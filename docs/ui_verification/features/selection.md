# 选股（`selection::selection.main`）

## 入口路径

- 左栏主导航点击 `#rail-tabs .rail-btn[data-card-key="selection::selection.main"]`（`aria-label="选股"`），或 URL 直达 `/#card=selection%3A%3Aselection.main`。
- 顶栏三大模式切换 `.sel-modewrap .sel-modebtn[data-mode="stock"|"pc"|"etf"]`（规则选股 / 完美图海选 / ETF），右侧双视图切换 `.sel-viewwrap .sel-modebtn[data-viewmode="card"|"list"]`（卡片 / 紧凑列表）。

## 稳定选择器

- 卡片宿主与首屏就绪锚点：`.card-host[data-card-key="selection::selection.main"][data-paint-ms][data-rows]`、`.sel-card`
- 顶栏控制区：模式钮 `.sel-modebtn[data-mode]`、期次切换 `.sel-pnav`、视图钮 `.sel-modebtn[data-viewmode]`、选股池钮 `.sel-pool-btn[data-panel="poolview"]`（计数 `.sel-cnt`）、公式插槽 `.sel-slot-ctrl .sel-slot-btn[data-act="slot-menu"]`
- 策略分组与单层筛选抽屉：策略分组标签 `.sel-tabs button`、筛选开关 `.sel-fbar-tog[data-act="toggle-fbar"]`、单层筛选条 `.sel-fbar`、等级滑块弹层 `[data-grade-pop="1"]`、卡片态排序触发器 `.sel-sort-trig[data-act="toggle-sort"]`
- 虚拟视口与行/卡节点：滚动视口 `.sel-vp`、行容器 `.sel-rows`；紧凑列表表头 `.sel-head .h.sortable[data-sort]`、列表行 `.sel-rows .sel-r[data-code]`（股名 `.sel-nm[data-open-kline]`、徽标 `.sel-sg` / `.sel-zg` / `.sel-role` / `.sel-htag`、星标 `.sel-star[data-pool]`）；卡片视图网格 `.sel-cgrid article.sel-bcard[data-code]`（徽标区 `.sel-bc-badges`）

## 最容易假通过的坑

- **虚拟滚动只扫首屏 DOM 漏检徽标（头号假阳性坑）**：紧凑列表（`ROW_H = 42, BUFFER = 6`）与卡片网格（`CARD_BUFFER_ROWS = 2`）均为窗口化虚拟渲染，`.sel-rows` 只挂载当前视口附近的少量节点！若仅在默认首屏查一次 `textContent.includes('超4%弃') === false`，未挂载的下方行或其它策略分组（`B1/B2/B3/单针/砖形图/精选Top30`）会直接逃逸，甚至空表 `0` 行也会假绿。**合规验法**：① 先断言已加载有效分组、非空分组挂载行数 `> 0` 且徽标正控计数 `> 0`；② 解析 `/api/selection`（覆盖最新快照与全部非最新历史期次快照）及完美图 `/api/p/perfect_chart/map`、`/api/p/perfect_chart/rows` 全量 JSON 递归扫描键与字符串零 `超4%弃`；③ 在 `stock` 与 `pc` 完美图海选双模式下，遍历各自全部策略分组并在 `list` 与 `card` 双视图下按视口高度步进滚动 `.sel-vp`，断言挂载出的行/卡片及 `.sel-zg / .sel-sg / .sel-role / .sel-htag / .sel-ml / .sel-dk / .sel-pc` 文本、`[title]` 与 `[aria-label]` 均零 `超4%弃`（注意勿将未入库的便携旧缓存目录 `BattlePanel_本地测试/` 混同于 `:8810` 现行代码）。
- **ETF 模式残留导致测偏**：若 `localStorage['sel_mode_v1'] === 'etf'`，进入选股页渲染的是 ETF 动量表（不走个股 `zgTags` 徽标逻辑），验收个股徽标前必须确认 `[data-mode="stock"].on`。

## 刷新持久化检查点

- 本地偏好保持：`localStorage['sel_mode_v1']`（`stock`|`pc`|`etf`）、`localStorage['sel_view_v1']`（`card`|`list`）、`localStorage['sel_slot_v1']`（活跃公式插槽）、`localStorage['sel_live_scope_v1']`、`localStorage['sel_mcap_v2']` 在 `reload()` 后原样恢复。
- 服务端偏好与选股池：筛选抽屉变更经 `300ms` 防抖 `POST /api/selection_prefs` 并即时 `GET` 回读校验（状态栏 `.sel-okbar` 显式确认一致），星标入池持久化至 `/api/selection_pool`。
