"""panel-v2 AI Pet Strategy Verification, Deflated Sharpe & Anti-Overfitting Gate.

100% pure Python stdlib (zero scipy dependency).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Literal, Optional, Sequence, Set, Tuple
import math
import re

EquipSlot = Literal["pool_filter", "wake_trigger", "size_multiplier", "risk_veto"]
CardStatus = Literal[
    "DRAFT",
    "REJECTED_FAST",
    "DOJO_CANDIDATE",
    "DOJO_FAILED",
    "AWAITING_HUMAN_APPROVAL",
    "EQUIPPED_LIVE",
    "WATCH",
    "SUSPENDED",
    "RETIRED",
]

EULER_GAMMA = 0.5772156649015329


def _norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Acklam's inverse standard normal CDF approximation (rel error < 1.15e-9, zero scipy)."""
    if p <= 0.0 or p >= 1.0:
        raise ValueError("Probability p must be strictly in (0, 1).")
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00)
    p_low = 0.02425
    p_high = 1.0 - p_low
    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / (
            (((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0
        )
    if p <= p_high:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5]) * q / (
            ((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / (
        (((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0
    )


@dataclass(frozen=True)
class PetPersonaSpec:
    pet_name: str
    style_title: str
    allowed_families: Set[str]
    forbidden_factors: Set[str]
    target_prior: str
    preferred_slot: EquipSlot
    max_equipped_cards: int = 2
    weekly_trial_cap: int = 3


PET_PERSONA_REGISTRY: Dict[str, PetPersonaSpec] = {
    "鲸鱼娘": PetPersonaSpec(
        pet_name="鲸鱼娘",
        style_title="低波高质量回踩流",
        allowed_families={"dual_line", "chip_waterline", "low_vol", "pit_fundamental", "spatial_resonance", "spatial_guard"},
        forbidden_factors={"high_amp_chase", "deep_knife_rsi6"},
        target_prior="sharpe_20d",
        preferred_slot="size_multiplier",
    ),
    "千问娘": PetPersonaSpec(
        pet_name="千问娘",
        style_title="多维均衡中枢流",
        allowed_families={"dual_line", "sector_0amv", "pv_clean", "low_vol", "pit_fundamental", "spatial_resonance", "spatial_guard"},
        forbidden_factors={"single_indicator_bet"},
        target_prior="xgbr_combine_rank",
        preferred_slot="pool_filter",
    ),
    "小狐狸": PetPersonaSpec(
        pet_name="小狐狸",
        style_title="冰点转修复游击流",
        allowed_families={"reversal_short", "pv_clean", "kline_shadow", "sector_0amv"},
        forbidden_factors={"slow_value_only", "high_crowding_chase"},
        target_prior="excess_5d_discrete",
        preferred_slot="wake_trigger",
    ),
    "Claude娘": PetPersonaSpec(
        pet_name="Claude娘",
        style_title="风控纪律与高危否决流",
        allowed_families={"low_vol", "dual_line", "sector_crowding", "twin_mae", "spatial_guard"},
        forbidden_factors={"unconditional_long", "high_amp_chase"},
        target_prior="ir_downside_guarded",
        preferred_slot="risk_veto",
    ),
    "Gemini娘": PetPersonaSpec(
        pet_name="Gemini娘",
        style_title="主线共振趋势流",
        allowed_families={"sector_0amv", "dual_line", "intraday_5m", "momentum_clean", "spatial_resonance"},
        forbidden_factors={"deep_knife_rsi6", "bear_rebound_catch"},
        target_prior="excess_5d",
        preferred_slot="wake_trigger",
    ),
    "GPT娘": PetPersonaSpec(
        pet_name="GPT娘",
        style_title="基本面估值右侧流",
        allowed_families={"pit_fundamental", "dual_line", "low_vol", "spatial_guard"},
        forbidden_factors={"intraday_noise_scalp", "high_amp_chase"},
        target_prior="excess_20d_ir",
        preferred_slot="pool_filter",
    ),
    "Kimi娘": PetPersonaSpec(
        pet_name="Kimi娘",
        style_title="长周期筹码突破流",
        allowed_families={"chip_waterline", "b1_structure", "pv_clean", "dual_line", "spatial_resonance"},
        forbidden_factors={"below_chip_overhang"},
        target_prior="excess_10d",
        preferred_slot="wake_trigger",
    ),
    "Grok娘": PetPersonaSpec(
        pet_name="Grok娘",
        style_title="历史孪生赔率博弈流",
        allowed_families={"twin_mae", "intraday_5m", "b1_structure", "momentum_clean"},
        forbidden_factors={"unbounded_mae_tail"},
        target_prior="return_over_twin_mae",
        preferred_slot="size_multiplier",
    ),
}


def compute_deflated_sharpe_ratio(
    observed_sr_ann: float,
    n_obs_days: int,
    n_trials: int,
    skewness: float = 0.0,
    raw_kurtosis: float = 3.0,
    trials_sr_std_ann: float = 0.5,
    periods_per_year: float = 242.0,
) -> float:
    """Compute Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio probability in [0, 1]."""
    if n_obs_days < 20:
        return 0.0
    n_eff = max(1, int(n_trials))
    sr_daily = observed_sr_ann / math.sqrt(periods_per_year)
    std_trials_daily = max(1e-6, trials_sr_std_ann / math.sqrt(periods_per_year))

    if n_eff == 1:
        sr0_daily = 0.0
    else:
        z1 = _norm_ppf(1.0 - 1.0 / n_eff)
        z2 = _norm_ppf(1.0 - 1.0 / (n_eff * math.e))
        expected_max_z = (1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2
        sr0_daily = std_trials_daily * expected_max_z

    var_term = 1.0 - skewness * sr_daily + ((raw_kurtosis - 1.0) / 4.0) * (sr_daily ** 2)
    denom = math.sqrt(max(var_term, 1e-8) / max(1, n_obs_days - 1))
    return _norm_cdf((sr_daily - sr0_daily) / denom)


@dataclass
class DojoCampaignRecord:
    campaign_id: str
    blind_verified: bool
    equipped_net_exp_bps: float
    baseline_net_exp_bps: float
    equipped_max_dd: float
    baseline_max_dd: float


@dataclass
class TacticalGeneCard:
    card_id: str
    owner_pet: str
    slot: EquipSlot
    hypothesis: str
    factors: List[str]
    factor_families: List[str]
    enabled_regimes: List[str]
    pack_id: str
    trial_index: int
    val_ic_mean: float = 0.0
    val_dsr: float = 0.0
    max_zoo_corr: float = 0.0
    status: CardStatus = "DRAFT"
    reject_reason: Optional[str] = None
    position_scale: float = 1.0
    dojo_records: List[DojoCampaignRecord] = field(default_factory=list)
    negative_memory_note: Optional[str] = None


def _combo_signature(factors: Sequence[str], regimes: Sequence[str]) -> str:
    return f"F:{','.join(sorted(set(factors)))}|R:{','.join(sorted(set(regimes)))}"


_ISO_WEEK_RE = re.compile(r"^\d{4}-W(?:0[1-9]|[1-4]\d|5[0-3])$")


def is_intraday_trading_window(
    now_dt: Optional[datetime],
    *,
    is_trading_day: Optional[bool] = None,
) -> bool:
    if now_dt is None:
        return False
    trading = (now_dt.weekday() < 5) if is_trading_day is None else bool(is_trading_day)
    return bool(trading and (9, 15) <= (now_dt.hour, now_dt.minute) <= (15, 2))


class PetEvolutionLedger:
    """Enforces trial quotas, negative-memory dedup, Blind Dojo graduation, and live decay."""

    def __init__(self) -> None:
        self.cumulative_trials: Dict[str, int] = {k: 0 for k in PET_PERSONA_REGISTRY}
        self.weekly_trials: Dict[Tuple[str, str], int] = {}
        self.cards: Dict[str, TacticalGeneCard] = {}
        self.negative_memories: Dict[str, List[str]] = {k: [] for k in PET_PERSONA_REGISTRY}
        self.suspended_signatures: Dict[str, Set[str]] = {k: set() for k in PET_PERSONA_REGISTRY}

    def submit_hypothesis(
        self,
        card_id: str,
        owner_pet: str,
        iso_week: str,
        trigger_source: Literal["sentinel_2100", "post_dojo", "intraday"],
        hypothesis: str,
        factors: Sequence[str],
        factor_families: Sequence[str],
        enabled_regimes: Sequence[str],
        pack_id: str,
        slot: Optional[EquipSlot] = None,
        *,
        now_dt: Optional[datetime] = None,
        is_trading_day: Optional[bool] = None,
    ) -> TacticalGeneCard:
        if owner_pet not in PET_PERSONA_REGISTRY:
            raise KeyError(f"Unknown panel-v2 companion seat: {owner_pet!r}")
        if trigger_source not in ("sentinel_2100", "post_dojo", "intraday"):
            raise ValueError(f"Unsupported trigger_source: {trigger_source!r}")
        if trigger_source == "intraday" or is_intraday_trading_window(now_dt, is_trading_day=is_trading_day):
            raise PermissionError("Intraday factor mining is strictly forbidden; wait for 21:00 review.")
        iso_wk = str(iso_week or "").strip()
        if not _ISO_WEEK_RE.match(iso_wk):
            raise ValueError(f"Invalid ISO week format: {iso_week!r}")
        if len(hypothesis.strip()) == 0 or len(hypothesis) > 280:
            raise ValueError("Pet hypothesis must be 1..280 characters.")
        if len(factors) == 0 or len(factors) > 3:
            raise ValueError("Each pet tactical card allows at most 3 factors (anti-overfitting cap).")
        if len(enabled_regimes) == 0:
            raise ValueError("At least 1 Emotion v2.1 regime state must be specified.")

        sig = _combo_signature(factors, enabled_regimes)
        if sig in self.suspended_signatures[owner_pet]:
            raise ValueError(f"{owner_pet} negative memory blocked re-mining suspended combo: {sig}")

        spec = PET_PERSONA_REGISTRY[owner_pet]
        wk_key = (owner_pet, iso_wk)
        used_wk = self.weekly_trials.get(wk_key, 0)
        if used_wk >= spec.weekly_trial_cap:
            raise PermissionError(
                f"{owner_pet} exceeded weekly trial cap ({spec.weekly_trial_cap}/week in {iso_wk})."
            )

        forbidden_hit = set(factors) & spec.forbidden_factors
        if forbidden_hit:
            raise ValueError(f"{owner_pet} persona forbids factors: {sorted(forbidden_hit)}")
        outside_fam = set(factor_families) - spec.allowed_families
        if outside_fam:
            raise ValueError(f"{owner_pet} persona affinity excludes families: {sorted(outside_fam)}")

        self.weekly_trials[wk_key] = used_wk + 1
        self.cumulative_trials[owner_pet] += 1

        card = TacticalGeneCard(
            card_id=card_id,
            owner_pet=owner_pet,
            slot=slot or spec.preferred_slot,
            hypothesis=hypothesis.strip(),
            factors=list(factors),
            factor_families=list(factor_families),
            enabled_regimes=list(enabled_regimes),
            pack_id=pack_id,
            trial_index=self.cumulative_trials[owner_pet],
        )
        self.cards[card_id] = card
        return card

    def evaluate_fast_gate(
        self,
        card_id: str,
        ic_mean: float,
        icir_ann: float,
        ann_excess_return: float,
        observed_sr_ann: float,
        n_obs_days: int,
        skewness: float,
        raw_kurtosis: float,
        max_corr_with_equipped: float,
        min_abs_ic: float = 0.03,
        min_icir_ann: float = 0.50,
        min_dsr: float = 0.90,
        max_allowed_corr: float = 0.75,
    ) -> TacticalGeneCard:
        card = self.cards[card_id]
        dsr = compute_deflated_sharpe_ratio(
            observed_sr_ann=observed_sr_ann,
            n_obs_days=n_obs_days,
            n_trials=card.trial_index,
            skewness=skewness,
            raw_kurtosis=raw_kurtosis,
        )
        card.val_ic_mean = round(ic_mean, 5)
        card.val_dsr = round(dsr, 4)
        card.max_zoo_corr = round(max_corr_with_equipped, 4)

        reasons: List[str] = []
        if max_corr_with_equipped >= max_allowed_corr:
            reasons.append(f"与既有装备卡高度共线(|corr|={max_corr_with_equipped:.2f}>={max_allowed_corr})")
        if abs(ic_mean) < min_abs_ic:
            reasons.append(f"截面|RankIC|不足({abs(ic_mean):.4f}<{min_abs_ic})")
        if abs(icir_ann) < min_icir_ann:
            reasons.append(f"年化|ICIR|不足({abs(icir_ann):.2f}<{min_icir_ann})")
        if ann_excess_return <= 0.0:
            reasons.append(f"扣费后Top组多头超额为负({ann_excess_return:.2%})")
        if dsr < min_dsr:
            reasons.append(f"累计第{card.trial_index}次试错缩水夏普未过关(DSR={dsr:.2f}<{min_dsr})")

        card.status = "REJECTED_FAST" if reasons else "DOJO_CANDIDATE"
        card.reject_reason = "；".join(reasons) if reasons else None
        return card

    def record_dojo_exam(
        self,
        card_id: str,
        campaigns: Sequence[DojoCampaignRecord],
        min_campaigns: int = 3,
    ) -> TacticalGeneCard:
        card = self.cards[card_id]
        if card.status != "DOJO_CANDIDATE":
            raise RuntimeError(f"Card {card_id} must be DOJO_CANDIDATE before Dojo exam (got {card.status}).")
        if len(campaigns) < min_campaigns:
            raise ValueError(f"At least {min_campaigns} Blind Dojo campaigns required.")
        if any(not c.blind_verified for c in campaigns):
            raise ValueError("All Dojo graduation campaigns must enforce blind PIT anti-lookahead.")

        card.dojo_records = list(campaigns)
        avg_eq_exp = sum(c.equipped_net_exp_bps for c in campaigns) / len(campaigns)
        avg_base_exp = sum(c.baseline_net_exp_bps for c in campaigns) / len(campaigns)
        worst_eq_dd = min(c.equipped_max_dd for c in campaigns)
        worst_base_dd = min(c.baseline_max_dd for c in campaigns)

        if avg_eq_exp > avg_base_exp and worst_eq_dd >= worst_base_dd:
            card.status = "AWAITING_HUMAN_APPROVAL"
            card.reject_reason = None
        else:
            card.status = "DOJO_FAILED"
            card.reject_reason = (
                f"盲测道场未跑赢基线(净期望 {avg_eq_exp:.1f} vs {avg_base_exp:.1f} bps, "
                f"最大回撤 {worst_eq_dd:.1%} vs {worst_base_dd:.1%})"
            )
        return card

    def approve_for_live(self, card_id: str, human_approved: bool) -> TacticalGeneCard:
        card = self.cards[card_id]
        if card.status != "AWAITING_HUMAN_APPROVAL":
            raise PermissionError(
                f"Cannot equip card {card_id} in state {card.status}; Blind Dojo graduation mandatory."
            )
        if not human_approved:
            card.status = "DOJO_FAILED"
            card.reject_reason = "主人驳回实盘挂载"
            return card

        spec = PET_PERSONA_REGISTRY[card.owner_pet]
        active_cnt = sum(
            1 for c in self.cards.values()
            if c.owner_pet == card.owner_pet and c.status in ("EQUIPPED_LIVE", "WATCH")
        )
        if active_cnt >= spec.max_equipped_cards:
            raise ValueError(
                f"{card.owner_pet} already has {active_cnt}/{spec.max_equipped_cards} active live cards."
            )

        card.status = "EQUIPPED_LIVE"
        card.position_scale = 1.0
        return card

    def update_live_health(
        self,
        card_id: str,
        rolling_60d_ic: float,
        consecutive_regime_stops: int,
        shadow_recovery_days_failed: int = 0,
    ) -> TacticalGeneCard:
        """Auto-throttle or retire zombie cards when live 60d rolling IC decays."""
        card = self.cards[card_id]
        if card.status not in ("EQUIPPED_LIVE", "WATCH", "SUSPENDED"):
            return card

        val_abs = abs(card.val_ic_mean)
        signed_live_ic = rolling_60d_ic if card.val_ic_mean >= 0 else -rolling_60d_ic

        if card.status in ("EQUIPPED_LIVE", "WATCH"):
            if signed_live_ic <= 0.0 or consecutive_regime_stops >= 3:
                card.status = "SUSPENDED"
                card.position_scale = 0.0
                note = (
                    f"[{card.card_id}] 已失效摘牌({' + '.join(card.factors)}): "
                    f"近60日IC跌至{rolling_60d_ic:+.4f}, 同环境连损{consecutive_regime_stops}次，禁止重复挖掘。"
                )
                card.negative_memory_note = note
                self.negative_memories[card.owner_pet].append(note)
                self.suspended_signatures[card.owner_pet].add(
                    _combo_signature(card.factors, card.enabled_regimes)
                )
            elif signed_live_ic < 0.5 * val_abs or consecutive_regime_stops >= 2:
                card.status = "WATCH"
                card.position_scale = 0.5
            else:
                card.status = "EQUIPPED_LIVE"
                card.position_scale = 1.0
        elif card.status == "SUSPENDED" and shadow_recovery_days_failed >= 40:
            card.status = "RETIRED"

        return card
