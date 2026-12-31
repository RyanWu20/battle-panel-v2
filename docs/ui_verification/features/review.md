# 每日复盘（`review::review.main`）

## 入口路径

- 左栏主导航点击 `:is(#rail-tabs,#rail-util-tabs) .rail-btn[data-card-key="review::review.main"]`（`aria-label="复盘"`）或 URL 直达 `/#card=review%3A%3Areview.main`（支持 `?date=YYYY-MM-DD` 与 `args.view="six"` 深链）。

## 稳定选择器

- 根节点与顶栏控制：`.card-host[data-card-key="review::review.main"]:not([hidden]):not([data-keep-alive="1"]) #panel-review`、主视图胶囊 `.rv-vtabs button.rv-vpill[data-rvview="paper"|"six"]`（激活态 `.active[aria-selected="true"]`）、原稿开关 `button.rv-btn-raw[data-rv-raw="1"]`（仅 `paper` 视图可见，激活 `.is-on[aria-pressed="true"]`）、错误条 `.rv-err`、回退提示条 `.rv-note-line`
- 日期翻页器：上一交易日 `button.rv-date-step[data-rvdate-step="prev"]`、历史日期下拉 `select.rv-date-sel[data-rvdate-sel="1"]`、下一交易日 `button.rv-date-step[data-rvdate-step="next"]`、回最新 `button.rv-date-latest[data-rvdate-latest="1"]`（仅非最新日期显示）
- 精排纸面与原稿分支：精排容器 `.rv-paper > .sheet main.doc`、章节快跳 `<nav class="rv-paper-toc"> button.rv-paper-toc-btn[data-rvjump]`（章节 `>=3` 时取消 `hidden`）、文内个股 K 线触发 `.k-name[data-open-kline]`；原稿容器 `.rv-md`；缺失/封存指引页 `.rv-guide`（标题 `h2.rv-guide-h`）
- 板块六格与台账带：六格网格 `.rv-six .rv-six-grid .rv-six-card[data-key]`（固定 6 张卡片，板块触发 `[data-open-amv]`）、判断台账兑现带 `.rv-ledger-bar` 及展开钮 `[data-rvlg-toggle="1"]`

## 最容易假通过的坑

- **精排失败自动回退 `.rv-md` 或 404/423 指引页 `.rv-guide` 均正常返回 `{ ok: true }`**：若只断言 `#panel-review` 非空或无异常，预编译 sidecar 损坏、Markdown 缺失或回放封存都会 100% 假通过。验收精排正文必须同时断言 `.rv-paper .sheet main.doc` 子节点非空、`.rv-md` 与 `.rv-guide` 不存在、`.rv-err[hidden]` 且 `.rv-note-line[hidden]`（并配一条拦截 `GET /api/review.md?paper=1*` 返回 502 的负向金丝雀核验自动回退提示生效）。
- **误拿 `<style id="review-paper-css">` 当精排挂载信号或要求六格每格必有命中板块**：`#review-paper-css` 注入 `<head>` 后切入原稿或切卡仍可常驻 DOM，不能替代 `.rv-paper` 断言；`six` 视图下部分格子（如缩量背离格）在真实交易日合法出现 `今日无` 空命中，应断言 `.rv-six-card[data-key]` 卡片总数为 `6` 而非每格行数 `>0`。
- **误点头部「刷新」击穿服务端目录扫描缓存**：点击「刷新」会附带 `refresh=1` 触发 `invalidate_scan()` 重扫磁盘，常规冒烟用 `select[data-rvdate-sel="1"]` 与 `[data-rvdate-latest="1"]` 验证翻页即可，拦截器同时阻断未授权 `refresh=1`。

## 刷新持久化检查点

- 复盘插件自身零 `localStorage` 持久化键（历史环境可能残留退役死键 `panel_rv_mode`，源码不读写，严禁用于断言）；后端零非 `GET` 路由。
- 在 `six` 视图、开启 `原稿` 或切至历史日期后执行 `reload()`，壳层 `sessionStorage['v2.shell.activeCard']` 保持停留在 `review::review.main`，页内状态确定性复位至最新交易日的 `paper` 精排正文（`rawDoc=false`）。
