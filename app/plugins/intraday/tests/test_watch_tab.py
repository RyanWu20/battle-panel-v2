"""盘中第 4 Tab「个股盯盘」(watch) 聚焦门禁单测（§5.2）：
1. 交易时钟状态机（09:25–11:32 / 12:58–15:02 / hidden / Tab 非激活 / 午休 / 盘后 / 周末 / 回放）；
2. 除权（除权·—）/ 停牌（—）绝不丢行与分时昨收优先取快照 pre_close_price + 对称纵轴锚定；
3. 快速连按 ↑/↓ 时的 AbortController 请求中止与防旧包覆盖 + 盘中原地 patch 零跳行 + 批量分块零风暴。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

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


def test_watch_trading_clock_state_machine(watch_out: dict) -> None:
    c = watch_out["clockCases"]
    for key in ("amOpenEdge", "amMid", "amCloseEdge", "pmOpenEdge", "pmCloseEdge"):
        assert c[key]["phase"] == "trading" and c[key]["label"] == "交易中"
        assert c[key]["allowPoll"] is True and c[key]["frozen"] is False

    assert c["preOpen"]["phase"] == "pre_open" and c["preOpen"]["label"] == "盘前定格" and c["preOpen"]["allowPoll"] is False
    assert c["lunch"]["phase"] == "lunch" and c["lunch"]["label"] == "午休" and c["lunch"]["allowPoll"] is False
    assert c["postClose"]["phase"] == "post_close" and c["postClose"]["label"] == "盘后定格" and c["postClose"]["allowPoll"] is False
    assert c["weekendSat"]["phase"] == "non_trading" and c["weekendSat"]["label"] == "非交易日" and c["weekendSat"]["allowPoll"] is False
    assert c["holidayServer"]["phase"] == "non_trading" and c["holidayServer"]["allowPoll"] is False
    assert c["hiddenTrading"]["phase"] == "trading" and c["hiddenTrading"]["allowPoll"] is False and c["hiddenTrading"]["reason"] == "doc-hidden"
    assert c["inactiveTrading"]["phase"] == "trading" and c["inactiveTrading"]["allowPoll"] is False and c["inactiveTrading"]["reason"] == "tab-inactive"
    assert c["replayTrading"]["phase"] == "replay" and c["replayTrading"]["label"] == "回放定格" and c["replayTrading"]["allowPoll"] is False


def test_watch_xdxr_suspension_no_drop_and_pre_close_priority(watch_out: dict) -> None:
    xp = watch_out["xdxrPreClose"]
    assert xp["resolvedPre"] == 10.0, "除权日必须优先采用快照 pre_close_price=10.0 而非未复权日K昨收 20.0"
    assert xp["ok"] is True and xp["symmetric"] is True and xp["halfPctFloor"] is True
    assert xp["cleanReason"] == "分时行情暂不可用"

    wl = watch_out["wlNorm"]
    assert wl["count"] == 4, "自选池含除权/停牌/空行情标的时绝不可静默丢行"
    assert "GO-" not in wl["tipClean"] and "G2" not in wl["tipClean"] and "+8分" not in wl["tipClean"]
    assert wl["xdxrText"] == "除权·—"
    assert wl["suspPrice"] == "—" and wl["suspChg"] == "—"
    assert wl["nullQuoteChg"] == "—"

    sel = watch_out["selNorm"]
    assert sel["liveCount"] == 5, "跨日选股池遇到 etf.py:343 过滤或停牌/除权时必须保留全部 5 行"
    assert "GO-" not in sel["tipClean"] and "G3" not in sel["tipClean"]
    assert sel["bydTodayChg"] == "+3.00%" and sel["bydCrossXdxr"] == "除权·—"
    assert sel["cyxXdxrChg"] == "除权·—"
    assert sel["zijinSuspPrice"] == "—" and sel["zijinSuspChg"] == "—"
    assert sel["wlyDroppedByEtfPrice"] == "—" and sel["wlyDroppedByEtfChg"] == "—"
    assert all(px != "—" for px in sel["preOpenFrozenPrices"]), "盘前未开盘空实时快照必须定格上一交易日价格，严禁白板"


def test_watch_lazy_abort_anti_race_and_zero_jump_dom(watch_out: dict) -> None:
    d = watch_out["domFlow"]
    assert d["lazyBefore"] == {"calls": 0, "timer": 0, "active": False}
    assert d["intraCallsOnBootCount"] == 1, "激活时只允许拉当前选中 1 只票的分时，严禁左表逐票风暴"
    assert d["pollResLive"]["polled"] is True
    assert d["zeroRowJump"] is True, "盘中实时轮询严禁跳行重排"
    assert d["row0TickDn"] is True and d["row2TickUp"] is True
    assert d["row2PriceTxt"] == "54.80"

    r = d["raceOut"]
    assert r["p600002Aborted"] is True and r["abortedCount"] >= 1, "快速连按 ↓ 必须通过 AbortController 中止上一笔在途请求"
    assert r["p600003SkippedByDebounce"] is True, "防抖期内滑过的中间标的不得发包抢锁"
    assert r["selected"] == "600004.SH" and r["pvCode"] == "600004.SH" and r["pvName"] == "丁股终点"
    assert "88.00" in r["yMid"], "迟到的旧响应绝不可覆盖当前标的 600004.SH 的分时昨收坐标"

    assert d["mode1440Kline"] == {"intraHidden": True, "klineHidden": False, "kBodyFilled": True}
    assert d["mode1920Dual"] == {"dualBtnVisible": True, "intraHidden": False, "klineHidden": False}
    assert d["menuOpened"] is True and d["menuClosedByEsc"] is True
    assert d["groupAfterRightClick"] == "stock_holdings"
    assert d["openedKlineCode"] != "" and d["openedKlineListLen"] >= 1

    assert d["batchQuoteCallsCount"] == 2, "95 只选股必须按 SNAP_BATCH_SIZE=80 分 2 批拉取内存快照"
    assert d["selIntraCallsCount"] == 1, "切换 95 只选股池时只允许拉取右侧当前选中 1 只票分时"
    assert d["pollDuringLunch"]["polled"] is False and d["pollDuringLunch"]["phase"] == "lunch"
    assert d["pollDuringReplay"]["polled"] is False and d["pollDuringReplay"]["phase"] == "replay"
    assert d["simSyncReloaded"] is True
    assert d["afterDeactivate"] == {"active": False, "timer": 0}
    assert d["hasDevChatter"] is False

    host_js = PANEL / "app" / "plugins" / "kline" / "frontend" / "v2" / "host.js"
    if host_js.is_file():
        assert len(host_js.read_text(encoding="utf-8").splitlines()) <= 600
