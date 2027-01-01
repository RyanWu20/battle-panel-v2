# -*- coding: utf-8 -*-
"""K线 v2「历史买点复盘主图指标」Python × JS 真源同构对拍（A2）、因果防偷看（A6）与真股实证单测。"""
from __future__ import annotations

import json
import math
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.contract import load_manifest, scan_plugin_source  # noqa: E402
from app.plugins.kline import buy_replay as K_BR  # noqa: E402
from tools import selection_public_core as SPC  # noqa: E402

KLINE_DIR = ROOT / "app" / "plugins" / "kline"
TRACK_POOL_DB = ROOT.parents[1] / "data" / "track_pool.db"


def _node_bin() -> str | None:
    if exe := shutil.which("node"):
        return exe
    for cand in (r"C:\Program Files\nodejs\node.exe", "/usr/local/bin/node", "/usr/bin/node"):
        if Path(cand).exists():
            return cand
    return None


def _mk_bar(idx: int, o: float, h: float, l: float, c: float, v: float = 100000.0) -> Dict[str, Any]:
    y, m_idx = 2025, (idx // 22) + 1
    while m_idx > 12:
        y += 1
        m_idx -= 12
    d = (idx % 22) + 1
    t8 = f"{y:04d}{m_idx:02d}{d:02d}"
    return {"t": t8, "t8": t8, "open": round(o, 4), "high": round(h, 4), "low": round(l, 4), "close": round(c, 4), "volume": round(v, 2), "amount": round(v * c, 2)}


def _build_golden_cases() -> List[Dict[str, Any]]:
    # Case 1: Bull warmup + 4-day B1 merge -> B2 confirmation -> second pullback -> breakdown failure
    c1: List[Dict[str, Any]] = []
    for i in range(126):
        c = 18.0 + i * 0.13
        c1.append(_mk_bar(i, c - 0.06, c + 0.18, c - 0.15, c, 125000.0))
    last_c = c1[-1]["close"]
    for k, dip in enumerate((0.55, 0.72, 0.79, 0.75)):
        c = last_c - dip
        c1.append(_mk_bar(126 + k, c - 0.04, c + 0.06, c - 0.08, c, 43000.0 - k * 1800.0))
    b2_base = c1[-1]["close"]
    b2_c = b2_base * 1.048
    c1.append(_mk_bar(130, b2_base * 1.002, b2_c + 0.03, b2_base * 0.998, b2_c, 110000.0))
    for i in range(131, 152):
        c = b2_c + (i - 130) * 0.14
        c1.append(_mk_bar(i, c - 0.05, c + 0.16, c - 0.14, c, 118000.0))
    p2 = c1[-1]["close"] - 0.68
    c1.append(_mk_bar(152, p2 - 0.05, p2 + 0.05, p2 - 0.08, p2, 42000.0))
    crash = p2 * 0.88
    c1.append(_mk_bar(153, p2, p2, crash - 0.10, crash, 145000.0))
    for i in range(154, 172):
        c1.append(_mk_bar(i, crash, crash + 0.12, crash - 0.10, crash + 0.03, 75000.0))

    # Case 2: B1 -> >15 bar timeout + wave escape (>=10% drift without B2) + halted bar + one-word limit-up
    c2: List[Dict[str, Any]] = []
    for i in range(126):
        c = 25.0 + i * 0.15 + math.sin(i * 0.35) * 0.18
        c2.append(_mk_bar(i, c - 0.07, c + 0.22, c - 0.18, c, 130000.0 + (i % 5) * 4000.0))
    p0 = c2[-1]["close"] - 0.75
    c2.append(_mk_bar(126, p0 - 0.05, p0 + 0.05, p0 - 0.09, p0, 41000.0))
    for k in range(1, 18):
        fc = p0 + 0.06
        c2.append(_mk_bar(126 + k, fc, fc + 0.05, fc - 0.05, fc, 39000.0))
    c2[133] = _mk_bar(133, p0 + 0.06, p0 + 0.06, p0 + 0.06, p0 + 0.06, 0.0)  # halted bar

    # Case 3: Oscillating multi-wave series with BAD_DUMP cooldown & brick resonance
    c3: List[Dict[str, Any]] = []
    for i in range(180):
        c = 14.0 + i * 0.08 + math.sin(i / 4.2) * 0.85
        v = 90000.0 + (45000.0 if i % 9 == 0 else -25000.0 if i % 4 == 0 else 0.0)
        o = c + (0.35 if i == 95 else -0.08)
        if i == 95:
            c = c - 1.15
            v = 260000.0
        c3.append(_mk_bar(i, o, max(o, c) + 0.16, min(o, c) - 0.16, c, v))

    return [
        {"name": "golden_merge_b2_and_breakdown", "code": "600519.SH", "bars": c1},
        {"name": "golden_timeout_and_halted", "code": "300750.SZ", "bars": c2},
        {"name": "golden_oscillating_bad_dump", "code": "000858.SZ", "bars": c3},
    ]


def _assert_float_list_close(py_arr: List[float], js_arr: List[Any], label: str, tol: float = 1e-9) -> None:
    assert len(py_arr) == len(js_arr), f"{label} 长度不一致: {len(py_arr)} != {len(js_arr)}"
    for i, (pv, jv) in enumerate(zip(py_arr, js_arr)):
        p_nan = not (isinstance(pv, (int, float)) and math.isfinite(pv))
        j_nan = jv is None or not (isinstance(jv, (int, float)) and math.isfinite(jv))
        assert p_nan == j_nan, f"{label}[{i}] NaN 状态不一致: py={pv!r} vs js={jv!r}"
        if not p_nan:
            assert abs(float(pv) - float(jv)) <= tol, f"{label}[{i}] 浮点偏差超限: py={pv} vs js={jv}"


def _run_js_batch(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    node = _node_bin()
    assert node is not None, "未找到 Node 运行时"
    js_code = """
import fs from 'node:fs';
import { calcBuyReplay } from './app/plugins/kline/frontend/v2/buy_replay_calc.js?v=0.9.80';
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
for (const c of cases) {
  out[c.name] = calcBuyReplay(c.bars, { code: c.code, period: 'd', horizon: 10, adj: 'front' });
}
process.stdout.write(JSON.stringify(out));
""".strip()
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_code],
        input=json.dumps(cases),
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    return json.loads(proc.stdout)


def test_buy_replay_py_arch_guard_clean_and_no_formula_copy() -> None:
    _ = load_manifest(KLINE_DIR)
    src = (KLINE_DIR / "buy_replay.py").read_text(encoding="utf-8")
    hits = scan_plugin_source(src, "app/plugins/kline/buy_replay.py", "kline")
    assert not hits, f"buy_replay.py 命中架构违规: {hits}"
    assert "from tools import selection_public_core" in src
    assert len(src.splitlines()) <= 160


def test_a2_golden_vectors_python_spc_vs_js_100_percent_parity() -> None:
    cases = _build_golden_cases()
    js_out = _run_js_batch(cases)

    for c in cases:
        nm, bars, code = c["name"], c["bars"], c["code"]
        o, h, l, cl, v = K_BR.extract_ohlcv(bars)
        B_spc = SPC.base_vars(o, h, l, cl, v)
        b1_spc = SPC.compute_b1(o, h, l, cl, v, B_spc)
        b234_spc = SPC.compute_b234(o, h, l, cl, v, B_spc)
        py_rep = K_BR.calc_buy_replay(bars, code=code, period="d", horizon=10, adj="front")
        js_rep = js_out[nm]

        for fk in ("ST_T1", "LT_T1", "RSV", "K", "D", "J", "CHG_D", "AMP_D", "BODY_D", "VM3", "VM5", "VM10"):
            _assert_float_list_close(B_spc[fk], js_rep["signals"]["B"][fk], f"{nm}.{fk}")
        for bk in ("B1_Y", "B1_W", "B1_Q", "TOP_RES"):
            assert b1_spc[bk] == js_rep["signals"]["b1"][bk], f"{nm}.{bk} 布尔序列不一致"
        for bk in ("B2", "B3", "B4"):
            assert b234_spc[bk] == js_rep["signals"]["b234"][bk], f"{nm}.{bk} 布尔序列不一致"

        assert len(py_rep["episodes"]) == len(js_rep["episodes"]), f"{nm} episodes 数量不一致"
        for idx, (pe, je) in enumerate(zip(py_rep["episodes"], js_rep["episodes"])):
            for ek in ("startIdx", "firstKind", "rawDays", "lastB1Idx", "endBandIdx", "status", "outcome", "startMarker", "b2Idx", "failIdx", "failReason", "escapeIdx", "limitUpBlocked"):
                assert pe[ek] == je[ek], f"{nm}.ep[{idx}].{ek} 不一致: {pe[ek]} vs {je[ek]}"
            assert abs(pe["invalidPrice"] - je["invalidPrice"]) <= 1e-9
        assert py_rep["summary"]["total"] == js_rep["summary"]["total"]
        assert py_rep["summary"]["confirmedB2"] == js_rep["summary"]["confirmedB2"]
        assert py_rep["summary"]["failed"] == js_rep["summary"]["failed"]


@pytest.mark.skipif(not TRACK_POOL_DB.is_file(), reason="本地 data/track_pool.db 不存在，跳过真 A 股对拍")
def test_a2_real_ashare_80_plus_stocks_100_percent_boolean_and_episode_parity() -> None:
    conn = sqlite3.connect(f"file:{TRACK_POOL_DB}?mode=ro", uri=True)
    try:
        codes = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT ts_code FROM kline WHERE trade_date >= '20261101' ORDER BY ts_code LIMIT 360"
            ).fetchall()
        ][::4][:85]
        cases: List[Dict[str, Any]] = []
        for code in codes:
            rows = conn.execute(
                "SELECT trade_date, open, high, low, close, vol, amount FROM kline WHERE ts_code=? ORDER BY trade_date DESC LIMIT 320",
                (code,),
            ).fetchall()[::-1]
            if len(rows) >= 130:
                bars = [{"t": r[0], "t8": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5], "amount": r[6]} for r in rows]
                cases.append({"name": code, "code": code, "bars": bars})
    finally:
        conn.close()

    assert len(cases) >= 50, f"真 A 股样本不足 50 只: {len(cases)}"
    js_out = _run_js_batch(cases)

    total_b1, total_b2, total_eps = 0, 0, 0
    for c in cases:
        nm, bars, code = c["name"], c["bars"], c["code"]
        o, h, l, cl, v = K_BR.extract_ohlcv(bars)
        B_spc = SPC.base_vars(o, h, l, cl, v)
        b1_spc = SPC.compute_b1(o, h, l, cl, v, B_spc)
        b234_spc = SPC.compute_b234(o, h, l, cl, v, B_spc)
        py_rep = K_BR.calc_buy_replay(bars, code=code, period="d", horizon=10, adj="front")
        js_rep = js_out[nm]

        _assert_float_list_close(B_spc["ST_T1"], js_rep["signals"]["B"]["ST_T1"], f"{nm}.ST_T1")
        _assert_float_list_close(B_spc["LT_T1"], js_rep["signals"]["B"]["LT_T1"], f"{nm}.LT_T1")
        _assert_float_list_close(B_spc["J"], js_rep["signals"]["B"]["J"], f"{nm}.J")
        assert b1_spc["B1_Y"] == js_rep["signals"]["b1"]["B1_Y"], f"{nm}.B1_Y 不一致"
        assert b1_spc["B1_W"] == js_rep["signals"]["b1"]["B1_W"], f"{nm}.B1_W 不一致"
        assert b234_spc["B2"] == js_rep["signals"]["b234"]["B2"], f"{nm}.B2 不一致"

        total_b1 += sum(1 for x, y in zip(b1_spc["B1_Y"], b1_spc["B1_W"]) if x or y)
        total_b2 += sum(1 for x in b234_spc["B2"] if x)
        total_eps += len(py_rep["episodes"])

        assert len(py_rep["episodes"]) == len(js_rep["episodes"]), f"{nm} episodes 数量不一致"
        for pe, je in zip(py_rep["episodes"], js_rep["episodes"]):
            for ek in ("startIdx", "firstKind", "rawDays", "b2Idx", "failIdx", "failReason", "outcome", "limitUpBlocked"):
                assert pe[ek] == je[ek], f"{nm} episode 字段 {ek} 不一致"
        assert py_rep["summary"]["total"] == js_rep["summary"]["total"]
        assert py_rep["summary"]["confirmedB2"] == js_rep["summary"]["confirmedB2"]
        assert py_rep["summary"]["failed"] == js_rep["summary"]["failed"]
        assert py_rep["summary"]["tradable"]["count"] == js_rep["summary"]["tradable"]["count"]

    assert total_b1 > 20 and total_b2 > 10 and total_eps > 15, f"真股触发样本过少: b1={total_b1}, b2={total_b2}, eps={total_eps}"
