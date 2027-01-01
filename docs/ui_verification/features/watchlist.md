# 自选（`watchlist::watchlist.main`）

## 入口路径

- 左栏主导航点击 `#rail-tabs .rail-btn[data-card-key="watchlist::watchlist.main"]`（`aria-label="自选"`），或 URL 直达 `/#card=watchlist%3A%3Awatchlist.main`。
- 顶栏视图分段切换 `.wl-view-seg [data-wl-view="list"]`（列表视图）与 `[data-wl-view="card"]`（卡片视图）；「入池以来」列仅在**个股分组 + 列表视图**下渲染。

## 稳定选择器

- 卡片宿主与根容器：`.card-host[data-card-key="watchlist::watchlist.main"] .wl-root`
- 分组栏与每日选股胶囊：`.wl-groups .wl-group[data-gid]`（全池 `data-gid="__all__"`，默认自选 `data-gid="stock_default"`）、`.wl-mmdd .wl-group[data-gid]`
- 视图 / 盘后实时 / 字号切换：`[data-wl-view="list"|"card"]`、`.wl-mode button.wl-sw[aria-label="盘后/实时切换"]`、`[data-wl-font="sm"|"md"|"lg"]`
- 摘要过滤胶囊：`.wl-summary .wl-sum-pill[data-filter=""|"bad"|"buy"|"near"|"core"]`
- 列表与「入池以来」列：`.wl-list-tbl:not(.is-sec-tbl)`、表头 `thead th[data-sort="since"]`（文案含 `入池以来`）、恢复手动序表头 `thead th[data-sort="order"]`、数据行 `tbody tr.wl-tr[data-kind="stock"][data-code]`、入池涨跌单元 `.wl-sa-cell`、涨跌幅值 `.wl-sa-pct`（缺基准显 `.is-empty` 即 `—`）、入池短日期 `.wl-sa-dt`

## 最容易假通过的坑

- **卡片态或板块分组下误判列缺失/假跳过**：当 `localStorage['wl_view_v1'] === 'card'` 或激活了板块分组（`data-gkind="sector"`，渲染 `.is-sec-tbl`）时，DOM 不渲染 `th[data-sort="since"]`；驱动前必须显式切至个股分组并点击 `[data-wl-view="list"]`。
- **把 `—` 当 `0`、无空值样本空转或三击只看表头 class 导致假通过**：缺入池日期或基准价的行 `.wl-sa-pct` 为 `—`（`pctVal = null`），`sortedGroupItems` 在升序（`↑`）和降序（`↓`）下均将 `null` **固定排在末尾**；若实盘池恰无缺失基准标的，需注入至少 1 条无基准样本验证 `—` 恒置底；第三次点击必须同时断言 `th[data-sort="since"]` 移除 `.is-on` **且整表 `tr.wl-tr[data-code]` 序列完整恢复至点击前手动序**。
- **在「全部」池或列排序态测拖拽换序静默无效**：`canReorder()` 强制要求 `S.group !== '__all__' && !S.filter && !S.q && S.sort.key === 'order'`，未满足条件时拖行不发 `/api/p/watchlist/reorder`。

## 刷新持久化检查点

- 壳层路由保持：`location.hash`（`#card=watchlist%3A%3Awatchlist.main`）与 `sessionStorage['v2.shell.activeCard']` 在 `reload()` 后保持停留在自选页。
- 本地偏好保持：`localStorage['wl_view_v1']`（`list`|`card`）、`localStorage['wl_mode_v1']`（`eod`|`live`）、`localStorage['wl_font_v1']`（`sm`|`md`|`lg`）跨刷新保留。
- 内存态与服务端边界：列排序 `S.sort`（如 `since`）与临时过滤 `S.filter` 为单页会话内存态，`reload()` 后回归默认 `order:asc`；具名个股分组内的手动拖拽序通过 `POST /api/p/watchlist/reorder` 持久化于 `groups[].item_order`。
