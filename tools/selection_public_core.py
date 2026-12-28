# -*- coding: utf-8 -*-
"""tools/selection_public_core.py · 公用版经典规则选股核心公式（单一真相源转发 app.shared.selection_public_math）。"""
from __future__ import annotations

from app.shared import selection_public_math as _M
from app.shared.selection_public_math import *  # noqa: F401,F403

globals().update({k: v for k, v in vars(_M).items() if not k.startswith("__")})
