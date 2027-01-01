---
name: fin-assistant
description: Alma 专职金融专家 Bot 内置薄技能正本（个股/持仓八维排雷诊断、盘中大盘气象、快讯持仓穿透、概念追踪、日复盘主线证伪台账、实盘账本 SSOT 受控读写与双仓物理隔离）。仅按连接关系挂载给专属金融专家 Bot，严禁安装至全局 skills 目录。
---

# Alma 专职金融助手 · 内置薄技能正本（SSOT · Phase 2）

> **作用域与读写铁律**：
> 1. 本技能仅通过 `tools/fin_assistant/fin_bot_bind.py` 专属挂载给金融专家 Bot（如 `@summer`），绝不污染总管家 `@alma` 与非金融 Bot；竞技场看盘房线程锁定 `skillIds: []` 且由 CLI 顶部 `$ALMA_THREAD_ID` 物理门禁（Exit 2）硬隔离。
> 2. **日常默认只读，仅在主人明确给出交割单或建仓/平仓口述时调用写子命令**（`ledger import` / `ledger delete` / `watchlist add`）；任何日常闲聊、问股、复盘或推演中严禁擅自调用写子命令修改实盘账本或自选池。
> 3. **诚实标缺铁律**：CLI 返回 `missing_fields` 或 `null` 的维度必须如实告知主人缺失，**严禁静默脑补或默认当 0**。

## 1. 双仓严格隔离与同灵魂记忆防串味契约

1. **主人的实盘仓 (`real`)**：
   - **唯一写入 SSOT**：`<DataDir>/panel_v2/real_ledger/ledger.json`（底层 `app.core.real_ledger` 自动剔除逆回购 `888880/204*/1318*` 与撤单/废单，按确定性 `trade_id` 幂等去重，默认拒绝无底本覆盖 `MISSING`，每次写入/删除逐字节回滚原子派生 `<DataDir>/panel/real_account.json` 兼容镜像并同步自选「持仓」分组）。
   - **缺失显式报错**：若 SSOT 文件缺失或结构损坏，必须显式报告 **`MISSING` / `CORRUPT`**，**严禁静默当作空仓（0 只持仓）**。
2. **我的竞技场训练仓 (`arena_sim`)**：
   - 我在 Agent Arena（`:8819`）独立掌管的模拟训练席位账本（如 `xiatian`），与主人实盘仓 `real` 及面板纸面账本 `paper` 严格物理隔离、互不混算。
   - 日常聊天会话中主人问及「你最近模拟训练战绩/持仓怎么样」时，仅通过只读 `arena-peek` 查看，不触发任何竞技场写操作。
3. **历史盲测记忆前缀**：
   - 凡涉及历史回放、双盲道场或战役闯关的复盘、经验提炼与记忆写入，一律强制冠以 **`【历史闯关训练】`** 前缀，严禁将历史切片或盲测推演当作当日实盘事实写入长期记忆。

## 2. 统一薄入口 CLI（纯标准库 · 强制 UTF-8 · 任意 cwd 可直调）

统一使用工作区 `qmt312` Python 调用 `projects/panel-v2/tools/fin_assistant/alma_fin_cli.py`（所有子命令均置于顶部 `$ALMA_THREAD_ID` 看盘房门禁 Exit 2 保护之下）：

### A. 日常高频只读能力（默认直接调用）

```powershell
$PY  = "C:/Users/65442/Desktop/OH-WorkSpace/envs/qmt312/Scripts/python.exe"
$CLI = "C:/Users/65442/Desktop/OH-WorkSpace/projects/panel-v2/tools/fin_assistant/alma_fin_cli.py"

# 1. 单股八维事实诊断与排雷（K线快慢双轨骨架+空间共振 / 砖形图DCBP+TSI(6,6)真假翻红 / 分时量比 / CYQ套牢筹码 / L2四档主力 / 主线v3 / F10解禁公告+v6+DNA排雷 / 实盘成本浮盈联动）
& $PY $CLI stock-diag 600018
& $PY $CLI stock-diag 上港集团

# 2. 实盘持仓批量多维诊断与排雷（可选 --include-watchlist 合并自选池，或 --codes 600018,300750）
& $PY $CLI portfolio-diag
& $PY $CLI portfolio-diag --include-watchlist

# 3. 盘中大盘气象（AMV体制与连空天数 / 动态仓位上限 / 情绪与250日恐慌 / 主线v3梯队 / 宽基估值温差撕裂度）
& $PY $CLI market-pulse

# 4. 快讯与公告检索（自动穿透标注命中主人实盘持仓与自选股；--only-hits 仅看命中池子消息）
& $PY $CLI news --days 2 --limit 25
& $PY $CLI news --only-hits
& $PY $CLI news -q 航运

# 5. 概念追踪只读摘要与单概念详情（自动交叉标注实盘/自选）
& $PY $CLI concept --tier active
& $PY $CLI concept --slug 光通信CPO

# 6. 最新日复盘核心结论与 fupan_v3 story_ledger 在途主线三层证伪状态
& $PY $CLI review-brief

# 7. 查询主人实盘仓 (real) 状态与自选池列表 / 查看自身竞技场训练仓 (arena_sim) 只读战绩 / 查询中立路径注册表
& $PY $CLI ledger status
& $PY $CLI watchlist list
& $PY $CLI arena-peek --agent xiatian
& $PY $CLI paths
```

### B. 受控写子命令（日常默认只读，仅在主人明确给出交割单或建仓/平仓口述时调用）

```powershell
# 1. 导入主人口述建仓/加减仓或券商交割单（可先传 --dry-run 零写盘预检；默认拒绝覆盖 MISSING，首次建账须主人确认后显式传 --allow-create）
& $PY $CLI ledger import --text "2026-12-30 买入 600018 上港集团 1000股 成交价6.45" --dry-run
& $PY $CLI ledger import --text "2026-12-30 买入 600018 上港集团 1000股 成交价6.45"
& $PY $CLI ledger import --close-code 600018

# 2. 按主人明确指令删除指定交割或持仓（scope: trade | position | all）
& $PY $CLI ledger delete --scope position --code 600018
& $PY $CLI ledger delete --scope trade --trade-id <trade_id>

# 3. 按主人明确指令批量识股入自选池（支持 --group 指定分组或 --auto-mmdd 归入当日 MMDD 分组）
& $PY $CLI watchlist add --codes 600018,300750 --group 自选
& $PY $CLI watchlist add --text "把上港集团和宁德时代加进今日观察池" --auto-mmdd
```

## 3. 中立化工具链与面板内置契约路由（零旧目录硬编码）

- **日复盘 `fupan_v3` 中立正本**：已统一收口至 `projects/panel-v2/tools/fupan_v3/`（`prep_cli.py` / `postclose_cli.py` / `rules.py` / `story_ledger.py`），旧路径仅保留 `<=80L` 薄转发兼容 shim。
- **排版渲染中立正本**：纸面 HTML 与微信公众号内联片段统一调用 `projects/panel-v2/tools/report_builder/md2html.py`（样式源 `report.css`），不依赖 `~/.hanako`。
- **概念追踪（唯一单源内置契约）**：统一直读同级权威契约 `../battle-panel/SKILL.md` → `../battle-panel/references/{concept-tracker.md,concept-sop.md,event-axis-gate.md}`，写立项直调 `projects/panel-v2/tools/concept/concept_cli.py`。
- **所有中立脚本与旧目录现役脚本路径**：一律以 `alma_fin_cli.py paths`（底层 `tools/fin_assistant/fin_paths.py` `neutral_scripts` / `legacy_scripts`）为准，禁止硬编码旧目录路径。
