# -*- coding: utf-8 -*-
"""fupan_v3 · A 股日复盘 v3 模块化确定性引擎（已中立化收口至 panel-v2/tools/fupan_v3，单文件 <=450L）。"""
from __future__ import annotations

__version__ = "3.0.0"

from .config import (
    BRIEF_MAX_BYTES,
    CANDIDATES_MAX_BYTES,
    FORBIDDEN_RISK_KEYS,
    FupanConfig,
    PostcloseConfig,
    _code6,
    _dash,
    _fmt_num,
    _fmt_pct,
    _norm_date8,
    _read_json,
    _ro_connect,
    _trim_utf8,
    _v3_cn,
)

__all__ = [
    "__version__",
    "BRIEF_MAX_BYTES",
    "CANDIDATES_MAX_BYTES",
    "FORBIDDEN_RISK_KEYS",
    "FupanConfig",
    "PostcloseConfig",
    "_code6",
    "_dash",
    "_fmt_num",
    "_fmt_pct",
    "_norm_date8",
    "_read_json",
    "_ro_connect",
    "_trim_utf8",
    "_v3_cn",
]
