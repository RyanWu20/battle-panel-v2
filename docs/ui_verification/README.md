# panel-v2 UI 验收清单与高频页面功能地图（一/二期）

结构参考 `poteto/verification-skill-example`（Scoped 按页局部加载 / Actionable 可执行四问 / Sweepable 自上而下回归序 / Maintained as code 随改动同步演进）：单模块改动只读对应 `features/*.md`，跨壳层、主题或公共模块改动按下方**顶层回归顺序索引**自上而下执行。

## 1. Doctor & Drive（前置健康检查与一键冒烟）

```powershell
# 1) Doctor：确认 8810 活体与全部插件在线
curl.exe -s http://127.0.0.1:8810/api/health
curl.exe -s http://127.0.0.1:8810/_plugins/health

# 2) Drive（一期）：核心看盘选股四链路真浏览器冒烟（截图落 _vis/ui_smoke/）
node app/tests/js/ui_smoke.playwright.mjs
node app/tests/js/ui_smoke.playwright.mjs --base http://127.0.0.1:8810 --shots _vis/ui_smoke

# 3) Drive（二期）：K线真工作台 + 板块/复盘/因子/账户高频重交互页冒烟（截图落 _vis/ui_smoke_phase2/）
node app/tests/js/ui_smoke_phase2.playwright.mjs
node app/tests/js/ui_smoke_phase2.playwright.mjs --base http://127.0.0.1:8810 --shots _vis/ui_smoke_phase2

# 4) Property Pilot（二期）：盘中 watch 最小 Bombadil 属性不变量随机探索 + 违例负控单测
node app/tests/js/ui_bombadil_watch.playwright.mjs --steps 48 --seed 20261230 --shots _vis/ui_bombadil_watch
node --test app/tests/js/bombadil_watch.test.mjs
```

## 2. 验收红线（Proof Bar）

1. **零业务数据写穿**：所有同源非只读请求（`POST / PUT / PATCH / DELETE`，如 `/api/p/watchlist/reorder`、`/api/p/ths_sync/sync` 后台云同步；非预期写如 `/api/selection_prefs`、`/api/selection_pool`、`/api/p/intraday/watch-notes`、`/api/ui_notes/*` 直接客户端阻断并判败）在浏览器回归中按精确路径拦截并记录方法、路径与载荷键名审计日志，绝不篡改用户真实自选池、筛选偏好或账本（`:8810` 后端行情只读穿透缓存 `_cache/` 由服务端自治；服务端落盘契约由各插件 `pytest` 单测独立守门）。
2. **等待可观测终态与防陈旧绿灯**：统一等待语义就绪条件（如 `/_plugins/health`、`#stage-shield[hidden]`、`data-paint-ms`、`.itw-emp-intra[hidden]`），禁止固定死睡；冒烟脚本开跑前必清旧产物并写入 `running` 状态，任何中途失败覆写 `ok: false` 摘要并以退出码 `1` 终止。
3. **选择器优先级**：优先 `data-card-key`、`data-wb-tab`、`data-sort`、`data-wl-view`、`data-viewmode`、`data-mode`、`aria-label` 等稳定语义属性；每个页面清单固定只写 **入口路径、稳定选择器、最容易假通过的坑、刷新持久化检查点**。

## 3. 顶层回归顺序索引（Top-to-Bottom Sweep Order）

| 顺序 | 功能地图文件 | 页面 / 卡片键 | 一期关键验收点 | 冒烟覆盖 |
|---|---|---|---|---|
| `00` | （壳层前置） | `/api/health` · `/_plugins/health` · `#rail-tabs` | `:8810` 全部插件健康全绿、左栏主导航渲染可达、`#stage-shield[hidden]`、全程零 `pageerror` 与零 5xx | `ui_smoke.playwright.mjs` |
| `01` | `features/intraday-watch.md` | `intraday::intraday.main` → `watch`（盘中盯盘） | `.itw-row-grip` 行拖拽全量序列校验 + 客户端 `localStorage` / 内存回放 `reload()` 保持；双图预览分时与 55 日 K 横竖准星移入双显、量区隐横线、移出双清 | `ui_smoke.playwright.mjs` |
| `02` | `features/watchlist.md` | `watchlist::watchlist.main`（自选） | 个股列表视图 `th[data-sort="since"]`「入池以来」展示、`↓` 降序 / `↑` 升序单调性、确定性空值 `—` 恒置底与三击恢复完整初始代码序 | `ui_smoke.playwright.mjs` |
| `03` | `features/selection.md` | `selection::selection.main`（选股） | 最新与历史期次 `/api/selection` + 完美图 API 递归字符串扫描，配合 `stock`（列表/卡片全分组步进滚动）与 `pc` 模式 DOM 核验零「超4%弃」徽标 | `ui_smoke.playwright.mjs` |
| `04` | `features/kline.md` | `#klineModal.klv2` / `kline::kline.main`（K线） | 跨页 `[data-open-kline]` 唤起 `#klineModal`（拒绝 `:not([hidden])` 恒真假绿）、周期 `d/w` 与 `single/split` 分屏切换、右检查器多页签与 `v2.kline.rightTab` / `kline_lc_settings_v1` 持久化、`PUT /api/kline-indicator-settings` 写拦截 | `ui_smoke_phase2.playwright.mjs` |
| `05` | `features/sector.md` | `sector::sector.board`（板块轮动 v3） | `mainline` / `migration`（4×4 矩阵联动）/ `table`（全量宽表排序、本榜搜索与重置）三视图切换、近 60 日效度抽屉开关、刷新复位，全程禁跳兄弟概念页 | `ui_smoke_phase2.playwright.mjs` |
| `06` | `features/review.md` | `review::review.main`（每日复盘） | `paper` 精排 sidecar 正主核验（排除 `.rv-md`/`.rv-guide` 静默回退假绿 + 502 负向回退金丝雀）、`原稿` 切换、`板块六格` 6 卡结构与台账带、历史日期翻页与回最新 | `ui_smoke_phase2.playwright.mjs` |
| `07` | `features/factor.md` | `factor::factor.main`（量化因子工作台） | 四模式切换、左四层 Bento 抽屉与条件勾选联动检查单、授权录制夹具桩接 `POST /api/p/factor/cook` 校验 3 套方案渲染与 dirty 标记（核验磁盘 `workbench_trials.json` 零增长）、切底盘战法翻转 `cook-now` → `react-now` | `ui_smoke_phase2.playwright.mjs` |
| `08` | `features/dashboard.md` | `dashboard::dashboard.main`（账户工作台） | 风控三闸门 + 6 张账户 KPI、`positions/active/history` 与历史子筛选、`sim` 插槽新建表单开关、合成活跃单注入与 `[data-cancel]` 零写穿拦截载荷核验 | `ui_smoke_phase2.playwright.mjs` |

## 4. Bombadil 属性不变量压测（`watch` 唯一试点页与本机成本结论）

1. **平台与运行成本实测结论**：`@antithesishq/bombadil@0.9.0`（tarball 25.0 MB / 解包 52.9 MB）仅内置 `linux-x64`、`linux-arm64`、`darwin-arm64` 二进制，在 Windows x64 直接运行会报 `unsupported platform win32-x64` 退出码 `1`（本机无 WSL2 / Docker / Cargo）；且默认 `clicks` 直连线上 `:8810` 会触达 `POST /api/shell/restart`、`POST /api/p/watchlist/*` 及不受 `PANEL_V2_DATA_DIR` 管控的 `PUT /api/kline-indicator-settings`。
2. **最小可落地双模架构（唯一试点页 `intraday::intraday.main` → `watch`）**：
   - 规范层 `app/tests/js/bombadil/watch.bombadil.spec.mjs` 严格采用 Bombadil 0.9.0 `extract` / `always` / `next` / `actions` / `weighted` 语义编写三条最小属性不变量：**`watch_state_consistent`（防状态错乱）**、**`watch_empty_data_no_crash`（防空数据崩溃）**、**`watch_drag_no_lost_order`（防拖拽后丢序）** 及白名单安全动作生成器 `pilotActions`。
   - Windows 本机由 `app/tests/js/ui_bombadil_watch.playwright.mjs` 基于本地 `playwright-core` + `bombadil_shim.mjs` 执行确定性 PRNG 随机步进探索（48 步约 15–25 秒，内存回放 `/api/p/watchlist/reorder` 并硬封一切写穿透与 `refresh=1`，退出码 `0` 通过 / `2` 属性违例 / `1` 运行器异常，产物落 `_vis/ui_bombadil_watch/`）；Linux CI / 容器环境可将 spec 导入切换至 `@antithesishq/bombadil/browser` 并指向隔离沙箱副本（硬封 `/api/shell/*`、`/api/notify/*`、`/api/ai/*`、`PUT /api/kline-indicator-settings`）零改写复用。
