# -*- coding: utf-8 -*-
"""K 线「自适应快慢双轨骨架 v2」(`skeleton.py`) 单测、200+ 真股实证校验、Sim Replay PIT 水位与 Python/JS 黄金向量 100% 对拍。"""
from __future__ import annotations

import json
import math
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import sim_clock as sc  # noqa: E402
from app.core.contract import PluginContext, load_manifest, scan_plugin_source  # noqa: E402
from app.plugins.kline import backend as K_BE  # noqa: E402
from app.plugins.kline import daily as K_D  # noqa: E402
from app.plugins.kline import skeleton as K_SK  # noqa: E402

KLINE_DIR = ROOT / "app" / "plugins" / "kline"
TRACK_POOL_DB = ROOT.parents[1] / "data" / "track_pool.db"


def _node_bin() -> str | None:
    if exe := shutil.which("node"):
        return exe
    for cand in (r"C:\Program Files\nodejs\node.exe", "/usr/local/bin/node", "/usr/bin/node"):
        if Path(cand).exists():
            return cand
    return None


def _mk_bar(idx: int, o: float, h: float, l: float, c: float, v: float = 120000.0) -> Dict[str, Any]:
    y, m_idx = 2026, (idx // 22) + 1
    while m_idx > 12:
        y += 1
        m_idx -= 12
    d = (idx % 22) + 1
    t8 = f"{y:04d}{m_idx:02d}{d:02d}"
    return {"t": f"{y:04d}-{m_idx:02d}-{d:02d}", "t8": t8, "open": round(o, 4), "high": round(h, 4), "low": round(l, 4), "close": round(c, 4), "volume": v, "amount": round(v * c, 2)}


def _build_golden_datasets() -> List[Dict[str, Any]]:
    # 1. Trend MA Bull Resonance (close >= fastPrice >= slowPrice)
    trend_res: List[Dict[str, Any]] = []
    for i in range(140):
        base = 20.0 + i * 0.22
        cyc = i % 16
        c, l, h = base + 0.85, base + 0.50, base + 1.27
        if cyc == 8:
            ma_ap = base - 1.95
            l, c, h = ma_ap - 0.05, ma_ap + 0.18, ma_ap + 0.56
        elif cyc == 9:
            c, l, h = base + 0.35, base - 1.30, base + 0.80
        trend_res.append(_mk_bar(i, c - 0.12, h, l, c))

    # 2. Trend MA Bull Pullback (slowPrice <= close < fastPrice)
    trend_pb = [dict(b) for b in trend_res]
    for k, dip in enumerate((0.0, 0.9, 2.95)):
        idx = len(trend_pb) - 3 + k
        b0 = trend_pb[idx]
        nc = round(b0["close"] - dip, 4)
        trend_pb[idx] = _mk_bar(idx, nc + 0.22, nc + 0.35, nc - 0.25, nc)

    # 3. Trend MA Bear Suppress (close < fastPrice < slowPrice)
    bear_tr: List[Dict[str, Any]] = []
    for i in range(135):
        base = 52.0 - i * 0.21
        cyc = i % 15
        c, l, h = base - 0.80, base - 1.22, base - 0.42
        if cyc == 7:
            ma_ap = base + 1.75
            h, c, l = ma_ap + 0.06, ma_ap - 0.20, ma_ap - 0.58
        elif cyc == 8:
            c, h, l = base - 0.35, base + 1.15, base - 0.82
        bear_tr.append(_mk_bar(i, c + 0.10, h, l, c))

    # 4. Horizontal Box Range
    box_bars = []
    for i in range(120):
        ph = math.sin((i * 2.0 * math.pi) / 14.0)
        c = 15.0 + 1.05 * ph
        box_bars.append(_mk_bar(i, c - 0.05 * ph, c + (0.32 if ph > 0.75 else 0.20), c - (0.32 if ph < -0.75 else 0.20), c))

    # 5. Log-Slope Parallel Channels (bullish + bearish)
    up_chan_bars = []
    for i in range(130):
        mid = 24.0 * math.exp(0.0038 * i)
        w = math.sin((i * 2.0 * math.pi) / 11.0)
        c = mid * math.exp(0.044 * w)
        up_chan_bars.append(_mk_bar(i, c * 0.998, c * 1.015, c * 0.985, c))

    chan_bars = []
    for i in range(130):
        mid = 40.0 * math.exp(-0.0038 * i)
        w = math.sin((i * 2.0 * math.pi) / 11.0)
        c = mid * math.exp(0.044 * w)
        chan_bars.append(_mk_bar(i, c * 1.002, c * 1.015, c * 0.985, c))

    # 6. Bollinger Band Volatility Mean-Reversion
    boll_bars = []
    for i in range(110):
        zig = (1.0 if i % 2 == 0 else -1.0) * (1.25 + (i % 5) * 0.35)
        c = 30.0 + zig + math.sin(i * 0.93) * 0.8 + math.cos(i * 1.71) * 0.7
        boll_bars.append(_mk_bar(i, 30.0 - zig * 0.4, c + 1.6, c - 1.6, c))

    # 7. Noisy fakeout whipsaw (overshoots bands then crashes across MAs)
    noisy_bars = []
    prev_n = 30.0
    for i in range(120):
        cyc = i % 24
        if cyc < 9:
            c_nv = 26.0 + cyc * 1.35
        elif cyc < 12:
            c_nv = 38.0 + (cyc - 8) * 1.8
        elif cyc < 21:
            c_nv = 43.0 - (cyc - 12) * 1.95
        else:
            c_nv = 25.0 - (cyc - 20) * 1.6
        c_nv += 0.4 if i % 2 == 0 else -0.4
        noisy_bars.append(_mk_bar(i, prev_n, max(prev_n, c_nv) + 0.35, min(prev_n, c_nv) - 0.35, c_nv))
        prev_n = c_nv

    # 8. ETF 3-decimal + interleaved malformed row + one-word locked boards
    etf_bars: List[Dict[str, Any]] = []
    for i, b in enumerate(trend_res[:95]):
        if i == 17:
            etf_bars.append({"t": "bad-row", "open": None, "high": -1, "low": 0, "close": None})
        etf_bars.append({
            "t": b["t"], "t8": b["t8"],
            "open": round(b["open"] * 0.05, 4), "high": round(b["high"] * 0.05, 4),
            "low": round(b["low"] * 0.05, 4), "close": round(b["close"] * 0.05, 4),
            "volume": 500000.0, "amount": 1000000.0,
        })
    p0 = etf_bars[70]["close"]
    for j in range(1, 3):
        lim = round(p0 * (1.10 ** j), 3)
        etf_bars[70 + j] = _mk_bar(70 + j, lim, lim, lim, lim, 10000.0)

    # 9. Sub-new short parabolic sample (46 bars: 35 <= N < 65, accelerating along MA5/MA10, MA60 not yet warmed up)
    subnew_bars: List[Dict[str, Any]] = []
    for i in range(46):
        base = 18.0 + 0.14 * i + 0.0065 * (i ** 2)
        cyc = i % 9
        c, l, h = base + 0.45, base + 0.18, base + 0.78
        if cyc == 5:
            dip_p = base - (0.65 + 0.025 * i)
            l, c, h = dip_p - 0.04, dip_p + 0.16, dip_p + 0.48
        subnew_bars.append(_mk_bar(i, c - 0.08, h, l, c))

    # 10. 320-bar MA250 annual chassis support (3 clean bounces off MA250)
    ma250_bars: List[Dict[str, Any]] = []
    cs250: List[float] = []
    for i in range(320):
        if i < 250:
            c250 = 18.0 + 0.032 * i
            l250, h250 = c250 - 0.20, c250 + 0.24
        else:
            k250 = i - 250
            ma250_cur = (sum(cs250[-249:]) + cs250[-1]) / 250.0
            c250 = ma250_cur + 1.15 + 0.028 * k250
            l250, h250 = c250 - 0.22, c250 + 0.30
            if k250 in (14, 34, 54):
                l250, c250, h250 = ma250_cur - 0.03, ma250_cur + 0.22, ma250_cur + 0.68
            elif k250 in (15, 35, 55):
                l250, c250, h250 = ma250_cur + 0.30, ma250_cur + 1.05, ma250_cur + 1.38
        cs250.append(c250)
        ma250_bars.append(_mk_bar(i, c250 - 0.08, h250, l250, c250))

    # 11. MA10 pulse + consolidation support pairing with MA30 (3.0x orthogonal separation)
    ma10_bars: List[Dict[str, Any]] = []
    cs_m: List[float] = []
    for i in range(120):
        base_b = 20.0 + i * 0.24
        cyc_b = i % 13
        cb = base_b + (2.10 if cyc_b in (1, 2) else 0.75)
        lb_p, hb_p = cb - 0.24, cb + 0.30
        if i >= 25 and cyc_b == 10:
            ma10_cur = (sum(cs_m[-9:]) + base_b) / 10.0
            lb_p, cb, hb_p = ma10_cur - 0.04, ma10_cur + 0.10, ma10_cur + 0.42
        elif i >= 25 and cyc_b in (11, 12):
            cb = base_b + 0.85
            lb_p, hb_p = cb - 0.20, cb + 0.45
        cs_m.append(cb)
        ma10_bars.append(_mk_bar(i, cb - 0.08, hb_p, lb_p, cb))

    # 12. Box with isolated upper/lower needles + 1-day false-breakout close recovery (v0.9.79 NECK + Dual-Zone wick buffer)
    wick_box_bars = [dict(b) for b in box_bars]
    wick_box_bars[74] = _mk_bar(74, 15.88, 17.15, 15.72, 15.96)
    wick_box_bars[82] = _mk_bar(82, 14.12, 14.25, 12.95, 14.05)
    wick_box_bars[95] = _mk_bar(95, 16.05, 16.52, 15.95, 16.46)
    wick_box_bars[96] = _mk_bar(96, 16.18, 16.24, 15.42, 15.55)

    return [
        {"name": "trend_res_300750", "code": "300750.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": trend_res},
        {"name": "trend_pullback_300750", "code": "300750.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": trend_pb},
        {"name": "trend_bear_601012", "code": "601012.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": bear_tr},
        {"name": "box_601398", "code": "601398.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": box_bars},
        {"name": "wick_box_601398", "code": "601398.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": wick_box_bars},
        {"name": "up_chan_600519", "code": "600519.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": up_chan_bars},
        {"name": "bear_chan_002594", "code": "002594.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": chan_bars},
        {"name": "boll_600036", "code": "600036.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": boll_bars},
        {"name": "noisy_000001", "code": "000001.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": noisy_bars},
        {"name": "etf_malformed_510300", "code": "510300.SH", "period": "d", "mode": "ma_only", "lookback": 50, "bars": etf_bars},
        {"name": "subnew_46_688981", "code": "688981.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": subnew_bars},
        {"name": "ma250_annual_000568", "code": "000568.SZ", "period": "d", "mode": "ma_only", "lookback": 60.5, "bars": ma250_bars},
        {"name": "ma10_pulse_300308", "code": "300308.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": ma10_bars},
        {"name": "insufficient_short", "code": "688981.SH", "period": "w", "mode": "auto", "lookback": 60, "bars": trend_res[:20]},
    ]


def test_skeleton_plugin_contract_and_line_budget() -> None:
    src_path = KLINE_DIR / "skeleton.py"
    src = src_path.read_text(encoding="utf-8")
    lines = src.splitlines()
    assert len(lines) <= 600, f"skeleton.py 超过 600 行红线: {len(lines)}"
    hits = scan_plugin_source(src, "app/plugins/kline/skeleton.py", "kline", set(), {"kline"})
    assert hits == set(), f"kline/skeleton.py 存在架构违规: {hits}"
    math_path = KLINE_DIR / "skeleton_math.py"
    math_src = math_path.read_text(encoding="utf-8")
    assert len(math_src.splitlines()) <= 600, f"skeleton_math.py 超过 600 行红线: {len(math_src.splitlines())}"
    assert scan_plugin_source(math_src, "app/plugins/kline/skeleton_math.py", "kline", set(), {"kline"}) == set()


def test_python_and_js_golden_vector_exact_parity() -> None:
    node = _node_bin()
    assert node is not None, "未找到 Node.js 运行时，无法执行 Python/JS 黄金向量对拍"
    cases = _build_golden_datasets()
    py_out = {
        c["name"]: K_SK.analyze_skeleton_bars(
            c["bars"], code=c["code"], period=c["period"], mode=c["mode"], lookback=c["lookback"]
        )
        for c in cases
    }

    # Verify v2 dual-line invariants across all synthetic regimes
    assert py_out["trend_res_300750"]["regime"] == "TREND_MA"
    assert py_out["trend_res_300750"]["pairState"] == "BULL_RESONANCE"
    assert py_out["trend_pullback_300750"]["regime"] == "TREND_MA"
    assert py_out["trend_pullback_300750"]["pairState"] == "BULL_PULLBACK"
    assert py_out["trend_bear_601012"]["regime"] == "TREND_MA"
    assert py_out["trend_bear_601012"]["pairState"] == "BEAR_SUPPRESS"
    assert py_out["subnew_46_688981"]["regime"] == "TREND_MA"
    assert py_out["noisy_000001"]["regime"] == "NOISY"
    assert py_out["noisy_000001"]["fastLine"] is None and py_out["noisy_000001"]["slowLine"] is None
    assert all(v is None for v in py_out["noisy_000001"]["dynamicLine"])

    assert [k for k, *_ in K_SK.FAST_CANDIDATES] == ["ma5", "ma10", "ma20"]
    assert [k for k, *_ in K_SK.SLOW_CANDIDATES] == ["ma30", "ma60", "ma120", "ma250"]
    assert py_out["ma250_annual_000568"]["regime"] == "TREND_MA"
    assert py_out["ma250_annual_000568"]["slowLine"]["key"] == "ma250"
    assert py_out["ma10_pulse_300308"]["regime"] == "TREND_MA"
    assert py_out["ma10_pulse_300308"]["fastLine"]["key"] == "ma10"
    assert py_out["ma10_pulse_300308"]["slowLine"]["key"] == "ma30"
    assert py_out["ma10_pulse_300308"]["stats"]["periodRatio"] == 3.0
    wb_doc = py_out["wick_box_601398"]
    assert wb_doc["regime"] == "BOX_RANGE"
    assert wb_doc["envelope"]["upperWickPrice"] is not None and wb_doc["envelope"]["upperWickPrice"] > wb_doc["envelope"]["upperPrice"]
    assert wb_doc["envelope"]["lowerWickPrice"] is not None and wb_doc["envelope"]["lowerWickPrice"] < wb_doc["envelope"]["lowerPrice"]
    assert py_out["boll_600036"]["regime"] == "NOISY", "retired BOLL_BAND catch-all must fall back honestly to NOISY"
    assert py_out["boll_600036"]["envelope"] is None

    for name, doc in py_out.items():
        assert doc["regime"] in {"TREND_MA", "BOX_RANGE", "SLOPE_CHANNEL", "NOISY", "INSUFFICIENT"}
        assert all(c["key"] != "boll20" and c["regime"] != "BOLL_BAND" for c in doc["candidates"])
        if doc["regime"] == "TREND_MA":
            fl, sl = doc["fastLine"], doc["slowLine"]
            assert fl is not None and sl is not None, f"{name} TREND_MA must output both fastLine and slowLine"
            assert fl["key"] in {"ma5", "ma10", "ma20"}
            assert sl["key"] in {"ma30", "ma60", "ma120", "ma250"}
            assert sl["effPeriod"] / fl["effPeriod"] >= 2.2 - 1e-9, f"{name} violated >=2.2x period separation"
            assert {fl["key"], sl["key"]} != {"ma20", "ma30"}, f"{name} tangled MA20+MA30"
            assert doc["dynamicLine"] == sl["values"], f"{name} dynamicLine must continuously equal slowLine.values"
            assert len(doc["anchors"]) <= 5
        elif doc["regime"] in {"BOX_RANGE", "SLOPE_CHANNEL"}:
            env = doc["envelope"]
            assert env is not None, f"{name} {doc['regime']} must output envelope"
            for ac in doc["anchors"]:
                ai = ac["i"]
                assert env["startIdx"] <= ai <= env["endIdx"] - 3, f"{name} anchor {ac} fell outside drawn envelope span"
                rail_px = env["upper"][ai] if ac["kind"] == "res" else env["lower"][ai]
                assert ac["linePrice"] == rail_px, f"{name} floating anchor {ac['linePrice']} != drawn rail {rail_px}"
            assert doc["stats"]["winCount"] >= 4, f"{name} box/channel requires >=4 (2+2) swing wins"
            assert {a["kind"] for a in doc["anchors"]} == {"sup", "res"}, f"{name} box/channel anchors must cover both rails"

    # Single blow-off spike inside box must NOT be quantile-clipped into a fake lower-ceiling BOX_RANGE
    spiked_box = [dict(b) for b in next(c["bars"] for c in cases if c["name"] == "box_601398")]
    spiked_box[-14] = _mk_bar(len(spiked_box) - 14, 16.2, 18.85, 16.0, 18.40)
    spiked_doc = K_SK.analyze_skeleton_bars(spiked_box, code="601398.SH")
    if spiked_doc["regime"] == "BOX_RANGE":
        assert spiked_doc["envelope"]["startIdx"] > len(spiked_box) - 14 or spiked_doc["envelope"]["upperPrice"] >= 18.20

    js_runner = """
import fs from 'node:fs';
import { calcSkeleton } from './app/plugins/kline/frontend/v2/skeleton_calc.js?v=0.9.80';
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
for (const c of cases) {
  out[c.name] = calcSkeleton(c.bars, { code: c.code, period: c.period, mode: c.mode, lookback: c.lookback });
}
process.stdout.write(JSON.stringify(out));
""".strip()

    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_runner],
        input=json.dumps(cases),
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    js_out = json.loads(proc.stdout)

    for c in cases:
        name = c["name"]
        p_doc, j_doc = py_out[name], js_out[name]
        assert p_doc == j_doc, f"Python vs JS 对拍不一致 ({name}):\nPY={p_doc.get('regime')}/{p_doc.get('winnerKey')}/{p_doc.get('score')}/{p_doc.get('verdict')}\nJS={j_doc.get('regime')}/{j_doc.get('winnerKey')}/{j_doc.get('score')}/{j_doc.get('verdict')}"


@pytest.mark.skipif(not TRACK_POOL_DB.is_file(), reason="本地 data/track_pool.db 不存在，跳过 200+ 真实 A 股实证校验")
def test_empirical_200_plus_real_ashare_dual_line_invariants_and_js_parity() -> None:
    node = _node_bin()
    assert node is not None
    conn = sqlite3.connect(f"file:{TRACK_POOL_DB}?mode=ro", uri=True)
    try:
        codes = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT ts_code FROM kline WHERE trade_date >= '20261101' ORDER BY ts_code LIMIT 690"
            ).fetchall()
        ][::3][:220]
        cases = []
        for code in codes:
            rows = conn.execute(
                "SELECT trade_date, open, high, low, close, vol, amount FROM kline WHERE ts_code=? ORDER BY trade_date DESC LIMIT 320",
                (code,),
            ).fetchall()[::-1]
            if len(rows) >= 35:
                bars = [{"t": r[0], "t8": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5], "amount": r[6]} for r in rows]
                cases.append({"name": code, "code": code, "period": "d", "mode": "auto", "lookback": 60, "bars": bars})
    finally:
        conn.close()

    assert len(cases) >= 200, f"实证真股样本不足 200 只: {len(cases)}"
    py_out = {c["name"]: K_SK.analyze_skeleton_bars(c["bars"], code=c["code"]) for c in cases}

    js_runner = """
import fs from 'node:fs';
import { calcSkeleton } from './app/plugins/kline/frontend/v2/skeleton_calc.js?v=0.9.80';
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
for (const c of cases) out[c.name] = calcSkeleton(c.bars, { code: c.code });
process.stdout.write(JSON.stringify(out));
""".strip()
    proc = subprocess.run([node, "--input-type=module", "-e", js_runner], input=json.dumps(cases), cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert proc.returncode == 0, proc.stderr
    js_out = json.loads(proc.stdout)

    trend_cnt = 0
    fast_seen, slow_seen = set(), set()
    for c in cases:
        nm = c["name"]
        doc = py_out[nm]
        assert doc == js_out[nm], f"真股 {nm} Python/JS 输出不一致"
        assert doc["regime"] in {"TREND_MA", "BOX_RANGE", "SLOPE_CHANNEL", "NOISY", "INSUFFICIENT"}
        assert all(cand["key"] != "boll20" and cand["regime"] != "BOLL_BAND" for cand in doc["candidates"])
        if doc["regime"] == "TREND_MA":
            trend_cnt += 1
            fl, sl = doc["fastLine"], doc["slowLine"]
            assert fl is not None and sl is not None
            assert fl["key"] in {"ma5", "ma10", "ma20"}
            assert sl["key"] in {"ma30", "ma60", "ma120", "ma250"}
            fast_seen.add(fl["key"])
            slow_seen.add(sl["key"])
            assert sl["effPeriod"] / fl["effPeriod"] >= 2.2 - 1e-9, f"{nm} 快慢线周期跨度不足 2.2x"
            assert {fl["key"], sl["key"]} != {"ma20", "ma30"}, f"{nm} 出现 MA20+MA30 粘连"
            assert "segments" not in doc, f"{nm} 不应残留分段跳崖 segments 字段"
            assert len(doc["anchors"]) <= 5
        elif doc["regime"] in {"BOX_RANGE", "SLOPE_CHANNEL"}:
            env = doc["envelope"]
            assert env is not None, f"{nm} {doc['regime']} 缺少 envelope"
            for ac in doc["anchors"]:
                ai = ac["i"]
                assert env["startIdx"] <= ai <= env["endIdx"] - 3, f"{nm} 触点锚点越出当前绘制区间: {ac['t']} ({ai} not in [{env['startIdx']}, {env['endIdx'] - 3}])"
                rail_px = env["upper"][ai] if ac["kind"] == "res" else env["lower"][ai]
                assert ac["linePrice"] == rail_px, f"{nm} 出现悬空触点圆环: linePrice={ac['linePrice']} != rail={rail_px}"
            assert doc["stats"]["winCount"] >= 4, f"{nm} {doc['regime']} 必须满足 >=4 次 (2顶+2底) 实证波段触点"
            assert {a["kind"] for a in doc["anchors"]} == {"sup", "res"}, f"{nm} {doc['regime']} 锚点必须同时覆盖上下双轨"
            atr_px = c["bars"][env["endIdx"]]["close"] * (doc["stats"]["atrPct"] / 100.0)
            consec_hi = consec_lo = 0
            for k in range(env["startIdx"], env["endIdx"]):
                bk = c["bars"][k]
                assert bk["close"] <= env["upper"][k] + max(1.25 * atr_px, env["upper"][k] * 0.048), f"{nm} K线收盘削顶越界 k={k}"
                assert bk["close"] >= env["lower"][k] - max(1.25 * atr_px, env["lower"][k] * 0.048), f"{nm} K线收盘砍底越界 k={k}"
                consec_hi = (consec_hi + 1) if bk["close"] > env["upper"][k] + 0.30 * atr_px else 0
                consec_lo = (consec_lo + 1) if bk["close"] < env["lower"][k] - 0.30 * atr_px else 0
                assert consec_hi < 2 and consec_lo < 2, f"{nm} 连续2日收盘真破位未失效 k={k}"
    assert trend_cnt >= 30
    assert "ma10" in fast_seen and "ma250" in slow_seen, f"220只真股中应覆盖 MA10 与 MA250 胜出样本: fast={fast_seen}, slow={slow_seen}"


def test_skeleton_endpoint_ai_snapshot_and_sim_replay_pit(monkeypatch: pytest.MonkeyPatch) -> None:
    K_SK.clear_skeleton_cache()
    base_bars = _build_golden_datasets()[0]["bars"]
    # Spike bars after cut_idx=80 by +45% to prove swingPct at cut_idx=80 never leaks future bars > 80
    spiked_bars = [dict(b) for b in base_bars]
    for idx in range(81, len(spiked_bars)):
        b = spiked_bars[idx]
        spiked_bars[idx] = _mk_bar(idx, b["open"] * 1.45, b["high"] * 1.55, b["low"] * 1.40, b["close"] * 1.50)
    # Append undated & masked-date valid-OHLC rows to verify Sim Replay PIT truncation is strictly fail-closed
    spiked_bars.append({"t": "bad-row", "open": 88.0, "high": 96.0, "low": 85.0, "close": 95.0, "volume": 100000.0, "amount": 9500000.0})
    spiked_bars.append({"t": "bad-row", "date": "2026-12-31", "open": 90.0, "high": 99.0, "low": 88.0, "close": 98.0, "volume": 100000.0, "amount": 9800000.0})

    def fake_build_kline(_ctx: Any, ts_code: str, *, period: str = "d", limit: int = 320, **_kw: Any) -> Dict[str, Any]:
        return {"code": ts_code.upper(), "period": period, "source": "fake_qfq", "bars": spiked_bars[-limit:]}

    def fake_build_bars(_ctx: Any, ts_code: str, limit: int = 25, adjust: str = "qfq") -> Dict[str, Any]:
        return {"code": ts_code.upper(), "adjust": adjust, "source": "fake_qfq", "bars": spiked_bars[-limit:], "warnings": []}

    monkeypatch.setattr(K_D, "build_kline", fake_build_kline)
    monkeypatch.setattr(K_D, "build_bars", fake_build_bars)
    monkeypatch.setattr(K_BE, "build_bars", fake_build_bars)

    hooks: Dict[str, Any] = {}
    real_ctx = PluginContext(load_manifest(KLINE_DIR))
    ctx = SimpleNamespace(
        id=real_ctx.id,
        manifest=real_ctx.manifest,
        quotes=SimpleNamespace(),
        log=SimpleNamespace(info=lambda *a, **k: None, warning=lambda *a, **k: None),
        register_hook=lambda name, fn: hooks.setdefault(name, fn),
        sim=None,
    )
    app = FastAPI()
    app.include_router(K_BE.register(ctx), prefix="/api/p/kline")
    client = TestClient(app)

    # 1. Compact endpoint (include_series=0) omits heavy per-bar arrays on dynamicLine, fastLine, slowLine, envelope
    r0 = client.get("/api/p/kline/skeleton/300750.SZ?period=d&lookback=60")
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["ok"] is True and d0["pit_safe"] is True and d0["available"] is True
    assert "dynamicLine" not in d0
    if d0.get("fastLine"):
        assert "values" not in d0["fastLine"]
    if d0.get("slowLine"):
        assert "values" not in d0["slowLine"]

    # 2. Full series endpoint (include_series=1) includes continuous per-bar arrays
    r1 = client.get("/api/p/kline/skeleton/300750.SZ?include_series=1")
    assert r1.status_code == 200
    d1 = r1.json()
    assert isinstance(d1.get("dynamicLine"), list) and len(d1["dynamicLine"]) == len(spiked_bars)

    # 3. AI Snapshot hook includes compact skeleton diagnosis
    assert "kline.ai_snapshot" in hooks and "kline.skeleton" in hooks
    snap = hooks["kline.ai_snapshot"]("300750.SZ")
    assert snap["skeleton"] is not None
    assert "dynamicLine" not in snap["skeleton"]

    # 4. Sim Replay PIT watermark clamp prevents future-bar & swingPct leakage
    cut_t8 = base_bars[80]["t8"]
    cut_dash = f"{cut_t8[:4]}-{cut_t8[4:6]}-{cut_t8[6:8]}"
    pure_prefix_doc = K_SK.analyze_skeleton_bars(base_bars[:81], code="300750.SZ")
    sim_ctx = sc.SimContext(
        mode="replay",
        session_id="rep_skel_pit",
        as_of_date=cut_t8,
        as_of_time="15:00:00",
        daily_watermark=cut_t8,
        stream_ts=sc._compute_stream_ts(cut_t8, "15:00:00"),
    )
    ctx.sim = SimpleNamespace(
        is_replay=lambda: True,
        current=lambda: sim_ctx,
        effective_now=lambda: datetime(int(cut_t8[:4]), int(cut_t8[4:6]), int(cut_t8[6:8]), 15, 0),
        cache_scope=lambda g="stream": f"replay:{g}:{cut_t8}",
    )
    try:
        with sc.use_sim_context(sim_ctx):
            r_pit = client.get("/api/p/kline/skeleton/300750.SZ?include_series=1")
            assert r_pit.status_code == 200
            dp = r_pit.json()
            assert dp["sim_replay"] is True
            assert dp["asof"] == cut_dash
            assert dp["stats"]["validBars"] == 81
            assert all(a["t"] <= cut_t8 and a["i"] <= 77 for a in dp["anchors"])
            assert dp["anchors"] == pure_prefix_doc["anchors"], "Sim Replay swingPct/anchors leaked future bars beyond cut_t8!"

        # 5. Sim Replay fail-closed when watermark is missing or malformed (and falls back from malformed as_of_date to valid daily_watermark)
        bad_sim = sc.SimContext(mode="replay", session_id="rep_bad", as_of_date="", as_of_time="15:00:00", daily_watermark="")
        ctx.sim = SimpleNamespace(is_replay=lambda: True, current=lambda: bad_sim, cache_scope=lambda g="stream": f"replay:{g}:empty")
        with sc.use_sim_context(bad_sim):
            r_fc = client.get("/api/p/kline/skeleton/300750.SZ?include_series=1")
            assert r_fc.status_code == 200
            dfc = r_fc.json()
            assert dfc["available"] is False and dfc["regime"] == "INSUFFICIENT" and dfc["stats"]["validBars"] == 0
        fb_sim = sc.SimContext(mode="replay", session_id="rep_fb", as_of_date="invalid", as_of_time="15:00:00", daily_watermark=cut_t8)
        ctx.sim = SimpleNamespace(is_replay=lambda: True, current=lambda: fb_sim, cache_scope=lambda g="stream": f"replay:{g}:fb")
        with sc.use_sim_context(fb_sim):
            r_fb = client.get("/api/p/kline/skeleton/300750.SZ?include_series=1")
            assert r_fb.json()["stats"]["validBars"] == 81
    finally:
        ctx.sim = None


def test_skeleton_last_bar_envelope_consistency_and_hard_brk_bypass() -> None:
    ds = {c["name"]: c for c in _build_golden_datasets()}

    # 1. Last-bar envelope midPrice matches causal dynamicLine[-1] exactly for BOX_RANGE and SLOPE_CHANNEL
    for name, exp_reg in (("box_601398", "BOX_RANGE"), ("bear_chan_002594", "SLOPE_CHANNEL")):
        c = ds[name]
        doc = K_SK.analyze_skeleton_bars(c["bars"], code=c["code"], period="d", mode="auto", lookback=60)
        assert doc["regime"] == exp_reg
        assert doc["envelope"] is not None
        assert doc["envelope"]["midPrice"] == doc["dynamicLine"][-1], f"{name} last-bar envelope/dynamicLine drift"

    # 2. hard_brk 1-bar bypass fires on sharp breakout from SLOPE_CHANNEL, and BOLL_BAND is completely evicted
    chan_bars = list(ds["bear_chan_002594"]["bars"])
    ch_base = K_SK.analyze_skeleton_bars(chan_bars, code="002594.SZ")
    assert ch_base["regime"] == "SLOPE_CHANNEL"
    brk_px = ch_base["envelope"]["upperPrice"] * 1.18
    chan_bars.append(_mk_bar(len(chan_bars), brk_px * 0.99, brk_px * 1.01, brk_px * 0.98, brk_px))
    ch_after = K_SK.analyze_skeleton_bars(chan_bars, code="002594.SZ")
    assert ch_after["regime"] != "SLOPE_CHANNEL", f"SLOPE_CHANNEL failed 1-bar hard_brk bypass: {ch_after['regime']}"

    boll_bars = list(ds["boll_600036"]["bars"])
    bl_base = K_SK.analyze_skeleton_bars(boll_bars, code="600036.SH")
    assert bl_base["regime"] == "NOISY"
    assert bl_base["envelope"] is None
    assert "BOLL_BAND" not in K_SK.REGIME_CN and "BOLL" not in K_SK.FAMILY_CN
