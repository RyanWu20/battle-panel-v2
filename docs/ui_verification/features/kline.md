# K线（`#klineModal.klv2` 工作台 / `kline::kline.main`）

## 入口路径

- 高频真路径（全屏 K 线 v2 工作台 `#klineModal`）：在自选页点击 `.wl-nm[data-open-kline]`、在盘中 `watch` 点 `.itw-kbtn[data-open-kline]` 或在选股页点 `.sel-nm[data-open-kline]` / `.sel-bcard[data-open-kline]`（由壳层捕获监听直调 `ctxOpenKline`），在盘中 `watch` 双击 `tr.itw-tr`（派发 `panel:open-kline`），或通过左栏 `#rail-search` 搜股点选（直调壳层 `ctxOpenKline`）打开弹窗。
- 独立简版卡路径（仅单画布兜底核对）：URL 直达 `/#card=kline%3A%3Akline.main`（挂载 `.kl-card`）。

## 稳定选择器

- 工作台根与顶栏身份：`#klineModal.klv2`（打开态 `getComputedStyle(el).display !== 'none'`）、返回钮 `#klineModal [data-act="back"]`、搜股切换钮 `#klineModal .klv2-stock-btn`（股名 `[data-el="nameEl"]`、代码 `[data-el="codeEl"]`、空间共振标 `[data-el="metaBadge"]`）、报价 `[data-el="priceEl"]` / `[data-el="chgEl"]`
- 周期与视图模式：`#klineModal .klv2-seg-btn[data-period="t"|"d"|"w"]`、分钟周期钮 `[data-act="min-btn"]`（点右侧箭头 `[data-act="min-pop"]` 或右键按钮展开弹层 `#klv2-popover .klv2-pop-row[data-p]`）、视图切换 `.klv2-seg-btn[data-mode="single"|"split"|"compare"]`
- 指标模板与工具抽屉：指标模板钮 `[data-act="ind"]`（`指标①/②/③ ▾` 或 `分时指标 ▾`）、图层钮 `[data-act="layers"]`、自选星标 `[data-act="watch"]`、左列表开关 `[data-act="toggle-list"]`（抽屉 `[data-el="listDrawer"].is-open`）、右检查器开关 `[data-act="toggle-right"]`（抽屉 `[data-el="rightDrawer"].is-open` 及 `.klv2-rtab[data-rtab="overview"|"quote"|"score"|"f10"|"order"]`）、左画线栏 `[data-el="drawRail"] [data-draw-tool]`
- 画布与内联 HUD：K 线主窗格 `#klv2CandlePane:not(.is-loading) canvas`、K 线 HUD `[data-el="candleHud"]`、筹码钮 `[data-act="toggle-chips"]`；分时窗格 `#klv2IntradayPane:not(.is-loading) canvas`、分时 HUD `[data-el="intraHud"]`

## 最容易假通过的坑

- **误测简版卡 `kline.main` 漏掉真工作台 `#klineModal`**：交易主链路全部走 `#klineModal.klv2` 多窗格工作台；若只打开 `/#card=kline%3A%3Akline.main`，主副图模板、筹码、画线栏与右抽屉均未挂载。
- **`#klineModal` 关闭后节点常驻 DOM 造成存在性假阳性**：弹窗关闭仅将 `style.display` 置为 `'none'` 而不销毁节点；断言弹窗打开必须同时核对 `display !== 'none'`、`[data-el="codeEl"]` 与点击标的一致、主画布尺寸 `> 0` 且 `.is-loading` 已移除。
- **自适应骨架清退 `BOLL_BAND` 与手动 `BOLL` 混淆**：自适应骨架（`main.skeleton`）仅竞争 `TREND_MA / BOX_RANGE / SLOPE_CHANNEL` 三类硬标尺并将散乱图判为 `NOISY`，绝不应再出现 `BOLL_BAND` 兜底，但手动指标菜单中的 `main.boll`（`BOLL 布林带`）属独立保留功能；图表 canvas 的 `cursor: crosshair` 不得外溢污染分隔条与顶栏按钮。

## 刷新持久化检查点

- 单一配置源：`localStorage['kline_lc_settings_v1']` 持久化三套指标模板（`tpl.active` 与 `tpl.saved[0..2]`）、主副图开关及窗格顺序、图表质感 `tools.chartStyle`（`glass` | `obsidian` | `classic`，历史 `vol` 自动迁移 `obsidian`）、各周期窗格高度比 `tools.paneRatios` 与前复权开关 `tools.adjust`。
- 视野、画线与抽屉：可视 K 线根数 `kline_visible_bars_v1`、本票画线与标签 `ko_marks` / `klm_labels_v1`、左列表开关 `v2.kline.listOpen`、右抽屉开关与页签 `v2.kline.rightOpen` / `v2.kline.rightTab`、画线栏折叠 `v2.kline.drawRail`。注：`reload()` 后覆盖弹窗默认收起，重新从任一列表点开个股后上述设置须原样生效。
