# 量化因子工作台（`factor::factor.main`）

## 入口路径

- 左栏主导航点击 `:is(#rail-tabs,#rail-util-tabs) .rail-btn[data-card-key="factor::factor.main"]`（`aria-label="因子"`）或 URL 直达 `/#card=factor%3A%3Afactor.main`（几何并排断言需视口宽度 `>=1440px`，避免 `<=1079px` 响应式塌缩为单列）。

## 稳定选择器

- 顶栏就绪与四模式 Tab：`.card-host[data-card-key="factor::factor.main"]:not([hidden]):not([data-keep-alive="1"]) .fw-root`、数据截止胶囊 `.fw-top-r .fw-pill-info`（含 `截止 YYYY-MM-DD`）、同步钮 `[data-fw-act="refresh-cube"]:not([disabled])`、模式切换 `.fw-modes[role="tablist"] .fw-mode-btn[data-fw-mode="fast"|"arena"|"fpacks"|"pets"]`（激活态 `.is-on[aria-selected="true"]`）
- 左侧四层 Bento 微舱与条件货架：股性池 `[data-fw-shelf="style-pool"]`（池胶囊 `.fw-pool-cap[data-fw-style]`、口径 `.fw-norm-btn[data-fw-snorm]`、主线过滤 `[data-fw-act="toggle-mainline"]`）；底盘战法 `[data-fw-shelf="base-playbook"] .fw-pb-cap[data-fw-base-pick]`；大盘闸门 `[data-fw-shelf="market-gate"]`（折叠头 `[data-fw-tier="market_gate"]`、门条件 `.fw-ing.is-gate[data-fw-gate]`）；离场风控 `[data-fw-shelf="exit-rule"]`（自由合成态微舱带 `.is-disabled`，抽屉开关 `[data-fw-act="toggle-exit-drawer"]`、面板 `[data-fw-panel="exit-drawer"] [data-fw-exit]`）；选股条件 `.fw-ing[data-fw-fid]`（未解锁带 `.is-locked`，解锁说明关闭钮 `[data-fw-act="close-unlock"]`）
- 右侧检查单与结果区：检查单 `[data-fw-panel="receipt"]`（移除芯片 `[data-fw-rm]`、角色切换 `[data-fw-role]`、推荐预设 `[data-fw-act="preset-basket"]`、清空 `[data-fw-act="clear-basket"]`）；自由合成主按钮 `[data-fw-act="cook-now"]`、战法提纯主按钮 `[data-fw-act="react-now"]`（选非 `universe_default` 底盘后切换出现，伴随 `[data-fw-horizon]`）；合成结果卡 `.fw-dish[data-fw-dish]` 与评级章 `.fw-stamp[data-grade]`；环境擂台按钮 `[data-fw-act="run-arena"]` 与音源 `[data-fw-arena-src]`

## 最容易假通过的坑

- **隐性写盘陷阱（`plugin.json` 声明 `write: []` 但回测 POST 实际落盘）**：`POST /api/p/factor/cook`、`/react`、`/deep_verify` 在后端均调用 `_bump_trials` 改写 `data/panel_v2/factor/workbench_trials.json`（永久抬高实盘 DSR 多重检验 `n_trials` 计数），而 `/fpacks`、`/pet_cards/propose`、`/pet_cards/*/approve`（宠物页无二次确认）及 `GET /catalog?refresh=true` 均会改盘或重算缓存。连接 `:8810` 的浏览器冒烟必须拦截全部 `POST /api/p/factor/*` 与 `refresh=true`，对 `cook` 仅在授权窗口回放录制夹具并在收尾核验磁盘 `workbench_trials.json` 零变动。
- **骨架先行假就绪与整棵 `innerHTML` 重绘失效**：`mount()` 拉取 `/catalog` 前即渲染 `.fw-root` 空骨架（`[data-fw-fid]` 为 `0`、同步钮显示 `同步中…`），且每次 `_paint()` 全量替换 `host.innerHTML`；必须等待 `[data-fw-fid]` 数量 `>=30` 且截止日期就绪，并全程用动态 Locator 重查，禁止缓存旧 DOM 句柄。
- **回测主按钮双形态与 `basketDirty` 陈旧结果残留**：切底盘战法后 `cook-now` 会变为 `react-now`（结果区也由 `.fw-dish` 变为提纯面板），且增删因子不会清空旧 `.fw-dish`，仅打上 `配方已改` 陈旧标记；验收重测必须同步核验 dirty 提示的显隐变化。

## 刷新持久化检查点

- 因子工作台前端零 `localStorage` / `sessionStorage` 自有键（私房配方 `.fpack` 属服务端持久化，非浏览器本地刷新状态）。
- 勾选自定义条件或切至 `arena` 模式后 `reload()`，壳层 `sessionStorage['v2.shell.activeCard']` 保持停留在 `factor::factor.main`，页内模式确定性复位至 `fast` 且回到默认初始状态。
