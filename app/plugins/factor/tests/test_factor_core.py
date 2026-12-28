"""Adversarial & End-to-End Test Suite for panel-v2 Factor Workbench V1 Core."""
from __future__ import annotations

from pathlib import Path
import time
import zipfile
import numpy as np
import pytest

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_ANCHOR = Path(__file__).resolve().parents[1] / "factor_math.py"
_math = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "factor_math")
_reg = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "factor_registry")
_io = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "fpack_io")
_gate = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "pet_evolution_gate")

check_zoo_redundancy = _math.check_zoo_redundancy
combine_factors = _math.combine_factors
evaluate_factor_ic = _math.evaluate_factor_ic
preprocess_cross_section = _math.preprocess_cross_section
simulate_quantile_backtest = _math.simulate_quantile_backtest

EMOTION_V2_REGIMES = _reg.EMOTION_V2_REGIMES
FACTOR_ZOO_CATALOG = _reg.FACTOR_ZOO_CATALOG
get_factor_map = _reg.get_factor_map
list_factors_for_family = _reg.list_factors_for_family

MAX_PET_CARD_BYTES = _io.MAX_PET_CARD_BYTES
render_pet_card_md = _io.render_pet_card_md
validate_fpack_pit = _io.validate_fpack_pit
write_fpack = _io.write_fpack

DojoCampaignRecord = _gate.DojoCampaignRecord
PET_PERSONA_REGISTRY = _gate.PET_PERSONA_REGISTRY
PetEvolutionLedger = _gate.PetEvolutionLedger
compute_deflated_sharpe_ratio = _gate.compute_deflated_sharpe_ratio


def _make_synthetic_panel(t_len: int = 180, n_len: int = 80, seed: int = 42):
    rng = np.random.default_rng(seed)
    universe = np.ones((t_len, n_len), dtype=bool)
    universe[:, :5] = False

    industries = np.arange(n_len) % 8
    industries[-1] = 99
    log_mktcap = 22.5 + rng.normal(0.0, 0.8, size=(t_len, n_len))

    true_alpha = rng.normal(0.0, 1.0, size=(t_len, n_len))
    ind_bias = (industries * 1.5)[None, :]
    raw_factor = true_alpha + ind_bias + 0.9 * (log_mktcap - 22.5)
    raw_factor[:, 10] = 500.0

    open_prices = np.full((t_len, n_len), 20.0, dtype=np.float64)
    for u in range(2, t_len):
        active_sigs = true_alpha[max(0, u - 6) : u - 1]
        sig_drift = np.mean(active_sigs, axis=0)
        r_u = 0.0035 * sig_drift + rng.normal(0.0, 0.015, size=n_len)
        open_prices[u] = open_prices[u - 1] * np.maximum(0.2, 1.0 + r_u)

    fwd_5d = np.full((t_len, n_len), np.nan, dtype=np.float64)
    for t in range(t_len - 6):
        fwd_5d[t] = open_prices[t + 6] / open_prices[t + 1] - 1.0

    can_buy = np.ones((t_len, n_len), dtype=bool)
    can_sell = np.ones((t_len, n_len), dtype=bool)
    return raw_factor, open_prices, fwd_5d, universe, log_mktcap, industries, can_buy, can_sell


def test_pit_no_future_leakage_and_t0_overnight_gap_unharvestable():
    raw, _, fwd_5d, univ, cap, ind, _, _ = _make_synthetic_panel()
    clean_a = preprocess_cross_section(raw, univ, "ind_and_size", cap, ind)
    f2 = np.roll(clean_a, 1, axis=1) * 0.3 + clean_a * 0.7
    comp_a, _ = combine_factors(
        {"f1": clean_a, "f2": f2}, univ, mode="icir_weighted", fwd_returns_for_icir=fwd_5d, horizon_days=5
    )

    raw_corrupt = raw.copy()
    fwd_corrupt = fwd_5d.copy()
    raw_corrupt[101:] = -9999.0
    fwd_corrupt[95:] = -0.95

    clean_b = preprocess_cross_section(raw_corrupt, univ, "ind_and_size", cap, ind)
    f2_b = np.roll(clean_b, 1, axis=1) * 0.3 + clean_b * 0.7
    comp_b, _ = combine_factors(
        {"f1": clean_b, "f2": f2_b}, univ, mode="icir_weighted", fwd_returns_for_icir=fwd_corrupt, horizon_days=5
    )

    np.testing.assert_allclose(clean_a[:101], clean_b[:101], rtol=0, atol=1e-12)
    np.testing.assert_allclose(comp_a[:101], comp_b[:101], rtol=0, atol=1e-12)

    rng = np.random.default_rng(123)
    sig_t0_only = rng.normal(0.0, 1.0, size=(160, 60))
    open_gap_only = np.full((160, 60), 20.0)
    for u in range(1, 160):
        open_gap_only[u] = open_gap_only[u - 1] * (1.0 + 0.02 * sig_t0_only[u - 1] + rng.normal(0, 0.01, 60))
    bt_t0 = simulate_quantile_backtest(
        sig_t0_only, open_gap_only, np.ones((160, 60), bool), np.ones((160, 60), bool), np.ones((160, 60), bool), horizon_days=5
    )
    assert bt_t0["ann_excess_return"] < 0.03


def test_mad_neutralization_recovers_pure_alpha_and_handles_singleton_industry():
    raw, _, fwd_5d, univ, cap, ind, _, _ = _make_synthetic_panel()
    clean = preprocess_cross_section(raw, univ, "ind_and_size", cap, ind)

    row = clean[20, univ[20]]
    assert abs(np.mean(row)) < 1e-6
    assert abs(np.std(row, ddof=1) - 1.0) < 1e-4
    assert np.max(np.abs(row)) < 6.0

    ic_raw = evaluate_factor_ic(raw, fwd_5d, univ, horizon_days=5)
    ic_clean = evaluate_factor_ic(clean, fwd_5d, univ, horizon_days=5, regime_states=["TREND"] * 90 + ["FREEZE"] * 90)
    assert ic_clean["ic_mean"] > max(0.04, ic_raw["ic_mean"] + 0.03)
    assert ic_clean["nw_t_stat"] > 2.5
    assert "TREND" in ic_clean["regime_ic"] and "FREEZE" in ic_clean["regime_ic"]


def test_t1_limit_up_blocks_entry_and_limit_down_delays_exit():
    raw, open_p, _, univ, cap, ind, can_buy, can_sell = _make_synthetic_panel()
    clean = preprocess_cross_section(raw, univ, "ind_and_size", cap, ind)

    bt_free = simulate_quantile_backtest(clean, open_p, univ, can_buy, can_sell, horizon_days=5)
    assert bt_free["monotonicity"] >= 0.9
    assert bt_free["ann_excess_return"] > 0.08

    rng = np.random.default_rng(7)
    can_buy_blocked = rng.random(open_p.shape) > 0.30
    can_sell_blocked = rng.random(open_p.shape) > 0.25
    bt_blocked = simulate_quantile_backtest(clean, open_p, univ, can_buy_blocked, can_sell_blocked, horizon_days=5)
    audit = bt_blocked["tradability_audit"]
    assert 0.15 < audit["blocked_buy_ratio"] < 0.45
    assert 0.10 < audit["delayed_sell_ratio"] < 0.40


def test_deflated_sharpe_penalizes_multiple_testing_p_hacking():
    dsr_1 = compute_deflated_sharpe_ratio(observed_sr_ann=1.45, n_obs_days=500, n_trials=1)
    dsr_25 = compute_deflated_sharpe_ratio(observed_sr_ann=1.45, n_obs_days=500, n_trials=25)
    dsr_500 = compute_deflated_sharpe_ratio(observed_sr_ann=1.45, n_obs_days=500, n_trials=500)
    assert dsr_1 > 0.98
    assert dsr_1 > dsr_25 > dsr_500
    assert dsr_500 < 0.65


def test_pet_persona_boundaries_dojo_graduation_and_negative_memory_block():
    assert set(PET_PERSONA_REGISTRY.keys()) == {
        "鲸鱼娘", "千问娘", "小狐狸", "Claude娘", "Gemini娘", "GPT娘", "Kimi娘", "Grok娘"
    }
    ledger = PetEvolutionLedger()

    with pytest.raises(PermissionError, match="Intraday"):
        ledger.submit_hypothesis(
            "c_bad", "鲸鱼娘", "2026-W52", "intraday", "盘中乱试", ["roe_ttm"], ["pit_fundamental"], ["TREND"], "fp1"
        )

    with pytest.raises(ValueError, match="forbids"):
        ledger.submit_hypothesis(
            "c_bad2", "鲸鱼娘", "2026-W52", "sentinel_2100", "追涨高波妖股", ["high_amp_chase"], ["low_vol"], ["TREND"], "fp1"
        )

    card = ledger.submit_hypothesis(
        card_id="gene_whale_01",
        owner_pet="鲸鱼娘",
        iso_week="2026-W52",
        trigger_source="sentinel_2100",
        hypothesis="情绪修复与主升期，双线多头回档叠加筹码活水线支撑且低波标的具有显著正超额",
        factors=["dualline_pullback", "chip_support_pct", "atr_low_20d"],
        factor_families=["dual_line", "chip_waterline", "low_vol"],
        enabled_regimes=["STATE_RECOVERY", "STATE_TREND"],
        pack_id="fp_20261226_whale01",
    )
    ledger.evaluate_fast_gate("gene_whale_01", 0.044, 1.15, 0.142, 1.65, 480, -0.2, 4.1, 0.32)
    assert card.status == "DOJO_CANDIDATE"

    with pytest.raises(PermissionError, match="Blind Dojo graduation mandatory"):
        ledger.approve_for_live("gene_whale_01", human_approved=True)

    dojo_runs = [
        DojoCampaignRecord("camp_1", True, 38.0, 21.0, -0.062, -0.085),
        DojoCampaignRecord("camp_2", True, 29.0, 18.0, -0.071, -0.079),
        DojoCampaignRecord("camp_3", True, 44.0, 25.0, -0.055, -0.090),
    ]
    ledger.record_dojo_exam("gene_whale_01", dojo_runs)
    assert card.status == "AWAITING_HUMAN_APPROVAL"
    ledger.approve_for_live("gene_whale_01", human_approved=True)
    assert card.status == "EQUIPPED_LIVE" and card.position_scale == 1.0

    ledger.update_live_health("gene_whale_01", rolling_60d_ic=0.018, consecutive_regime_stops=1)
    assert card.status == "WATCH" and card.position_scale == 0.5

    ledger.update_live_health("gene_whale_01", rolling_60d_ic=-0.005, consecutive_regime_stops=2)
    assert card.status == "SUSPENDED" and card.position_scale == 0.0

    with pytest.raises(ValueError, match="negative memory blocked"):
        ledger.submit_hypothesis(
            card_id="gene_whale_zombie_retry",
            owner_pet="鲸鱼娘",
            iso_week="2027-W01",
            trigger_source="sentinel_2100",
            hypothesis="换个马甲重挖上周刚失效的同一套组合",
            factors=["atr_low_20d", "dualline_pullback", "chip_support_pct"],
            factor_families=["low_vol", "dual_line", "chip_waterline"],
            enabled_regimes=["STATE_TREND", "STATE_RECOVERY"],
            pack_id="fp_zombie",
        )

    ledger.submit_hypothesis("g2", "鲸鱼娘", "2026-W52", "sentinel_2100", "假设2", ["roe"], ["pit_fundamental"], ["TREND"], "fp2")
    ledger.submit_hypothesis("g3", "鲸鱼娘", "2026-W52", "sentinel_2100", "假设3", ["ep"], ["pit_fundamental"], ["TREND"], "fp3")
    with pytest.raises(PermissionError, match="weekly trial cap"):
        ledger.submit_hypothesis("g4", "鲸鱼娘", "2026-W52", "sentinel_2100", "假设4", ["bp"], ["pit_fundamental"], ["TREND"], "fp4")


def test_fpack_serialization_pit_validation_and_zero_bare_code_guard(tmp_path: Path):
    raw, open_p, fwd_5d, univ, cap, ind, can_buy, can_sell = _make_synthetic_panel()
    clean = preprocess_cross_section(raw, univ, "ind_and_size", cap, ind)
    ic_res = evaluate_factor_ic(clean, fwd_5d, univ, horizon_days=5, regime_states=["STATE_TREND"] * 180)
    bt_res = simulate_quantile_backtest(clean, open_p, univ, can_buy, can_sell, horizon_days=5)

    metrics = {
        **{k: v for k, v in ic_res.items() if k != "daily_ic"},
        "ann_excess_return": bt_res["ann_excess_return"],
        "excess_max_dd": bt_res["excess_max_dd"],
        "monotonicity": bt_res["monotonicity"],
        "n_trials": 2,
        "dsr": 0.97,
        "max_zoo_corr": 0.28,
        "cost_round_trip_bps": 18.0,
    }
    weights = {"dualline_spread": 0.55, "sector_0amv_vel": 0.45}

    zip_file = write_fpack(
        out_dir=tmp_path,
        pack_id="fp_20261227_gemini_trend",
        cutoff_date="2026-12-26",
        horizon_days=5,
        neutralize_mode="ind_and_size",
        uses_fundamentals=True,
        weights=weights,
        metrics=metrics,
        enabled_regimes=["STATE_RECOVERY", "STATE_TREND"],
        muted_regimes=["STATE_FREEZE"],
        q_navs=bt_res["q_navs"],
        bench_nav=bt_res["bench_nav"],
        excess_nav=bt_res["excess_nav"],
        signal_matrix=clean,
        owner_pet="Gemini娘",
        slot="wake_trigger",
        make_zip=True,
    )
    assert zip_file.exists()
    with zipfile.ZipFile(zip_file) as zf:
        names = set(zf.namelist())
        assert "fp_20261227_gemini_trend.fpack/manifest.json" in names
        assert "fp_20261227_gemini_trend.fpack/pet_card.md" in names

    pack_dir = tmp_path / "fp_20261227_gemini_trend.fpack"
    manifest = validate_fpack_pit(pack_dir, require_pass_for_sim=True)
    assert manifest["validation"]["status_gate"] == "PASS"
    assert (pack_dir / "pet_card.md").stat().st_size <= MAX_PET_CARD_BYTES

    with pytest.raises(ValueError, match="Bare 6-digit stock code"):
        render_pet_card_md(
            pack_id="fp_leak_600519",
            engine_tier="local_fast",
            status_gate="PASS",
            cutoff_date="2026-12-26",
            horizon_days=5,
            cost_rt_bps=18.0,
            weights=weights,
            metrics=metrics,
            enabled_regimes=["STATE_TREND"],
            muted_regimes=[],
        )


def test_redundancy_detector_and_laptop_speed_budget():
    rng = np.random.default_rng(99)
    t_len, n_len = 480, 1800
    univ = np.ones((t_len, n_len), dtype=bool)
    sig = rng.normal(0.0, 1.0, size=(t_len, n_len)).astype(np.float32)
    fwd = (0.04 * sig + rng.normal(0.0, 1.0, size=(t_len, n_len))).astype(np.float32)
    open_p = np.cumprod(1.0 + rng.normal(0.0002, 0.02, size=(t_len, n_len)), axis=0) * 15.0
    can_trade = np.ones((t_len, n_len), dtype=bool)

    t0 = time.perf_counter()
    ic_out = evaluate_factor_ic(sig, fwd, univ, horizon_days=5)
    bt_out = simulate_quantile_backtest(sig, open_p, univ, can_trade, can_trade, horizon_days=5)
    elapsed = time.perf_counter() - t0

    assert ic_out["ic_mean"] > 0.02
    assert len(bt_out["q_terminal_returns"]) == 5
    assert elapsed < 3.0, f"Fast eval took {elapsed:.2f}s, exceeding 3.0s laptop target!"

    dup = sig * 0.95 + rng.normal(0.0, 0.1, size=(t_len, n_len))
    red = check_zoo_redundancy(dup[:120, :300], {"existing_mom": sig[:120, :300]}, univ[:120, :300])
    assert not red["passed"] and red["conflict_factor"] == "existing_mom"


def test_end_to_end_registry_and_8_pet_family_wiring():
    fmap = get_factor_map()
    assert len(FACTOR_ZOO_CATALOG) == 34 and len(fmap) == 34
    assert len(EMOTION_V2_REGIMES) == 6
    reg_families = {f.family for f in FACTOR_ZOO_CATALOG}
    for pet_name, spec in PET_PERSONA_REGISTRY.items():
        missing = spec.allowed_families - reg_families
        assert not missing, f"{pet_name} references unregistered factor families: {missing}"
        for fam in spec.allowed_families:
            assert len(list_factors_for_family(fam)) >= 1
