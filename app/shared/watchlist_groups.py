# -*- coding: utf-8 -*-
"""自选池独立非互斥分组纯逻辑（持仓 / 自选 / 自建分组 / 每日选股均独立共存，零 IO）。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

HOLDINGS_GROUP_ID = "stock_holdings"
DEFAULT_STOCK_GROUP_ID = "stock_default"
DEFAULT_SECTOR_GROUP_ID = "sector_default"
_MMDD_RE = re.compile(r"^(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])$")


def is_mmdd_name(name: Any) -> bool:
    return bool(_MMDD_RE.fullmatch(str(name or "").strip()))


def is_mmdd_group(grp: Optional[Dict[str, Any]], gid: str = "") -> bool:
    if isinstance(grp, dict):
        if str(grp.get("kind") or "stock") != "stock":
            return False
        if is_mmdd_name(grp.get("name")):
            return True
    g = str(gid or (grp.get("id") if isinstance(grp, dict) else "") or "").strip()
    return g.startswith("sel_") and len(g) == 8 and is_mmdd_name(g[4:])


def group_category(gid: str, gmap: Dict[str, Dict[str, Any]], kind: str = "stock") -> str:
    g = str(gid or "").strip()
    grp = gmap.get(g) if isinstance(gmap, dict) else None
    if str((grp or {}).get("kind") or kind or "stock") == "sector":
        return "sector"
    if g == HOLDINGS_GROUP_ID:
        return "holdings"
    if g == DEFAULT_STOCK_GROUP_ID:
        return "default"
    return "mmdd" if is_mmdd_group(grp, g) else "custom"


def _dedupe(seq: Sequence[Any]) -> List[str]:
    return list(dict.fromkeys(s for x in seq if (s := str(x or "").strip())))


def _drop_watchlist(cur: Sequence[str], gmap: Dict[str, Dict[str, Any]]) -> List[str]:
    return [g for g in cur if g != DEFAULT_STOCK_GROUP_ID and group_category(g, gmap, "stock") != "custom"]


def item_groups(
    item: Dict[str, Any], valid_gids: Optional[Sequence[str]] = None,
    legacy_holdings_ids: Optional[Set[str]] = None,
) -> List[str]:
    kind = str(item.get("kind") or "stock")
    if kind not in ("stock", "sector"):
        kind = "stock"
    raw_groups = item.get("groups")
    raw_list = [s for x in raw_groups if (s := str(x or "").strip())] if isinstance(raw_groups, list) and raw_groups else []
    single = str(item.get("group") or "").strip()
    if single and single not in raw_list:
        raw_list = [single] + raw_list if not raw_list else raw_list + [single]
    if legacy_holdings_ids:
        raw_list = [HOLDINGS_GROUP_ID if g in legacy_holdings_ids else g for g in raw_list]
    deduped = _dedupe(raw_list)
    if valid_gids is not None:
        valid_set = {str(v) for v in valid_gids}
        deduped = [g for g in deduped if g in valid_set]
    return deduped or [DEFAULT_SECTOR_GROUP_ID if kind == "sector" else DEFAULT_STOCK_GROUP_ID]


def sync_item_groups(item: Dict[str, Any], groups_list: Sequence[str], primary: Optional[str] = None) -> List[str]:
    deduped = _dedupe(groups_list) or [
        DEFAULT_SECTOR_GROUP_ID if str(item.get("kind") or "stock") == "sector" else DEFAULT_STOCK_GROUP_ID
    ]
    item["groups"] = deduped
    cur_g = str(item.get("group") or "").strip()
    item["group"] = primary if (primary and primary in deduped) else (cur_g if cur_g in deduped else deduped[0])
    return deduped


def item_in_group(item: Dict[str, Any], gid: str, gmap: Dict[str, Dict[str, Any]]) -> bool:
    target = str(gid or "").strip()
    if not target:
        return False
    if target == DEFAULT_STOCK_GROUP_ID and str(item.get("kind") or "stock") != "stock":
        return False
    return target in item_groups(item)


def has_holdings(item: Dict[str, Any], hold_gids: Optional[Set[str]] = None) -> bool:
    targets = hold_gids if hold_gids is not None else {HOLDINGS_GROUP_ID}
    return bool(set(item_groups(item)) & targets)


def add_group_membership(
    cur_groups: Sequence[str], target_gid: str, gmap: Dict[str, Dict[str, Any]], kind: str = "stock",
) -> Tuple[List[str], bool, bool]:
    cur, tgt = _dedupe(cur_groups), str(target_gid or "").strip()
    if not tgt:
        return cur, False, False
    if kind == "sector" or group_category(tgt, gmap, kind) == "sector":
        return [tgt], (cur != [tgt]), False
    if tgt in cur:
        return cur, False, False
    return _dedupe([*cur, tgt]), True, False


def move_group_membership(
    cur_groups: Sequence[str], target_gid: str, gmap: Dict[str, Dict[str, Any]],
    kind: str = "stock", from_gid: str = "",
) -> List[str]:
    cur, tgt, src = _dedupe(cur_groups), str(target_gid or "").strip(), str(from_gid or "").strip()
    if not tgt:
        return cur
    if kind == "sector" or group_category(tgt, gmap, kind) == "sector":
        return [tgt]
    base = [g for g in cur if g != src] if (src and src != "__all__" and src != tgt and src in cur) else cur
    return _dedupe([*base, tgt])


def remove_group_membership(
    cur_groups: Sequence[str], target_gid: str, gmap: Dict[str, Dict[str, Any]], kind: str = "stock",
) -> List[str]:
    _ = (gmap, kind)
    tgt = str(target_gid or "").strip()
    if not tgt:
        return []
    return [g for g in _dedupe(cur_groups) if g != tgt]
