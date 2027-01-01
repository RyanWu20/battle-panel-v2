"""盘中第 4 Tab「个股盯盘」(watch) 聚焦门禁单测：
- 后端 watch_metrics（5分涨速 + 5日个股/20日ETF量比，纯内存+只读库零 TDX 抢锁，SimReplay 防前视）；
- 可拖拽分隔条、左表去代码/去行内K线按钮、纯自选分组向下抽屉（自由勾选+排序+极窄一格自适应）、指标列自由排序与显隐；
- 交易时钟状态机、除权/停牌不丢行与快照 pre_close 优先、AbortController 连续 ↑/↓ 竞态与原地零跳行。
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from app.plugins.intraday import watch_metrics as WM
from app.plugins.intraday import watch_notes as WN

TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
PANEL = PLUGIN.parent.parent.parent


@pytest.fixture(scope="module")
def watch_out() -> dict:
    proc = subprocess.run(
        ["node", str(TESTS / "watch_tab.mjs")],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=90, cwd=str(PANEL),
    )
    if proc.returncode != 0:
        pytest.fail(
            f"node 执行 watch_tab.mjs 失败：\nSTDOUT:\n{proc.stdout[-3000:]}\nSTDERR:\n{proc.stderr[-3000:]}"
        )
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    return json.loads(lines[-1])


def test_watch_metrics_backend_5m_speed_and_vol_ratio(tmp_path: Path) -> None:
    WM._BASE_CACHE.update(key="", at=0.0, data={})
    db_file = tmp_path / "track_pool.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE kline (ts_code TEXT, trade_date TEXT, vol REAL, amount REAL)")
    for d8 in ("20261221", "20261222", "20261223", "20261224", "20261225"):
        # 5 日平均每天 1,000,000 股 = 10,000 手
        conn.execute("INSERT INTO kline VALUES (?, ?, ?, ?)", ("600519.SH", d8, 1000000.0, 1.5e9))
    # 故意放一条未来日极大成交量，验证 anchor_d8 / watermark8 严格 < 过滤不泄露
    conn.execute("INSERT INTO kline VALUES (?, ?, ?, ?)", ("600519.SH", "20261228", 99000000.0, 9.9e10))
    conn.commit()
    conn.close()

    class _FakeQuotes:
        def live_snapshot(self, codes=None, **kw):
            assert kw.get("allow_fetch") is False, "watch_metrics 严禁触发 TDX 主动拉取抢锁"
            return {
                "trade_date": "20261228",
                "asof": "2026-12-28 10:30:00",
                "phase": "trading",
                "frozen_close": False,
                "quotes": {
                    # 10:30 已开盘 60 分钟 (1/4 天)；当前成交 5,000 手 -> 折算全天 20,000 手 -> 量比 = 2.00
                    "600519.SH": {"price": 1520.0, "pre_close": 1500.0, "pct_5m": 1.68, "volume": 5000.0, "amount": 7.6e8, "quote_time": "10:30:00"},
                    # ETF 按成交额量比：10:30 成交 3e9，20 日均额 6e9 -> 折算全天 12e9 -> 量比 = 2.00
                    "588170.SH": {"price": 0.72, "pre_close": 0.70, "pct_5m": 0.85, "volume": 4e7, "amount": 3.0e9, "quote_time": "10:30:00"},
                },
            }

    ctx = SimpleNamespace(
        quotes=_FakeQuotes(),
        db_read=lambda name: sqlite3.connect(str(db_file)) if name == "track_pool.db" else None,
        panel_json=lambda name: {"date": "20261225", "rows": [{"code": "sh588170", "avg20_amount": 6.0e9}]} if name == "etf_snapshot_latest" else None,
        trade_clock=None,
    )
    res = WM.build_watch_metrics(ctx, "600519.SH,588170.SH", sim_replay=True, watermark8="20261228")
    assert res["ok"] is True
    assert res["metrics"]["600519.SH"] == {"pct_5m": 1.68, "vol_ratio": 2.0}
    assert res["metrics"]["588170.SH"] == {"pct_5m": 0.85, "vol_ratio": 2.0}


def test_watch_trading_clock_state_machine(watch_out: dict) -> None:
    c = watch_out["clockCases"]
    for key in ("amOpenEdge", "amMid", "amCloseEdge", "pmOpenEdge", "pmCloseEdge"):
        assert c[key]["phase"] == "trading" and c[key]["label"] == "交易中" and c[key]["allowPoll"] is True
    assert c["preOpen"]["phase"] == "pre_open" and c["preOpen"]["allowPoll"] is False
    assert c["lunch"]["phase"] == "lunch" and c["lunch"]["allowPoll"] is False
    assert c["postClose"]["phase"] == "post_close" and c["postClose"]["allowPoll"] is False
    assert c["weekendSat"]["phase"] == "non_trading" and c["weekendSat"]["allowPoll"] is False
    assert c["holidayServer"]["phase"] == "non_trading" and c["holidayServer"]["allowPoll"] is False
    assert c["hiddenTrading"]["allowPoll"] is False and c["hiddenTrading"]["reason"] == "doc-hidden"
    assert c["inactiveTrading"]["allowPoll"] is False and c["inactiveTrading"]["reason"] == "tab-inactive"
    assert c["replayTrading"]["phase"] == "replay" and c["replayTrading"]["allowPoll"] is False


def test_watch_xdxr_suspension_metrics_and_pure_watchlist_groups(watch_out: dict) -> None:
    xp = watch_out["xdxrPreClose"]
    assert xp["resolvedPre"] == 10.0
    assert xp["ok"] is True and xp["symmetric"] is True and xp["halfPctFloor"] is True
    assert xp["cleanReason"] == "分时行情暂不可用"

    wl = watch_out["wlNorm"]
    assert wl["count"] == 4, "含除权/停牌/空行情标的时绝不静默丢行，且自动排除板块项"
    assert wl["groupIds"] == ["g_trend", "", "recent_selection", "stock_holdings"] and wl["noSectorGroup"] is True
    assert wl["p5Text"] == "+1.62%" and wl["vrText"] == "2.35"
    assert "GO-" not in wl["tipClean"] and "G2" not in wl["tipClean"]
    assert wl["xdxrText"] == "除权·—"
    assert wl["suspPrice"] == "—" and wl["suspChg"] == "—"
    assert wl["nullQuoteChg"] == "—"


def test_watch_recent_selection_dynamic_resolution_fallback_and_empty_state(watch_out: dict) -> None:
    rr = watch_out["recentRules"]
    assert rr["recentHas1229"]["mmdd"] == "1229" and rr["recentHas1229"]["count"] == 2
    assert rr["recentFallback1228"]["mmdd"] == "1228" and rr["recentFallback1228"]["count"] == 2
    assert rr["recentNewYear"]["mmdd"] == "0104" and rr["recentNewYear"]["date8"] == "20270104"

    nd = rr["nextDayFollow"]
    assert nd["groupId"] == "recent_selection"
    assert nd["triggerText"] == "最近选股 · 1229 (2)"
    assert nd["visibleCodes"] == ["600001.SH", "600004.SH"]

    sf = rr["selFallbackFlow"]
    assert sf["triggerText"] == "最近选股 · 1228 (3)"
    assert sf["rowCount"] == 3
    assert sf["normalChg"] == "+1.94%" and sf["normalP5"] == "+0.58%"
    assert sf["xdxrChg"] == "除权·—"
    assert sf["suspPrice"] == "—" and sf["suspChg"] == "—"

    ef = rr["emptyRecentFlow"]
    assert ef["triggerText"] == "最近选股 (0)"
    assert ef["rowCount"] == 0 and ef["emptyVisible"] is True
    assert "暂无最近选股" in ef["emptyText"]
    assert ef["pvName"] == "暂无选中标的"


def test_watch_splitter_drawer_col_reorder_abort_and_zero_jump(watch_out: dict) -> None:
    d = watch_out["domFlow"]
    assert d["lazyBefore"] == {"calls": 0, "timer": 0, "active": False}

    cl = d["cleanLeftChecks"]
    assert cl["noPoolSwitcher"] is True, "顶栏不得再放选股池切换器"
    assert cl["noRowCode6"] is True, "左列表必须去掉 6 位股票代码节省宽度"
    assert cl["noRowKlineBtn"] is True, "左列表必须去掉行内 K线↗ 按钮（靠右键菜单/双击/Enter 打开）"
    assert cl["rowCtxStockCount"] == 4
    assert "5分涨速" in cl["defaultHeaders"] and "量比" in cl["defaultHeaders"]
    assert cl["row2P5"] == "+0.45%" and cl["row2Vr"] == "2.68"

    assert d["splitAfterDrag"]["pct"] == 25.0 and d["splitAfterDrag"]["cssVar"] == "25.00%"
    assert d["hiddenPinsWhen1Cell"] is True, "左栏拖到仅够一格宽度时，多余置顶胶囊自动隐藏，仅留向下抽屉入口"
    assert d["splitAfterReset"] == {"pct": None, "cssVar": ""}

    assert d["topRecentPinLabel"] == "最近选股 · 1228"
    assert d["drawerRecentLabel"] == "最近选股 · 1228"
    assert d["afterPickRecent1228"] == {
        "groupId": "recent_selection",
        "lsGroup": "recent_selection",
        "triggerText": "最近选股 · 1228 (1)",
        "visibleCodes": ["600003.SH"],
    }
    assert d["grpDrawerOpened"] is True
    assert d["drawerGroupIdsBefore"] == ["", "recent_selection", "stock_holdings", "g_obs", "g_sel1228"]
    assert d["drawerGroupIdsAfterMove"] == ["", "recent_selection", "stock_holdings", "g_sel1228", "g_obs"]
    assert d["holdingsUnpinned"] is True
    assert d["afterPickObsGroup"] == {"drawerHidden": True, "groupId": "g_obs", "visibleRows": 2}

    assert d["headersAfterColCustom"][0] == "标的" and d["headersAfterColCustom"][1] == "量比"
    assert "距预警 / 止损" not in d["headersAfterColCustom"]
    assert d["firstMetricCellForC"] == "2.68"

    assert d["pollResLive"]["polled"] is True
    assert d["zeroRowJump"] is True and d["row2TickUp"] is True and d["row2UpdatedPrice"] == "54.80"

    r = d["raceOut"]
    assert r["p600002Aborted"] is True and r["p600003SkippedByDebounce"] is True
    assert r["selected"] == "600004.SH" and r["pvCode"] == "600004.SH" and "88.00" in r["yMid"]

    assert d["openedKlineCode"] != ""
    assert d["pollDuringLunch"]["polled"] is False and d["pollDuringReplay"]["polled"] is False
    assert d["afterDeactivate"] == {"active": False, "timer": 0}
    assert d["hasDevChatter"] is False


def test_watch_recent_submodule_guards() -> None:
    import re
    for fname in ("watch_recent.js", "watch_notes.js"):
        p = PLUGIN / "frontend" / fname
        assert p.is_file() and p.stat().st_size > 200
        src = p.read_text(encoding="utf-8")
        assert len(src.splitlines()) <= 600
        assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", src)
        assert not re.search(r"(^|\s)(?:window|globalThis)\.[A-Za-z_$]+\s*=", src)


def test_watch_notes_backend_persistence_and_guards() -> None:
    storage: dict[str, dict] = {}
    ctx = SimpleNamespace(
        output_read=lambda pid, name, default=None: storage.get(f"{pid}:{name}", default),
        output_write=lambda name, payload: storage.__setitem__(f"intraday:{name}", json.loads(json.dumps(payload))),
    )
    init = WN.read_watch_notes(ctx)
    assert init == {"ok": True, "notes": {}, "updated_at": ""}

    r1 = WN.upsert_watch_note(ctx, {"code": "600519", "note": "  突破前高\n分批跟踪  "}, sim_replay=False)
    assert r1["ok"] is True and r1["code"] == "600519.SH" and r1["action"] == "saved"
    assert r1["note"] == "突破前高 分批跟踪"
    assert WN.read_watch_notes(ctx)["notes"] == {"600519.SH": "突破前高 分批跟踪"}

    xss = "<img src=x onerror=alert(1)>低吸观察"
    r2 = WN.upsert_watch_note(ctx, {"code": "000001", "note": xss}, sim_replay=False)
    assert r2["code"] == "000001.SZ" and r2["notes"]["000001.SZ"] == xss

    r_del = WN.upsert_watch_note(ctx, {"code": "600519.SH", "note": "   "}, sim_replay=False)
    assert r_del["action"] == "deleted" and "600519.SH" not in r_del["notes"]
    assert WN.read_watch_notes(ctx)["notes"] == {"000001.SZ": xss}

    with pytest.raises(HTTPException) as exc_replay:
        WN.upsert_watch_note(ctx, {"code": "000001.SZ", "note": "回放禁改"}, sim_replay=True)
    assert exc_replay.value.status_code == 403
    assert WN.read_watch_notes(ctx)["notes"] == {"000001.SZ": xss}

    for bad_body in ({"code": "", "note": "x"}, {"code": "<script>", "note": "x"}, {"code": "600519.SH", "note": "字" * 121}):
        with pytest.raises(HTTPException) as exc_bad:
            WN.upsert_watch_note(ctx, bad_body, sim_replay=False)
        assert exc_bad.value.status_code == 422


def test_watch_notes_ui_quiet_hover_edit_xss_and_recent_sync(watch_out: dict) -> None:
    nf = watch_out["notesFlow"]
    assert nf["row1HasTag"] is True
    assert nf["row2QuietNoPlaceholder"] is True, "无备注行不得塞文字占位符，仅保留悬停绝对定位图标入口"
    assert nf["pvNoteInitial"] == {"hidden": False, "text": "突破前高确认，分批跟踪"}
    assert nf["hoverTipShown"] is True and nf["hoverTipHidden"] is True
    assert nf["popOpen1"] is True
    assert nf["afterEscCancel"] == {"popHidden": True, "hasTag": False}
    assert nf["draftPreservedAcrossPoll"] is True, "盘中 10s 轮询原地刷新绝不打断正在输入的备注浮层"
    assert nf["afterXssSave"] == {
        "popHidden": True,
        "noKlineHijack": True,
        "rowTagText": "<img src=x onerror=alert(1)>回踩五日线",
        "pvNoteVisible": True,
        "pvNoteText": "<img src=x onerror=alert(1)>回踩五日线",
        "injectedImgCount": 0,
        "searchByNoteCount": 1,
    }
    assert nf["afterClearDelete"] == {
        "hasRowTag": False,
        "hasHoverAddOnly": True,
        "pvNoteHidden": True,
        "toastCount": 2,
    }
    assert nf["recentSelNoteText"] == "选股池回踩观察"


def test_watch_capsule_name_only_and_row_drag_reorder(watch_out: dict) -> None:
    dr = watch_out["dragReorderFlow"]
    assert dr["rowsAreDraggable"] is True
    assert dr["capsuleBlockedOnPrice"] is True, "非名称区 pointer 拖拽绝不得触发桌宠胶囊"
    assert dr["html5BlockedOnPrice"] is True, "非名称区 HTML5 dragstart 绝不得触发桌宠投喂态"
    assert dr["rowDragIgnoredOnName"] is True, "名称区拖拽必须留给桌宠胶囊，不触发行排序"
    assert dr["capsuleAllowedOnName"] is True and dr["draggableRestoredAfterPet"] is True
    assert dr["sortActiveBeforeRowDrag"] is True and dr["sortClearedAfterDrag"] is True
    assert dr["rowDraggingClassSet"] is True and dr["dropAfterClassSet"] is True
    assert dr["rowAfterDrag"] == list(reversed(dr["rowBeforeDrag"]))
    assert dr["savedLocalOrder"] == dr["rowAfterDrag"]
    assert dr["reorderPostCount"] == 1
    assert dr["reorderPostLast"] == {"codes": dr["rowAfterDrag"], "group": "g_obs"}
    assert dr["rowOrderAfterReload"] == dr["rowAfterDrag"]


def test_modified_watch_drag_files_within_line_budget() -> None:
    for rel in (
        "app/plugins/agent_arena/frontend/companion_feed_drag.js",
        "app/plugins/intraday/frontend/watch.css.js",
        "app/plugins/intraday/frontend/watch_list.js",
        "app/plugins/intraday/frontend/watch.js",
        "app/plugins/intraday/frontend/watch_preview.js",
    ):
        p = PANEL / rel
        assert p.is_file()
        assert len(p.read_text(encoding="utf-8").splitlines()) <= 600, f"{rel} exceeded 600 lines"


def test_watch_xy_crosshair_lines(watch_out: dict) -> None:
    cf = watch_out["crosshairFlow"]
    assert cf["crossOnPrice"]["vHidden"] is False
    assert cf["crossOnPrice"]["hHidden"] is False
    assert cf["crossOnPrice"]["hTop"] in ("40%", "40.00%")
    assert cf["crossOnPrice"]["vLeftSet"] is True
    assert cf["crossInVol"] == {"vHidden": False, "hHidden": True}
    assert cf["crossAfterLeave"] == {"vHidden": True, "hHidden": True}
