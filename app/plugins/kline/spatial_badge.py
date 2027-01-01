# -*- coding: utf-8 -*-
"""kline 空间共振状态只读查询与跨插件缓存桥接（严格复用 app.shared.spatial_resonance_pit 单一真相源）。"""
from __future__ import annotations

import contextlib
import math
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.shared.arena_qfq import is_index_or_breadth_code, norm_d8
from app.shared.codes import suffix_of
from app.shared.plugin_kit import load_sibling_module
from app.shared.selection_public_math import eval_stock_last
from app.shared.spatial_resonance_pit import (
    build_pit_causal_window,
    classify_spatial_resonance,
    evaluate_top30_spatial_decision,
    summarize_spatial_micro_badge,
)
from app.shared.spatial_style_pit import (
    compute_l2_breadth_from_conn,
    load_pit_universe_style_pool_from_conn,
)

_C = load_sibling_module(__file__, __package__ or "", "kline", "common")

_A_STOCK_RE = re.compile(r"^(?:60[0135]|68[89])\d{3}\.SH$|^(?:00[0123]|30[01])\d{3}\.SZ$")
_SIG_TO_STRAT: Dict[str, str] = {
    "B1_Y": "B1", "B1_W": "B1", "TOP_RES": "B1", "B1_Q": "B1", "B1": "B1",
    "B2": "B2",
    "ZHU_P": "砖形图", "ZHU_O": "砖形图", "ZHU_W": "砖形图", "砖形图": "砖形图",
}
_SP_LOCK = threading.Lock()
_SP_CACHE: Dict[Tuple[Any, ...], Tuple[float, Any, Any, Dict[str, Any]]] = {}
_SNAP_LOCK = threading.Lock()
_SNAP_CACHE: Dict[int, Tuple[float, str, Dict[str, Tuple[str, Dict[str, Any]]]]] = {}
_DATE_CTX_LOCK = threading.Lock()
_DATE_CTX_CACHE: Dict[Tuple[int, str], Tuple[float, Dict[str, str], Optional[float]]] = {}
_SP_CACHE_MAX, _SP_TTL_LIVE_S, _SP_TTL_POST_S, _SNAP_TTL_S = 256, 15.0, 600.0, 20.0


def clear_spatial_badge_cache() -> None:
    with _SP_LOCK:
        _SP_CACHE.clear()
    with _SNAP_LOCK:
        _SNAP_CACHE.clear()
    with _DATE_CTX_LOCK:
        _DATE_CTX_CACHE.clear()


def _fmt_d10(d8: str) -> str:
    s = norm_d8(d8)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else ""


def _canon_ts(ctx: Any, raw_code: Any) -> str:
    with contextlib.suppress(Exception):
        if ts := _C._to_ts(ctx, raw_code):
            return str(ts).strip().upper()
    s = str(raw_code or "").strip().upper()
    if len(s) == 6 and s.isdigit() and (sfx := suffix_of(s)):
        return f"{s}.{sfx}"
    return s


def _norm_state3(raw: Any) -> str:
    s = str(raw or "").strip()
    if s in ("多", "偏多"):
        return "多" if s == "多" else "震"
    if s in ("空", "偏空"):
        return "空" if s == "空" else "震"
    return s if s in ("多", "震", "空") else ""


def _load_snapshot_index(ctx: Any) -> Tuple[str, Dict[str, Tuple[str, Dict[str, Any]]]]:
    if _C._is_sim_replay(ctx):
        return "", {}
    now_m = time.monotonic()
    ck = id(ctx)
    with _SNAP_LOCK:
        if (hit := _SNAP_CACHE.get(ck)) is not None and (now_m - hit[0]) < _SNAP_TTL_S:
            return hit[1], hit[2]

    idx: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    latest_d8 = ""
    docs: List[Optional[Dict[str, Any]]] = []
    if callable(pj := getattr(ctx, "panel_json", None)):
        with contextlib.suppress(Exception):
            docs.append(pj("selection_latest"))
    if callable(ord_fn := getattr(ctx, "output_read", None)):
        with contextlib.suppress(Exception):
            docs.append(ord_fn("selection", "slot_public_classic", default=None))

    for doc in docs:
        if not isinstance(doc, dict) or not isinstance(doc.get("groups"), list):
            continue
        sd8 = norm_d8((doc.get("asof") or {}).get("signal_date") or doc.get("date"))
        if not sd8:
            continue
        if sd8 > latest_d8:
            latest_d8 = sd8
        # Prefer `精选Top30` verdict first within each snapshot, then strategy tabs
        ordered_groups = sorted(doc["groups"], key=lambda g: 0 if (isinstance(g, dict) and g.get("key") == "精选Top30") else 1)
        for g in ordered_groups:
            if not isinstance(g, dict):
                continue
            for r in (g.get("rows") or ()):
                if not isinstance(r, dict):
                    continue
                ts = str(r.get("code") or "").strip().upper()
                sp = r.get("spatial_resonance")
                if ts and isinstance(sp, dict):
                    prev = idx.get(ts)
                    if prev is None or sd8 > prev[0]:
                        idx[ts] = (sd8, sp)
            if g.get("key") == "精选Top30" and isinstance(tmeta := g.get("top30_meta"), dict):
                for vw in (tmeta.get("spatial_vetoed_watch") or ()):
                    if isinstance(vw, dict) and (vts := str(vw.get("code") or "").strip().upper()) and vts not in idx:
                        idx[vts] = (sd8, {
                            "vetoed": True, "veto_code": str(vw.get("veto_code") or ""),
                            "veto_badge": str(vw.get("veto_badge") or ""),
                            "veto_reason": str(vw.get("reason") or ""),
                            "bonus": 0.0, "go_rules": [], "badges": [],
                            "group": "G4", "style_pool": str(vw.get("style_pool") or ""),
                        })

    with _SNAP_LOCK:
        if len(_SNAP_CACHE) >= 16:
            _SNAP_CACHE.clear()
        _SNAP_CACHE[ck] = (now_m, latest_d8, idx)
    return latest_d8, idx


def _is_st_stock(ctx: Any, canon_code: str) -> bool:
    c6 = canon_code.split(".")[0].zfill(6)
    if callable(jr := getattr(ctx, "json_read", None)):
        with contextlib.suppress(Exception):
            raw = jr("stock_names")
            mp = raw.get("names") if isinstance(raw, dict) and isinstance(raw.get("names"), dict) else raw
            if isinstance(mp, dict):
                nm = str(mp.get(canon_code) or mp.get(c6) or "").replace(" ", "").upper()
                return ("ST" in nm) or ("退" in nm)
    return False


def _resolve_causal_state3(ctx: Any, eff_d8: str) -> str:
    if not _C._is_sim_replay(ctx) and callable(pj := getattr(ctx, "panel_json", None)):
        with contextlib.suppress(Exception):
            rdoc = pj("amv_regime_latest")
            if isinstance(rdoc, dict):
                rd8 = norm_d8(rdoc.get("date") or rdoc.get("asof"))
                if not eff_d8 or not rd8 or rd8 == eff_d8:
                    return _norm_state3(rdoc.get("state"))
    if callable(dbr := getattr(ctx, "db_read", None)) and callable(lib_fn := getattr(ctx, "lib", None)):
        with contextlib.suppress(Exception):
            lib = lib_fn("amv_regime")
            with contextlib.closing(dbr("amv_board.db")) as conn:
                rows = conn.execute(
                    "SELECT date, amv FROM daily_total WHERE date <= ? ORDER BY date DESC LIMIT 120",
                    (f"{eff_d8[:4]}-{eff_d8[4:6]}-{eff_d8[6:8]}",),
                ).fetchall()
                if not rows:
                    rows = conn.execute("SELECT date, amv FROM daily_total WHERE REPLACE(date,'-','') <= ? ORDER BY date DESC LIMIT 120", (eff_d8,)).fetchall()
                if lib and len(rows) >= 15:
                    seq = list(reversed(rows))
                    st = lib.compute_regime([r[0] for r in seq], [float(r[1]) if r[1] is not None else None for r in seq])["state"]
                    return _norm_state3(st[-1] if st else "")
    return ""


def _read_names_map(ctx: Any) -> Dict[str, str]:
    if callable(jr := getattr(ctx, "json_read", None)):
        with contextlib.suppress(Exception):
            raw = jr("stock_names")
            mp = raw.get("names") if isinstance(raw, dict) and isinstance(raw.get("names"), dict) else raw
            if isinstance(mp, dict):
                return {str(k).split(".")[0].zfill(6): str(v) for k, v in mp.items()}
    return {}


def _resolve_pit_date_context(ctx: Any, track_conn: Any, eff_d8: str) -> Tuple[Dict[str, str], Optional[float]]:
    """1:1 cross-sectional V1.7 style pool & L2 breadth for `eff_d8` (cached per `(ctx, eff_d8)`)."""
    now_m = time.monotonic()
    ck = (id(ctx), eff_d8)
    with _DATE_CTX_LOCK:
        if (hit := _DATE_CTX_CACHE.get(ck)) is not None and (now_m - hit[0]) < _SP_TTL_POST_S:
            return hit[1], hit[2]

    style_map: Dict[str, str] = {}
    with contextlib.suppress(Exception):
        style_map, _ = load_pit_universe_style_pool_from_conn(track_conn, eff_d8, _read_names_map(ctx))

    breadth_l2: Optional[float] = None
    if callable(dbr := getattr(ctx, "db_read", None)):
        with contextlib.suppress(Exception):
            with contextlib.closing(dbr("amv_board.db")) as amv_conn:
                breadth_l2 = compute_l2_breadth_from_conn(amv_conn, eff_d8)

    with _DATE_CTX_LOCK:
        if len(_DATE_CTX_CACHE) >= 16:
            _DATE_CTX_CACHE.clear()
        _DATE_CTX_CACHE[ck] = (now_m, style_map, breadth_l2)
    return style_map, breadth_l2


def _eval_causal_from_db(
    ctx: Any, canon_code: str, cut_d8: str, strats_hint: Optional[Sequence[str]] = None,
    hint_date: Optional[str] = None,
) -> Tuple[str, Optional[Dict[str, Any]]]:
    if not callable(dbr := getattr(ctx, "db_read", None)) or _is_st_stock(ctx, canon_code):
        return cut_d8, None
    with contextlib.suppress(Exception):
        with contextlib.closing(dbr("track_pool.db")) as conn:
            tbls = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' OR type='view'").fetchall()}
            if "kline" not in tbls:
                return cut_d8, None
            has_factor = "factor" in tbls
            fsh = 0.0
            if "float_anchor" in tbls:
                fa_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(float_anchor)").fetchall()}
                if (fa_key := ("ts_code" if "ts_code" in fa_cols else ("code" if "code" in fa_cols else None))) and "float_shares" in fa_cols:
                    c6 = canon_code.split(".")[0].zfill(6)
                    fr = conn.execute(f"SELECT float_shares FROM float_anchor WHERE {fa_key} IN (?, ?) LIMIT 1", (canon_code, c6)).fetchone()
                    fsh = float(fr[0]) if (fr and fr[0] is not None and float(fr[0]) > 0) else 0.0

            k_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(kline)").fetchall()}
            amt_expr = "k.amount" if ("amount" in k_cols and has_factor) else ("amount" if "amount" in k_cols else "0.0")
            where_d = " AND k.trade_date <= ?" if (has_factor and cut_d8) else (" AND trade_date <= ?" if cut_d8 else "")
            params: Tuple[Any, ...] = (canon_code, cut_d8) if cut_d8 else (canon_code,)
            sql = (
                f"SELECT k.trade_date, k.open, k.high, k.low, k.close, k.vol, {amt_expr}, f.qfq_scale, f.qfq_offset "
                f"FROM kline k LEFT JOIN factor f ON f.ts_code=k.ts_code AND f.trade_date=k.trade_date "
                f"WHERE k.ts_code = ?{where_d} ORDER BY k.trade_date DESC LIMIT 265"
                if has_factor else
                f"SELECT trade_date, open, high, low, close, vol, {amt_expr}, 1.0, 0.0 "
                f"FROM kline WHERE ts_code = ?{where_d} ORDER BY trade_date DESC LIMIT 265"
            )
            rows = conn.execute(sql, params).fetchall()
            if len(rows) < 35:
                return (norm_d8(rows[0][0]) if rows else cut_d8), None

            raw_bars: List[Dict[str, Any]] = []
            for td, o, h, l, c, v, amt, sc, off in reversed(rows):
                if c is not None and v is not None and float(c) > 0:
                    cr = float(c)
                    raw_bars.append({
                        "trade_date": norm_d8(td), "raw_open": float(o if o is not None else cr),
                        "raw_high": float(h if h is not None else cr), "raw_low": float(l if l is not None else cr),
                        "raw_close": cr, "vol": float(v), "amount": float(amt or 0.0),
                        "qfq_scale": 1.0 if sc is None else float(sc), "qfq_offset": 0.0 if off is None else float(off),
                        "float_shares": fsh,
                    })
            if len(raw_bars) < 35:
                return cut_d8, None

            eff_d8 = raw_bars[-1]["trade_date"]
            t_idx = len(raw_bars) - 1
            # SimReplay 回放态或 hint 日期与截断评估日不一致时，一律忽略外部 hints 重算当日信号。
            use_hint = strats_hint is not None and not _C._is_sim_replay(ctx) and (not hint_date or norm_d8(hint_date) == eff_d8)
            if use_hint:
                elig = list(dict.fromkeys(_SIG_TO_STRAT[s] for s in strats_hint if s in _SIG_TO_STRAT))
            else:
                win_bars, _, _, _ = build_pit_causal_window(raw_bars, t_idx, code=canon_code, max_lookback=250)
                base_off = max(0, len(raw_bars) - len(win_bars))
                mc_seq = [((raw_bars[base_off + i]["raw_close"] * fsh) / 1e8) if fsh > 0 else math.nan for i in range(len(win_bars))]
                sigs, *_ = eval_stock_last(
                    [b["open"] for b in win_bars], [b["high"] for b in win_bars], [b["low"] for b in win_bars],
                    [b["close"] for b in win_bars], [b["volume"] for b in win_bars], mc_seq, include_momentum=False,
                )
                elig = list(dict.fromkeys(_SIG_TO_STRAT[s] for s in sigs if s in _SIG_TO_STRAT))

            if not elig:
                return eff_d8, None

            style_map, breadth_l2 = _resolve_pit_date_context(ctx, conn, eff_d8)
            style_pool = style_map.get(canon_code, "")
            state3 = _resolve_causal_state3(ctx, eff_d8)
            is_bull = (state3 == "多") or (breadth_l2 is not None and float(breadth_l2) >= 0.50)
            sp = classify_spatial_resonance(
                raw_bars, t_idx, code=canon_code, has_b2=("B2" in elig), is_bull_amv=is_bull, chip_win=120,
            )
            dec = evaluate_top30_spatial_decision(sp, eligible_strats=elig, style_pool=style_pool, state3=state3, breadth_l2=breadth_l2)
            return eff_d8, {
                **dec, "regime": sp["regime"], "pair_state": sp["pair_state"], "chip_peak": sp["chip_peak"],
                "lower_rail": sp["lower_rail"], "lower_outer": sp["lower_outer"], "g4_reason": sp["g4_reason"],
            }
    return cut_d8, None


def build_spatial_badge(
    ctx: Any, ts_code: str, *, asof: Optional[str] = None, strats_hint: Optional[Sequence[str]] = None,
    hint_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Return SSOT spatial resonance decision & single UI micro-badge for `(ts_code, asof <= cut_d8)`."""
    canon = _canon_ts(ctx, ts_code)
    sim_replay, sim_scope, q = _C._is_sim_replay(ctx), _C._sim_scope(ctx, "stream"), getattr(ctx, "quotes", None)
    empty = {"ok": True, "code": canon, "asof": "", "source": "none", "sim_replay": sim_replay, "pit_safe": True, "spatial_resonance": None, "spatial_badge": None}
    if not canon or not _A_STOCK_RE.match(canon) or is_index_or_breadth_code(canon):
        return empty

    req_d8 = norm_d8(asof)
    if sim_replay:
        sim_c = _C._sim_context(ctx)
        sim_d8 = _C._d8(getattr(sim_c, "as_of_date", "")) or _C._d8(getattr(sim_c, "daily_watermark", ""))
        if len(sim_d8) != 8:
            return empty
        cut_d8 = min(req_d8, sim_d8) if len(req_d8) == 8 else sim_d8
    else:
        cut_d8 = req_d8

    if sim_replay:
        strats_hint, hint_date = None, None
    hint_key = (tuple(strats_hint), norm_d8(hint_date)) if strats_hint is not None else None
    ck = (id(ctx), canon, cut_d8, hint_key, sim_scope)
    if (cached := _C._ttl_get(_SP_CACHE, _SP_LOCK, ck, ctx, q)) is not None:
        return cached

    latest_snap_d8, snap_idx = _load_snapshot_index(ctx)
    if not sim_replay and canon in snap_idx:
        sd8, sp_dec = snap_idx[canon]
        if not cut_d8 or cut_d8 == sd8:
            out = {
                "ok": True, "code": canon, "asof": _fmt_d10(sd8), "source": "selection_snapshot",
                "sim_replay": False, "pit_safe": True, "spatial_resonance": sp_dec,
                "spatial_badge": summarize_spatial_micro_badge(sp_dec),
            }
            _C._ttl_put(_SP_CACHE, _SP_LOCK, _SP_CACHE_MAX, ck, ctx, q, out, _SP_TTL_POST_S if _C._is_postclose(ctx) else _SP_TTL_LIVE_S)
            return out

    eff_d8, sp_db = _eval_causal_from_db(ctx, canon, cut_d8, strats_hint=strats_hint, hint_date=hint_date)
    out = {
        "ok": True, "code": canon, "asof": _fmt_d10(eff_d8 or latest_snap_d8),
        "source": "track_pool_pit" if sp_db is not None else ("selection_snapshot" if latest_snap_d8 else "none"),
        "sim_replay": sim_replay, "pit_safe": True,
        "spatial_resonance": sp_db, "spatial_badge": summarize_spatial_micro_badge(sp_db),
    }
    _C._ttl_put(_SP_CACHE, _SP_LOCK, _SP_CACHE_MAX, ck, ctx, q, out, _SP_TTL_POST_S if (_C._is_postclose(ctx) and not sim_replay) else _SP_TTL_LIVE_S)
    return out


def build_spatial_badges_batch(
    ctx: Any,
    codes: Sequence[str],
    *,
    asof: Optional[str] = None,
    signal_map: Optional[Dict[str, Sequence[str]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Fast batch lookup for Watchlist/cards: snapshot-first O(1) lookup + bounded fallback for active-signal stocks."""
    if not codes:
        return {}
    sim_replay = _C._is_sim_replay(ctx)
    req_d8 = norm_d8(asof)
    latest_snap_d8, snap_idx = _load_snapshot_index(ctx)
    out: Dict[str, Dict[str, Any]] = {}
    fallback_budget = 8
    for raw_c in codes:
        canon = _canon_ts(ctx, raw_c)
        if not canon or not _A_STOCK_RE.match(canon):
            continue
        if not sim_replay and canon in snap_idx:
            sd8, sp_dec = snap_idx[canon]
            if not req_d8 or req_d8 == sd8:
                if (bd := summarize_spatial_micro_badge(sp_dec)) is not None:
                    out[canon] = bd
                continue
        raw_hint = (signal_map or {}).get(canon)
        hints = raw_hint.get("strats") if isinstance(raw_hint, dict) else raw_hint
        h_date = str(raw_hint.get("date") or "") if isinstance(raw_hint, dict) else ""
        if sim_replay:
            hints, h_date = None, ""
        if fallback_budget > 0 and (sim_replay or req_d8 or not latest_snap_d8) and (hints or sim_replay or req_d8):
            fallback_budget -= 1
            res = build_spatial_badge(ctx, canon, asof=asof, strats_hint=hints, hint_date=h_date)
            if isinstance(bd := res.get("spatial_badge"), dict) and bd.get("active"):
                out[canon] = bd
    return out
