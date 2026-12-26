# -*- coding: utf-8 -*-
"""K 线「自适应操盘骨架与动态均线体系」(`skeleton.py`) 单测、Sim Replay PIT 水位与 Python/JS 双端黄金向量 100% 对拍。"""
from __future__ import annotations

import json
import math
import shutil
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
    # 1. Trend MA + late overextension tactical trail
    trend_bars: List[Dict[str, Any]] = []
    for i in range(140):
        base = 20.0 + i * 0.22
        cyc = i % 16
        c, l, h = base + 0.85, base + 0.50, base + 1.27
        if cyc == 8:
            ma_ap = base - 1.95
            l, c, h = ma_ap - 0.05, ma_ap + 0.18, ma_ap + 0.56
        elif cyc == 9:
            c, l, h = base + 0.35, base - 1.30, base + 0.80
        if i >= 134:
            jmp = (i - 133) * 1.95
            c += jmp
            h, l = c + 0.50, c - 0.45
        trend_bars.append(_mk_bar(i, c - 0.12, h, l, c))

    # 2. Horizontal Box Range
    box_bars = []
    for i in range(120):
        ph = math.sin((i * 2.0 * math.pi) / 14.0)
        c = 15.0 + 1.05 * ph
        box_bars.append(_mk_bar(i, c - 0.05 * ph, c + (0.32 if ph > 0.75 else 0.20), c - (0.32 if ph < -0.75 else 0.20), c))

    # 3. Log-Slope Parallel Channel (bearish)
    chan_bars = []
    for i in range(130):
        mid = 40.0 * math.exp(-0.0038 * i)
        w = math.sin((i * 2.0 * math.pi) / 11.0)
        c = mid * math.exp(0.044 * w)
        chan_bars.append(_mk_bar(i, c * 1.002, c * 1.015, c * 0.985, c))

    # 3b. Bollinger Band Volatility Mean-Reversion
    boll_bars = []
    for i in range(110):
        zig = (1.0 if i % 2 == 0 else -1.0) * (1.25 + (i % 5) * 0.35)
        c = 30.0 + zig + math.sin(i * 0.93) * 0.8 + math.cos(i * 1.71) * 0.7
        boll_bars.append(_mk_bar(i, 30.0 - zig * 0.4, c + 1.6, c - 1.6, c))

    # 4. Noisy fakeout whipsaw (overshoots bands then crashes across MAs)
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

    # 5. ETF 3-decimal + interleaved malformed row + one-word locked boards
    etf_bars: List[Dict[str, Any]] = []
    for i, b in enumerate(trend_bars[:95]):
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

    return [
        {"name": "trend_hot_300750", "code": "300750.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": trend_bars},
        {"name": "box_601398", "code": "601398.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": box_bars},
        {"name": "bear_chan_002594", "code": "002594.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": chan_bars},
        {"name": "boll_600036", "code": "600036.SH", "period": "d", "mode": "auto", "lookback": 60, "bars": boll_bars},
        {"name": "noisy_000001", "code": "000001.SZ", "period": "d", "mode": "auto", "lookback": 60, "bars": noisy_bars},
        {"name": "etf_malformed_510300", "code": "510300.SH", "period": "d", "mode": "ma_only", "lookback": 50, "bars": etf_bars},
        {"name": "insufficient_short", "code": "688981.SH", "period": "w", "mode": "auto", "lookback": 60, "bars": trend_bars[:20]},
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

    js_runner = """
import fs from 'node:fs';
import { calcSkeleton } from './app/plugins/kline/frontend/v2/skeleton_calc.js?v=0.9.73';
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


def test_skeleton_endpoint_ai_snapshot_and_sim_replay_pit(monkeypatch: pytest.MonkeyPatch) -> None:
    K_SK.clear_skeleton_cache()
    trend_bars = _build_golden_datasets()[0]["bars"]

    def fake_build_kline(_ctx: Any, ts_code: str, *, period: str = "d", limit: int = 240, **_kw: Any) -> Dict[str, Any]:
        return {"code": ts_code.upper(), "period": period, "source": "fake_qfq", "bars": trend_bars[-limit:]}

    def fake_build_bars(_ctx: Any, ts_code: str, limit: int = 25, adjust: str = "qfq") -> Dict[str, Any]:
        return {"code": ts_code.upper(), "adjust": adjust, "source": "fake_qfq", "bars": trend_bars[-limit:], "warnings": []}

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

    # 1. Compact endpoint (include_series=0) omits heavy per-bar arrays
    r0 = client.get("/api/p/kline/skeleton/300750.SZ?period=d&lookback=60")
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["ok"] is True and d0["pit_safe"] is True and d0["available"] is True
    assert d0["regime"] == "TREND_MA"
    assert "dynamicLine" not in d0 and "segments" not in d0
    if d0.get("tactical"):
        assert "values" not in d0["tactical"]

    # 2. Full series endpoint (include_series=1) includes per-bar arrays
    r1 = client.get("/api/p/kline/skeleton/300750.SZ?include_series=1")
    assert r1.status_code == 200
    d1 = r1.json()
    assert isinstance(d1.get("dynamicLine"), list) and len(d1["dynamicLine"]) == len(trend_bars)
    assert isinstance(d1.get("segments"), list) and len(d1["segments"]) >= 1

    # 3. AI Snapshot hook includes compact skeleton diagnosis
    assert "kline.ai_snapshot" in hooks and "kline.skeleton" in hooks
    snap = hooks["kline.ai_snapshot"]("300750.SZ")
    assert snap["skeleton"] is not None
    assert snap["skeleton"]["regime"] == "TREND_MA"
    assert "dynamicLine" not in snap["skeleton"]

    # 4. Sim Replay PIT watermark clamp prevents future-bar leakage
    cut_t8 = trend_bars[80]["t8"]
    cut_dash = f"{cut_t8[:4]}-{cut_t8[4:6]}-{cut_t8[6:8]}"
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
            assert all(a["t"] <= cut_t8 for a in dp["anchors"])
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

    # 2. hard_brk 1-bar bypass fires on sharp breakout from SLOPE_CHANNEL and BOLL_BAND
    chan_bars = list(ds["bear_chan_002594"]["bars"])
    ch_base = K_SK.analyze_skeleton_bars(chan_bars, code="002594.SZ")
    assert ch_base["regime"] == "SLOPE_CHANNEL"
    brk_px = ch_base["envelope"]["upperPrice"] * 1.18
    chan_bars.append(_mk_bar(len(chan_bars), brk_px * 0.99, brk_px * 1.01, brk_px * 0.98, brk_px))
    ch_after = K_SK.analyze_skeleton_bars(chan_bars, code="002594.SZ")
    assert ch_after["regime"] != "SLOPE_CHANNEL", f"SLOPE_CHANNEL failed 1-bar hard_brk bypass: {ch_after['regime']}"

    boll_bars = list(ds["boll_600036"]["bars"])
    bl_base = K_SK.analyze_skeleton_bars(boll_bars, code="600036.SH")
    assert bl_base["regime"] == "BOLL_BAND"
    bl_brk = bl_base["envelope"]["upperPrice"] * 1.25
    boll_bars.append(_mk_bar(len(boll_bars), bl_brk * 0.99, bl_brk * 1.01, bl_brk * 0.98, bl_brk))
    bl_after = K_SK.analyze_skeleton_bars(boll_bars, code="600036.SH")
    assert bl_after["regime"] != "BOLL_BAND", f"BOLL_BAND failed 1-bar hard_brk bypass: {bl_after['regime']}"
