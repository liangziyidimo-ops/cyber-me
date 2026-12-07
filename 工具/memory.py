#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博永生 · 记忆库工具

单一数据源：数据/memories.jsonl   每行一条 JSON。
被淘汰的记忆不删除，移到 数据/archive.jsonl 留痕。

分层：
    core   — 关于"这个人是谁"的稳定信息，默认层级，进主视图
    detail — 有用素材，进 07-细节与素材.md，不挤占主视图

用法：
    python memory.py add --type fact --title "..." --text "..." [--tier core|detail] [--tags a,b]
    python memory.py list [--type fact] [--tier core] [--limit 20]
    python memory.py show                     列出全部记录及其 id
    python memory.py archive <id前缀> [...]    把记录移入 archive（不是删除）
    python memory.py render
    python memory.py stats
"""
import argparse
import datetime
import json
import os
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "数据", "memories.jsonl")
ARCHIVE = os.path.join(ROOT, "数据", "archive.jsonl")
LIB = os.path.join(ROOT, "记忆库")

TYPES = {
    "event":  ("事件", "01-时间线.md", True),
    "pref":   ("偏好", "02-偏好与习惯.md", False),
    "fact":   ("事实", "03-事实库.md", False),
    "quote":  ("原话", "04-原话存档.md", True),
    "goal":   ("目标", "05-项目与目标.md", False),
    "person": ("人物", "06-人物与关系.md", False),
}
ORDER = list(TYPES.keys())
DETAIL_FILE = "07-细节与素材.md"

HEADER = (
    "<!-- 本文件由 工具/memory.py 自动生成，请勿手工修改。 -->\n"
    "<!-- 新增：python 工具/memory.py add --type ... --title ... --text ... -->\n\n"
)


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 读写

def _read_raw(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"  ! {os.path.basename(path)} 第 {lineno} 行不是合法 JSON，已跳过",
                      file=sys.stderr)
    return out


def _write_raw(path, recs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def _normalize(rec, i):
    rec.setdefault("id", f"legacy-{i}")
    rec.setdefault("ts", "")
    rec.setdefault("type", "fact")
    rec.setdefault("tier", "core")
    rec.setdefault("title", "")
    rec.setdefault("text", "")
    rec.setdefault("tags", [])
    return rec


def load():
    return [_normalize(r, i) for i, r in enumerate(_read_raw(DATA), 1)]


def append(rec):
    _write_raw(DATA, _read_raw(DATA) + [rec])


# ---------------------------------------------------------------- 渲染

def _day(rec):
    return (rec.get("date") or rec.get("ts") or "")[:10]


def _sort(records, by_time):
    if by_time:
        return sorted(records, key=lambda r: (_day(r), r.get("ts", "")))
    return sorted(records, key=lambda r: (-len(r.get("text", "")), _day(r)))


def _fmt(rec):
    d = _day(rec)
    tags = rec.get("tags") or []
    tag_s = ("  `" + "` `".join(tags) + "`") if tags else ""
    src = rec.get("source") or ""
    meta = " · ".join(x for x in (d, src) if x)
    head = f"### {rec.get('title') or '（无标题）'}{tag_s}"
    body = (rec.get("text") or "").strip().replace("\r\n", "\n")
    body = "\n".join("> " + ln if ln.strip() else ">" for ln in body.split("\n"))
    return f"{head}\n\n{body}\n\n<sub>{meta}</sub>\n"


def render():
    os.makedirs(LIB, exist_ok=True)
    records = load()
    core = [r for r in records if r.get("tier", "core") == "core"]
    detail = [r for r in records if r.get("tier", "core") != "core"]

    for t, (label, filename, by_time) in TYPES.items():
        items = _sort([r for r in core if r.get("type") == t], by_time)
        parts = [HEADER, f"# {label}（{len(items)} 条）\n\n"]
        if not items:
            parts.append("_暂无记录。_\n")
        for r in items:
            parts.append(_fmt(r) + "\n---\n\n")
        with open(os.path.join(LIB, filename), "w", encoding="utf-8") as f:
            f.write("".join(parts).rstrip() + "\n")

    # 细节层
    dp = [HEADER, f"# 细节与素材（{len(detail)} 条）\n\n",
          "> 有用但不够身份级的信息。需要时来翻，不必记住。\n\n"]
    if not detail:
        dp.append("_暂无记录。_\n")
    for t in ORDER:
        items = _sort([r for r in detail if r.get("type") == t], True)
        if not items:
            continue
        dp.append(f"## {TYPES[t][0]}\n\n")
        for r in items:
            dp.append(_fmt(r) + "\n---\n\n")
    with open(os.path.join(LIB, DETAIL_FILE), "w", encoding="utf-8") as f:
        f.write("".join(dp).rstrip() + "\n")

    # 索引
    n_core = len(core)
    counts = " · ".join(f"{TYPES[t][0]} {sum(1 for r in core if r.get('type') == t)}"
                        for t in ORDER)
    idx = [HEADER, "# 记忆索引\n\n",
           f"**核心 {n_core} 条**（关于我是谁）· 细节 {len(detail)} 条 · "
           f"已归档 {len(_read_raw(ARCHIVE))} 条\n\n", counts + "\n\n"]
    idx.append(f"| 类别 | 文件 |\n| --- | --- |\n")
    for t in ORDER:
        label, filename, _ = TYPES[t]
        idx.append(f"| {label} | [{filename}]({filename}) |\n")
    idx.append(f"| 细节素材 | [{DETAIL_FILE}]({DETAIL_FILE}) |\n")
    recent = sorted(core, key=lambda r: r.get("ts", ""), reverse=True)[:10]
    idx.append("\n## 最近核心记忆\n\n")
    if not recent:
        idx.append("_暂无记录。_\n")
    for r in recent:
        idx.append(f"- `{_day(r)}` **{r.get('title') or '（无标题）'}** — "
                   f"{(r.get('text') or '')[:60].replace(chr(10), ' ')}\n")
    with open(os.path.join(LIB, "09-索引.md"), "w", encoding="utf-8") as f:
        f.write("".join(idx).rstrip() + "\n")

    return len(records)


# ---------------------------------------------------------------- 命令

def cmd_add(args):
    text = (args.text or "").strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("错误：需要 --text（或用管道传入正文）", file=sys.stderr)
        return 2
    title = (args.title or text.split("\n")[0])[:60]
    tags = [x.strip() for x in (args.tags or "").split(",") if x.strip()]
    ts = now_iso() if not args.date else f"{args.date}T00:00:00+08:00"
    rec = {
        "id": datetime.datetime.now().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6],
        "ts": ts,
        "date": args.date or ts[:10],
        "type": args.type,
        "tier": args.tier,
        "title": title,
        "text": text,
        "tags": tags,
        "source": args.source or "conversation",
    }
    append(rec)
    n = render()
    print(f"已记录 [{TYPES[args.type][0]}/{args.tier}] {title}  ·  共 {n} 条")
    return 0


def cmd_list(args):
    records = load()
    if args.type:
        records = [r for r in records if r.get("type") == args.type]
    if args.tier:
        records = [r for r in records if r.get("tier", "core") == args.tier]
    records = sorted(records, key=lambda r: r.get("ts", ""), reverse=True)[: args.limit]
    for r in records:
        print(f"{_day(r)}  [{TYPES.get(r.get('type'), ('?',))[0]}/"
              f"{r.get('tier', 'core')}]  {r.get('title')}  ::  {(r.get('text') or '')[:60]}")
    print(f"\n共 {len(records)} 条")
    return 0


def cmd_show(args):
    for i, r in enumerate(load(), 1):
        print(f"{i:>3}. {r['id']}  [{TYPES.get(r.get('type'), ('?',))[0]}/"
              f"{r.get('tier', 'core')}]  {r.get('title')}")
    return 0


def cmd_archive(args):
    actives = _read_raw(DATA)
    archived = _read_raw(ARCHIVE)
    keep, moved = [], []
    for r in actives:
        rid = str(r.get("id", ""))
        if any(rid.startswith(p) for p in args.prefix):
            moved.append(r)
        else:
            keep.append(r)
    if not moved:
        print("没有匹配到任何记录。")
        return 1
    now = now_iso()
    for r in moved:
        r["archived_at"] = now
        r["archive_reason"] = args.reason or ""
    _write_raw(DATA, keep)
    _write_raw(ARCHIVE, archived + moved)
    render()
    for r in moved:
        print(f"  归档  {r.get('id')}  {r.get('title')}")
    print(f"\n已归档 {len(moved)} 条，剩余 {len(keep)} 条活跃记忆。")
    if args.reason:
        print(f"原因：{args.reason}")
    return 0


def cmd_stats(args):
    records = load()
    core = [r for r in records if r.get("tier", "core") == "core"]
    print(f"活跃 {len(records)} 条（核心 {len(core)} · 细节 {len(records) - len(core)}）"
          f" · 已归档 {len(_read_raw(ARCHIVE))} 条")
    for t in ORDER:
        n = sum(1 for r in records if r.get("type") == t)
        if n:
            print(f"  {TYPES[t][0]:<4} {n}")
    days = sorted({_day(r) for r in records if _day(r)})
    if days:
        print(f"时间跨度：{days[0]} → {days[-1]}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="赛博永生记忆库")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="新增一条记忆")
    a.add_argument("--type", choices=ORDER, default="fact")
    a.add_argument("--tier", choices=["core", "detail"], default="core")
    a.add_argument("--title", default="")
    a.add_argument("--text", default="")
    a.add_argument("--tags", default="")
    a.add_argument("--date", default="", help="YYYY-MM-DD，留空取当前时间")
    a.add_argument("--source", default="", help="来源，默认 conversation")
    a.set_defaults(func=cmd_add)

    l = sub.add_parser("list", help="列出记忆")
    l.add_argument("--type", choices=ORDER, default="")
    l.add_argument("--tier", choices=["core", "detail"], default="")
    l.add_argument("--limit", type=int, default=20)
    l.set_defaults(func=cmd_list)

    sh = sub.add_parser("show", help="列出全部记录及 id")
    sh.set_defaults(func=cmd_show)

    ar = sub.add_parser("archive", help="把记录移入 archive（不是删除）")
    ar.add_argument("prefix", nargs="+")
    ar.add_argument("--reason", default="")
    ar.set_defaults(func=cmd_archive)

    r = sub.add_parser("render", help="重新生成 Markdown")
    r.set_defaults(func=lambda _a: print(f"已渲染，共 {render()} 条") or 0)

    s = sub.add_parser("stats", help="统计")
    s.set_defaults(func=cmd_stats)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
