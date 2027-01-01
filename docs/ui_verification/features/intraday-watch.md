# 盘中盯盘 watch（`intraday::intraday.main` → `watch`）

## 入口路径

- 左栏主导航点击 `#rail-tabs .rail-btn[data-card-key="intraday::intraday.main"]`（`aria-label="盘中"`）或 URL 直达 `/#card=intraday%3A%3Aintraday.main`。
- 在盘中分组工作台顶栏点击第 4 个 Tab：`.it-wb-tabs button.it-wb-tab[data-wb-tab="watch"]`（文案 `个股盯盘`），触发懒加载 `watch.activate()`。

## 稳定选择器

- 工作台 Tab 与面板：`button.it-wb-tab[data-wb-tab="watch"][aria-selected="true"]`、`.it-wb-panel[data-wb-panel="watch"]:not([hidden]) .itw-root`
- 左表与行拖拽区：`.itw-tbl tbody tr.itw-tr[data-code]`、行拖拽把手 `.itw-row-grip`、股名 `.itw-nm`（专供桌宠投喂胶囊拖拽，不触发行换序）、备注钮 `[data-watch-note]`、表头排序 `[data-watch-sort]`、表头列拖拽 `th[data-watch-col]`
- 顶栏抽屉与左右分栏：分组触发钮 `.itw-grp-trigger[data-watch-drawer="groups"]`、顶栏快捷分组胶囊 `.itw-grp-pins .itw-pin-pill[data-watch-grp]`、指标触发钮 `.itw-col-trigger[data-watch-drawer="cols"]`、分隔条 `.itw-splitter[role="separator"]`
- 右侧预览与十字准星线：预览头 `.itw-pv-id[data-code]`、模式钮 `[data-watch-cmode="intraday"|"kline"|"dual"]`、完整 K 线跳转 `.itw-kbtn[data-open-kline]`；分时绘图列 `.itw-col-intra`（主价格区 `.itw-svg-price`、竖准星 `.itw-cur-intra`、横准星 `.itw-cur-h-intra`、空态层 `.itw-emp-intra`、读数条 `.itw-ro-intra`）；55 日 K 绘图列 `.itw-col-kline`（主价格区 `.itw-svg-price`、竖准星 `.itw-cur-kline`、横准星 `.itw-cur-h-kline`、空态层 `.itw-emp-kline`）

## 最容易假通过的坑

- **从股名 `.itw-nm` 起拖导致行拖拽完全不触发**：上游桌宠投喂控制器（`companion_feed_drag.js`）在 `pointerdown` 命中 `.itw-nm` 时会临时挂起宿主原生 `draggable`，且 `watch` 自身的 `bindDragReorder` 也显式排除了 `.itw-nm, .itw-cd, [data-watch-note]`；因此对 `.itw-nm` 发起鼠标拖拽不会进入行换序（验收 `watch` 自身排除逻辑须配合以 `.itw-nm` 为 target 的合成 `DragEvent('dragstart')` 负控）。正向重排必须从 `.itw-row-grip` 或右侧数值单元格起拖，并明确落点在目标行上半区（前插）或下半区（`clientY > rect.top + rect.height / 2` 后插）。
- **指针落入成交量副图或未等曲线就绪导致横准星漏显**：`syncHorzCrosshair` 仅当 `clientY` 位于上半区 `.itw-svg-price` 矩形内才点亮 `.itw-cur-h-*`（滑到下方 `.itw-svg-vol` 时横线会故意隐藏，仅留竖线）；且必须先等 `.itw-emp-intra[hidden]` 与 `.itw-px-ln:not([d=""])`（宽屏双图下同步等 `.itw-emp-kline[hidden]` 并一并核验 `.itw-col-kline`）加载完毕再移动指针，移入查双显（`hidden === false` 且 `left`/`top` 位于 `0%–100%`）、移出查双清（`hidden === true`）。
- **刷新后未重切 `watch` Tab 或混淆 `effectiveRowOrderKey` 与服务端组序优先级**：① 盘中工作台 `defaultTab` 恒为 `'index'`，`reload()` 后需再次点击 `[data-wb-tab="watch"]`；② `effectiveRowOrderKey(st)` 会先将来源于自选分组的 `'recent_selection'` 映射为真实 `targetGroupId`，随后 `savedRowOrderFor(st, key)` 对具名自选分组（`key !== '' && key !== 'recent_selection'`）优先读 `/api/p/watchlist/enriched` 的 `grp.item_order` 并向该 `key` 发 `POST /api/p/watchlist/reorder`，仅在全部分组（`key === ''`）、非自选来源的 `'recent_selection'`（不发 reorder）或无 `item_order` 时直读 `localStorage['it_watch_row_order'][key]`——在禁写生产盘的浏览器冒烟中，拦截 `POST /api/p/watchlist/reorder` 校验请求契约与 `localStorage` 全数组一致性，服务端真实落盘由 `watchlist` 插件 `pytest` 独立验证。

## 刷新持久化检查点

- 行顺序持久化：`localStorage['it_watch_row_order'][effectiveRowOrderKey]` 写入完整代码数组，非回放且非 `'recent_selection'` 组同步发出 `POST /api/p/watchlist/reorder`；`reload()` 并重开 `[data-wb-tab="watch"]` 后，整表 `tr.itw-tr[data-code]` 全量顺序与拖拽后完全一致（在拦截写盘模式下校验客户端与内存回放闭环）。
- 布局与抽屉偏好：当前分组 `it_watch_grp_cur`、分组顺序/置顶 `it_watch_grp_order` / `it_watch_grp_pins`、列顺序/显隐 `it_watch_col_order` / `it_watch_col_hidden`、左右分栏宽度 `it_watch_split_pct`（夹紧于 `18%–72%`，写入 `.itw-stage` 的 `--itw-left-w`）、窄屏图模式 `it_watch_cmode`（宽屏 `>=1640px` 自动双图）、紧致开关 `it_watch_compact`。
