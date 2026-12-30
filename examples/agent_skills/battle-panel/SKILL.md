---
name: battle-panel
description: BattlePanel 作战面板 v2 内置只读权威协作契约。面向多宿主 AI（Tier 1: Alma 专属专家 Bot / HANA / Claude Code / Codex / Gemini CLI；Tier 2: Workbuddy / Cursor；Tier 3: 豆包 / 网页端），按工单路径直读命中章节并输出至沙箱 output/ 目录，由面板提交闸门校验并原子落盘。
---

# BattlePanel 作战面板 · 内置只读权威协作契约

> 本目录随 BattlePanel 构建脚本（`build_patch.ps1` / `build_portable.ps1`）**整体只读内置**，是唯一权威契约源（Single Source of Truth）。采用**渐进式披露（Progressive Disclosure）**：按工单 `task.md` 指引只读取命中的 `references/` 文件，零私有平台或私有 MCP 绑定。

## 1. 内置只读权威源与工单直读规范（已废弃全量复制）

- **无需把本目录复制到全局 skills，也无需新建手写 `workspace.json`**：
  - BattlePanel 通过 `TaskRun` 工单（`<DataDir>/panel_v2/agent_runs/<run_id>/task.md`）动态注入所有路径（统一 POSIX 正斜杠，兼容 Windows 中文与空格路径）及本机 Python 绝对路径；
  - 外部宿主按 `task.md` 中列出的只读路径**直读**本文件及命中章节即可，规则随面板热更新永不漂移；
  - 如需日常口头唤起，可在面板「设置 → AI 协作宿主」一键挂载极轻门牌（`SKILL.md` <= 30 行 + 3 行 `locator.json`），零业务正文副本；历史遗留 `workspace.json` 仅作只读兼容参考。
- **沙箱输出与安全纪律**：工单运行的工作目录固定在外部 `<DataDir>/panel_v2/agent_runs/<run_id>/`（符合 `assert_cwd_not_in_app()`），仅允许以 **UTF-8 无 BOM** 写入 `<run_dir>/output/`（如 `draft.md`、`draft.json`），由 `tools/agent_bridge` 执行信封校验、四表结构校验、写前自动快照、乐观锁比对与 `os.replace` 原子落盘。

---

## 2. 渐进式披露 · 按需加载路由表

> **重要**：执行任务时，**只读取下表命中的 reference 文件**，不要一次性加载无关参考文档。

| 任务类型 / 意图 | 允许宿主层级 | 按需读取的参考文件 | 工单产物与最终落点 |
|---|---|---|---|
| `daily_review`：写每日复盘 / 接入自有复盘 | Tier 1 / 2 / 3 | `references/daily-review.md` + `references/data-sources.md` | 工单 `output/draft.md` → `<WorkspaceDir>/夏天-activity/每日复盘/日复盘 YYYY-MM-DD.md`（可选 `output/alert_drafts.json`） |
| `concept_master`：更新概念追踪全量总表 | **仅限 Tier 1 / 2（需本地 FS）** | `references/concept-tracker.md` + `references/concept-sop.md` + `references/event-axis-gate.md` + `references/data-sources.md` | 消费预处理简报，写工单 `output/draft.md` → `<WorkspaceDir>/夏天-activity/概念追踪/概念与催化总表.md`（可选 `output/event_updates.json`） |
| `concept_card`：新增/更新单概念概况卡 | Tier 1 / 2 / 3 | `references/concept-tracker.md` + `references/concept-sop.md` + `references/event-axis-gate.md` + `references/data-sources.md` | 工单 `output/draft.md`（或带 `BP-RUN` 信封文本）→ `<WorkspaceDir>/夏天-activity/概念追踪/{概念名}/概况.md` |
| **盘中口头关注 / 新建概念立项（无工单口头触发）** | Tier 1（本地 FS） | `references/concept-tracker.md` + `references/concept-sop.md`（§盘中口头关注与新建概念立项流程） | 直调 `tools/concept/concept_cli.py`（`inspect` / `add-active` / `add-watch` / `update-card` / `rollback`），原子过检落盘 `概念与催化总表.md`、`{slug}/概况.md` 与 `concept_config.json`，严禁裸写总表 |
| `stock_deep` / `quick_ask`：个股报告 / 随手问 | Tier 1 / 2 / 3 | `references/data-sources.md` | 仅留存工单 `output/` 或剪贴板，**严禁写入** `每日复盘/` 或 `概念追踪/` |
| `ledger_extract`：持仓/交割单结构化提取 | Tier 1 / 2 / 3 | `references/real-ledger-import.md` | 工单 `output/draft.json` 供前端预览确认，不自动覆写 `ledger.json` |
| **找回旧版数据包并安全迁移/绑定** | Tier 1 / 2 | `references/migrate-old-data.md` | `<PortableRoot>/data/` 与 `<PortableRoot>/state/launcher.json` |

---

## 3. 全局三条铁律（所有宿主必须严守）

1. **确定性预处理优先、严禁编造数字**：所有涨跌幅、成交额、拥挤分位、连板梯队、扣 `880008` β 超额与回撤必须来自本地确定性预处理简报或 `<DataDir>` 真实文件（前复权 `qfq`）；缺失项写 `—`，绝不臆测。
2. **工具中立与严格信源溯源**：不依赖任何私有定时任务或私有财经 MCP；外部政策/公告催化一律标明**发布日期、信源名称、原始 URL 或公告编号、信源级别（`一手公告` / `官方文件` / `二手转述`）**，严禁把旧研报当新催化翻炒。
3. **冷热分离与防暴跌熔断**：总表只保留四张结构化表 + 最近 1 期摘要 + 上周预测核销台账（历史周评归档 `_archive/weekly_notes/`），单卡 `§3` 只保留最新 1–2 期判断（旧评归档 `_archive/cards/`）；增量维护严禁无故删行，有效行数异常暴跌将触发 `CONTENT_SHRINK_GUARD` 熔断。
