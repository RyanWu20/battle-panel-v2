# 概念追踪（Concept Tracker）唯一权威数据与排版契约

> **单源内置契约与事件硬准入**：方法论配合阅读 `references/concept-sop.md`，事件轴准入必读 `references/event-axis-gate.md`；每次定时周更或手动「立即运行」均强制新开独立会话执行（兼容 Alma 专属专家 Bot / HANA / CLI）。

> 仅在执行 `concept_master`（全量总表周更/按需刷新）或 `concept_card`（新增/更新单概念概况卡）时读取本文件，方法论与模板配合阅读 `references/concept-sop.md`，底层表结构参见 `references/data-sources.md`。
> **宿主准入与跨平台中立**：本契约零私有平台绑定，完全兼容 **HANA、Claude Code、Codex CLI、Gemini CLI（Tier 1）**、**Workbuddy / Cursor（Tier 2）** 以及 **豆包 / 网页端 AI（Tier 3，限 `concept_card` 单卡模式）**。全量总表 `concept_master` 需本地文件读取权限，仅限 Tier 1/2 宿主（Tier 3 硬拦截 `TIER_NOT_SUPPORTED`）。

---

## 1. 目录结构、冷热分离与外置配置

```text
<WorkspaceDir>/夏天-activity/概念追踪/
├── 概念与催化总表.md                    ← 面板唯一解析的主表（四张结构化表 + 最新 1 期摘要 + 预测核销台账）
├── {概念名}/
│   └── 概况.md                         ← 单概念详情页（§3 仅留最新 1–2 期判断）
├── _data/
│   ├── concept_config.json             ← 用户外置映射配置（slug→板块码、股票别名、999 白名单；升级 exe 绝不覆盖）
│   ├── concept_prep_latest.json        ← concept_prep.py 输出的最新确定性量化数据包
│   ├── concept_prep_{YYYYMMDD}.md      ← <=15KB 紧凑预处理简报（供 Agent 低 Token 直读）
│   ├── watchlist_state.json            ← 观察池稳定 slug 连续空头状态（无空码僵尸项）
│   ├── lifecycle_state.json            ← 活跃概念 stage_enum 与 days_in_stage 交易日计数
│   ├── prediction_ledger.json          ← 上周预测/验证节点核销台账（兑现/证伪/延期 + 滚动胜率）
│   └── snapshots/                      ← 写前自动快照目录（支持一键原子回滚）
└── _archive/
    ├── weekly_notes/                   ← 历史周评冷归档（weekly_YYYY-MM-DD.md）
    └── cards/                          ← 各概念旧期阶段判断冷归档（{slug}_history.md）
```

- `{概念名}` 使用干净中文/字母数字目录名，**严禁包含** `/ \ : * ? " < > |` 或 `.` `..`。
- 新增概念与同花顺板块映射或个股简称别名，统一维护在 `_data/concept_config.json`（注意：`光通信CPO -> 886033.TI`，`薄膜铌酸锂TFLN -> 886084.TI`，严禁多概念串用同一细分概念码）。

---

## 2. 多宿主执行与工具降级路径（必读）

1. **第一步：优先消费本地确定性预处理简报（严禁手工盲算指标）**
   - **Tier 1 / Tier 2（有本地 Shell / 文件权限）**：
     先用工单 `task.md` 注入的本机 Python 绝对路径运行只读预处理引擎（Windows 中文/空格路径外层必须加双引号）：
     ```bash
     "<PythonExe>" -X utf8 "<PanelAppDir>/tools/concept/concept_prep.py" --date YYYYMMDD --dry-run
     ```
     随后直接读取 `<WorkspaceDir>/夏天-activity/概念追踪/_data/concept_prep_YYYYMMDD.md`（已锁定 `TRACK_DATA_READONLY=1`、前复权 `qfq`、统一 `880008` 收盘价口径、跨源 `asof` 校验、周末/同日双跑幂等）。
   - **Tier 3（豆包 / 网页端 AI，执行 `concept_card`）**：
     面板提示词已自动内嵌 `concept_prep` 单概念量化切片与旧卡底稿，直接基于注入事实包推理即可。

2. **第二步：催化检索与信源降级路径（零私有 MCP 依赖）**
   - **本地优先**：先查 `<DataDir>/news/news.db`（`U1/U2` 高可用快讯）与 `<WorkspaceDir>/夏天-activity/事件台账/*.json`。
   - **通用联网检索（宿主具备 Web Search 时）**：检索上市公司公告、部委/行业协会官网文件或权威财经媒体一手报道，补齐**发布日期 + 信源名称 + 原始 URL 或公告编号 + 信源级别**。
   - **纯离线降级（宿主无联网工具时）**：仅使用本地 `news.db`、`事件台账` 与已有底稿中的已核实事件；无法核实一手出处的市场传闻必须显式标注 `信源级别：二手转述（待查一手公告）`，**严禁编造公告编号或 URL**。

---

## 3. 总表四分区与校验闸门硬契约（`concept_validate.py` 逐项硬拦）

1. **顶部更新声明**：前 15 行内必须包含 `最后更新：YYYY-MM-DD`。
2. **`## 活跃概念`**（每个分区只解析第一张 Markdown 表格）：
   - **必填表头关键字**：`概念`、`当前阶段`、`逻辑`、`持续性`、`最近更新`（或 `更新`）、`下一个验证节点`（或 `验证节点`）、`核心标的`；推荐保留第 8 列 `陈旧/停牌`（直接填入 `concept_prep` 汇总的 `0` 或 `N只`，严禁把停牌陈旧票藏在明细末尾污染均值）。
   - **`概念` 列链接**：必须严格写成 `[概念名](./目录名/概况.md)`，且磁盘上 `./目录名/概况.md` 必须真实存在（跨文件一致性硬校验）。
   - **`当前阶段` 显式状态机（去 `**` 后严格 `<= 14` 字）**：
     - 必须以唯一枚举 `STAGE_ENUMS` 之一开头：**`发酵` / `主升` / `分歧` / `退潮` / `二波` / `归档`**，并附交易日计数 `(Nd)`，标准格式：`**<状态枚举>·<2~5字特征>(<N>d)**`（例如 `**二波·PQC回流(5d)**`、`**分歧·软硬劈叉(5d)**`、`**退潮·订单未减(15d)**`）。
     - 面板温度带由状态枚举确定性映射：`主升 / 二波 -> hot（红）`，`发酵 / 分歧 -> warm（橙）`，`退潮 / 归档 -> cool（蓝）`。
   - **`下一个验证节点`**：去 `**` 后严格 **`<= 60` 字**，写明可证伪的价格锚、连板高度或公告/数据时间窗。
   - **`核心标的`**：用 `/` 或 `、` 分隔 A 股简称；支持可选 `[角色·含金量]` 标签（如 `索辰科技[容量中军·主业核心]/宇树科技[情绪先锋·主业核心]`），角色枚举：`容量中军 / 情绪先锋 / 连板高标 / 产业链配套`，含金量枚举：`主业核心 / 参股 / 蹭概念 / 公告证伪`。
   - **冷热分离与核销台账**：活跃表下方只保留**最新 1 期周度摘要（`<= 4` 段引用块）** + **`### 上周预测与验证节点核销台账`**（结构化记录 `兑现 / 证伪 / 延期` 与滚动胜率，旧周评迁入 `_archive/weekly_notes/`）。
3. **`## 观察池`**：
   - **必填表头关键字**：`方向`、`参照板块`、`AMV 多空`、`待验证`。
   - **防错铁律**：第三列表头**必须保留「多空」二字**（如 `AMV 多空`），严禁简写成 `AMV`；`参照板块` 列中的同花顺板块码必须带 `.TI` 后缀（如 `华为昇腾 886058.TI`）。
4. **`## 产业链链位映射`**：
   - **必填表头关键字**：`概念`、`上游`、`本环节`、`下游`。
   - **括号语法**：括号外写产业环节标签，**中文括号 `（）` 内写 A 股简称**（`/` 分隔），面板仅将括号内个股渲染为可点击 K 线芯片（防止行业词误链指数）。
5. **`## 已归档`**：
   - **必填表头关键字**：`概念`、`说明`（可含 `归档日期` 列）。
   - **互斥约束**：同一概念 `slug` **严禁同时出现在 `活跃概念` 与 `已归档` 两张表中**。

---

## 4. 提交、乐观锁、熔断与一键回滚

- 工单模式下只写 `<run_dir>/output/draft.md`（UTF-8 无 BOM）；Tier 3 网页端粘贴回填须保留首尾成对的 `<!-- BP-RUN:... -->` 信封。
- 提交闸门（`tools/agent_bridge/commit.py`）自动执行：
  1. 四表结构、表头、字数上限、状态枚举与跨文件链接存在性校验（违者报 `CONTRACT_VIOLATION` 拒写）；
  2. 行数暴跌熔断（原表 `>= 20` 行且有效行数下降 `> 40%` 报 `CONTENT_SHRINK_GUARD`，除非冷热迁移后显式 `force_overwrite=True`）；
  3. `base_sha256` 乐观锁比对（并发改动报 `CONFLICT` 暂存 `candidate.md`）；
  4. 跨进程文件锁 + 写前自动快照（`_data/snapshots/`）+ `.tmp + os.replace` 原子替换 + 面板缓存即时刷新。
- 如需紧急恢复上一版：执行 `"<PythonExe>" "<PanelAppDir>/tools/concept/concept_prep.py" --rollback`（若回滚的是 `concept_cli.py` 立项快照，推荐执行 `"<PythonExe>" -X utf8 "<PanelAppDir>/tools/concept/concept_cli.py" rollback`，会一并清理新建的空概念目录）。

---

## 5. 盘中口头关注与新建概念立项流程

> 本小节专门约束**无工单、在 HANA 对话框直接口头要求关注/新建概念追踪**的场景；与 `references/concept-sop.md` 同名小节为同一口径。

### 5.1 三条铁律

1. **双门槛分流**：
   - **双达标**：**一手硬催化（公告编号 / 部委官网文件 / 实锤订单 URL，严禁把旧研报或无出处小作文当新催化）+ 盘面放量/涨停梯队响应**同时成立 → 调 `concept_cli.py add-active` 新建 `{slug}/概况.md` 并入 `## 活跃概念`，**初始状态固定为 `**发酵·<2~5字特征>(1d)**`**。若标的原在 `## 观察池` 或 `## 已归档`，由命令自动移出（活跃与归档严格互斥）。
   - **仅满足其一**：有政策文件但板块零响应，或盘中异动但未查到可靠一手催化 → 调 `concept_cli.py add-watch` 先入 `## 观察池` 跟踪（保留第三列表头含 `多空` 字样，`--sectors` 中裸 6 位板块码自动补 `.TI`），**严禁强行建空壳活跃卡**。
   - **双不达标**：纯二手传闻且盘面无响应 → **直接口头驳回并给出证伪依据，零文件写入**。
2. **盘中禁改日终状态计数**：盘中（`09:15–15:05`）一律只用 `concept_cli.py inspect` 或 `concept_prep.py --dry-run` 预检，**严禁不带 `--dry-run` 跑 `concept_prep.py`**（防止半截 K 线占用当日幂等标记，晚间收盘正式跑漏计天数）。
3. **严禁裸 `write_file` 绕过闸门**：无论从面板按钮唤起还是在 HANA 口头触发，禁止直接手改 `概念与催化总表.md` 或裸写 `concept_config.json` 绕过 `concept_validate.py`。

### 5.2 子命令与硬约束速查

统一调用形式：`"<PythonExe>" -X utf8 "<PanelAppDir>/tools/concept/concept_cli.py" <子命令> ...`（可用 `--concept-dir` 指定非默认目录做隔离测试，生产默认 `<WorkspaceDir>/夏天-activity/概念追踪`）。

- **`inspect --name <概念名> [--sector 88xxxx.TI] [--stocks 简称1,简称2]`**：纯只读预检（板块码是否在 `ths_board.db` 存在、是否与现有 `slug_sector_map` 撞码、个股简称能否在 `stock_names.json` 解析、目标是否已在活跃/观察池/已归档），绝不改写 `lifecycle_state.json` 或 `watchlist_state.json`。
- **`add-active --name <展示名> [--slug <目录名>] --sector <88xxxx.TI|999xxx.TI> --stage "<状态枚举·特征(1d)>" --logic "<逻辑>" --duration "<持续性>" --next-node "<验证节点<=60字>" --targets "<标的[角色·含金量]/...>" --card-file <草稿概况.md路径> [--chain-up ... --chain-mid ... --chain-down ...]`**：
  - `--card-file` 草稿必须含一级标题与「概念定位 / 产业链链位 / 当前阶段 / 时间线 / 核心标的池」五大必选章节，且时间线每条带日期催化均含信源名称/公告编号/URL（否则报 `CONTRACT_VIOLATION`）。
  - 板块码不得与其它活跃概念串码（除非显式 `--allow-shared-sector`）；`88xxxx` 代码必须在 `ths_board.db` 存在（`999xxx` 自建码库内暂缺可放行，非 `.TI` 后缀一律拒绝）；`--next-node` ≤60 字、阶段去 `**` ≤14 字。
  - 严格顺序：跨进程统一写锁内预检过闸（零快照）→ 建写前快照（`concept_config.json` + `{slug}/概况.md` + 总表）→ 原子写 `slug_sector_map`（及 `--alias 简称=代码` 到 `name_code_aliases`）与概况卡 → 更新总表（顶部 `最后更新`、活跃行第 8 列 `陈旧/停牌` 默认 `0`、从观察池/已归档自动移出；链位表仅传了非空值的列才覆盖已有行，未传列保留原值，已有链位行保留原「概念」列文本）→ `validate_concept_master_markdown` 全量过检后原子落盘 → 在线校验 `:8810/api/concept.json`。任一步写后失败自动回滚并删除本次失败快照目录、清理新建空目录。
- **`add-watch --name <方向名> --sectors "<板块名 88xxxx.TI / ...>" --amv "<多空状态简述>" --question "<待验证问题>" [--watch-slug <英文稳定键>]`**：自动补/规范 `.TI`（拒非 `.TI` 后缀与双后缀）；若方向名/slug 已在活跃概念中默认报 `WATCH_OVERLAP_ACTIVE` 拒绝；仅在显式传 `--watch-slug` 时写入/覆盖 `watch_slug_aliases`（未传不改配置文件中别名映射），原子过检写入 `## 观察池`。
- **`update-card (--slug <目录名> | --name <概念名>) --card-file <草稿路径>`**：对已有 `概况.md` 做增量过检原子替换（沿用 `CONTENT_SHRINK_GUARD` 与新增时间线条目信源校验）。
- **`rollback [--snapshot-id <id>] [--force]`**：缺省**只回滚最近一次 `concept_cli` 成功快照**（绝不选 `concept_prep`/`commit` 快照）；显式指定 ID 若快照含 `lifecycle_state.json`、`watchlist_state.json` 等非 CLI 管理文件报 `SNAPSHOT_SCOPE_FORBIDDEN` 拒绝；回滚前校验文件当前 SHA 与快照写入后 SHA 一致（被第三方改过报 `SNAPSHOT_CONFLICT`，`--force` 可强制），并清理本次新建留下的空概念目录。
