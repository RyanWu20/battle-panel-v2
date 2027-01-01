# 账户与模拟工作台（`dashboard::dashboard.main`）

## 入口路径

- 左栏主导航点击 `:is(#rail-tabs,#rail-util-tabs) .rail-btn[data-card-key="dashboard::dashboard.main"]`（`aria-label="账户 / 道场"`）或 URL 直达 `/#card=dashboard%3A%3Adashboard.main`。
- 承载关系澄清：`paper` 插件 `plugin.json` 中 `frontend.cards` 为 `[]`，壳层不存在独立 `paper::paper.main`（`.pp-card`）入口；真实纸面账本（`/api/ledger?mode=paper`）与撤单工作台均由 `dashboard::dashboard.main` 承载，并在顶部 `[data-slot="dashboard-toolbar"]` 挂载 `sim` 宇宙工具条（同组兄弟子标签为 `.shell-subtab[data-subtab-key="sim::sim.main"]`）。

## 稳定选择器

- 宿主与风控三闸门：`.card-host[data-card-key="dashboard::dashboard.main"]:not([hidden]):not([data-keep-alive="1"]) .db-root`、账本状态 `.db-status:not(.is-err)`（就绪文案含 `模拟盘账本 · asof`）、风控灯卡 `.gate-lamp[data-gate-key="gate1"|"gate2"|"gate3"]`、仓位进度尺 `.db-cap-ruler .db-ruler-track[role="progressbar"]`、6 张核心账户 KPI `.lg-kpis .lg-sum .kpi`
- 交易工作台与分页：工作台页签 `.db-tabs[role="tablist"] > button.db-tab[data-tab="positions"|"active"|"history"]`（激活 `.active[aria-selected="true"]`、计数 `.db-tab-cnt`）、历史二级筛选 `.db-seg button.db-seg-btn[data-hist-sub="all"|"trades"|"orders"]`、分页钮 `.db-pager-btn[data-page-tab][data-page-dir]`、持仓并列 K 线钮 `[data-act="open-pool-compare"]`、行内个股 K 线触发 `[data-open-kline]`
- 撤单与顶部 `sim` 插槽：行内撤委托 `button.bk-mini[data-cancel]`、撤条件单 `button.bk-mini[data-ccancel]`；顶部实验宇宙槽 `[data-slot="dashboard-toolbar"]`（宇宙下拉 `select[data-ds="uid"]`、新建表单展开 `[data-ds-act="toggle-create"]`、名称输入 `[data-ds="cname"]`）

## 最容易假通过的坑

- **误找 `.pp-card` 独立卡或把空仓账本当异常**：真实环境空仓/无挂单时 `持仓0` 会渲染 `<p class="muted">无持仓</p>` / `无活跃单`，属正常健康态；应以 `.db-status:not(.is-err)`、三闸门与 6 张 KPI 完整挂载为准，并通过路由层对 `GET /api/ledger?mode=paper` 注入合成活跃单夹具来确定性验收活跃委托渲染与撤单链路。
- **行内撤单按钮零二次确认直发真实写接口**：点击 `[data-cancel]` 或 `[data-ccancel]` 会立即发出 `POST /api/order/cancel` 或 `POST /api/condition/cancel`（无 `paper.frontend` 独立卡的二次点击保护），顶部 `sim` 插槽中的 `[data-ds-act="confirm-create"|"reset-univ"|"delete-univ"]` 与切换 `select[data-ds="uid"]` 也会直写 `/api/p/sim/*`。冒烟必须在 `context.route` 严密阻断一切未授权非 `GET` 请求，仅对合成单撤单做单次授权桩接校验载荷。
- **非交易时段跳过 3 秒定时刷新**：文案恒显示 `每 3s 刷新`，但壳层 `startRefreshTimer` 在休市与回放态会跳过自动轮询，禁止死等定时器触发重绘。

## 刷新持久化检查点

- `dashboard` 自身零 `localStorage` 键，页内 `activeTab`、`histSub` 与分页页码均存于内存。
- 切至 `history`（`委托流水`）后执行 `reload()`，壳层 `sessionStorage['v2.shell.activeCard']` 保持停留在 `dashboard::dashboard.main`，工作台页签确定性复位至默认 `positions`（`持仓`）。
