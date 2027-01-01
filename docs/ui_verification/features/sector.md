# 板块轮动 v3（`sector::sector.board`）

## 入口路径

- 左栏主导航点击 `:is(#rail-tabs,#rail-util-tabs) .rail-btn[data-card-key="sector::sector.board"]`（`aria-label="板块"`）或 URL 直达 `/#card=sector%3A%3Asector.board`。
- 注意同组壳层子标签含题材图谱兄弟页（`.shell-subtab[data-subtab-key="concept::concept.main"]`）与行内跳转胶囊 `[data-sec-concept]`，板块专项冒烟只锁定 `sector::sector.board`，禁止点击兄弟子标签或 `[data-sec-concept]`。

## 稳定选择器

- 宿主就绪与顶栏分段：`.card-host[data-card-key="sector::sector.board"]:not([hidden]):not([data-keep-alive="1"]) .sector-card`、状态条隐藏 `.sector-card > .meta[hidden]`、舞台非加载 `.sec-stage:not(.is-loading)`；主视图切换 `.sec-top-l .seg[role="tablist"] > button.seg-btn[role="tab"]`（`主线雷达` / `分位迁移` / `全量排行`，激活态 `.active[aria-selected="true"]`）；层级与周期分段位于 `.sec-board-ctrls`（仅在 `分位迁移` / `全量排行` 下取消 `hidden`），近 60 日效度抽屉钮 `[data-sec-validity-btn="1"]` 与抽屉 `[data-sec-validity-drawer="1"]`
- 主线雷达（`mainline`）：容器 `.ml-pool`、v3 徽标 `.ml-v3-tag`、战况条 `[data-ml-bento="1"] [data-bento-key]`、v3 主题赛道卡 `.ml-th-card[data-theme-id][data-sel-key]`（展开钮 `[data-theme-drawer-toggle]`）、板块卡 `.ml-item[data-code][data-sel-key]`、右侧解剖舱 `.ml-detail-dock`、空头真空态 `.ml-bear-empty`、深潜弹窗触发 `[data-full-dive]` → `#sector-modal .modal[role="dialog"]`（关闭钮 `.card-x`）
- 分位迁移（`migration`）：4×4 迁移矩阵 `[data-mig-matrix="1"] .mig-mat-cell[data-mat-r][data-mat-c]`（选中 `.is-on`）、重置筛选 `.sec-qbtn.is-reset`、迷你跃迁卡 `[data-mig-mini="1"]`、迁移表 `[data-mig-table="1"] table.mig-tbl th[data-sort-k]`
- 全量排行（`table`）：布局切换 `.st-seg .seg-btn`（`前/后10%双榜对照` / `全量宽表工作台`）、快捷筛选 `button.sec-qbtn[data-rk-filter]`、本榜搜索 `input[data-rk-search="1"]`、重置 `[data-rk-reset="1"]`、双榜行 `li.row[data-code]`、宽表工作台 `[data-rk-workbench="1"] table.rk-tbl`（排序表头 `th[data-rk-sort]` 激活 `.is-on`、数据行 `tr.rk-row[data-code]`、右详情舱 `.rk-detail-dock`）

## 最容易假通过的坑

- **只看 `.sector-card` 或 `.ml-pool` 存在而漏检失败条与 v3 静默降级**：接口异常时 `.sector-card > .meta` 保持可见并显示 `加载失败：…`；且后端 `/api/p/sector/mainline` 在拥挤度增强 503 时仍返回 `version: "v3"`，`/board_flow` 与 `/migration_panel` 503 也会被前端 `.catch(() => null)` 静默吞掉。就绪门必须同时断言 `.sector-card > .meta[hidden]`、`.sec-stage:not(.is-loading)` 及核心接口 HTTP 200。
- **在 `mainline` 下硬写死 `.ml-item` 数量或盲点隐藏周期钮**：v3 默认落入主题赛道视图时渲染 `.ml-th-card[data-theme-id]` 而 `.ml-item[data-code]` 可为 `0`（空头期则为 `.ml-bear-empty`），且 `.sec-board-ctrls` 在 `mainline` 下整体 `hidden`，点层级/周期前必须先切到 `全量排行` 或 `分位迁移`；此外 SimReplay 回放态会自动把默认视图从 `mainline` 切为 `table`。
- **Keep-Alive 隐藏宿主与弹窗残留**：同组切换会保留 `data-keep-alive="1"` 的隐藏 `.card-host`，定位器必须带 `:not([hidden]):not([data-keep-alive="1"])`；打开 `#sector-modal` 后须显式关闭并确认其从 DOM 移除。

## 刷新持久化检查点

- 板块插件前端零自有 `localStorage` / `sessionStorage` 键，后端零非 `GET` 写路由；`reload()` 后仅由壳层 `sessionStorage['v2.shell.activeCard']` 与 URL hash 保持停留在 `sector::sector.board`。
- 刷新重挂载后，视图、层级、周期与表格布局必须确定性复位至默认初值（非回放态为 `主线雷达`、`二级`、`3天`、双榜对照且筛选词清空）。
