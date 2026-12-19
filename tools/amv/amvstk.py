# -*- coding: utf-8 -*-
"""AMVSTK 个股递推（明文套件 2026-09-21）。

口径见 docs/modules/investment-realtime-architecture.md §6.2。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence

ALGO_VERSION = "amvstk-20260921"
DD = 2.0 ** (-1.0 / 10.0)
POWER = 1.15
YI = 1e8


@dataclass(frozen=True)
class AmvBar:
    date: str
    active_mv: float
    ma10: Optional[float]
    bbi: Optional[float]
    delta_mv: Optional[float]
    active_pct: float
    free_mv: float
    prev_base: Optional[float]
    aa: float

    @property
    def active_mv_yi(self) -> float:
        return self.active_mv / YI


def _sma(values: Sequence[float], end: int, window: int) -> Optional[float]:
    start = end - window + 1
    if start < 0:
        return None
    return sum(values[start : end + 1]) / window


def _bbi(active_mvs: Sequence[float], end: int) -> Optional[float]:
    parts = [_sma(active_mvs, end, w) for w in (3, 6, 12, 24)]
    if any(p is None for p in parts):
        return None
    return sum(parts) / 4.0  # type: ignore[arg-type]


def compute_series(
    dates: Sequence[str],
    closes: Sequence[float],
    amounts: Sequence[float],
    free_float: float,
) -> List[AmvBar]:
    n = len(dates)
    if not (n == len(closes) == len(amounts)):
        raise ValueError("dates/closes/amounts 长度须一致")
    if free_float is None or free_float <= 0:
        return []

    out: List[AmvBar] = []
    aa_prev: Optional[float] = None
    active_mvs: List[float] = []

    for i in range(n):
        c = float(closes[i])
        amt = float(amounts[i])
        if c <= 0 or amt < 0:
            continue
        mv = c * float(free_float)
        if mv <= 0:
            continue

        uu = 1.0 - math.exp(-amt / mv)
        aa = uu if aa_prev is None else uu + DD * (1.0 - uu) * aa_prev
        aa = max(0.0, min(1.0, aa))

        factor = aa ** POWER
        active_mv = mv * factor
        prev_base = None if not out else out[-1].active_mv
        active_mvs.append(active_mv)
        idx = len(active_mvs) - 1
        out.append(
            AmvBar(
                date=str(dates[i]),
                active_mv=active_mv,
                ma10=_sma(active_mvs, idx, 10),
                bbi=_bbi(active_mvs, idx),
                delta_mv=None if prev_base is None else active_mv - prev_base,
                active_pct=factor * 100.0,
                free_mv=mv,
                prev_base=prev_base,
                aa=aa,
            )
        )
        aa_prev = aa
    return out
