# -*- coding: utf-8 -*-
"""panel-v2 Quantitative Factor Workbench V1.9 — API Request Schemas (`schemas.py`, <= 200 lines)."""
from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

from app.shared.plugin_kit import load_sibling_module as _load_sibling

_reg = _load_sibling(__file__, __package__ or "", "factor", "factor_registry")
EMOTION_V2_REGIMES = _reg.EMOTION_V2_REGIMES

StyleSliceLiteral = Literal["all", "dividend", "whitehorse", "growth", "hotmoney"]
StyleNormLiteral = Literal["size_neutral", "raw_share"]
RoleLiteral = Literal["score", "filter", "veto"]
TightnessLiteral = Literal["loose", "standard", "strict"]


class EvalFastReq(BaseModel):
    factors: List[str] = Field(..., min_length=1, max_length=5)
    horizon_days: Literal[5, 10, 20] = 5
    neutralize_mode: Literal["default", "none", "size_only", "ind_and_size"] = "default"
    combine_mode: Literal["equal", "rank_average", "icir_weighted", "custom"] = "equal"
    custom_weights: Optional[Dict[str, float]] = None
    enabled_regimes: List[str] = Field(default_factory=lambda: list(EMOTION_V2_REGIMES))
    selected_gates: List[str] = Field(default_factory=list)
    selected_exits: List[str] = Field(default_factory=list, max_length=4)
    factor_roles: Dict[str, RoleLiteral] = Field(default_factory=dict)
    mainline_only: bool = False
    style_slice: StyleSliceLiteral = "all"
    style_norm: StyleNormLiteral = "size_neutral"
    owner_pet: Optional[str] = None
    slot: Optional[Literal["pool_filter", "wake_trigger", "size_multiplier", "risk_veto"]] = None
    recipe_mode: Literal["standard", "fast_stir", "slow_stew", "weather_special", "strategy_reaction"] = "standard"
    tightness: TightnessLiteral = "standard"
    base_strategy_id: str = ""
    custom_signals_text: str = Field(default="", max_length=40000)
    asof: str = ""


class ReactReq(BaseModel):
    base_strategy_id: str = Field(..., min_length=1, max_length=96)
    factors: List[str] = Field(default_factory=list, max_length=5)
    factor_roles: Dict[str, RoleLiteral] = Field(default_factory=dict)
    selected_gates: List[str] = Field(default_factory=list)
    selected_exits: List[str] = Field(default_factory=list, max_length=4)
    custom_signals_text: str = Field(default="", max_length=40000)
    horizon_days: Literal[5, 10, 20] = 20
    tightness: TightnessLiteral = "standard"
    mainline_only: bool = False
    style_slice: StyleSliceLiteral = "all"
    style_norm: StyleNormLiteral = "size_neutral"
    asof: str = ""


class DeepVerifyReq(BaseModel):
    base_strategy_id: str = Field(default="", max_length=96)
    factors: List[str] = Field(default_factory=list, max_length=5)
    factor_roles: Dict[str, RoleLiteral] = Field(default_factory=dict)
    selected_gates: List[str] = Field(default_factory=list)
    selected_exits: List[str] = Field(default_factory=list, max_length=4)
    enabled_regimes: List[str] = Field(default_factory=lambda: list(EMOTION_V2_REGIMES))
    custom_signals_text: str = Field(default="", max_length=40000)
    horizon_days: Literal[5, 10, 20] = 10
    tightness: TightnessLiteral = "standard"
    mainline_only: bool = False
    style_slice: StyleSliceLiteral = "all"
    style_norm: StyleNormLiteral = "size_neutral"
    asof: str = ""


class ArenaReq(BaseModel):
    strategy_source: Literal["basket", "builtin_peer", "custom_signals"] = "basket"
    factors: List[str] = Field(default_factory=list, max_length=5)
    factor_roles: Dict[str, RoleLiteral] = Field(default_factory=dict)
    base_strategy_id: str = Field(default="", max_length=96)
    selected_gates: List[str] = Field(default_factory=list)
    selected_exits: List[str] = Field(default_factory=list, max_length=4)
    builtin_peer_id: str = "peer_b2"
    custom_signals_text: str = Field(default="", max_length=40000)
    peer_benchmark_id: str = "peer_b2"
    horizon_days: Literal[5, 10, 20] = 5
    mainline_only: bool = False
    style_slice: StyleSliceLiteral = "all"
    style_norm: StyleNormLiteral = "size_neutral"
    asof: str = ""


class CreateFpackReq(EvalFastReq):
    factors: List[str] = Field(default_factory=list, max_length=5)


class ProposePetCardReq(EvalFastReq):
    owner_pet: str
    hypothesis: str = Field(..., min_length=1, max_length=280)
    trigger_source: Literal["sentinel_2100", "post_dojo", "intraday"] = "post_dojo"


class ApprovePetCardReq(BaseModel):
    approved: bool = True
