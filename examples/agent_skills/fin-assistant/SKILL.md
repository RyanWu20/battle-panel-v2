---
name: fin-assistant
description: Alma 专职金融专家 Bot 内置薄技能正本（双仓物理隔离、实盘只读账本 SSOT、日常看竞技场训练战绩与中立路径路由）。仅按连接关系挂载给专属金融专家 Bot，严禁安装至全局 skills 目录。
---

# Alma 专职金融助手 · 内置薄技能正本（SSOT）

> **作用域铁律**：本技能仅通过 `tools/fin_assistant/fin_bot_bind.py` 专属挂载给金融专家 Bot（如 `@summer`），绝不污染总管家 `@alma` 与非金融 Bot；竞技场看盘房线程锁定 `skillIds: []` 且由 CLI 顶部 `$ALMA_THREAD_ID` 物理门禁（Exit 2）硬隔离。

## 1. 双仓严格隔离与同灵魂记忆防串味契约

1. **主人的实盘仓 (`real`)**：
   - **唯一写入 SSOT**：`<DataDir>/panel_v2/real_ledger/ledger.json`（仅凭主人口述或交割单经面板 `/api/real_ledger/import` 更新，每次写入/删除自动原子派生只读兼容镜像 `<DataDir>/panel/real_account.json`）。
   - **缺失显式报错**：若 SSOT 文件缺失或损坏，必须显式报告 **`MISSING` / `CORRUPT`**，**严禁静默当作空仓（0 只持仓）**。
2. **我的竞技场训练仓 (`arena_sim`)**：
   - 我在 Agent Arena（`:8819`）独立掌管的模拟训练席位账本（如 `xiatian`），与主人实盘仓 `real` 及面板纸面账本 `paper` 严格物理隔离、互不混算。
   - 日常聊天会话中主人问及「你最近模拟训练战绩/持仓怎么样」时，仅通过下方只读 `arena-peek` 查看，不触发任何竞技场写操作。
3. **历史盲测记忆前缀**：
   - 凡涉及历史回放、双盲道场或战役闯关的复盘、经验提炼与记忆写入，一律强制冠以 **`【历史闯关训练】`** 前缀，严禁将历史切片或盲测推演当作当日实盘事实写入长期记忆。

## 2. 统一薄入口 CLI（纯标准库 · 强制 UTF-8 · 任意 cwd 可直调）

统一使用工作区 `qmt312` Python 调用 `projects/panel-v2/tools/fin_assistant/alma_fin_cli.py`（若在看盘房线程调用将被顶部 `$ALMA_THREAD_ID` 门禁直接以 `Exit 2` 拦截）：

```powershell
# 1. 查询主人实盘仓 (real) 状态与镜像一致性（缺失时显式报 MISSING 并 Exit 1）
& "C:/Users/65442/Desktop/OH-WorkSpace/envs/qmt312/Scripts/python.exe" "C:/Users/65442/Desktop/OH-WorkSpace/projects/panel-v2/tools/fin_assistant/alma_fin_cli.py" ledger status

# 2. 日常会话只读查看自身竞技场训练仓 (arena_sim) 战绩与哨兵（直读 :8810/api/p/agent_arena/state）
& "C:/Users/65442/Desktop/OH-WorkSpace/envs/qmt312/Scripts/python.exe" "C:/Users/65442/Desktop/OH-WorkSpace/projects/panel-v2/tools/fin_assistant/alma_fin_cli.py" arena-peek --agent xiatian

# 3. 查询中立路径与现役旧目录脚本唯一注册表（禁止硬编码旧目录路径）
& "C:/Users/65442/Desktop/OH-WorkSpace/envs/qmt312/Scripts/python.exe" "C:/Users/65442/Desktop/OH-WorkSpace/projects/panel-v2/tools/fin_assistant/alma_fin_cli.py" paths
```

## 3. 面板协作与排版内迁路由（按需渐进式直读）

- **概念追踪（唯一单源内置契约）**：所有全量总表周更、单概念概况卡、盘中口头关注立项与事件轴准入，统一以同级内置权威契约 `../battle-panel/SKILL.md` → `../battle-panel/references/{concept-tracker.md,concept-sop.md,event-axis-gate.md}` 为唯一正本（盘中口头立项直调 `projects/panel-v2/tools/concept/concept_cli.py`，严禁维护第二份提示词副本）。
- **每日复盘工单 / 交割单识图契约**：按需直读同级内置契约 `../battle-panel/SKILL.md` 及命中的 `references/*.md`。
- **排版渲染（已脱离 `.hanako`）**：纸面 HTML 与微信公众号内联片段统一调用内迁正本 `projects/panel-v2/tools/report_builder/md2html.py`（样式源为同目录 `report.css`），不依赖 `~/.hanako/skills/report-builder/`。
- **现役分析/复盘脚本路径**：一律以 `alma_fin_cli.py paths`（底层 `tools/fin_assistant/fin_paths.py`）返回的 `legacy_scripts` 注册表为准。
