#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""赛博永生 · 记忆库工具

单一数据源：数据/memories.jsonl   每行一条 JSON，只追加，不覆写。
渲染输出：记忆库/*.md             自动生成，勿手改。

用法：
    python memory.py add --type fact --title "..." --text "..." [--tags a,b] [--date 2026-12-08]
    python memory.py list [--type fact] [--limit 20]
    python memory.py render
    python memory.py stats
"""
import argparse
import datetime
import json
import os
import re
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "数据", "memories.jsonl")
LIB = os.path.join(ROOT, "记忆库")

# type -> (中文名, 目标文件, 是否按时间排序)
TYPES = {
    "event":  ("事件", "01-时间线.md", True),
    "pref":   ("偏好", "02-偏好与习惯.md", False),
    "fact":   ("事实", "03-事实库.md", False),
    "quote":  ("原话", "04-原话存档.md", True),
    "goal":   ("目标", "05-项目与目标.md", False),
    "person": ("人物", "06-人物与关系.md", False),
}
ORDER = list(TYPES.keys())

HEADER = (
    "<!-- 本文件由 工具/memory.py 自动生成，请勿手工修改。 -->\n"
    "<!-- 要新增记忆：python 工具/memory.py add --type ... --title ... --text ... -->\n\n"
)


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def ensure_dirs():
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    os.makedirs(LIB, exist_ok=True)


def load():
    if not os.path.exists(DATA):
        return []
    out = []
    with open(DATA, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                print(f"  ! 第 {lineno} 行不是合法 JSON，已跳过", file=sys.stderr)
                continue
            rec.setdefault("id", f"legacy-{lineno}")
            rec.setdefault("ts", "")
            rec.setdefault("type", "fact")
            rec.setdefault("title", "")
            rec.setdefault("text", "")
            rec.setdefault("tags", [])
            out.append(rec)
    return out


def append(rec):
    ensure_dirs()
    line = json.dumps(rec, ensure_ascii=False, sort_keys=True)
    with open(DATA, "a", encoding="utf-8") as f:
        f.write(line + "\n")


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
    ensure_dirs()
    records = load()
    by_type = {t: [] for t in TYPES}
    for r in records:
        by_type.setdefault(r.get("type", "fact"), []).append(r)

    for t, (label, filename, by_time) in TYPES.items():
        items = _sort(by_type.get(t, []), by_time)
        parts = [HEADER, f"# {label}（{len(items)} 条）\n\n"]
        if not items:
            parts.append("_暂无记录。_\n")
        for r in items:
            parts.append(_fmt(r) + "\n---\n\n")
        with open(os.path.join(LIB, filename), "w", encoding="utf-8") as f:
            f.write("".join(parts).rstrip() + "\n")

    # 索引
    counts = " · ".join(f"{TYPES[t][0]} {len(by_type.get(t, []))}" for t in ORDER)
    idx = [HEADER, "# 记忆索引\n\n", f"总计 **{len(records)}** 条记忆：{counts}\n\n"]
    idx.append("| 类别 | 文件 | 条数 |\n| --- | --- | --- |\n")
    for t in ORDER:
        label, filename, _ = TYPES[t]
        idx.append(f"| {label} | [{filename}]({filename}) | {len(by_type.get(t, []))} |\n")
    recent = sorted(records, key=lambda r: r.get("ts", ""), reverse=True)[:10]
    idx.append("\n## 最近 10 条\n\n")
    if not recent:
        idx.append("_暂无记录。_\n")
    for r in recent:
        idx.append(f"- `{_day(r)}` **{r.get('title') or '（无标题）'}** — "
                   f"{(r.get('text') or '')[:60].replace(chr(10), ' ')}\n")
    with open(os.path.join(LIB, "09-索引.md"), "w", encoding="utf-8") as f:
        f.write("".join(idx).rstrip() + "\n")

    return len(records)


def cmd_add(args):
    text = (args.text or "").strip()
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read().strip()
    if not text:
        print("错误：需要 --text（或用管道传入正文）", file=sys.stderr)
        return 2
    title = (args.title or text.split("\n")[0])[:60]
    tags = [x.strip() for x in (args.tags or "").split(",") if x.strip()]
    ts = now_iso() if not args.date else f"{args.date}T00:00:00+00:00"
    rec = {
        "id": datetime.datetime.now().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6],
        "ts": ts,
        "date": args.date or ts[:10],
        "type": args.type,
        "title": title,
        "text": text,
        "tags": tags,
        "source": args.source or "conversation",
    }
    append(rec)
    n = render()
    print(f"已记录 [{TYPES[args.type][0]}] {title}  ·  共 {n} 条")
    return 0


def cmd_list(args):
    records = load()
    if args.type:
        records = [r for r in records if r.get("type") == args.type]
    records = sorted(records, key=lambda r: r.get("ts", ""), reverse=True)[: args.limit]
    for r in records:
        print(f"{_day(r)}  [{TYPES.get(r.get('type'), ('?',))[0]}]  "
              f"{r.get('title')}  ::  {(r.get('text') or '')[:70]}")
    print(f"\n共 {len(records)} 条")
    return 0


def cmd_stats(args):
    records = load()
    print(f"总计 {len(records)} 条记忆")
    for t in ORDER:
        n = sum(1 for r in records if r.get("type") == t)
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
    a.add_argument("--title", default="")
    a.add_argument("--text", default="")
    a.add_argument("--tags", default="")
    a.add_argument("--date", default="", help="YYYY-MM-DD，留空取当前时间")
    a.add_argument("--source", default="", help="来源，默认 conversation")
    a.set_defaults(func=cmd_add)

    l = sub.add_parser("list", help="列出记忆")
    l.add_argument("--type", choices=ORDER, default="")
    l.add_argument("--limit", type=int, default=20)
    l.set_defaults(func=cmd_list)

    r = sub.add_parser("render", help="重新生成 Markdown")
    r.set_defaults(func=lambda _a: print(f"已渲染，共 {render()} 条") or 0)

    s = sub.add_parser("stats", help="统计")
    s.set_defaults(func=cmd_stats)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
