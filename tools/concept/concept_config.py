# -*- coding: utf-8 -*-
"""tools/concept/concept_config.py · 概念追踪外置配置与枚举契约唯一加载器。

设计目标：
1. 将原散落在 md_parse.py / backend.py / concept_health.py / concept_to_custom.py 的硬编码映射
   统一收口至用户数据区 JSON（默认 `<WorkspaceDir>/夏天-activity/概念追踪/_data/concept_config.json`，
   可选覆盖 `<DataDir>/panel_v2/concept/concept_config.json`），升级 BattlePanel.exe 绝不覆盖用户新增映射。
2. 修复历史串码冲突：`光通信CPO -> 886033.TI`（共封装光学(CPO)），`薄膜铌酸锂TFLN -> 886084.TI`（光纤概念）。
3. 统一生命周期状态机枚举、核心标的角色/含金量枚举、催化信源级别与预测核销枚举。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Mapping

from tools.concept.concept_consts import (
    DEFAULT_CUSTOM_ALLOW_NAMES,
    DEFAULT_NAME_CODE_ALIASES,
    DEFAULT_SLUG_SECTOR_MAP,
    DEFAULT_WATCH_SLUG_ALIASES,
    EVENT_FOLD_LEVELS,
    EVENT_HARD_LEVELS,
    EVENT_HARD_SOURCE_TIERS,
    EVENT_IMPACT_DOMAINS,
    EVENT_NODE_TYPES,
    PREDICTION_VERDICT_ENUMS,
    PROVENANCE_TIER_ENUMS,
    STAGE_ENUMS,
    STAGE_HEAT_MAP,
    STOCK_PURITY_ENUMS,
    STOCK_ROLE_ENUMS,
)

CONFIG_FILENAME = "concept_config.json"

_PAREN_TAIL_RE = re.compile(r"[（(].*$")
_NON_SLUG_CHARS_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")


def default_config_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "note": "概念追踪用户数据区外置配置（BattlePanel 升级不覆盖本文件；新增概念或别名请在此维护）",
        "slug_sector_map": dict(DEFAULT_SLUG_SECTOR_MAP),
        "name_code_aliases": dict(DEFAULT_NAME_CODE_ALIASES),
        "custom_sector_allow_names": list(DEFAULT_CUSTOM_ALLOW_NAMES),
        "watch_slug_aliases": dict(DEFAULT_WATCH_SLUG_ALIASES),
    }


def resolve_default_workspace() -> Path:
    if raw := os.environ.get("PANEL_V2_WS"):
        return Path(raw).expanduser().resolve()
    here = Path(__file__).resolve()
    panel_dir = here.parents[2]
    return panel_dir.parents[1] if len(panel_dir.parents) >= 2 else panel_dir.parent


def resolve_config_candidates(
    concept_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> list[Path]:
    ws = resolve_default_workspace()
    cdir = Path(concept_dir).expanduser().resolve() if concept_dir else (ws / "夏天-activity" / "概念追踪")
    ddir = (
        Path(data_dir).expanduser().resolve()
        if data_dir
        else (Path(os.environ["PANEL_V2_DATA_DIR"]).expanduser().resolve() if os.environ.get("PANEL_V2_DATA_DIR") else (ws / "data"))
    )
    out = [cdir / "_data" / CONFIG_FILENAME]
    alt = ddir / "panel_v2" / "concept" / CONFIG_FILENAME
    if alt not in out:
        out.append(alt)
    return out


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def load_concept_config(
    concept_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    """合并内置默认配置与外部用户 JSON（用户配置优先级更高）。"""
    slug_sector_map = dict(DEFAULT_SLUG_SECTOR_MAP)
    name_code_aliases = dict(DEFAULT_NAME_CODE_ALIASES)
    custom_allow: list[str] = list(DEFAULT_CUSTOM_ALLOW_NAMES)
    watch_aliases = dict(DEFAULT_WATCH_SLUG_ALIASES)
    loaded_from: list[str] = []

    # 先读 concept_dir/_data/concept_config.json，再读 data_dir/panel_v2/concept/concept_config.json
    for cand in resolve_config_candidates(concept_dir=concept_dir, data_dir=data_dir):
        doc = _read_json_dict(cand)
        if not doc:
            continue
        loaded_from.append(cand.as_posix())
        if isinstance(ssm := doc.get("slug_sector_map"), Mapping):
            for k, v in ssm.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs:
                    slug_sector_map[ks] = vs
        if isinstance(nca := doc.get("name_code_aliases"), Mapping):
            for k, v in nca.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs:
                    name_code_aliases[ks] = vs
        if isinstance(can := doc.get("custom_sector_allow_names"), list):
            cleaned = [str(x).strip() for x in can if str(x or "").strip()]
            if cleaned:
                custom_allow = list(dict.fromkeys(cleaned))
        if isinstance(wsa := doc.get("watch_slug_aliases"), Mapping):
            for k, v in wsa.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs:
                    watch_aliases[ks] = vs

    return {
        "schema_version": 1,
        "loaded_from": loaded_from,
        "slug_sector_map": slug_sector_map,
        "name_code_aliases": name_code_aliases,
        "custom_sector_allow_names": custom_allow,
        "watch_slug_aliases": watch_aliases,
    }


def watch_base_title(raw_title: str) -> str:
    """剥离观察池『方向』列括号内的历史演变记录，保留稳定主标题。"""
    cleaned = re.sub(r"\*\*", "", str(raw_title or "")).strip()
    base = _PAREN_TAIL_RE.sub("", cleaned).strip()
    return base or cleaned


def watch_slug_of(raw_title: str, watch_slug_aliases: Mapping[str, str] | None = None) -> str:
    """从观察池行标题推导稳定 slug（不受括号演变史修改影响）。"""
    base = watch_base_title(raw_title)
    norm_cn = _NON_SLUG_CHARS_RE.sub("", base)
    aliases = DEFAULT_WATCH_SLUG_ALIASES if watch_slug_aliases is None else watch_slug_aliases
    if norm_cn in aliases:
        return str(aliases[norm_cn])
    return norm_cn or "watch_unknown"
