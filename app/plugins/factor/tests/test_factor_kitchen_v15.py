# -*- coding: utf-8 -*-
"""T0 Adversarial Tests for V1.5 Factor Synthesis Workbench (`kitchen_chef.py` + `POST /cook` + Guardrail 2)."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from app.core.contract import SimContext
from app.core.sim_clock import use_sim_context
from app.shared.plugin_kit import load_sibling_module as _load_sibling

_ANCHOR = Path(__file__).resolve().parents[1] / "backend.py"
_chef = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "kitchen_chef")
_reg = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "factor_registry")
_io = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "fpack_io")
_store = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "tensor_store")
_backend = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "backend")
_e2e = _load_sibling(Path(__file__).resolve(), "app.plugins.factor.tests", "tests", "test_factor_plugin_e2e")

BANNED_FOOD_POLLUTION = (
    "五花肉", "牛排", "牛筋", "春笋", "虾仁", "黑松露", "牛柳", "牛腩",
    "花椒", "高汤", "鸡汤", "卤汁", "鲈鱼", "骨汤", "鱼汤", "豆腐",
    "山药", "凉茶", "莲藕", "小米辣", "冬瓜", "苦瓜", "青菜", "金针菇",
    "香葱", "老母鸡", "松茸", "党参", "枸杞", "红枣", "莲子",
)


def test_all_32_factors_use_clean_plain_chinese_with_zero_food_spam_and_zero_bare_codes():
    stall_ids = {s["id"] for s in _chef.MARKET_STALLS}
    assert stall_ids == {"main_meat", "broth_base", "side_shield", "tonic_herb"}
    seen_names = set()
    for sp in _reg.FACTOR_ZOO_CATALOG:
        assert sp.factor_id in _chef.INGREDIENT_META, f"Unmapped factor_id: {sp.factor_id}"
        enriched = _chef.enrich_catalog_factor({
            "factor_id": sp.factor_id,
            "cn_name": sp.cn_name,
            "description": sp.description,
            "available": True,
            "ic_60d": 0.042,
        })
        assert enriched["stall_id"] in stall_ids
        assert enriched["freshness_id"] == "hot" and enriched["freshness_label"] == "近期强势"
        assert not _io.BARE_TICKER_RE.search(enriched["ingredient_name"])
        assert not _io.BARE_TICKER_RE.search(enriched["flavor_note"])
        for bad_word in BANNED_FOOD_POLLUTION:
            assert bad_word not in enriched["ingredient_name"], f"Food name pollution in {enriched['ingredient_name']}"
            assert bad_word not in enriched["flavor_note"], f"Food name pollution in {enriched['flavor_note']}"
        seen_names.add(enriched["ingredient_name"])
    assert len(seen_names) == 34


def test_guardrail2_never_promotes_thin_sample_or_low_dsr_or_nan_to_signature():
    # 1. High return + high DSR, but thin sample N=45 (< 60) -> MUST be THIN_SAMPLE, NEVER SIGNATURE!
    thin = _chef._classify_dish(
        recipe_id="weather_special", active_days=45, total_days=120, dsr=0.98, n_trials_eff=10,
        ic_mean=0.088, icir_ann=2.1, ann_excess=0.42, max_dd=-0.04, turnover=6.0,
        blocked_buy=0.01, max_corr=0.25, disc_days=28,
    )
    assert thin["grade"] == "THIN_SAMPLE"
    assert thin["status_gate"] == "FAIL" and thin["guard_passed"] is False
    assert "N=45天" in thin["guard_badge"] and "禁封招牌" in thin["badge_text"]

    # 2. OOS sample N=72 >= 60, but discovery half had < 10 days (or None / NaN) -> fail-closed THIN_SAMPLE!
    for bad_disc in (6, None, float("nan")):
        thin_disc = _chef._classify_dish(
            recipe_id="weather_special", active_days=72, total_days=120, dsr=0.96, n_trials_eff=10,
            ic_mean=0.062, icir_ann=1.5, ann_excess=0.25, max_dd=-0.05, turnover=7.0,
            blocked_buy=0.01, max_corr=0.20, disc_days=bad_disc,
        )
        assert thin_disc["grade"] == "THIN_SAMPLE" and thin_disc["guard_passed"] is False

    # 3. Large sample N=135 & strong excess, but DSR=0.74 (< 0.90) -> OVERFIT_SUSPECT, NEVER SIGNATURE!
    low_dsr = _chef._classify_dish(
        recipe_id="weather_special", active_days=135, total_days=180, dsr=0.74, n_trials_eff=12,
        ic_mean=0.055, icir_ann=1.4, ann_excess=0.21, max_dd=-0.05, turnover=8.0,
        blocked_buy=0.01, max_corr=0.30, disc_days=36,
    )
    assert low_dsr["grade"] == "OVERFIT_SUSPECT"
    assert low_dsr["status_gate"] == "WARN_OVERFIT" and low_dsr["guard_passed"] is False
    assert "N=135天" in low_dsr["guard_badge"] and "74%" in low_dsr["guard_badge"]

    # 4. Weather-picked dish loses money on pure OOS slice -> DARK_CUISINE (盲测翻车)!
    faded = _chef._classify_dish(
        recipe_id="weather_special", active_days=80, total_days=120, dsr=0.10, n_trials_eff=9,
        ic_mean=-0.012, icir_ann=-0.4, ann_excess=-0.065, max_dd=-0.11, turnover=7.5,
        blocked_buy=0.01, max_corr=0.22, disc_days=32,
    )
    assert faded["grade"] == "DARK_CUISINE" and "盲测翻车" in faded["badge_text"]

    # 5. High turnover broker fee drag -> DARK_CUISINE (给券商打工)
    fee_burn = _chef._classify_dish(
        recipe_id="fast_stir", active_days=180, total_days=240, dsr=0.40, n_trials_eff=2,
        ic_mean=0.032, icir_ann=0.9, ann_excess=-0.018, max_dd=-0.09, turnover=14.5,
        blocked_buy=0.01, max_corr=0.25,
    )
    assert fee_burn["grade"] == "DARK_CUISINE" and "给券商打工" in fee_burn["badge_text"]

    # 6. Genuine signature dish requires ALL gates green simultaneously
    sig = _chef._classify_dish(
        recipe_id="weather_special", active_days=88, total_days=120, dsr=0.95, n_trials_eff=9,
        ic_mean=0.052, icir_ann=1.45, ann_excess=0.19, max_dd=-0.052, turnover=7.2,
        blocked_buy=0.01, max_corr=0.31, disc_days=38,
    )
    assert sig["grade"] == "SIGNATURE" and sig["status_gate"] == "PASS" and sig["guard_passed"] is True


def test_weather_special_pure_oos_isolation_and_no_fpack_laundering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _backend._CATALOG_IC_CACHE.clear()
    client, ctx, dates_d8, _ = _e2e._make_isolated_client(tmp_path / "kitchen", monkeypatch)

    # 1. SimReplay /cook MUST NOT write any files to disk
    mid_d8 = dates_d8[115]
    with use_sim_context(SimContext(mode="replay", session_id="s_cook_ro", as_of_date=mid_d8, as_of_time="15:00:00", daily_watermark=mid_d8)):
        rep_cook = client.post("/api/p/factor/cook", json={"factors": ["dl_dist_to_fast", "vol_atr_norm_14"]}).json()
        assert rep_cook["ok"] is True and rep_cook["is_replay"] is True
        assert [d["dish_id"] for d in rep_cook["dishes"]] == ["fast_stir", "slow_stew", "weather_special"]
    written = [p for p in Path(ctx.data_dir).rglob("*") if p.is_file()] if Path(ctx.data_dir).exists() else []
    assert written == []

    # 2. Live /catalog includes clean stalls & zero food-name pollution
    cat = client.get("/api/p/factor/catalog").json()
    assert len(cat["stalls"]) == 4
    f0 = cat["factors"][0]
    assert "ingredient_name" in f0 and "stall_id" in f0 and "freshness_label" in f0

    # 3. Live /cook with colliding + clashing conditions emits plain-Chinese warnings & pure-OOS weather_special
    res = client.post("/api/p/factor/cook", json={
        "factors": ["vol_atr_norm_14", "vol_downside_20d", "rev_ret_5d", "mom_ret_20_skip5"],
    }).json()
    assert res["ok"] is True
    notes_txt = " ".join(n["text"] for n in res["basket_notes"])
    assert "条件偏多" in notes_txt and "方向打架" in notes_txt
    assert ("高度重合" in notes_txt) or ("同类重复" in notes_txt)
    assert res["matched_pets"] == []

    fast_d = next(d for d in res["dishes"] if d["dish_id"] == "fast_stir")
    w_dish = next(d for d in res["dishes"] if d["dish_id"] == "weather_special")
    # Pure OOS proof: weather_special curve dates strictly cover ONLY the second half `[t_mid..T)`!
    assert len(w_dish["curves"]["dates"]) < len(fast_d["curves"]["dates"])
    assert w_dish["curves"]["dates"][0] > fast_d["curves"]["dates"][0]
    assert f"N={w_dish['sample_days']}天" in w_dish["guard_badge"]

    # 4. Unconditional P1-a & P1-b parity + anti-laundering checks:
    # 4a. Subset regimes (<6) slow_stew & weather_special n_trials parity between /cook and _run_evaluation
    sub_regs = ["STATE_RECOVERY", "STATE_TREND", "STATE_FREEZE"]
    sub_cook = client.post("/api/p/factor/cook", json={
        "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
        "enabled_regimes": sub_regs,
    }).json()
    c_fast = next(d for d in sub_cook["dishes"] if d["dish_id"] == "fast_stir")
    c_slow = next(d for d in sub_cook["dishes"] if d["dish_id"] == "slow_stew")
    c_weat = next(d for d in sub_cook["dishes"] if d["dish_id"] == "weather_special")
    assert c_slow["metrics"]["n_trials"] == c_fast["metrics"]["n_trials"] + 1  # base + 2 + 1 = base + 3

    ev_slow = client.post("/api/p/factor/eval_fast", json={
        "factors": c_slow["dish_factors"],
        "horizon_days": 20,
        "enabled_regimes": sub_regs,
        "recipe_mode": "slow_stew",
    }).json()
    assert ev_slow["metrics"]["n_trials"] == c_slow["metrics"]["n_trials"]

    ev_weat = client.post("/api/p/factor/eval_fast", json={
        "factors": c_weat["dish_factors"],
        "horizon_days": 5,
        "enabled_regimes": c_weat["enabled_regimes"],
        "recipe_mode": "weather_special",
    }).json()
    assert ev_weat["metrics"]["n_trials"] == c_weat["metrics"]["n_trials"]

    # 4b. Unconditional thin-sample (<60 days) block in standard AND kitchen modes
    cube = _store.get_or_build_cube(ctx, asof="")
    t_mid = max(20, len(cube["dates"]) // 2)
    # Pick the rarest regime so full-window or OOS active days < 60 unconditionally
    rare_reg = min(_reg.EMOTION_V2_REGIMES, key=lambda st: sum(1 for r in cube["regimes"] if r == st))
    assert sum(1 for r in cube["regimes"] if r == rare_reg) < 60
    ev_thin_std = client.post("/api/p/factor/eval_fast", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "enabled_regimes": [rare_reg],
        "recipe_mode": "standard",
    }).json()
    assert ev_thin_std["metrics"]["valid_days"] < 60
    assert ev_thin_std["status_gate"] == "FAIL" and ev_thin_std["metrics"]["dsr"] == 0.0
    r_thin_fpack = client.post("/api/p/factor/fpacks", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14"],
        "enabled_regimes": [rare_reg],
        "recipe_mode": "fast_stir",
    })
    assert r_thin_fpack.status_code == 400

    # 4c. Deterministic P1-a check: disc_days=6 (<10) while OOS metrics are ALL green (N>=60, high IC/Sharpe/DSR)
    # MUST fail-close to FAIL (400 on POST /fpacks, REJECTED_FAST on POST /pet_cards/propose)!
    orig_discover = _chef._discover_causal_weather_regimes
    orig_combine = _chef._math.combine_factors

    def _oracle_oos_signal(clean_factors, universe_mask, **kwargs):
        _, w = orig_combine(clean_factors, universe_mask, **kwargs)
        fwd5 = _store.compute_forward_open_returns(cube["open_prices"], 5)
        return np.where(np.isfinite(fwd5), fwd5, 0.0), w

    monkeypatch.setattr(_chef._math, "combine_factors", _oracle_oos_signal)
    monkeypatch.setattr(_backend._math, "combine_factors", _oracle_oos_signal)
    monkeypatch.setattr(
        _chef, "_discover_causal_weather_regimes",
        lambda *a, **kw: (list(_reg.EMOTION_V2_REGIMES), t_mid, 6),
    )
    cook_disc6 = client.post("/api/p/factor/cook", json={"factors": ["dl_dist_to_fast", "vol_atr_norm_14"]}).json()
    w_disc6 = next(d for d in cook_disc6["dishes"] if d["dish_id"] == "weather_special")
    assert w_disc6["sample_days"] >= 60 and w_disc6["grade"] == "THIN_SAMPLE" and w_disc6["status_gate"] == "FAIL"

    r_fpack_disc6 = client.post("/api/p/factor/fpacks", json={
        "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
        "horizon_days": 5,
        "enabled_regimes": list(_reg.EMOTION_V2_REGIMES),
        "recipe_mode": "weather_special",
    })
    assert r_fpack_disc6.status_code == 400

    r_prop_disc6 = client.post("/api/p/factor/pet_cards/propose", json={
        "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
        "horizon_days": 5,
        "enabled_regimes": list(_reg.EMOTION_V2_REGIMES),
        "recipe_mode": "weather_special",
        "owner_pet": "鲸鱼娘",
        "hypothesis": "测试探索期样本仅6天时严禁偷过道场门禁",
        "trigger_source": "post_dojo",
    }).json()
    assert r_prop_disc6["card"]["status"] == "REJECTED_FAST"
    monkeypatch.setattr(_chef, "_discover_causal_weather_regimes", orig_discover)
    monkeypatch.setattr(_backend._math, "combine_factors", orig_combine)

    # 5. Adversarial P1-1 check: inject sign-flip signal (wins in first half `[0..t_mid)`, loses in second half `[t_mid..T)`)
    def _overfit_first_half_signal(clean_factors, universe_mask, **kwargs):
        _, w = orig_combine(clean_factors, universe_mask, **kwargs)
        op = cube["open_prices"]
        fwd5 = _store.compute_forward_open_returns(op, 5)
        fake = np.where(np.isfinite(fwd5), fwd5, 0.0)
        fake_flipped = fake.copy()
        fake_flipped[t_mid:] = -fake_flipped[t_mid:]
        return fake_flipped, w

    monkeypatch.setattr(_chef._math, "combine_factors", _overfit_first_half_signal)
    flipped_cook = client.post("/api/p/factor/cook", json={"factors": ["dl_dist_to_fast", "vol_atr_norm_14"]}).json()
    w_flip = next(d for d in flipped_cook["dishes"] if d["dish_id"] == "weather_special")
    assert w_flip["metrics"]["ann_excess_return"] < 0.0
    assert w_flip["grade"] == "DARK_CUISINE" and "盲测翻车" in w_flip["badge_text"]
    assert w_flip["guard_passed"] is False


def test_v16_market_gates_factor_roles_arena_and_replay_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import json as _json

    _store._MEM_CUBE_CACHE.clear()
    _store._CLEAN_FAC_CACHE.clear()
    _backend._CATALOG_IC_CACHE.clear()
    client, ctx, dates_d8, codes = _e2e._make_isolated_client(tmp_path / "v16_arena", monkeypatch)

    # 1. SimReplay zero-disk-write guarantee on BOTH /cook (with gates+roles) and /arena
    mid_d8 = dates_d8[120]
    with use_sim_context(SimContext(mode="replay", session_id="s_v16_ro", as_of_date=mid_d8, as_of_time="15:00:00", daily_watermark=mid_d8)):
        rc = client.post("/api/p/factor/cook", json={
            "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
            "selected_gates": ["gate_amv_non_bear"],
            "factor_roles": {"vol_atr_norm_14": "veto"},
        }).json()
        assert rc["ok"] is True and rc["is_replay"] is True
        ra = client.post("/api/p/factor/arena", json={
            "strategy_source": "basket",
            "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
            "factor_roles": {"vol_atr_norm_14": "filter"},
            "peer_benchmark_id": "peer_b2",
            "horizon_days": 5,
        }).json()
        assert ra["ok"] is True and ra["is_replay"] is True and ra["arena_kind"] == "HISTORICAL_PK"
    written = [p for p in Path(ctx.data_dir).rglob("*") if p.is_file()] if Path(ctx.data_dir).exists() else []
    assert written == [], f"SimReplay leaked files to disk: {written}"

    # 2. Catalog exposes 32 stock factors (with unlock_guide on unavailable) + 10 market_gates + 5 peers
    cat = client.get("/api/p/factor/catalog").json()
    assert len(cat["factors"]) == 34
    assert len(cat["market_gates"]) == 10
    assert cat["gate_stall"]["id"] == "market_gate"
    assert len(cat["peers_catalog"]) == 5
    locked_factors = [f for f in cat["factors"] if not f["available"]]
    assert len(locked_factors) >= 1
    for lf in locked_factors:
        ug = lf["unlock_guide"]
        assert isinstance(ug, dict) and ug.get("badge") and ug.get("artifact") and ug.get("steps")

    # 3. /cook & /eval_fast trial penalty parity when selected_gates & factor_roles are active
    g_cook = client.post("/api/p/factor/cook", json={
        "factors": ["dl_quadrant_score", "vol_atr_norm_14", "fund_roe_ttm"],
        "selected_gates": ["gate_amv_bull", "gate_amv_non_bear"],
        "factor_roles": {"vol_atr_norm_14": "filter", "fund_roe_ttm": "veto"},
    }).json()
    assert g_cook["ok"] is True
    assert g_cook["selected_gates"] == ["gate_amv_bull", "gate_amv_non_bear"]
    assert g_cook["factor_roles"] == {"vol_atr_norm_14": "filter", "fund_roe_ttm": "veto"}
    g_fast = next(d for d in g_cook["dishes"] if d["dish_id"] == "fast_stir")
    ev_g = client.post("/api/p/factor/eval_fast", json={
        "factors": g_fast["dish_factors"],
        "selected_gates": g_fast["selected_gates"],
        "factor_roles": g_fast["factor_roles"],
        "horizon_days": 5,
        "recipe_mode": "fast_stir",
    }).json()
    assert ev_g["metrics"]["n_trials"] == g_fast["metrics"]["n_trials"]
    assert abs(ev_g["metrics"]["ann_excess_return"] - g_fast["metrics"]["ann_excess_return"]) < 1e-6

    # 4. Strategy Arena: basket PK, builtin_peer PK, dated custom_signals PK, and undated SNAPSHOT_DIAGNOSIS guard
    pk_basket = client.post("/api/p/factor/arena", json={
        "strategy_source": "basket",
        "factors": ["dl_dist_to_fast", "vol_atr_norm_14"],
        "factor_roles": {"vol_atr_norm_14": "veto"},
        "peer_benchmark_id": "peer_b2",
        "horizon_days": 5,
    }).json()
    assert pk_basket["arena_kind"] == "HISTORICAL_PK"
    assert [z["zone_id"] for z in pk_basket["amv_zones"]] == ["amv_bull", "amv_chop", "amv_bear"]
    assert len(pk_basket["sentiment_slices"]) == 4
    dl = pk_basket["discipline_ledger"]
    assert len(dl["recommended_gates"]) >= 1
    assert not _io.BARE_TICKER_RE.search(_json.dumps(pk_basket, ensure_ascii=False))

    # Undated stock picks (< 5 dates) MUST refuse fake historical backtest -> SNAPSHOT_DIAGNOSIS with zero bare codes!
    undated_txt = "\n".join(c[:6] for c in codes[:6])
    snap_diag = client.post("/api/p/factor/arena", json={
        "strategy_source": "custom_signals",
        "custom_signals_text": undated_txt,
        "horizon_days": 5,
    }).json()
    assert snap_diag["ok"] is True and snap_diag["arena_kind"] == "SNAPSHOT_DIAGNOSIS"
    assert snap_diag["matched_stocks"] == 6
    assert not _io.BARE_TICKER_RE.search(_json.dumps(snap_diag, ensure_ascii=False))

    # Dated historical picks (>= 5 distinct dates) run full HISTORICAL_PK
    dated_lines = [f"{dates_d8[20 + k * 8]} {codes[k % 5]}" for k in range(8)]
    pk_custom = client.post("/api/p/factor/arena", json={
        "strategy_source": "custom_signals",
        "custom_signals_text": "\n".join(dated_lines),
        "peer_benchmark_id": "peer_brick",
        "horizon_days": 5,
    }).json()
    assert pk_custom["ok"] is True and pk_custom["arena_kind"] == "HISTORICAL_PK"
    assert not _io.BARE_TICKER_RE.search(_json.dumps(pk_custom, ensure_ascii=False))

    # 5. P1-1 Full-chain contract proof: saved .fpack & exported live pet_card.md MUST preserve
    # `factor_roles` (`门槛(前35%)`/`排雷(剔后20%)`, NEVER `+0.00*`) and `selected_gates` in `weights_or_rules.json` & `pet_card.md`!
    _bridge = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "pet_bridge")
    cube_v16 = _store.get_or_build_cube(ctx, asof="")
    out_fdir = Path(ctx.data_dir) / "fpacks"
    metrics_p1 = {
        "valid_days": 120, "ic_mean": 0.058, "icir_ann": 1.55, "nw_t_stat": 3.4,
        "ann_excess_return": 0.19, "excess_max_dd": -0.05, "dsr": 0.96, "n_trials": 3,
        "monotonicity": 0.9, "max_zoo_corr": 0.25, "cost_round_trip_bps": 18.0,
        "factor_roles": {"vol_atr_norm_14": "veto", "fund_roe_ttm": "filter"},
        "selected_gates": ["gate_amv_non_bear"],
    }
    c_d8 = cube_v16["cutoff_d8"]
    _io.write_fpack(
        out_fdir, "fp_26m12d25_roles", cube_v16["cutoff_iso"], 5, "ind_and_size", True,
        {"dl_dist_to_fast": 1.0, "vol_atr_norm_14": 0.0, "fund_roe_ttm": 0.0},
        metrics_p1, list(_reg.EMOTION_V2_REGIMES), [],
        q_navs=np.ones((5, 10)), bench_nav=np.ones(10), excess_nav=np.ones(10),
        owner_pet="鲸鱼娘", slot="size_multiplier", make_zip=False, created_ts14=f"{c_d8}213000",
    )
    p_dir = out_fdir / "fp_26m12d25_roles.fpack"
    saved_rules = _json.loads((p_dir / "weights_or_rules.json").read_text(encoding="utf-8"))
    assert saved_rules["factor_roles"] == {"vol_atr_norm_14": "veto", "fund_roe_ttm": "filter"}
    assert saved_rules["selected_gates"] == ["gate_amv_non_bear"]
    saved_md = (p_dir / "pet_card.md").read_text(encoding="utf-8")
    assert "排雷(剔后20%):vol_atr_norm_14" in saved_md
    assert "门槛(前35%):fund_roe_ttm" in saved_md
    assert "+0.00*" not in saved_md
    assert "大盘总闸门:[gate_amv_non_bear]" in saved_md

    ledger, card_meta = _bridge.load_pet_ledger(ctx)
    c_obj = ledger.submit_hypothesis(
        "gene_v16roles", "鲸鱼娘", "2026-W52", "post_dojo", "大盘锁与排雷角色全链路一致测试",
        ["dl_dist_to_fast", "vol_atr_norm_14", "fund_roe_ttm"], ["dual_line", "low_vol", "pit_fundamental"],
        list(_reg.EMOTION_V2_REGIMES), "fp_26m12d25_roles", slot="size_multiplier",
    )
    c_obj.status = "AWAITING_HUMAN_APPROVAL"
    _bridge.record_card_proposal_meta(card_meta, c_obj, cutoff_d8=c_d8, proposed_ts=f"{c_d8}213000")
    ledger.approve_for_live("gene_v16roles", human_approved=True)
    _bridge.record_card_approval_meta(card_meta, c_obj, approved_ts=f"{c_d8}214500")
    _bridge.save_pet_ledger(ctx, ledger, card_meta)
    live_prompt_md = _bridge.get_equipped_pet_cards_markdown("whale", c_d8, ctx=ctx)
    assert "排雷(剔后20%):vol_atr_norm_14" in live_prompt_md
    assert "大盘总闸门:[gate_amv_non_bear]" in live_prompt_md
    assert "+0.00*" not in live_prompt_md


def test_write_fpack_fail_closed_dsr_nan_and_thin_sample_and_nanmean_clean(tmp_path: Path):
    import json as _json
    import warnings

    out_dir = tmp_path / "fpacks"
    base_metrics = {
        "ic_mean": 0.06, "icir_ann": 1.6, "ann_excess_return": 0.18,
        "max_zoo_corr": 0.20, "n_trials": 5, "cost_round_trip_bps": 18.0,
    }
    cases = [
        ("missing_dsr", {**base_metrics}, "WARN_OVERFIT"),
        ("nan_dsr", {**base_metrics, "dsr": float("nan")}, "FAIL"),
        ("nan_ic", {**base_metrics, "ic_mean": float("nan"), "dsr": 0.99}, "FAIL"),
        ("thin_days", {**base_metrics, "valid_days": 45, "dsr": 0.99}, "FAIL"),
        ("valid_pass", {**base_metrics, "valid_days": 90, "dsr": 0.95}, "PASS"),
    ]
    for tag, m, expected_gate in cases:
        pid = f"fp_26m12d25_{tag}"
        _io.write_fpack(
            out_dir, pid, "2026-12-25", 5, "ind_and_size", False,
            {"dl_dist_to_fast": 1.0}, m, list(_reg.EMOTION_V2_REGIMES), [],
            q_navs=np.ones((5, 5)), bench_nav=np.ones(5), excess_nav=np.ones(5),
            make_zip=False, created_ts14="20261225213000",
        )
        mf = _json.loads((out_dir / f"{pid}.fpack" / "manifest.json").read_text(encoding="utf-8"))
        assert mf["validation"]["status_gate"] == expected_gate, f"{tag}: got {mf['validation']['status_gate']}"

    # All-NaN cell in combine_factors(mode='equal') must produce NaN without RuntimeWarning
    _math = _load_sibling(_ANCHOR, "app.plugins.factor", "factor", "factor_math")
    m1 = np.array([[np.nan, 1.0], [2.0, np.nan]])
    m2 = np.array([[np.nan, 3.0], [4.0, np.nan]])
    um = np.ones((2, 2), dtype=bool)
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        comp, _ = _math.combine_factors({"a": m1, "b": m2}, um, mode="equal")
    assert not [x for x in w if "Mean of empty slice" in str(x.message)]
    assert np.isnan(comp[0, 0]) and np.isnan(comp[1, 1])
    np.testing.assert_allclose(comp[0, 1], 2.0)
    np.testing.assert_allclose(comp[1, 0], 3.0)
