#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博永生 · GitHub 同步器（只用标准库，不依赖 git）

把本地记忆库推送为 GitHub 仓库内容。使用 Git Data API：
一次同步 = **一个原子 commit**，而不是每个文件一个 commit。

凭证查找顺序：
    1. 环境变量 GITHUB_TOKEN / GH_TOKEN
    2. .secrets/github.json   {"token": "...", "owner": "...", "repo": "..."}
    3. .secrets/github_token  纯文本 token

用法：
    python github_sync.py check     # 检查 token / 仓库 / 待推送
    python github_sync.py init      # 仓库不存在则创建（私有）
    python github_sync.py push      # 推送变化（单次原子提交）
    python github_sync.py reset     # 重建基线：把全部文件压成一个初始提交
"""
import argparse
import base64
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

def find_root(start=None):
    """向上找到含 .gitignore 的目录作为仓库根。"""
    d = os.path.abspath(start or os.path.dirname(os.path.abspath(__file__)))
    for _ in range(6):
        if os.path.exists(os.path.join(d, ".gitignore")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


ROOT = find_root()
SECRETS = os.path.join(ROOT, ".secrets")
CFG = os.path.join(SECRETS, "github.json")
TOKEN_FILE = os.path.join(SECRETS, "github_token")

INCLUDE = ["README.md", ".gitignore", "thoughts", "knowledge", "works", "timeline", "schema"]
# 历史遗留目录：本地已废弃，远端也要清掉，否则会留下孤儿副本
LEGACY = ["记忆库", "数据", "工具", "档案"]
EXCLUDE_NAMES = {"__pycache__", ".secrets"}
EXCLUDE_EXT = {".pyc", ".pyo"}
API = "https://api.github.com"


# ---------------------------------------------------------------- HTTP

def api(method, path, token, payload=None, attempts=3):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    last = (0, {})
    for i in range(attempts):
        req = urllib.request.Request(API + path, data=data, method=method)
        req.add_header("Authorization", "Bearer " + token)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "cyber-me-sync/2.0")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                body = resp.read().decode("utf-8")
                return resp.status, (json.loads(body) if body.strip() else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                last = (e.code, json.loads(raw))
            except json.JSONDecodeError:
                last = (e.code, {"raw": raw})
            # 5xx 才重试；4xx 是逻辑错误，重试无意义
            if e.code < 500:
                return last
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            last = (0, {"raw": f"网络错误: {reason}"})
        if i < attempts - 1:
            time.sleep(1.5 * (i + 1))
    return last


def repo_api(cfg, method, path, payload=None):
    return api(method, f"/repos/{cfg['owner']}/{cfg['repo']}" + path, cfg["token"], payload)


# ---------------------------------------------------------------- 配置

def load_config():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    owner = os.environ.get("GITHUB_OWNER") or ""
    repo = os.environ.get("GITHUB_REPO") or "cyber-me"
    if os.path.exists(CFG):
        try:
            with open(CFG, encoding="utf-8") as f:
                c = json.load(f)
            token = token or c.get("token", "")
            owner = owner or c.get("owner", "")
            repo = c.get("repo") or repo
        except (json.JSONDecodeError, OSError):
            pass
    if not token and os.path.exists(TOKEN_FILE):
        token = open(TOKEN_FILE, encoding="utf-8").read().strip()
    return {"token": token.strip(), "owner": owner.strip(), "repo": repo.strip()}


# ---------------------------------------------------------------- 本地文件

def iter_files():
    for item in INCLUDE:
        p = os.path.join(ROOT, item)
        if os.path.isfile(p):
            yield item.replace("\\", "/"), p
        elif os.path.isdir(p):
            for base, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES]
                for fn in sorted(files):
                    if os.path.splitext(fn)[1].lower() in EXCLUDE_EXT:
                        continue
                    full = os.path.join(base, fn)
                    yield os.path.relpath(full, ROOT).replace("\\", "/"), full


def local_snapshot():
    snap = {}
    for rel, full in iter_files():
        raw = open(full, "rb").read()
        h = hashlib.sha1()
        h.update(b"blob %d\0" % len(raw))
        h.update(raw)
        snap[rel] = (raw, h.hexdigest())
    return snap


def in_scope(path):
    for item in INCLUDE + LEGACY:
        if path == item or path.startswith(item + "/"):
            return True
    return False


# ---------------------------------------------------------------- 远端状态

def remote_state(cfg, branch):
    """返回 (commit_sha, tree_sha, {path: blob_sha})；空仓库时前两项为 None。"""
    code, ref = repo_api(cfg, "GET", f"/git/ref/heads/{branch}")
    if code != 200:
        return None, None, {}
    commit_sha = ref["object"]["sha"]
    code, commit = repo_api(cfg, "GET", f"/git/commits/{commit_sha}")
    if code != 200:
        return commit_sha, None, {}
    tree_sha = commit["tree"]["sha"]
    code, tree = repo_api(cfg, "GET", f"/git/trees/{tree_sha}?recursive=1")
    blobs = {}
    if code == 200:
        for e in tree.get("tree", []):
            if e.get("type") == "blob":
                blobs[e["path"]] = e["sha"]
    return commit_sha, tree_sha, blobs


def plan(cfg, snap, branch):
    commit_sha, tree_sha, remote = remote_state(cfg, branch)
    adds = [p for p in snap if p not in remote]
    updates = [p for p in snap if p in remote and remote[p] != snap[p][1]]
    deletes = [p for p in remote if in_scope(p) and p not in snap]
    return commit_sha, tree_sha, adds, updates, deletes


# ---------------------------------------------------------------- 写操作

def ensure_repo(cfg, private=True):
    code, body = api("GET", f"/repos/{cfg['owner']}/{cfg['repo']}", cfg["token"])
    if code == 200:
        print(f"仓库已存在：https://github.com/{cfg['owner']}/{cfg['repo']}")
        return True
    if code not in (404, 0):
        print(f"检查仓库失败（HTTP {code}）：{body}")
        if code in (401, 403):
            print("  → token 无效、已撤销或权限不足")
        return False
    code, body = api("POST", "/user/repos", cfg["token"], {
        "name": cfg["repo"],
        "description": "赛博永生 · 我的记忆库",
        "private": private,
        "auto_init": False,
    })
    if code in (200, 201):
        print(f"已创建仓库：https://github.com/{cfg['owner']}/{cfg['repo']}")
        return True
    print(f"创建仓库失败（HTTP {code}）：{body}")
    return False


def commit_files(cfg, snap, branch, message, orphans=False):
    """用 Git Data API 一次性提交，返回新 commit sha。"""
    if orphans:
        base_tree, parent, tree_sha = None, None, None
        old_sha, _, _ = remote_state(cfg, branch)
        paths = sorted(snap)
        deletes = []
    else:
        parent, tree_sha, adds, updates, deletes = plan(cfg, snap, branch)
        old_sha = parent
        paths = sorted(adds + updates)
        if not paths and not deletes:
            return None, (0, 0, 0)

    entries = []
    for rel in paths:
        raw = snap[rel][0]
        code, blob = repo_api(cfg, "POST", "/git/blobs", {
            "content": base64.b64encode(raw).decode("ascii"),
            "encoding": "base64",
        })
        if code not in (200, 201):
            raise RuntimeError(f"上传 blob 失败 {rel}（HTTP {code}）：{str(blob)[:200]}")
        entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    if not orphans:
        for rel in deletes:
            entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": None})

    tree_payload = {"tree": entries}
    if tree_sha:
        tree_payload["base_tree"] = tree_sha
    code, nt = repo_api(cfg, "POST", "/git/trees", tree_payload)
    if code not in (200, 201):
        raise RuntimeError(f"建 tree 失败（HTTP {code}）：{str(nt)[:300]}")

    cp = {"message": message, "tree": nt["sha"]}
    if parent:
        cp["parents"] = [parent]
    code, nc = repo_api(cfg, "POST", "/git/commits", cp)
    if code not in (200, 201):
        raise RuntimeError(f"建 commit 失败（HTTP {code}）：{str(nc)[:300]}")

    if old_sha:
        code, body = repo_api(cfg, "PATCH", f"/git/refs/heads/{branch}",
                              {"sha": nc["sha"], "force": bool(orphans)})
    else:
        code, body = repo_api(cfg, "POST", "/git/refs",
                              {"ref": f"refs/heads/{branch}", "sha": nc["sha"]})
    if code not in (200, 201):
        raise RuntimeError(f"更新分支失败（HTTP {code}）：{str(body)[:300]}")
    return nc["sha"], (len(paths), 0, len(deletes))


def default_branch(cfg):
    code, body = api("GET", f"/repos/{cfg['owner']}/{cfg['repo']}", cfg["token"])
    if code == 200 and isinstance(body, dict):
        return body.get("default_branch") or "main"
    return "main"


# ---------------------------------------------------------------- 命令

def main(argv=None):
    p = argparse.ArgumentParser(description="把记忆库同步到 GitHub（原子提交）")
    p.add_argument("cmd", choices=["check", "init", "push", "reset"])
    p.add_argument("-m", "--message", default="记忆更新")
    p.add_argument("--public", action="store_true", help="创建公开仓库（默认私有）")
    args = p.parse_args(argv)

    cfg = load_config()
    snap = local_snapshot()
    print(f"本地文件 {len(snap)} 个")

    if not cfg["token"]:
        print("\n未配置 GitHub token。任选一种：")
        print("  A. 把 token 写进 .secrets/github_token")
        print("  B. 写 .secrets/github.json: "
              '{"token": "ghp_xxx", "owner": "用户名", "repo": "cyber-me"}')
        print("  C. 设置环境变量 GITHUB_TOKEN")
        return 2

    if not cfg["owner"]:
        code, body = api("GET", "/user", cfg["token"])
        if code != 200:
            print(f"无法用该 token 获取账号信息（HTTP {code}）：{body}")
            return 1
        cfg["owner"] = body.get("login", "")
        print(f"token 属于账号：{cfg['owner']}")

    if args.cmd == "check":
        code, body = api("GET", f"/repos/{cfg['owner']}/{cfg['repo']}", cfg["token"])
        print(f"账号 {cfg['owner']} · 仓库 {cfg['repo']} · "
              + ("已存在" if code == 200 else f"不存在（HTTP {code}）"))
        if code == 200:
            branch = body.get("default_branch", "main")
            _, _, adds, updates, deletes = plan(cfg, snap, branch)
            print(f"分支 {branch} · 新增 {len(adds)} · 修改 {len(updates)} · 删除 {len(deletes)}")
            for x in adds:
                print(f"  + {x}")
            for x in updates:
                print(f"  ~ {x}")
            for x in deletes:
                print(f"  - {x}")
        return 0

    if args.cmd == "init":
        if not ensure_repo(cfg, private=not args.public):
            return 1
        print("提示：仓库为空，运行 push 即可写入首个提交。")
        return 0

    if args.cmd == "push":
        if not ensure_repo(cfg, private=not args.public):
            return 1
        branch = default_branch(cfg)
        try:
            sha, (n_new, _, n_del) = commit_files(cfg, snap, branch, args.message)
        except RuntimeError as e:
            print(f"推送失败：{e}")
            return 1
        if sha is None:
            print("没有变化，无需推送。")
            return 0
        print(f"已提交 {sha[:7]}：新增/更新 {n_new} 个文件，删除 {n_del} 个 → "
              f"https://github.com/{cfg['owner']}/{cfg['repo']}/commit/{sha}")
        return 0

    if args.cmd == "reset":
        branch = default_branch(cfg)
        print("⚠ 重建基线：将丢弃远端全部历史，把当前文件压成一个初始提交。")
        try:
            sha, (n_new, _, _) = commit_files(cfg, snap, branch, args.message, orphans=True)
        except RuntimeError as e:
            print(f"重建失败：{e}")
            return 1
        print(f"基线已重建为 {sha[:7]}，共 {n_new} 个文件 → "
              f"https://github.com/{cfg['owner']}/{cfg['repo']}/commit/{sha}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
