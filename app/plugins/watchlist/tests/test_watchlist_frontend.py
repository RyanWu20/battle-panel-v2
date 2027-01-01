# -*- coding: utf-8 -*-
"""watchlist 卡片前端静态检查（只读，不跑浏览器）。

守的是 docs/task_fe_batch1a.md §契约 与 tools/cutover_gate.py 的静态禁令：
  · 无裸 hex（颜色一律 themes.css token）
  · 零 import（不跨插件、不引依赖）
  · 无写盘 / 无子进程（门禁 banned tokens）
  · 只吃 ctx.api.get/post；写端点走 /api/watchlist/* 绝对路径（compat 层既定消费方式）
  · 刷新纪律：refreshEvery 5000 + 三种跳过条件
  · 卡片 id 与 manifest 一致
"""
import json
import re
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1]
FRONTEND_JS = PLUGIN_DIR / "frontend.js"
MANIFEST = PLUGIN_DIR / "plugin.json"

# 与 tools/cutover_gate.py::_check_no_write_code 同一份禁令（此处只守本插件前端）
BANNED = (
    ".write_text(", ".write_bytes(", ".mkdir(", ".touch(", ".unlink(", ".rmdir(", ".symlink_to(",
    "os.remove(", "os.unlink(", "os.rename(", "os.replace(", "os.makedirs(", "shutil.rmtree(",
    "shutil.move(", "shutil.copy", "json.dump(", ".to_sql(", ".to_csv(", ".to_parquet(",
    "INSERT INTO", "INSERT OR", "UPDATE ", "DELETE FROM", "DROP TABLE", "CREATE TABLE",
    "requests.post", "requests.put", "requests.delete", "requests.patch",
    "urllib.request.urlopen", "httpx.post", "httpx.put", "subprocess.", "os.system(", "os.popen(",
    "Popen(",
)

OPEN_WRITE_RE = re.compile(r"""open\s*\([^)]{0,240}?,\s*["'](?:w|a|wb|ab|x|xb)["']""")


def _src() -> str:
    files = [FRONTEND_JS] + sorted((PLUGIN_DIR / "frontend").glob("*.js"))
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


# ---------------------------------------------------------------- 主题 / 颜色


def test_no_raw_hex_colors() -> None:
    """任务书 §契约 2：颜色一律走 token，禁裸 hex（#d33 / #178a4c 那批必须换掉）。"""
    found = re.findall(r"#[0-9a-fA-F]{3,8}\b", _src())
    assert not found, "frontend.js 出现裸 hex 色值：%s" % found[:8]


def test_uses_theme_tokens() -> None:
    src = _src()
    for token in ("var(--up)", "var(--down)", "var(--dim)", "var(--accent)"):
        assert token in src, "缺少主题 token %s" % token


# ---------------------------------------------------------------- 写盘 / 依赖


def test_no_write_or_subprocess_tokens() -> None:
    src = _src()
    hits = [t for t in BANNED if t in src]
    assert not hits, "frontend.js 命中门禁禁令：%s" % hits
    assert not OPEN_WRITE_RE.search(src), "frontend.js 出现 open(...,'w') 写模式"


def test_only_local_or_shared_imports() -> None:
    """无框架无构建：只允许本插件 ./frontend/*.js 或 /web/shared/*.js 导入。"""
    for path in [FRONTEND_JS] + sorted((PLUGIN_DIR / "frontend").glob("*.js")):
        src = path.read_text(encoding="utf-8")
        for spec in re.findall(r"^\s*import\s[^'\"]*['\"]([^'\"]+)['\"]", src, re.M):
            assert spec.startswith("./") or spec.startswith("/web/shared/"), f"{path.name}: 非法导入 {spec}"
            assert "http://" not in spec and "https://" not in spec


def test_no_global_writes() -> None:
    """卡片只操作自己的 el，不写全局变量（任务书 §契约 4）。"""
    assert not re.search(r"(^|\s)(?:window|globalThis)\.[A-Za-z_$]+\s*=", _src())


# ---------------------------------------------------------------- 端点


def test_only_allowed_endpoints() -> None:
    """只吃 ctx.api（不裸 fetch），写端点全部走 /api/watchlist/* 绝对路径。"""
    src = _src()
    assert "fetch(" not in src, "应统一走 ctx.api.get/post，不直接 fetch"
    assert "api.get(" in src and "api.post(" in src
    for path in ("/api/p/watchlist/add", "/api/p/watchlist/remove", "/api/p/watchlist/move",
                 "/api/p/watchlist/reorder", "/api/p/watchlist/group/add",
                 "/api/p/watchlist/group/rename", "/api/p/watchlist/group/remove",
                 "/api/p/watchlist/search", "/api/p/watchlist/enriched"):
        assert "'" + path in src or '"' + path in src, "缺少端点 %s" % path


def test_write_endpoints_all_absolute_api_path() -> None:
    """写操作必须带 /api/ 前缀 —— shell 的 makeCtx 对 /api/ 开头不拼插件前缀。"""
    src = _src()
    calls = re.findall(r"""api\.post\(\s*['"]([^'"]+)['"]""", src)
    assert calls, "找不到任何 api.post 调用"
    for path in calls:
        assert path.startswith("/api/"), "写端点必须用绝对 /api/ 路径：%s" % path


# ---------------------------------------------------------------- 刷新纪律


def test_refresh_every_is_5000() -> None:
    assert re.search(r"refreshEvery:\s*5000", _src()), "任务书 §功能 10：refreshEvery 必须是 5000"


def test_level_type_rendered_in_chinese() -> None:
    """2026-11-06 主人：自选池卡的关键位不许显英文类型（YELLOW/EK_OPEN…）。

    数据源 focus_levels.json 的 level_type 是枚举英文；页面必须走 LV_CN 映射。
    新增类型时回退原值（不吞信息），但存量四类必须中文。
    """
    src = _src()
    assert "const LV_CN" in src, "缺关键位中文映射表"
    for k, v in (("YELLOW", "黄线"), ("WHITE", "白线"),
                 ("EK_OPEN", "动能K下沿"), ("EK_CLOSE", "动能K上沿"),
                 ("N_LOW", "N型低点")):
        assert ("%s: '%s'" % (k, v)) in src, "LV_CN 缺 %s→%s" % (k, v)
    assert "esc(LV_CN[lv.level_type]" in src, "关键位渲染必须走 LV_CN 映射"
    assert "esc(lv.level_type || " not in src, "不许直接渲染英文 level_type"


def test_refresh_skips_three_cases() -> None:
    """任务书 §契约 6：搜索框聚焦/非空、拖拽中、分组名编辑中 三种情况跳过刷新。"""
    src = _src()
    m = re.search(r"async refresh\(\)\s*\{(.+?)\n    \},", src, re.S)
    assert m, "找不到 refresh() 实现"
    body = m.group(1)
    assert "S.drag" in body, "拖拽中必须跳过刷新"
    assert "S.editing" in body, "分组名编辑中必须跳过刷新"
    assert "activeElement" in body and ".trim()" in body, "搜索框聚焦/非空必须跳过刷新"
    assert "S.reload(" in body, "通过时应走同一份 loadAll（静默轮询）"


# ---------------------------------------------------------------- 卡片声明


def test_manifest_card_matches_frontend() -> None:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    cards = data["frontend"]["cards"]
    ids = [c["id"] for c in cards]
    assert ids == ["watchlist.main"]
    assert len(ids) == len(set(ids)), "卡片 id 必须唯一"
    src = _src()
    assert "export default" in src
    assert re.search(r"id:\s*['\"]watchlist\.main['\"]", src), "frontend.js 卡片 id 与 manifest 不一致"
    assert "mount(" in src and "unmount(" in src and "refresh(" in src


def test_cross_card_events_declared() -> None:
    """任务书 §不做：K 线/板块详情本批只派发 CustomEvent，无监听方时 console.debug。"""
    src = _src()
    assert "panel:open-kline" in src, "个股名称/代码需派发 panel:open-kline"
    assert "panel:open-sector" in src, "板块 chip 需派发 panel:open-sector"
    assert "console.debug" in src, "无监听方时应降级为 console.debug"


def test_mode_state_in_localstorage() -> None:
    """任务书 §功能 2：盘后/实时档状态存 localStorage 键 wl_mode_v1。"""
    src = _src()
    assert "wl_mode_v1" in src
    assert "localStorage.getItem" in src and "localStorage.setItem" in src


def test_meta_uses_relative_time() -> None:
    """主人标注 44：刷新时间不标到秒，用「刚刚 / N分钟前 / N小时前 / N天前」。"""
    src = _src()
    assert "const relTime = (s) =>" in src, "缺相对时间格式化"
    for word in ("刚刚", "分钟前", "小时前", "天前", "今天", "昨天"):
        assert word in src, "相对时间缺 %s 档" % word
    assert "relTime(d.quote_asof)" in src, "卡头行情时间未走 relTime"


# ---------------------------------------------------------------- 主人标注回归


def test_stock_card_kline_candles_and_volume() -> None:
    """自选卡主图 = 真实日 K 蜡烛图 + 黄白均线，副图 = 成交量柱（移除个股 AMV 副图）。"""
    src = _src()
    spark_src = (PLUGIN_DIR / "frontend" / "spark.js").read_text(encoding="utf-8")
    css_src = (PLUGIN_DIR / "frontend" / "css.js").read_text(encoding="utf-8")
    assert "ohlcv=1" in spark_src, "批量 spark 请求未开启 ohlcv=1"
    for cls in ("wl-wick", "wl-body", "wl-yl", "wl-wh", "wl-vol"):
        assert cls in spark_src and cls in css_src, "缺 K 线/成交量样式类：%s" % cls
    assert "stroke:var(--warn)" in css_src, "黄线未使用 var(--warn)"
    assert "stroke:var(--fg-strong)" in css_src, "白线未使用 var(--fg-strong)"
    assert "wl-amv-ma" not in src and "wl-amv-wh" not in src, "个股旧 AMV 副图应已移除"
    assert 'class="wl-amv"' not in src, "个股旧 AMV 副图线应已移除"
    # 板块卡片仍保留 AMV 副图
    assert "wl-amv2" in src and "sectorCardHtml" in src, "板块卡片 AMV 副图应保持正常"


def test_open_speed_module_cache() -> None:
    """主人标注 47：切 Tab 回来不再整页重拉。

    shell 切 Tab 会 unmount 并删宿主节点，插件内的 S 全部销毁；
    缓存必须放模块作用域（MOD）才活得过 unmount，重开时先画缓存再后台刷新。
    """
    src = _src()
    assert "const MOD = {" in src, "缺模块级缓存"
    for key in ("eod: MOD.eod", "live: MOD.live", "secEod: MOD.secEod", "secLive: MOD.secLive"):
        assert key in src, "缓存表未指向模块作用域：%s" % key
    assert "PAYLOAD_CACHE_MS" in src and "applyData(pc.data)" in src, "重开未走缓存首帧"
    # 缓存不能把旧价当现价：超过窗口就等新数据
    assert "(Date.now() - pc.at) < PAYLOAD_CACHE_MS" in src, "缓存窗口未做新鲜度判断"
    # 并行取数：条目与关键位一起发，不再串行等两个 RTT
    assert "Promise.all([" in src and "levelsP" in src, "条目/关键位未并行取"
    # 盘后档数据没变就不重建 DOM；但日线缓存过期必须重建（否则图停在旧数据上）
    assert "eodStale()" in src and "lastSig" in src, "缺「无变化不重绘」或日线过期重绘"



def test_yellow_line_has_enough_history() -> None:
    """主人标注 52：黄线 = (MA14+MA28+MA57+MA114)/4，前 113 根必然为空。

    原来只拉 limit=60 根，画出来的 45 个点里只有末尾 7 个有黄线（实测）；
    改 160 根后 45 个点全部有值，与收盘线同长。
    """
    src = _src()
    assert "limit=160" in src, "日线请求根数不足（黄线算不出全区间）"
    assert "bars.slice(-45)" in src, "显示窗口应保持最近 45 根"


def test_open_uses_batch_sparks() -> None:
    """2026-11-04：盘后档一次批量取整组 spark，不再逐票拉 /api/kline。

    取证：37 票逐票拉时服务端票均 112.8 ms（mf 43.8 / AMV 31.9 / 行业 4.9 / 流通股 3.9，
    副图一个都不用），合计 4.2 s 串行、1.5 MB 载荷；批量后 64 KB、冷取 ~0.9 s、20 s 内热取 ~5 ms。
    """
    src = _src()
    assert "/api/p/kline/sparks" in src, "关键：盘后档未走批量 spark 端点"
    assert "loadStockSparks" in src and "buildEodRec" in src
    assert "tail=45" in src and "limit=160" in src, "批量端点窗口应与单票口径一致"
    # 批量端点挂了不能整卡空图：必须保留逐票兜底
    assert "hydrateEodOneByOne" in src, "缺逐票兜底（批量端点故障时整组卡会空图）"
    spark_src = (PLUGIN_DIR / "frontend" / "spark.js").read_text(encoding="utf-8")
    m = re.search(r"const hydrateEodStocks = \(stocks\) => \{(.+?)\n  \};", spark_src, re.S)
    assert m, "找不到 hydrateEodStocks 实现"
    body = m.group(1)
    assert "loadStockSparks" in body, "盘后档主路径必须是批量"
    assert "hydrateEodOneByOne" in body, "批量失败时要退逐票"
    assert "FIRST_BATCH" in body, "盘后档应支持首屏优先分批加载"


def test_dual_view_list_and_card_toggle() -> None:
    """自选页支持列表（默认）与 Bento 卡片双视图切换。"""
    src = _src()
    assert "wl_view_v1" in src
    assert "wl-list-tbl" in src and "wl-view-btn" in src
    assert "if (visible.length) hydrate(visible);" in src
    assert "window.confirm" not in src and "confirm(" not in src, "应采用二次点击 armed 确认态，禁用原生 confirm"
    assert "window.prompt" not in src, "应采用内联胶囊输入框，禁用原生 window.prompt"
    assert "await loadAll();" not in src or "loadAll();\n    }," in src


# ---------------------------------------------------------------- 0.4.0 重构回归


def test_no_raw_rgba_colors() -> None:
    """深色/浅色/护眼三主题一律走 semantic token 或 color-mix，禁止裸 rgb()/rgba()。"""
    found = re.findall(r"rgba?\([^)]*\)", _src())
    assert not found, "watchlist 前端出现裸 rgb/rgba 色值：%s" % found[:8]


def test_summary_bar_and_focus_filters() -> None:
    """分组体检摘要条 + 四类一键聚焦筛选 + 空筛选重置。"""
    src = _src()
    for token in ("wl-summary", "summaryBarHtml", "filterGroupItems",
                  "data-filter", "reset-filter", "查看全组",
                  "红灯", "买点", "近防线", "S/A核心"):
        assert token in src, "缺分组摘要/筛选要素：%s" % token
    # 筛选或非手动序时禁止覆盖全组顺序
    assert "canReorder" in src, "拖拽改序缺筛选/排序状态守卫"


def test_high_density_stock_table_with_amount_spark_and_direct_level_price() -> None:
    """列表视图 8 列紧凑排布：含收盘/现价动态表头、成交额/动量、近20日走势与直显防线价格。"""
    render_src = (PLUGIN_DIR / "frontend" / "render.js").read_text(encoding="utf-8")
    for col in ("标的", "现价 / 涨跌%", "收盘 / 涨跌%", "成交额 / 动量", "近20日走势", "v6打分 & 板块位", "体检与要点提示", "关键防线"):
        assert col in render_src, "列表缺表头：%s" % col
    for key in ("chg", "amt", "score", "hint_tier", "lv", "order"):
        assert f"'{key}'" in render_src, "缺少排序键：%s" % key
    assert "num(lv.price, 2)" in render_src, "关键防线列未直显具体价格"
    assert "wl-list-spark" in render_src, "列表视图缺近20日迷你趋势线 SVG"
    assert "crossPoolTagsHtml" in render_src and "wl-gtag" in render_src, "缺跨池分组微标"


def test_v6_hints_single_source_integration() -> None:
    """只读消费 /api/p/score/hints_map（5 分钟 TTL + 404 静默降级 + 选股同源胶囊）。"""
    src = _src()
    assert "/api/p/score/hints_map?codes=" in src, "未对接 /api/p/score/hints_map"
    assert "HINTS_CACHE_MS" in src and "MOD.hints" in src, "缺 v6 hints 模块缓存与 TTL"
    assert "e.status === 404" in src and "disabled = true" in src, "缺 404 静默降级"
    for pill in ("1波建仓", "2波鱼身", "3波鱼尾", "平稳观察", "is-risk"):
        assert pill in src, "缺同源体检胶囊或风险行高亮：%s" % pill


def test_bento_three_tier_card_and_font_floor() -> None:
    """个股卡片：去三层嵌套毛玻璃笼子，采用顶栏+K线主副图+双行底栏（含防线价位与跨池微标），且字号全部 >= 0.6875rem。"""
    src = _src()
    render_src = (PLUGIN_DIR / "frontend" / "render.js").read_text(encoding="utf-8")
    css_src = (PLUGIN_DIR / "frontend" / "css.js").read_text(encoding="utf-8")
    for cls in ("wl-wc-top", "wl-wc-id", "wl-wc-px", "wl-wc-ft", "wl-wc-meta", "wl-card-sc", "wl-card-lv", "wl-wc-hints", "is-broken", "is-risk", "is-core"):
        assert cls in render_src, "个股卡片缺样式类：%s" % cls
    assert "wl-ov-tl" not in src and "wl-ov-tr" not in src, "应移除压图毛玻璃嵌套角标盒"
    assert "wl-src" not in src, "应移除底部冗余说明文字 .wl-src"
    assert "ALL_STOCK_GID" in src and "'全部'" in render_src, "分组栏缺少去重「全部」总览入口"
    # 字号底线校验：严禁 < 0.6875rem 的超微 rem 字号
    rems = [float(v) for v in re.findall(r"font-size\s*:\s*([0-9.]+)rem", css_src)]
    bad_rems = [v for v in rems if v < 0.6875]
    assert not bad_rems, f"css.js 存在低于 DESIGN.md 0.6875rem 底线的字号：{bad_rems}"
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert data["version"] == "0.5.0", "plugin.json 版本号应为 0.5.0"


def test_card_font_size_control_and_tokens() -> None:
    """自选池顶栏提供 字号: 小 | 中 | 大 分段控件，持久化 wl_font_v1，通过 CSS 变量驱动卡片字号。"""
    src = _src()
    css_src = (PLUGIN_DIR / "frontend" / "css.js").read_text(encoding="utf-8")
    assert "wl_font_v1" in src, "字号偏好未持久化到 localStorage['wl_font_v1']"
    assert "wl-font-seg" in src and "wl-font-btn" in src, "缺字号分段控件"
    for attr in ('data-wl-font="sm"', 'data-wl-font="md"', 'data-wl-font="lg"'):
        assert attr in css_src, "缺字号档位选择器：%s" % attr
    for var_name in ("--wl-fs-name", "--wl-fs-px", "--wl-fs-sub", "--wl-fs-chip"):
        assert var_name in css_src, "缺卡片字号 CSS 变量：%s" % var_name


def test_single_file_line_budget() -> None:
    """前端单文件须 <= 600 行。"""
    for path in [FRONTEND_JS] + sorted((PLUGIN_DIR / "frontend").glob("*.js")):
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 600, f"{path.name} 行数超限：{len(lines)} > 600"


def test_hydrate_live_stocks_has_freshness_guard() -> None:
    """live 卡片模式每 5s 刷新不得绕过 LIVE_TTL 重复拉取 /api/intraday/<code>。"""
    spark_src = (PLUGIN_DIR / "frontend" / "spark.js").read_text(encoding="utf-8")
    m = re.search(r"const hydrateLiveStocks = \(stocks\) => \{(.+?)\n  \};", spark_src, re.S)
    assert m, "找不到 hydrateLiveStocks 实现"
    body = m.group(1)
    assert "fresh(S.live.get(" in body and "LIVE_TTL" in body, "hydrateLiveStocks 缺 LIVE_TTL 新鲜度守卫"


def test_kline_extent_excludes_ma_and_clips_overflow() -> None:
    """K 线主图 Y 轴仅由蜡烛 OHLC 决定（不含 YL/WH），顶部余量 0.18，且 .wl-main 有裁切保护。"""
    spark_src = (PLUGIN_DIR / "frontend" / "spark.js").read_text(encoding="utf-8")
    css_src = (PLUGIN_DIR / "frontend" / "css.js").read_text(encoding="utf-8")
    m = re.search(r"const buildEodRec = \(s\) => \{(.+?)\n  \};", spark_src, re.S)
    assert m, "找不到 buildEodRec 实现"
    body = m.group(1)
    pg_m = re.search(r"const priceGroups\s*=\s*([^\n;]+);", body)
    assert pg_m, "buildEodRec 缺少 priceGroups 定义"
    pg_expr = pg_m.group(1)
    assert "YL" not in pg_expr and "WH" not in pg_expr, f"priceGroups 不得纳入 YL/WH：{pg_expr}"
    assert "[O, H, L, C]" in pg_expr and "[C]" in pg_expr, f"priceGroups 应仅取 OHLC/C：{pg_expr}"
    assert "* 0.18" in body and "* 0.24" not in body, "顶部角标预留余量应收紧至 0.18"
    main_css = re.search(r"\.wl-main\{([^}]+)\}", css_src)
    assert main_css and "overflow:hidden" in main_css.group(1), ".wl-main 必须设置 overflow:hidden 裁切溢出均线"


def test_group_add_uses_inline_input_not_prompt() -> None:
    """＋新建分组必须用页内输入框：window.prompt 在内嵌浏览器 / Electron 壳里被静默吞掉，点击会无反应。"""
    actions = (PLUGIN_DIR / "frontend" / "actions.js").read_text(encoding="utf-8")
    assert "prompt(" not in actions
    body = actions.split("const addGroup", 1)[1].split("const deleteGroup", 1)[0]
    assert "wl-ginput" in body and "/api/p/watchlist/group/add" in actions


def test_ctxmenu_http_error_rollback_and_sparks_partial_miss_recovery() -> None:
    """Node 行为对抗回归：
    1) 壳层右键菜单收到 HTTP 422/503 JSON `{detail:...}` 时必须回滚 data-on 与 ☆，绝不弹假成功，连续双击乱序返回不串状态；
    2) `/api/p/kline/sparks` 返回 200 但漏掉 3 只票时，这 3 只不写入 5 分钟 `empty:true` 死缓存，自动回退单票并在瞬时失败后重试恢复出线。
    """
    import shutil, subprocess
    node = shutil.which("node")
    assert node, "需要 node 环境运行前端 ESM 行为单测"
    panel_root = PLUGIN_DIR.parents[2]
    script = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const root = process.cwd();
const ctxWatchUrl = pathToFileURL(path.join(root, 'app/web/v2_ctx_watch.js')).href;
const { postWatchJson, runOptimisticWatchToggle } = await import(ctxWatchUrl);

// --- Part 1: Shell right-click 422/503 rollback & rapid double-click sequence guard ---
function makeFakeItem(initialOn = false) {
  const attrs = new Map([['data-act', 'toggle-group'], ['data-group', 'g_dead'], ['data-gname', '已删分组'], ['data-on', initialOn ? '1' : '0']]);
  const star = {
    textContent: initialOn ? '★' : '☆',
    cls: new Set(initialOn ? ['ctx-star', 'is-on'] : ['ctx-star']),
    classList: { toggle(c, v) { v ? star.cls.add(c) : star.cls.delete(c); }, contains(c) { return star.cls.has(c); } },
  };
  const lbl = { textContent: initialOn ? '自选分组 ★' : '加入自选' };
  const item = {
    isConnected: true,
    dataset: {},
    getAttribute: (k) => attrs.get(k) ?? null,
    setAttribute: (k, v) => attrs.set(k, String(v)),
    querySelector: (sel) => (sel === '.ctx-star' ? star : null),
  };
  const sub = {
    querySelector: (sel) => {
      if (sel === '.ctx-watch-lbl') return lbl;
      if (sel === '.ctx-submenu .ctx-item[data-on="1"]') return attrs.get('data-on') === '1' ? item : null;
      return null;
    },
  };
  const node = { querySelector: () => sub };
  return { node, item, star, lbl };
}

const toasts = [];
let invalidated = 0;
globalThis.document = { dispatchEvent() {} };

// 1A) HTTP 422 FastAPI error body {"detail": "未知分组：g_dead"} -> must return ok:false, rollback star & parent label
globalThis.fetch = async () => ({
  ok: false,
  status: 422,
  json: async () => ({ detail: '未知分组：g_dead' }),
});
const dom1 = makeFakeItem(false);
runOptimisticWatchToggle({
  node: dom1.node,
  item: dom1.item,
  kind: 'stock',
  code: '002223.SZ',
  name: '鱼跃医疗',
  ctxAddWatch: () => postWatchJson('/api/p/watchlist/add', {}, { toast: (m) => toasts.push(m), okMsg: () => '已加入', failPrefix: '加入失败', onInvalidate: () => { invalidated += 1; } }),
  ctxRemoveWatch: async () => ({ ok: true }),
});
assert.equal(dom1.item.getAttribute('data-on'), '1', 'optimistic state lights up first');
await new Promise((r) => setTimeout(r, 20));
assert.equal(dom1.item.getAttribute('data-on'), '0', '422 must rollback data-on to 0');
assert.equal(dom1.star.textContent, '☆', '422 must rollback star to ☆');
assert.equal(dom1.lbl.textContent, '加入自选', 'parent label must rollback');
assert.equal(invalidated, 1, '422 must invalidate stale groups cache');
assert.ok(toasts.some((t) => t.includes('加入失败：未知分组：g_dead')), `expected error toast, got ${JSON.stringify(toasts)}`);
assert.ok(!toasts.includes('已加入'), 'must never toast fake success on 422/503');

// 1B) Rapid double-click out-of-order response: click #1 (0->1) fails slowly; click #2 (1->0) succeeds fast -> final state must stay 0!
const dom2 = makeFakeItem(false);
let resolveFirst;
const slowFail = new Promise((res) => { resolveFirst = res; });
// Click #1: off -> optimistic on (seq=1)
runOptimisticWatchToggle({
  node: dom2.node, item: dom2.item, kind: 'stock', code: '002223.SZ', name: '鱼跃医疗',
  ctxAddWatch: () => slowFail, ctxRemoveWatch: async () => ({ ok: true }),
});
assert.equal(dom2.item.getAttribute('data-on'), '1');
// Click #2 immediately: optimistic on -> off (seq=2), succeeds fast
runOptimisticWatchToggle({
  node: dom2.node, item: dom2.item, kind: 'stock', code: '002223.SZ', name: '鱼跃医疗',
  ctxAddWatch: async () => ({ ok: true }), ctxRemoveWatch: async () => ({ ok: true }),
});
assert.equal(dom2.item.getAttribute('data-on'), '0');
// Now click #1 returns late failure: seq=1 !== current seq=2, so it must NOT overwrite state
resolveFirst({ ok: false, status: 503, detail: 'SimReadOnly' });
await new Promise((r) => setTimeout(r, 20));
assert.equal(dom2.item.getAttribute('data-on'), '0', 'stale click #1 failure must not clobber click #2');

// --- Part 2: spark.js partial missing batch items & transient failure retry ---
// Load spark.js by rewriting `/web/shared/*.js` specifiers to local file URLs
const rewriteShared = (code, baseDir) => code
  .replace(/from\s+['"]\/web\/shared\/([^'"]+)['"]/g, (_, f) => `from '${pathToFileURL(path.join(root, 'app/web/shared', f)).href}'`)
  .replace(/from\s+['"]\.\/css\.js['"]/g, () => `from '${cssDataUrl}'`);

const cssSrc = rewriteShared(fs.readFileSync(path.join(root, 'app/plugins/watchlist/frontend/css.js'), 'utf8'));
const cssDataUrl = 'data:text/javascript;base64,' + Buffer.from(cssSrc, 'utf8').toString('base64');
const sparkSrc = rewriteShared(fs.readFileSync(path.join(root, 'app/plugins/watchlist/frontend/spark.js'), 'utf8'));
const sparkDataUrl = 'data:text/javascript;base64,' + Buffer.from(sparkSrc, 'utf8').toString('base64');
const { createSparkHydrator, freshEod } = await import(sparkDataUrl);

const mkBarsObj = () => ({
  t: '20261225',
  o: Array.from({ length: 25 }, (_, i) => 10 + i * 0.1),
  h: Array.from({ length: 25 }, (_, i) => 10.2 + i * 0.1),
  l: Array.from({ length: 25 }, (_, i) => 9.9 + i * 0.1),
  c: Array.from({ length: 25 }, (_, i) => 10.1 + i * 0.1),
  v: Array.from({ length: 25 }, (_, i) => 1000 + i * 10),
  y: Array.from({ length: 25 }, (_, i) => 10 + i * 0.08),
  w: Array.from({ length: 25 }, (_, i) => 10.05 + i * 0.09),
});
const mkSingleBars = () => Array.from({ length: 30 }, (_, i) => ({
  t: '202612' + String((i % 28) + 1).padStart(2, '0'),
  o: 20 + i * 0.1, h: 20.3 + i * 0.1, l: 19.8 + i * 0.1, c: 20.1 + i * 0.1, v: 500 + i, yellow: 20 + i * 0.05, white: 20 + i * 0.07,
}));

const codes = ['600519.SH', '000001.SZ', '002223.SZ', '300750.SZ'];
const els = new Map();
for (const c of codes) {
  const listSpark = { innerHTML: '' };
  els.set(c, {
    dataset: { code: c },
    querySelector: (sel) => (sel === '.wl-list-spark' ? listSpark : null),
    _sp: listSpark,
  });
}
const S = {
  alive: true, mode: 'eod', view: 'list', eodSeq: 0, liveSeq: 0,
  eod: new Map(), live: new Map(), secEod: new Map(), secLive: new Map(), els,
};
let failOnce300750 = true;
const fakeApi = {
  // Omit `base` so silentGet routes through fakeApi.get in isolated test
  async get(url) {
    if (url.startsWith('/api/p/kline/sparks')) {
      // Intentionally return ONLY 600519.SH and omit 3 stocks!
      return { version: 1, items: { '600519.SH': mkBarsObj() } };
    }
    if (url.startsWith('/api/kline/300750.SZ')) {
      if (failOnce300750) {
        failOnce300750 = false;
        throw new Error('transient timeout');
      }
      return { bars: mkSingleBars() };
    }
    if (url.startsWith('/api/kline/')) {
      return { bars: mkSingleBars() };
    }
    return null;
  },
};
const items = codes.map((code) => ({ kind: 'stock', code }));
const { hydrate } = createSparkHydrator({ S, api: fakeApi, groupItems: () => items });
hydrate(items);
await new Promise((r) => setTimeout(r, 40));

// 600519.SH came from batch; 000001.SZ and 002223.SZ were omitted from batch -> automatically recovered via single-stock fallback!
for (const okCode of ['600519.SH', '000001.SZ', '002223.SZ']) {
  const rec = S.eod.get(okCode);
  assert.ok(rec && !rec.empty && !rec.failed, `${okCode} must not be cached as empty`);
  assert.ok(els.get(okCode)._sp.innerHTML.includes('<path '), `${okCode} must render sparkline path`);
}
// 300750.SZ was omitted from batch AND failed single-stock once -> must be marked failed (not empty:true 5m!) and show 重试
const failRec = S.eod.get('300750.SZ');
assert.ok(failRec && failRec.failed === true && !failRec.empty, 'transient failure must mark failed:true, never empty:true');
assert.ok(els.get('300750.SZ')._sp.innerHTML.includes('重试'), `expected 重试, got ${els.get('300750.SZ')._sp.innerHTML}`);

// Age failRec past 10s FAIL_RETRY_TTL (well under 5-minute EOD_TTL!) -> freshEod becomes false -> next hydrate recovers!
failRec.at -= 11000;
assert.equal(freshEod(failRec), false, 'failed record must expire after 10s, not 5 minutes');
hydrate(items);
await new Promise((r) => setTimeout(r, 40));
const recovered = S.eod.get('300750.SZ');
assert.ok(recovered && !recovered.failed && !recovered.empty, '300750.SZ must recover on retry');
assert.ok(els.get('300750.SZ')._sp.innerHTML.includes('<path '), '300750.SZ must render real sparkline path after retry');

console.log('WL_ADVERSARIAL_OK');
""".strip()
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=str(panel_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=25,
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    assert "WL_ADVERSARIAL_OK" in (proc.stdout or "")
