# panel-v2 UI 验收清单与高频页面功能地图（一期）

结构参考 `poteto/verification-skill-example`（Scoped 按页局部加载 / Actionable 可执行四问 / Sweepable 自上而下回归序 / Maintained as code 随改动同步演进）：单模块改动只读对应 `features/*.md`，跨壳层、主题或公共模块改动按下方**顶层回归顺序索引**自上而下执行。

## 1. Doctor & Drive（前置健康检查与一键冒烟）

```powershell
# 1) Doctor：确认 8810 活体与全部插件在线
curl.exe -s http://127.0.0.1:8810/api/health
curl.exe -s http://127.0.0.1:8810/_plugins/health

# 2) Drive：执行最小可用真浏览器 Playwright 冒烟（零业务数据写穿，截图落 _vis/ui_smoke/）
node app/tests/js/ui_smoke.playwright.mjs
node app/tests/js/ui_smoke.playwright.mjs --base http://127.0.0.1:8810 --shots _vis/ui_smoke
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
| `04` | `features/kline.md` | `#klineModal.klv2` / `kline::kline.main`（K线） | 跨页 `[data-open-kline]` 唤起 `#klineModal` 真工作台、周期/分屏/指标模板切换、`kline_lc_settings_v1` 持久化 | 二期专项扩展 |

## 4. 二期专项压测备注（暂不安装）

- **Bombadil（`@antithesishq/bombadil`）属性随机探索压测**：仅记为二期专项压测方案（基于 `extract + always/eventually` 对盘中 `watch` 抽屉/分栏、K 线多窗格/画线状态机及选股虚拟列表做只读随机交互探索，捕获预设路径之外的状态漂移与浮层泄漏）；**一期暂不安装、不引入依赖**。
