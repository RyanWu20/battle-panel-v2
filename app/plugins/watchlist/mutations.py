# -*- coding: utf-8 -*-
"""watchlist 读写查询：groups / state / add / remove / move / reorder / group*。"""
from __future__ import annotations

import contextlib, uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple
from fastapi import HTTPException

from app.shared.plugin_kit import load_sibling_module
from app.shared.watchlist_groups import (
    DEFAULT_STOCK_GROUP_ID, HOLDINGS_GROUP_ID, add_group_membership, group_category,
    is_mmdd_group, is_mmdd_name, item_groups, item_in_group, move_group_membership,
    remove_group_membership, sync_item_groups,
)

_store = load_sibling_module(__file__, __package__ or "", "watchlist", "store")
WATCH_GROUP_DEFAULT = _store.WATCH_GROUP_DEFAULT
LOCKED_GROUP_IDS = frozenset({*WATCH_GROUP_DEFAULT.values(), _store.WATCH_GROUP_HOLDINGS_ID})
MMDD_KEEP, MMDD_CUTOFF_HOUR = 3, 9


def _req(cond: Any, detail: str, status: int = 422) -> None:
    if not cond:
        raise HTTPException(status_code=status, detail=detail)
def _now_dt(owner: Any = None, ctx: Any = None) -> datetime:
    return _store._sim_now(ctx) if _store._is_sim_replay(ctx) else (fn() if (owner is not None and callable(fn := getattr(owner, "_now_dt", None))) else datetime.now())
@contextlib.contextmanager
def _panel_file_lock(ctx: Any) -> Iterator[None]:
    if not callable(fn := getattr(ctx, "panel_lock", None)):
        yield
        return
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(fn(_store.PANEL))
        except HTTPException:
            raise
        except PermissionError as exc:
            if "SimReadOnly" in str(exc):
                raise HTTPException(status_code=503, detail=f"watchlist 写入失败：{exc}") from None
            raise HTTPException(status_code=500, detail=f"watchlist 未在 data.write 声明：{exc}") from None
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=503, detail=f"watchlist 文件锁获取失败：{exc}") from None
        yield


@contextlib.contextmanager
def _edit_doc(ctx: Any) -> Iterator[Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]]:
    with _store._WATCH_LOCK, _panel_file_lock(ctx):
        doc = _store._read_doc_for_write(ctx)
        yield doc, _store._groups_of(doc), _store._items_of(doc)


def _group_codes_ordered(items: Sequence[Dict[str, Any]], gid: str, gmap: Dict[str, Dict[str, Any]]) -> List[str]:
    grp = gmap.get(gid) or {}
    members = [it["code"] for it in items if it.get("kind") == grp.get("kind") and item_in_group(it, gid, gmap)]
    if not isinstance(raw_ord := grp.get("item_order"), list) or not raw_ord:
        return members
    mset = set(members)
    head = list(dict.fromkeys(str(c).strip() for c in raw_ord if str(c).strip() in mset))
    hset = set(head)
    return head + [c for c in members if c not in hset]


def _validate_custom_group_name(name: str, kind: str, groups: Sequence[Dict[str, Any]], *, is_rename: bool = False, exclude_gid: str = "") -> None:
    _req(name, "分组名不能为空")
    if kind == "stock":
        _req(name != _store.WATCH_GROUP_HOLDINGS_NAME, "「持仓」为系统保留分组名，不可新建或改名")
        _req(name != "全部", "「全部」为总览保留名，不可新建或改名")
        _req(not (len(name) == 4 and name.isdigit()), "4位数字名称保留给每日选股（MMDD），请使用其它分组名")
    if is_rename:
        _req(not any(g["kind"] == kind and g["id"] != exclude_gid and str(g.get("name") or "").strip() == name for g in groups), f"已存在同名分组：{name}")
def _code_matches(item_code: str, raw_code: str) -> bool:
    ic, rc = str(item_code or "").strip().upper(), str(raw_code or "").strip().upper()
    return bool(ic and rc) and ((ic == rc or ("." not in ic and ic == rc.split(".", 1)[0])) if "." in rc else (ic == rc or ic.split(".", 1)[0] == rc))
def _find_item(items: Sequence[Dict[str, Any]], raw_code: str) -> Optional[Dict[str, Any]]:
    rc = str(raw_code or "").strip().upper()
    return next((x for x in items if str(x.get("code") or "").strip().upper() == rc), None) or next((x for x in items if _code_matches(str(x.get("code") or ""), rc)), None)
_is_mmdd = lambda g: is_mmdd_group(g)  # noqa: E731
def _mmdd_sorted(groups: Sequence[Dict[str, Any]], ref: Optional[datetime] = None, owner: Any = None) -> List[Dict[str, Any]]:
    cur = ref or _now_dt(owner)
    def _key(g: Dict[str, Any]) -> Tuple[int, str]:
        nm = str(g.get("name") or "")
        diff = (int(nm[:2]) if len(nm) >= 2 and nm[:2].isdigit() else cur.month) - cur.month
        return (cur.year - 1 if diff > 6 else (cur.year + 1 if diff < -6 else cur.year), nm)
    return sorted([g for g in groups if _is_mmdd(g)], key=_key, reverse=True)
def _tc_call(tc: Any, name: str, *args: Any) -> Any:
    if callable(fn := getattr(tc, name, None)):
        with contextlib.suppress(Exception):
            return fn(*args)
    return None
def _resolve_selection_mmdd(ctx: Any, now: datetime) -> str:
    tc = getattr(ctx, "trade_clock", None)
    if is_mmdd_name(val := str(_tc_call(tc, "selection_mmdd", now) or "").strip()):
        return val
    d, td = now.date(), _tc_call(tc, "is_trading_day", now.date())
    is_td = True if td is None else bool(td)
    if is_td and now.hour >= MMDD_CUTOFF_HOUR:
        return now.strftime("%m%d")
    if hasattr(dt := _tc_call(tc, "prev_trading_date" if is_td else "latest_trading_date", d), "strftime"):
        return dt.strftime("%m%d")
    cur = d - timedelta(days=1)
    while cur.weekday() >= 5:
        cur -= timedelta(days=1)
    return cur.strftime("%m%d")
def _prune_mmdd(groups: List[Dict[str, Any]], items: List[Dict[str, Any]], ref: Optional[datetime] = None, owner: Any = None) -> List[str]:
    if not (drop := _mmdd_sorted(groups, ref=ref, owner=owner)[MMDD_KEEP:]):
        return []
    drop_ids = {str(g.get("id")) for g in drop}
    groups[:] = [g for g in groups if str(g.get("id")) not in drop_ids]
    kept: List[Dict[str, Any]] = []
    for it in items:
        if gs := [g for g in item_groups(it) if g not in drop_ids]:
            sync_item_groups(it, gs)
            kept.append(it)
    items[:] = kept
    return [str(g.get("name")) for g in drop]

build_groups = lambda ctx: {"ok": True, "groups": _store._groups_of(_store._read_doc_lenient(ctx))}  # noqa: E731

def build_state(ctx: Any, kind: str = "stock", code: str = "", owner: Any = None) -> Dict[str, Any]:
    k, raw = ("sector" if str(kind or "").strip().lower() == "sector" else "stock"), str(code or "").strip()
    norm = raw.upper() if k == "sector" else (_store._to_ts_code(raw, ctx=ctx) or raw)
    doc = _store._read_doc_lenient(ctx)
    groups = _store._groups_of(doc)
    gmap, mmdd_name = {g["id"]: g for g in groups}, _resolve_selection_mmdd(ctx, _now_dt(owner, ctx=ctx))
    mmdd_hit = next((g for g in groups if _is_mmdd(g) and str(g.get("name")) == mmdd_name), None)
    mmdd_gid = str(mmdd_hit["id"]) if mmdd_hit else ("sel_" + mmdd_name)
    hit = next((it for it in _store._items_of(doc) if norm and it["kind"] == k and (it["code"] == norm or it["code"].upper() == norm.upper())), None)
    watched, matched, is_stk = (hit is not None), (item_groups(hit, valid_gids=list(gmap)) if hit else []), (k == "stock")
    return {
        "ok": True, "kind": k, "code": norm, "watched": watched, "groups": matched,
        "in_holdings": is_stk and (HOLDINGS_GROUP_ID in matched),
        "in_watchlist": is_stk and (DEFAULT_STOCK_GROUP_ID in matched),
        "in_mmdd": is_stk and (mmdd_gid in matched), "mmdd_group": mmdd_gid, "mmdd_name": mmdd_name, "ts": _store._sim_now_str(ctx),
    }

def build_add(ctx: Any, body: Any, owner: Any = None) -> Dict[str, Any]:
    p = _store._body_dict(body)
    kind = p.get("kind") if p.get("kind") in ("stock", "sector") else "stock"
    code = _store._to_ts_code(p.get("code"), ctx=ctx) if kind == "stock" else str(p.get("code") or "").strip().upper()
    _req(code, f"非法 ts_code：{p.get('code')}" if kind == "stock" else "板块代码不能为空")
    name, auto = _store._name_or_lookup(ctx, code, p.get("name")), bool(p.get("autoMmdd")) and kind == "stock"
    want_group = "" if auto else str(p.get("group") or "").strip()
    with _edit_doc(ctx) as (doc, groups, items):
        gmap, created_group, pruned = {g["id"]: g for g in groups}, "", []
        if want_group:
            _req(want_group in gmap, f"未知分组：{want_group}")
            _req(gmap[want_group]["kind"] == kind, f"分组类型不匹配：{want_group} 是 {gmap[want_group]['kind']} 组，不能放 {kind}")
        if auto:
            now = _now_dt(owner, ctx=ctx)
            mmdd = _resolve_selection_mmdd(ctx, now)
            hit_g = next((g for g in _mmdd_sorted(groups, ref=now, owner=owner) if str(g.get("name")) == mmdd), None)
            gid = str(hit_g["id"]) if hit_g else ("sel_" + mmdd)
            if not hit_g and gid not in gmap:
                grp = {"id": gid, "name": mmdd, "kind": "stock", "order": max((g.get("order", 0) for g in groups if g.get("kind") == "stock"), default=-1) + 1}
                groups.append(grp)
                gmap[gid] = grp
                created_group, pruned = mmdd, _prune_mmdd(groups, items, ref=now, owner=owner)
        else:
            gid = want_group or WATCH_GROUP_DEFAULT[kind]
        if hit := next((x for x in items if x["code"] == code), None):
            if name:
                hit["name"] = name
            prev_gs = item_groups(hit, valid_gids=list(gmap))
            nxt_gs, added_new, _ = add_group_membership(prev_gs, gid, gmap, kind=kind)
            sync_item_groups(hit, nxt_gs, primary=gid if gid in nxt_gs else None)
            if added_new and isinstance(gord := (gmap.get(gid) or {}).get("item_order"), list) and code not in gord:
                gord.insert(0, code)
            action = "exists"
        else:
            items.append({"kind": kind, "code": code, "name": name or code, "added_at": _store._sim_now_str(ctx), "order": min((x.get("order", 0) for x in items), default=0) - 1, "group": gid, "groups": [gid]})
            if isinstance(gord := (gmap.get(gid) or {}).get("item_order"), list) and code not in gord:
                gord.insert(0, code)
            action = "added"
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "action": action, "kind": kind, "code": code, "group": gid, "total": len(items), "group_name": str((gmap.get(gid) or {}).get("name") or ""), "created_group": created_group, "pruned": pruned}

def build_remove(ctx: Any, body: Any) -> Dict[str, Any]:
    p = _store._body_dict(body)
    raw_code, target_group = str(p.get("code") or "").strip(), str(p.get("group") or "").strip()
    _req(raw_code, "code 不能为空")
    g_code = str(g["code"]) if (g := _store._resolve_global_index(raw_code, ctx=ctx)) and g.get("code") else ""
    with _edit_doc(ctx) as (doc, groups, items):
        gmap, kept, removed = {grp["id"]: grp for grp in groups}, [], 0
        for x in items:
            if not (_code_matches(x["code"], raw_code) or (g_code and _code_matches(x["code"], g_code))):
                kept.append(x)
            elif not target_group:
                removed += 1
            else:
                cur_gs = item_groups(x, valid_gids=list(gmap))
                nxt_gs = remove_group_membership(cur_gs, target_group, gmap, kind=str(x.get("kind") or "stock"))
                removed += int(nxt_gs != cur_gs)
                if nxt_gs:
                    sync_item_groups(x, nxt_gs)
                    kept.append(x)
        _store._save(ctx, doc, kept, groups)
        return {"ok": True, "removed": removed, "total": len(kept)}

def build_move(ctx: Any, body: Any) -> Dict[str, Any]:
    raw_code, gid, from_gid = (str(_store._body_dict(body).get(k) or "").strip() for k in ("code", "group", "from_group"))
    _req(raw_code and gid, "code 与 group 均不能为空")
    with _edit_doc(ctx) as (doc, groups, items):
        gmap = {g["id"]: g for g in groups}
        _req(gid in gmap, f"未知分组：{gid}")
        hit = _find_item(items, raw_code) or (_find_item(items, str(g["code"])) if (g := _store._resolve_global_index(raw_code, ctx=ctx)) and g.get("code") else None)
        _req(hit is not None, f"自选池无此条目：{raw_code}", status=404)
        _req(gmap[gid]["kind"] == hit["kind"], f"跨类型不可拖动：{hit['kind']} 条目不能移入 {gmap[gid]['kind']} 组")
        old = "" if from_gid == "__all__" else (from_gid or hit["group"])
        sync_item_groups(hit, move_group_membership(item_groups(hit, valid_gids=list(gmap)), gid, gmap, kind=str(hit["kind"]), from_gid=old), primary=gid)
        if old and old != gid and isinstance(old_ord := (gmap.get(old) or {}).get("item_order"), list):
            old_ord[:] = [c for c in old_ord if c != hit["code"]]
        if isinstance(tgt_ord := (gmap.get(gid) or {}).get("item_order"), list) and hit["code"] not in tgt_ord:
            tgt_ord.append(hit["code"])
        hit["order"] = max((x.get("order", 0) for x in items if item_in_group(x, gid, gmap) and x is not hit), default=-1) + 1
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "code": hit["code"], "from": old or hit["group"], "group": gid}

def _apply_rank(rows: Sequence[Dict[str, Any]], seq: List[str], key: str, pred: Any = None) -> None:
    rank, n = {v: i for i, v in enumerate(seq)}, len(seq)
    for row in rows:
        if pred is None or pred(row):
            row["order"] = rank.get(row[key], n + int(row.get("order") or 0))

def build_reorder(ctx: Any, body: Any) -> Dict[str, Any]:
    p = _store._body_dict(body)
    seq, want_group = [str(c).strip() for c in (p.get("codes") or []) if str(c).strip()], str(p.get("group") or "").strip()
    with _edit_doc(ctx) as (doc, groups, items):
        gmap = {g["id"]: g for g in groups}
        if want_group and want_group in gmap:
            for g in groups:
                if g["id"] != want_group:
                    g["item_order"] = _group_codes_ordered(items, g["id"], gmap)
            cur_codes = _group_codes_ordered(items, want_group, gmap)
            cset = set(cur_codes)
            head = list(dict.fromkeys(c for c in seq if c in cset))
            hset = set(head)
            gmap[want_group]["item_order"] = head + [c for c in cur_codes if c not in hset]
            _apply_rank(items, seq, "code", lambda it: item_in_group(it, want_group, gmap))
        else:
            _apply_rank(items, seq, "code", None if not want_group else (lambda it: item_in_group(it, want_group, gmap)))
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "total": len(items)}

def build_group_add(ctx: Any, body: Any) -> Dict[str, Any]:
    p = _store._body_dict(body)
    kind, name, want_id = (p.get("kind") if p.get("kind") in ("stock", "sector") else ""), str(p.get("name") or "").strip(), str(p.get("id") or "").strip()
    _req(kind, "kind 必须为 stock 或 sector")
    _req(name, "分组名不能为空")
    with _edit_doc(ctx) as (doc, groups, items):
        if (hit := next((g for g in groups if g["kind"] == kind and g["name"] == name), None)) and (not want_id or str(hit.get("id")) == want_id):
            return {"ok": True, "action": "exists", "group": hit}
        if want_id and (hit_id := next((g for g in groups if str(g.get("id")) == want_id), None)):
            return {"ok": True, "action": "exists", "group": hit_id}
        _validate_custom_group_name(name, kind, groups)
        grp = {"id": want_id or uuid.uuid4().hex[:8], "name": name, "kind": kind, "order": max((g.get("order", 0) for g in groups if g["kind"] == kind), default=-1) + 1}
        groups.append(grp)
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "action": "added", "group": grp}

def build_group_rename(ctx: Any, body: Any) -> Dict[str, Any]:
    gid, name = str((p := _store._body_dict(body)).get("id") or "").strip(), str(p.get("name") or "").strip()
    _req(name, "分组名不能为空")
    _req(gid not in LOCKED_GROUP_IDS, "内置/默认分组不可改名")
    with _edit_doc(ctx) as (doc, groups, items):
        _req((hit := next((g for g in groups if g["id"] == gid), None)) is not None, f"分组不存在：{gid}", status=404)
        _validate_custom_group_name(name, str(hit.get("kind") or "stock"), groups, is_rename=True, exclude_gid=gid)
        hit["name"] = name
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "group": hit}

def build_group_remove(ctx: Any, body: Any) -> Dict[str, Any]:
    gid = str(_store._body_dict(body).get("id") or "").strip()
    _req(gid not in LOCKED_GROUP_IDS, "内置/默认分组不可删除")
    with _edit_doc(ctx) as (doc, groups, items):
        _req((hit := next((g for g in groups if g["id"] == gid), None)) is not None, f"分组不存在：{gid}", status=404)
        target, groups, moved = WATCH_GROUP_DEFAULT[hit["kind"]], [g for g in groups if g["id"] != gid], 0
        gmap_after = {g["id"]: g for g in groups}
        for item in items:
            if gid in (cur_gs := item_groups(item)):
                rem = [g for g in cur_gs if g != gid]
                if hit["kind"] == "stock" and target not in rem and not any(group_category(g, gmap_after, "stock") == "custom" for g in rem):
                    rem.append(target)
                elif hit["kind"] != "stock" and not rem:
                    rem = [target]
                sync_item_groups(item, rem, primary=target if item.get("group") == gid else None)
                moved += 1
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "moved": moved, "target": target}

def build_group_reorder(ctx: Any, body: Any) -> Dict[str, Any]:
    seq = [str(i).strip() for i in (_store._body_dict(body).get("ids") or []) if str(i).strip()]
    with _edit_doc(ctx) as (doc, groups, items):
        _apply_rank(groups, seq, "id")
        _store._save(ctx, doc, items, groups)
        return {"ok": True, "groups": groups}
