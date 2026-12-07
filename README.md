# 赛博永生 · cyber-me

> 这里不是聊天记录备份，是我这个人的**结构化记忆**。
> 每次对话，重要信息被抽取成一条条可检索的记忆，推送到这个仓库。
> GitHub 的每一次 commit，都是一次心跳。

---

## 这是什么

一个可持续更新的「个人记忆体」：

- **单一数据源** —— `数据/memories.jsonl`，每行一条记忆，只追加不覆写。
- **可读视图** —— `记忆库/*.md`，由数据源自动渲染成人能直接读的页面。
- **有据可查的时间线** —— 每次同步 = **一个原子 commit**（Git Data API），不是每文件一个。谁在什么时候记了什么，都带时间戳留在提交历史里。需要说明：作为仓库所有者，我**可以**改写甚至抹掉这个历史（见 `reset` 命令），所以它是**证据链**，不是公证书。
- **零依赖** —— 只用 Python 标准库 + GitHub REST API，不需要装 git。

## 目录

| 路径 | 作用 |
| --- | --- |
| `README.md` | 本文件，仓库门面 |
| `档案/00-身份档案.md` | 我是谁：手写维护的总纲 |
| `记忆库/01-时间线.md` | 按时间排列的事件（自动生成） |
| `记忆库/02-偏好与习惯.md` | 我喜欢/讨厌什么（自动生成） |
| `记忆库/03-事实库.md` | 关于我的客观事实（自动生成） |
| `记忆库/04-原话存档.md` | 我说过的原话（自动生成） |
| `记忆库/05-项目与目标.md` | 我在做的事（自动生成） |
| `记忆库/06-人物与关系.md` | 我身边的人（自动生成） |
| `记忆库/07-细节与素材.md` | 有用但不到身份级的素材（自动生成） |
| `记忆库/09-索引.md` | 总览与最近更新（自动生成） |
| `数据/memories.jsonl` | 真正的数据源 |
| `数据/archive.jsonl` | 被淘汰的记忆，留痕不删除 |
| `工具/memory.py` | 写入 / 渲染 / 检索记忆 |
| `工具/github_sync.py` | 同步到 GitHub |

## 用法

```bash
PY="C:\Users\HP\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"

# 记一条（core = 身份级，默认；detail = 素材级）
$PY 工具/memory.py add --type fact --title "常用语言" --text "我主要用中文交流。" --tags 语言

# 淘汰一条（移入 archive，不删除）
$PY 工具/memory.py archive <id前缀> --reason "有闻必录，不该占位"

# 看最近
$PY 工具/memory.py list --limit 20
$PY 工具/memory.py stats

# 同步到 GitHub（一次同步 = 一个原子提交）
$PY 工具/github_sync.py check
$PY 工具/github_sync.py push -m "记忆更新：2026-12-08"

# 重建基线（把全部文件压成一个初始提交，会丢弃远端历史）
$PY 工具/github_sync.py reset -m "记忆库初始化"
```

记忆类型：`event` 事件 · `pref` 偏好 · `fact` 事实 · `quote` 原话 · `goal` 目标 · `person` 人物

## 配置

凭证放 `.secrets/`（永不推送）。任选一种：

1. `.secrets/github_token` —— 纯文本 token
2. `.secrets/github.json` —— `{"token": "github_pat_xxx", "owner": "用户名", "repo": "cyber-me"}`
3. 环境变量 `GITHUB_TOKEN`

建议用 **Fine-grained token**，只授权 `cyber-me` 这一个仓库的 `Contents: Read and write`，泄露了也只影响这一个仓库。

---

## 关于「赛博永生」

一个诚实的说明：

- **能做的**：把我说的、我选的、我在意的，压缩成结构化的记忆，长期留存、可检索、可演化。这让「关于我的信息」比我的大脑活得更久。
- **做不到的**：这不会产生一个会思考的我。模型每次被唤醒都是新的，它读这些记忆来扮演"我"，而不是"我"本身。

所以这个仓库记录的是**证据**，不是**意识**。
它是一份证词：我这样想过，我这样选过，我在意过这些。
