# -*- coding: utf-8 -*-
"""Adversarial PIT, Ledger Math & E2E Tests: Factor Workbench V1.10 Exit & Risk-Control Rules (`<= 380` lines).

Verifies all 7 V1.10 architectural & empirical gates:
1. File line-count hard cap (`<= 600` lines across every `.py`, `.js`, and `.mjs` file in `app/plugins/factor/`).
2. `2x3` group canonical normalization, `compute_formula_hash` determinism & trial counter `+len(exits)` bump.
3. Strict A-share `T+1` (`u_out >= u_in + 1`), limit-down exit delay (`nxt_sellable`), `+1d` delayed-exit shock, and zero future leakage.
4. Matched-duration benchmark `bm(u_in -> u_out)` decoupling (zero fake alpha in uniform bull/bear drift markets).
5. 3-column entry conservation + dynamic 5-step purification waterfall (`Step 5.n == Step 4.n`) + snapshot live exit price anchors.
6. Dual-Track status gate (`Alpha Track` vs `Shield Track`) & anti-cash-dilution rejection.
7. Lossless `.fpack` persistence (`kept_exit_tau`, `pet_card.md <= 1536B`, zero bare codes), Deep Verify `delayed_exit_plus1d`, Pet Blind Dojo dynamic `u_out_mat` roundtrip, and Node JS test suite.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import numpy as np
import pytest

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_PLUGIN_DIR = Path(__file__).resolve().parents[1]
_ANCHOR = _PLUGIN_DIR / "backend.py"
_io = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "fpack_io")
_rm = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "reaction_metrics")
_exits = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "exit_rules")
_bridge = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "pet_bridge")
_t18 = _load_sibling(Path(__file__).resolve(), "app.plugins.factor.tests", "factor_tests", "test_factor_reaction_v18")


def test_v110_all_plugin_files_under_600_lines_and_js_suite_passes():
    checked = 0
    for ext in ("*.py", "*.js", "*.mjs"):
        for fp in sorted(_PLUGIN_DIR.rglob(ext)):
            if "__pycache__" in fp.parts:
                continue
            line_cnt = len(fp.read_text(encoding="utf-8").splitlines())
            assert line_cnt <= 600, f"{fp.relative_to(_PLUGIN_DIR)} exceeded 600-line redline ({line_cnt} lines)"
            checked += 1
    assert checked >= 26

    node_bin = shutil.which("node")
    assert node_bin, "Node.js binary required for factor_workbench.test.mjs"
    js_test = _PLUGIN_DIR / "tests" / "js" / "factor_workbench.test.mjs"
    res = subprocess.run([node_bin, "--test", str(js_test)], capture_output=True, text=True, timeout=45)
    assert res.returncode == 0, f"JS test failed:\n{res.stdout}\n{res.stderr}"


def test_v110_canonical_group_normalization_hash_and_dual_track_gate():
    # 1) 2-group x 3-rule canonicalization (max 1 shield + max 1 protect, deterministic [shield, protect] order)
    assert _exits.normalize_exit_rules(["trend_st2", "stop_atr2", "stop_struct35", "unknown_rule"]) == [
        "stop_struct35",
        "trend_st2",
    ]
    assert _exits.normalize_exit_rules(["tp_climax", "circuit_amv_bear"]) == ["circuit_amv_bear"]

    # 2) Formula hash parity when empty & order-invariance when populated
    w = {"dl_quadrant_score": 0.5, "vol_atr_norm_14": 0.5}
    bs = {"strategy_id": "sel:b2", "label": "B2 放量突破", "source_kind": "panel_selection"}
    h_empty = _io.compute_formula_hash(w, "ind_and_size", 20, base_strategy=bs)
    h_none = _io.compute_formula_hash(w, "ind_and_size", 20, base_strategy=bs, selected_exits=[])
    h_ex_ab = _io.compute_formula_hash(w, "ind_and_size", 20, base_strategy=bs, selected_exits=["stop_atr2", "trend_st2"])
    h_ex_ba_raw = _io.compute_formula_hash(w, "ind_and_size", 20, base_strategy=bs, selected_exits=["trend_st2", "stop_atr2"])
    h_ex_dup = _io.compute_formula_hash(w, "ind_and_size", 20, base_strategy=bs, selected_exits=["trail_atr3", "trend_st2", "stop_atr2"])
    assert h_empty == h_none
    assert h_ex_ab != h_empty
    assert h_ex_ab == h_ex_ba_raw == h_ex_dup

    # 3) Dual-Track gate: Alpha Track PASS, genuine Shield Track PASS, destructive exit piggybacking on factor alpha FAIL
    base_m = {"valid_days": 45, "ann_excess_return": 0.08, "max_zoo_corr": 0.35, "dsr": 0.91}
    assert _io.evaluate_reaction_status_gate({
        **base_m, "selected_exits": ["trend_st2"],
        "delta_ex_h_pct": 0.42, "oos_delta_ex_h_pct": 0.25,
        "exit_lift_pct": 0.18, "oos_exit_lift_pct": 0.11, "exit_regret5_pct": 14.0,
    }) == "PASS"
    assert _io.evaluate_reaction_status_gate({
        **base_m, "selected_exits": ["stop_atr2"],
        "delta_ex_h_pct": 0.50, "oos_delta_ex_h_pct": 0.30,
        "exit_lift_pct": -0.22, "oos_exit_lift_pct": -0.18,
        "exit_dd_cut_pct": -4.0, "exit_calmar_delta": -0.30, "exit_regret5_pct": 5.0,
    }) == "FAIL"
    assert _io.evaluate_reaction_status_gate({
        **base_m, "selected_exits": ["circuit_amv_bear"],
        "delta_ex_h_pct": -0.06, "oos_delta_ex_h_pct": -0.05,
        "exit_dd_cut_pct": 4.8, "exit_dd_cut_rel": 0.24, "exit_calmar_delta": 0.14,
        "exit_invested_keep_ratio": 0.72, "exit_cash_dilution_warn": False, "exit_regret5_pct": 11.5,
    }) == "PASS"
    # Fake cash-dilution shield (<55% exposure ratio or cash_dilution_warn) MUST fail-close to FAIL!
    assert _io.evaluate_reaction_status_gate({
        **base_m, "selected_exits": ["circuit_amv_bear"],
        "delta_ex_h_pct": -0.04, "oos_delta_ex_h_pct": -0.03,
        "exit_dd_cut_pct": 9.5, "exit_dd_cut_rel": 0.45, "exit_calmar_delta": -0.02,
        "exit_invested_keep_ratio": 0.38, "exit_cash_dilution_warn": True, "exit_regret5_pct": 10.0,
    }) == "FAIL"
    # High runner-regret (>22%) MUST fail-close to FAIL!
    assert _io.evaluate_reaction_status_gate({
        **base_m, "selected_exits": ["trend_st2"],
        "delta_ex_h_pct": 0.15, "oos_delta_ex_h_pct": 0.08, "exit_regret5_pct": 29.5,
    }) == "FAIL"


def test_v110_t1_limit_down_delay_zero_future_leakage_and_matched_benchmark_decoupling():
    # Build deterministic 40-day x 6-stock synthetic cube with uniform +1.0%/day drift
    t_len, n_len = 40, 6
    dates = [f"202601{i + 1:02d}" for i in range(t_len)]
    codes = [f"60100{j}.SH" for j in range(n_len)]
    op = np.zeros((t_len, n_len), dtype=np.float64)
    for t in range(t_len):
        op[t, :] = 10.0 * ((1.01) ** t)

    can_buy = np.ones((t_len, n_len), dtype=bool)
    can_sell = np.ones((t_len, n_len), dtype=bool)
    univ = np.ones((t_len, n_len), dtype=bool)
    cube = {
        "dates": dates, "codes": codes, "cutoff_d8": dates[-1], "cutoff_iso": "2026-02-15",
        "is_replay": False, "cache_scope": "unit_mirage",
        "open_prices": op, "raw_open": op, "raw_close": op,
        "qfq_scale": np.ones_like(op), "qfq_offset": np.zeros_like(op),
        "can_buy_open": can_buy, "can_sell_open": can_sell, "universe_mask": univ,
    }
    pre = _rm.precompute_trade_outcomes(cube)
    bm_dur = _exits.precompute_matched_benchmarks(cube)

    # 1) Benchmark mirage check: in a pure +1%/day uniform market, exiting at tau=3 on a 10d horizon
    # has zero stock-picking alpha -> matched-duration excess return MUST be exactly -18bps (-0.18%), NOT -7.5%!
    cand = np.zeros((t_len, n_len), dtype=bool)
    cand[5, 0] = True  # u_in = 6
    c_ev = op.copy()
    c_ev[8, 0] = op[6, 0] * 0.85  # Crash at d=8 close (k=2) -> triggers stop_atr2 -> exits at d+1 = 9 open (tau = 3)
    exit_ctx = {
        "o_ev": op.copy(), "h_ev": op * 1.005, "l_ev": np.minimum(op, c_ev) * 0.995, "c_ev": c_ev,
        "traded_ev": np.ones((t_len, n_len), dtype=bool),
        "atr14_ev": np.full((t_len, n_len), 0.15, dtype=np.float64),
        "p35_low_ev": np.full((t_len, n_len), 5.0, dtype=np.float64),
        "ll35_incl_last": np.full(n_len, 5.0, dtype=np.float64),
        "llv20_ev": np.full((t_len, n_len), 8.0, dtype=np.float64),
        "st_t1_ev": op * 0.99,
        "climax_ev": np.zeros((t_len, n_len), dtype=bool),
        "amv_state3": np.full(t_len, "多", dtype="U4"),
        "nxt_sellable": _rm.build_next_sellable_idx(can_sell),
    }
    u_out, early_m = _exits.build_exit_u_out_matrix(exit_ctx, cand, pre, 10, ["stop_atr2"])
    assert int(u_out[5, 0]) == 9  # d=8 close -> u_out=9 open (tau = 9 - 6 = 3)
    assert bool(early_m[5, 0]) is True

    col_dyn = _rm.summarize_mask_column(
        cand, np.ones(t_len, dtype=bool), pre, t_len, horizon_days=10,
        u_out_mat=u_out, early_trig_mask=early_m, bm_dur=bm_dur, cube=cube,
    )
    # Stock 0's open[9]/open[6] == benchmark's open[9]/open[6], so gross excess == 0.0, net excess == -0.18% (-18bps cost)!
    assert col_dyn["ex_h_pct"] == pytest.approx(-0.18, abs=0.01)
    assert col_dyn["avg_hold_days"] == pytest.approx(3.0, abs=0.01)

    # 2) Strict T+1 on entry-day crash (d = u_in = 6) + 2-day limit-down freeze on days 7 & 8 -> exits at day 9!
    c_ev2 = op.copy()
    c_ev2[6, 0] = op[6, 0] * 0.88  # Entry-day afternoon crash! Cannot sell on day 6 (T+1)!
    cs_locked = can_sell.copy()
    cs_locked[7, 0] = False
    cs_locked[8, 0] = False
    exit_ctx2 = {**exit_ctx, "c_ev": c_ev2, "nxt_sellable": _rm.build_next_sellable_idx(cs_locked)}
    u_out_lock, _ = _exits.build_exit_u_out_matrix(exit_ctx2, cand, pre, 10, ["stop_atr2"])
    assert int(u_out_lock[5, 0]) == 9  # Earliest sellable open >= u_in+1 (7) is 9!

    # 3) Delayed +1d stress shock shifts normal exit 9 -> 10, AND last-bar k=h-1 (d=15) shifts 16 -> 17 (not clipped by u_in+h)!
    u_out_d1, _ = _exits.build_exit_u_out_matrix(exit_ctx, cand, pre, 10, ["stop_atr2"], delay_bars=1)
    assert int(u_out_d1[5, 0]) == 10

    c_last_k = op.copy()
    c_last_k[15, 0] = op[6, 0] * 0.80  # Triggers at k=9 (d = u_in + 9 = 15, last observation bar before u_in+10=16)
    u_norm_last, _ = _exits.build_exit_u_out_matrix({**exit_ctx, "c_ev": c_last_k}, cand, pre, 10, ["stop_atr2"], delay_bars=0)
    u_dly_last, _ = _exits.build_exit_u_out_matrix({**exit_ctx, "c_ev": c_last_k}, cand, pre, 10, ["stop_atr2"], delay_bars=1)
    assert int(u_norm_last[5, 0]) == 16
    assert int(u_dly_last[5, 0]) == 17  # True +1d delay beyond nominal u_in+h!

    # 4) trail_atr3 strictly tracks max_C[u_in..d] (never polluted by high entry open O[u_in] > C[u_in])
    o_hi = op.copy()
    c_lo = op.copy()
    o_hi[6, 0], c_lo[6:, 0], c_lo[7, 0] = 20.0, 15.0, 16.0  # max_C[6..d]=16, threshold=16-3*1=13 < 15 -> must NOT trigger!
    ctx_trail = {**exit_ctx, "o_ev": o_hi, "c_ev": c_lo, "atr14_ev": np.ones((t_len, n_len), dtype=np.float64)}
    u_trail, e_trail = _exits.build_exit_u_out_matrix(ctx_trail, cand, pre, 20, ["trail_atr3"])
    assert int(u_trail[5, 0]) == 26
    assert bool(e_trail[5, 0]) is False

    # 5) 1x cash-constrained MTM strictly caps max_exposure <= 1.0 even under 25-day suspension/limit-down storms!
    cs_storm = np.ones((t_len, n_len), dtype=bool)
    cs_storm[8:33, :] = False  # 25 consecutive unsellable bars across all stocks!
    cube_storm = {**cube, "can_sell_open": cs_storm}
    pre_storm = _rm.precompute_trade_outcomes(cube_storm)
    buy_every_day = np.ones((t_len, n_len), dtype=bool)
    _, _, st_storm = _rm.compute_1x_mtm_max_dd(buy_every_day, np.ones(t_len, dtype=bool), pre_storm, t_len, horizon_days=10, return_stats=True)
    assert st_storm["max_exposure"] <= 1.0001

    c_ev_mut = c_ev.copy()
    c_ev_mut[10:, :] = 0.01
    amv_mut = exit_ctx["amv_state3"].copy()
    amv_mut[10:] = "空"
    u_out_after_mut, _ = _exits.build_exit_u_out_matrix({**exit_ctx, "c_ev": c_ev_mut, "amv_state3": amv_mut}, cand, pre, 10, ["stop_atr2", "circuit_amv_bear"])
    assert int(u_out_after_mut[5, 0]) == int(u_out[5, 0]) == 9


def test_v110_e2e_5step_waterfall_fpack_tau_deep_verify_and_blind_dojo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    client, ctx, dates_d8, dates_iso, codes, _ = _t18._build_v19_sandbox(tmp_path, monkeypatch)
    _exits._EXIT_CTX_CACHE.clear()
    _exits._BM_DUR_CACHE.clear()

    # 1) Catalog exposes exit_catalog (2 groups, 6 rules)
    cat = client.get("/api/p/factor/catalog").json()
    assert len(cat["exit_catalog"]["groups"]) == 2
    assert len(cat["exit_catalog"]["rules"]) == 6

    # 2) Historical Reaction: 4-step without exits -> 5-step with exits (Step 5.n == Step 4.n, 3-col entry conservation)
    r_no_ex = client.post("/api/p/factor/react", json={
        "base_strategy_id": "sel:b2",
        "factors": ["dl_quadrant_score"],
        "factor_roles": {"dl_quadrant_score": "filter"},
        "horizon_days": 20,
    }).json()
    assert len(r_no_ex["purification_waterfall"]["full"]) == 4
    assert r_no_ex["exit_ablation"] is None

    r_with_ex = client.post("/api/p/factor/react", json={
        "base_strategy_id": "sel:b2",
        "factors": ["dl_quadrant_score"],
        "factor_roles": {"dl_quadrant_score": "filter"},
        "selected_exits": ["stop_atr2", "trend_st2"],
        "horizon_days": 20,
    }).json()
    wf5 = r_with_ex["purification_waterfall"]["full"]
    assert len(wf5) == 5
    assert wf5[4]["step_id"] == "after_exits"
    assert wf5[4]["n"] == wf5[3]["n"]
    led = r_with_ex["three_col_ledger"]["full"]
    assert led["kept"]["n"] + led["dropped"]["n"] == led["baseline"]["n"]
    assert r_with_ex["exit_ablation"]["full"]["n"] == led["kept"]["n"]
    assert len(r_with_ex["exit_rule_scan"]["items"]) == 6
    assert r_with_ex["pack_preview"]["pack_id"] != r_no_ex["pack_preview"]["pack_id"]
    assert r_with_ex["pack_preview"]["n_trials"] >= r_no_ex["pack_preview"]["n_trials"] + 2

    # 3) Snapshot Reaction (<5 days paste) attaches live `¥` exit price anchors with zero bare 6-digit stock codes
    r_snap = client.post("/api/p/factor/react", json={
        "base_strategy_id": "ext:custom_paste",
        "custom_signals_text": f"{dates_iso[-1]} {codes[0]}\n{dates_iso[-1]} {codes[1]}",
        "selected_exits": ["stop_atr2", "trend_st2"],
    }).json()
    assert r_snap["reaction_mode"] == "SNAPSHOT_REACTION"
    assert r_snap["selected_exits"] == ["stop_atr2", "trend_st2"]
    assert any("¥" in a for cap in r_snap["hit_capsules"] for a in cap.get("exit_anchors", []))

    # 4) Deep Verify with `selected_exits` works even with `factors=[]` and includes `delayed_exit_plus1d`
    dv = client.post("/api/p/factor/deep_verify", json={
        "base_strategy_id": "sel:b2",
        "factors": [],
        "selected_exits": ["stop_atr2", "trend_st2"],
        "horizon_days": 20,
    }).json()
    assert dv["ok"] is True
    assert dv["selected_exits"] == ["stop_atr2", "trend_st2"]
    assert "delayed_exit_plus1d" in dv["stress_audit"]

    # 5) `.fpack` write + read roundtrip with `selected_exits` & `kept_exit_tau` + Pet Blind Dojo dynamic `u_out_mat`
    out_dir = Path(ctx.data_dir) / "fpacks"
    kept_m = np.zeros((len(dates_d8), len(codes)), dtype=bool)
    kept_m[30:190:8, :4] = True
    tau_m = np.where(kept_m, np.uint8(6), np.uint8(0))
    metrics_ok = {
        "valid_days": 45, "recipe_mode": "strategy_reaction", "horizon_days": 20, "tightness": "standard",
        "base_strategy": {"strategy_id": "sel:b2", "label": "B2 放量突破", "source_kind": "panel_selection"},
        "selected_exits": ["stop_atr2", "trend_st2"],
        "ic_mean": 0.045, "icir_ann": 1.15, "nw_t_stat": 2.65,
        "ann_excess_return": 0.14, "excess_sharpe": 1.45, "excess_max_dd": -0.06,
        "monotonicity": 0.68, "max_zoo_corr": 0.25, "n_trials": 3, "dsr": 0.92,
        "delta_ex_h_pct": 0.65, "oos_delta_ex_h_pct": 0.42, "exit_regret5_pct": 9.5,
    }
    _io.write_fpack(
        out_dir, "fp_25m08d29_exitok", dates_iso[-1], 20, "ind_and_size", True,
        {"dl_dist_to_fast": 1.0}, metrics_ok, ["STATE_TREND", "STATE_RECOVERY", "STATE_DIVERGE"], [],
        np.ones((5, 20)), np.ones(20), np.ones(20),
        dates=dates_iso, engine_tier="reaction_v110", owner_pet="鲸鱼娘", slot="size_multiplier",
        make_zip=True, created_ts14=dates_d8[-1] + "210500",
        base_strategy=metrics_ok["base_strategy"], kept_mask=kept_m, codes=codes,
        curve_kind="purify3col", selected_exits=["stop_atr2", "trend_st2"], kept_exit_tau=tau_m,
    )
    pdir = out_dir / "fp_25m08d29_exitok.fpack"
    mf = _io.validate_fpack_pit(pdir, require_pass_for_sim=True)
    assert mf["target"]["exit_rules"] == ["stop_atr2", "trend_st2"]
    pet_md = (pdir / "pet_card.md").read_text(encoding="utf-8")
    assert "离场风控: 2倍ATR硬止损 + 双日破快线护航" in pet_md
    assert len(pet_md.encode("utf-8")) <= _io.MAX_PET_CARD_BYTES
    assert not _t18.ANY_TICKER_RE.search(pet_md)
    with np.load(pdir / "signals.npz", allow_pickle=False) as z:
        assert "kept_exit_tau" in z.files
        assert int(np.max(z["kept_exit_tau"])) == 6

    det = client.get("/api/p/factor/fpacks/fp_25m08d29_exitok").json()
    assert det["item"]["selected_exits"] == ["stop_atr2", "trend_st2"]

    # Pet Blind Dojo: verify dynamic `selected_exits` executes cleanly and alters MTM trajectory vs fixed-20d hold
    ledger, _ = _bridge.load_pet_ledger(ctx)
    now_dt = _t18.datetime.strptime(dates_d8[-1] + "211000", "%Y%m%d%H%M%S")
    ledger.submit_hypothesis(
        "gene_exitdojo", "鲸鱼娘", "2025-W35", "post_dojo", "B2配双日破快线与ATR护盾",
        ["dl_dist_to_fast"], ["dual_line"], ["STATE_TREND", "STATE_RECOVERY", "STATE_DIVERGE", "STATE_HEAT", "STATE_FREEZE", "STATE_CHAOS"],
        "fp_25m08d29_exitok", slot="size_multiplier", now_dt=now_dt, is_trading_day=True,
    )
    ledger.cards["gene_exitdojo"].status = "DOJO_CANDIDATE"
    card_ex = _bridge.run_blind_dojo_graduation(ctx, ledger, "gene_exitdojo", pdir, effective_asof=dates_d8[-1])
    recs_with_exit = [(r.equipped_net_exp_bps, r.equipped_max_dd) for r in card_ex.dojo_records]
    assert len(recs_with_exit) == 3

    # Strip exit rules from weights_or_rules.json & manifest.json and re-run to prove Dojo genuinely simulates exits!
    for fn, key_path in (("weights_or_rules.json", "selected_exits"), ("metrics.json", "selected_exits")):
        doc = json.loads((pdir / fn).read_text(encoding="utf-8"))
        doc.pop(key_path, None)
        (pdir / fn).write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    mf_no = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
    mf_no["target"].pop("exit_rules", None)
    (pdir / "manifest.json").write_text(json.dumps(mf_no, ensure_ascii=False), encoding="utf-8")

    ledger.submit_hypothesis(
        "gene_fixdojo", "鲸鱼娘", "2025-W35", "post_dojo", "B2固定20日对照",
        ["dl_dist_to_fast"], ["dual_line"], ["STATE_TREND", "STATE_RECOVERY", "STATE_DIVERGE", "STATE_HEAT", "STATE_FREEZE", "STATE_CHAOS"],
        "fp_25m08d29_exitok", slot="size_multiplier", now_dt=now_dt, is_trading_day=True,
    )
    ledger.cards["gene_fixdojo"].status = "DOJO_CANDIDATE"
    card_fix = _bridge.run_blind_dojo_graduation(ctx, ledger, "gene_fixdojo", pdir, effective_asof=dates_d8[-1])
    recs_fixed = [(r.equipped_net_exp_bps, r.equipped_max_dd) for r in card_fix.dojo_records]
    assert recs_with_exit != recs_fixed
