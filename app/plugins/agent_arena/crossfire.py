# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/crossfire.py · 多宠同票交锋决胜引擎（真实成交过滤 + 账户净值贡献裁决 + 三态冠盾，零 import tools.*）。"""
from __future__ import annotations

import datetime as _dt
from collections import defaultdict, deque
from typing import Any

from app.shared.plugin_kit import load_sibling_module

_ALPHA = load_sibling_module(__file__, __package__ or "", "agent_arena", "pick_alpha")
_SPEC = load_sibling_module(__file__, __package__ or "", "agent_arena", "spectate")
_STYLE = load_sibling_module(__file__, __package__ or "", "agent_arena", "sentinel_style")

CROSSFIRE_CATEGORIES: dict[str, tuple[str, str]] = {
    "head_on": ("⚔️", "反手对狙 · 物理接盘"),
    "reject_slap": ("🎯", "弃子打脸 · 审美分歧"),
    "co_hold": ("🤝", "同票交锋 · 仓位对决"),
    "sentinel_clash": ("🌿", "草丛撞车 · 哨兵同频"),
}
TIE_EPSILON_PCT = 0.05


def _sf(v: Any) -> float | None:
    if v is None or isinstance(v, bool) or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _d8(raw: Any) -> str:
    s = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return s[:8] if len(s) >= 8 else ""


def _fmt_d8(d8: str) -> str:
    return f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}" if (len(d8) == 8 and d8.isdigit()) else str(d8 or "")


def _day_gap(d1: str, d2: str) -> int:
    if not d1 or not d2:
        return 999
    try:
        return abs((_dt.date(int(d1[:4]), int(d1[4:6]), int(d1[6:8])) - _dt.date(int(d2[:4]), int(d2[4:6]), int(d2[6:8]))).days)
    except ValueError:
        return 999


def _clean_reason(text: Any, blind_spec: dict[str, Any] | None, stock_names: dict[str, str]) -> str:
    tr, _ = _SPEC.translate_blind_text(text, blind_spec, stock_names)
    return (tr or "").strip()[:110]


def _extract_verified_fills(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """提取真实成交记录（优先校验 filled_qty > 0，保留分批同价真成交，剔除 0 成交撤单/拒单/挂单）。"""
    out: list[dict[str, Any]] = []
    exec_oids: set[str] = set()
    exec_sigs: dict[tuple[str, str, str, int, float], int] = defaultdict(int)

    def _parse_fill(raw: dict[str, Any], td_fb: str = "", tm_fb: str = "09:30", pl_fb: dict[str, Any] | None = None) -> dict[str, Any] | None:
        pl = pl_fb or {}
        st_u = str(raw.get("status") or pl.get("status") or "").strip().upper()
        if st_u in ("CANCELLED", "CANCELED", "REJECTED", "PENDING", "NEEDS_CONFIRM", "EXPIRED"):
            return None
        code = str(pl.get("ts_code") or raw.get("ts_code") or raw.get("code") or "").strip().upper()
        side = str(pl.get("side") or raw.get("side") or "").strip().upper()
        fq_raw = raw.get("filled_qty") if raw.get("filled_qty") is not None else pl.get("filled_qty")
        q_val = _sf(fq_raw) if fq_raw is not None else _sf(raw.get("qty") if raw.get("qty") is not None else pl.get("qty"))
        qty = int(q_val or 0)
        px = _sf(raw.get("fill_price") if raw.get("fill_price") is not None else (raw.get("price") if raw.get("price") is not None else pl.get("price")))
        if not code or side not in ("BUY", "SELL") or qty <= 0 or not px or px <= 0:
            return None
        td = _d8(td_fb or raw.get("trade_date") or raw.get("ts"))
        tm_full = str(raw.get("sim_time") or tm_fb or str(raw.get("ts") or "")[11:19] or "09:30:00")[:8]
        return {
            "ts_code": code, "side": side, "qty": qty, "price": float(px),
            "fee": max(0.0, float(_sf(raw.get("fee")) or 0.0)),
            "realized_pnl": _sf(raw.get("realized_pnl")), "stop_loss_1r": _sf(raw.get("stop_loss_1r")),
            "trade_date": td, "sim_time": tm_full[:5], "sort_time": tm_full,
            "order_id": str(raw.get("order_id") or pl.get("order_id") or "").strip(),
        }

    for ex in (bundle.get("executions") or []):
        if isinstance(ex, dict) and (rec := _parse_fill(ex)) is not None:
            out.append(rec)
            if rec["order_id"]:
                exec_oids.add(rec["order_id"])
            exec_sigs[(rec["trade_date"], rec["ts_code"], rec["side"], rec["qty"], round(rec["price"], 3))] += 1

    ev_sigs: dict[tuple[str, str, str, int, float], int] = defaultdict(int)
    for ev in (bundle.get("events") or []):
        if str(ev.get("event_type") or "") != "ORDER_FILL":
            continue
        pl = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        ex = pl.get("execution") if isinstance(pl.get("execution"), dict) else pl
        rec = _parse_fill(ex, td_fb=str(ev.get("trade_date") or ""), tm_fb=str(ev.get("sim_time") or "09:30:00"), pl_fb=pl)
        if rec is None:
            continue
        if rec["order_id"] and rec["order_id"] in exec_oids:
            continue
        sk = (rec["trade_date"], rec["ts_code"], rec["side"], rec["qty"], round(rec["price"], 3))
        ev_sigs[sk] += 1
        if ev_sigs[sk] <= exec_sigs.get(sk, 0):
            continue
        out.append(rec)

    out.sort(key=lambda r: (r["trade_date"], r.get("sort_time") or r["sim_time"]))
    return out


def _compute_stock_pnl_ledger(
    bundle: dict[str, Any], fills: list[dict[str, Any]], end_close_map: dict[str, float],
) -> dict[str, dict[str, Any]]:
    """按 (agent_id, ts_code) 核算全周期净盈亏 net_pnl（已实现 + 期末盯市浮盈 - 税费）与账户净值贡献%。"""
    init_cash = max(1.0, float(_sf(bundle.get("initial_cash")) or 500000.0))
    has_auth_pos = isinstance(bundle.get("positions"), list)
    pos_map = {
        str(p.get("ts_code") or "").upper(): p
        for p in (bundle.get("positions") or [])
        if isinstance(p, dict) and str(p.get("ts_code") or "").strip() and int(p.get("qty") or 0) > 0
    }
    by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in fills:
        by_code[f["ts_code"]].append(f)

    ledger: dict[str, dict[str, Any]] = {}
    for code in (set(by_code.keys()) | set(pos_map.keys())):
        c_fills, pos = (by_code.get(code) or []), pos_map.get(code)
        lots: deque[list[float]] = deque()
        run_qty, buy_qty, sell_qty = 0, 0, 0
        run_cost, peak_exp, peak_cost, tot_buy_cost, realized = 0.0, 0.0, 0.0, 0.0, 0.0
        first_px: float | None = None
        last_sl: float | None = _sf(pos.get("stop_loss_1r")) if pos else None

        for f in c_fills:
            qty, px, fee = int(f["qty"]), float(f["price"]), float(f["fee"])
            if f.get("stop_loss_1r"):
                last_sl = float(f["stop_loss_1r"])
            if f["side"] == "BUY":
                cost_w_fee = qty * px + fee
                lots.append([float(qty), cost_w_fee / qty])
                run_qty += qty
                run_cost += cost_w_fee
                tot_buy_cost += cost_w_fee
                buy_qty += qty
                peak_exp = max(peak_exp, run_qty * px)
                peak_cost = max(peak_cost, run_cost)
                if first_px is None:
                    first_px = px
            elif f["side"] == "SELL":
                sell_qty += qty
                sell_net_u, rem = (qty * px - fee) / qty, float(qty)
                while rem > 1e-6 and lots:
                    lot = lots[0]
                    take = min(rem, lot[0])
                    realized += take * (sell_net_u - lot[1])
                    run_cost = max(0.0, run_cost - take * lot[1])
                    run_qty = max(0, run_qty - int(round(take)))
                    lot[0] -= take
                    rem -= take
                    if lot[0] <= 1e-6:
                        lots.popleft()
                if rem > 1e-6 and f.get("realized_pnl") is not None:
                    realized += float(f["realized_pnl"]) * (rem / qty)

        unrealized = 0.0
        if pos is not None:
            p_qty = int(pos.get("qty") or 0)
            avg_c = _sf(pos.get("avg_cost")) or 0.0
            mark_px = _sf(pos.get("last_price")) or end_close_map.get(code) or avg_c
            rem_lot_qty = sum(q for q, _ in lots)
            if rem_lot_qty > 1e-6 and abs(rem_lot_qty - p_qty) < 1.0:
                unrealized = p_qty * mark_px - sum(q * uc for q, uc in lots)
            elif avg_c > 0:
                unrealized = p_qty * (mark_px - avg_c)
            peak_exp = max(peak_exp, p_qty * max(mark_px, avg_c))
            peak_cost = max(peak_cost, p_qty * avg_c)
            if first_px is None and avg_c > 0:
                first_px = avg_c
        elif not has_auth_pos and lots and code in end_close_map:
            epx = end_close_map[code]
            unrealized = sum(q * (epx - uc) for q, uc in lots)

        net_pnl = round(realized + unrealized, 2)
        contrib_raw = (net_pnl / init_cash) * 100.0
        cap_base = peak_cost if peak_cost > 0 else tot_buy_cost
        ledger[code] = {
            "net_pnl": net_pnl, "contrib_raw": contrib_raw,
            "account_contribution_pct": round(contrib_raw, 2),
            "stock_return_pct": round((net_pnl / cap_base) * 100.0, 2) if cap_base > 0 else 0.0,
            "peak_position_pct": round((peak_exp / init_cash) * 100.0, 1),
            "buy_filled_qty": buy_qty, "sell_filled_qty": sell_qty, "filled_qty": buy_qty + sell_qty,
            "open_qty": int(pos.get("qty") or 0) if pos else (0 if has_auth_pos else int(round(sum(q for q, _ in lots)))),
            "entry_price": round(first_px, 3) if first_px else None, "stop_loss_1r": last_sl,
        }
    return ledger


def _adjudicate_sides(
    sides: list[dict[str, Any]], *, is_settled: bool,
) -> tuple[str, str, str, float, list[dict[str, Any]]]:
    """按 account_contribution_pct 裁决三态徽章（👑 大金冠 / 🛡️ 铁血避险银盾 / ⚖️ 势均力敌 / ⚔️ 交锋进行中）。"""
    key_fn = lambda s: float(s.get("_contrib_raw") if s.get("_contrib_raw") is not None else (s.get("account_contribution_pct") or 0.0))
    ranked = sorted(sides, key=key_fn, reverse=True)
    for s in sides:
        s["is_winner"], s["is_loser"], s["badge_kind"], s["badge_label"] = False, False, "", ""

    if not is_settled or len(ranked) < 2:
        for s in sides:
            s.pop("_contrib_raw", None)
        return "in_progress", "", "⚔️ 交锋进行中", 0.0, sides

    top1, top2 = ranked[0], ranked[1]
    delta = round(key_fn(top1) - key_fn(top2), 4)
    p1_pnl = float(top1.get("net_pnl") or 0.0)

    if abs(delta) < TIE_EPSILON_PCT:
        state, wid, vbadge = "tie", "", "⚖️ 势均力敌"
    elif p1_pnl > 0:
        state, wid, vbadge = "gold_crown", str(top1["agent_id"]), f"👑 盈利胜出 (+{delta:.2f}%)"
        for s in sides:
            if s["agent_id"] == wid:
                s["is_winner"], s["badge_kind"], s["badge_label"] = True, "gold_crown", "盈利胜出"
            else:
                s["is_loser"] = True
    else:
        state, wid = "silver_shield", str(top1["agent_id"])
        lbl = f"止损少亏 +{delta:.2f}%"
        vbadge = f"🛡️ {lbl}"
        for s in sides:
            if s["agent_id"] == wid:
                s["is_winner"], s["badge_kind"], s["badge_label"] = True, "silver_shield", lbl
            else:
                s["is_loser"] = True

    for s in sides:
        s.pop("_contrib_raw", None)
    return state, wid, vbadge, round(delta, 2), sides


def detect_crossfire_alerts(
    ctx: Any, seat_bundles: list[dict[str, Any]], *, scope: str = "live",
    stock_names: dict[str, str] | None = None, ref_end_date: str = "",
) -> dict[str, Any]:
    """扫描多席位真实成交、淘汰与持仓，生成四类同票交锋卡片与账户净值贡献皇冠/银盾裁决。"""
    names = stock_names if isinstance(stock_names, dict) else _ALPHA.load_stock_names(ctx)
    empty_sum = {"total": 0, "head_on": 0, "reject_slap": 0, "co_hold": 0, "sentinel_clash": 0}
    if len(seat_bundles) < 2:
        return {"summary": empty_sum, "items": []}

    is_campaign = str(scope or "").strip().lower() == "campaign"
    is_settled = is_campaign and not any(str(b.get("campaign_status") or "FINISHED").upper() == "ACTIVE" for b in seat_bundles)

    buys, sells, rejects = [], [], []
    code_dates: list[tuple[str, str]] = []
    end_d8 = _d8(ref_end_date)
    fills_by_agent: dict[str, list[dict[str, Any]]] = {}
    thesis_by_key: dict[tuple[str, str, str], str] = {}
    bundle_by_agent: dict[str, dict[str, Any]] = {}

    def _track_cd(c: str, d: str) -> None:
        if d:
            code_dates.append((c, d))
            if end_d8:
                code_dates.append((c, end_d8))

    for b in seat_bundles:
        aid, aname = str(b["agent_id"]), str(b["name"])
        bundle_by_agent[aid] = b
        bspec = b.get("blind_spec") if isinstance(b.get("blind_spec"), dict) else None
        v_fills = _extract_verified_fills(b)
        fills_by_agent[aid] = v_fills

        for ev in (b.get("events") or []):
            et = str(ev.get("event_type") or "")
            pl = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
            if pl.get("kind") in ("cond_order_add", "cond_order_cancel", "order_cancel"):
                continue
            td, tm = _d8(ev.get("trade_date")), str(ev.get("sim_time") or "")[:5]
            code = str(pl.get("ts_code") or "").strip().upper()
            if et == "ORDER_SUBMIT" and code:
                side = str(pl.get("side") or "").strip().upper()
                if pl.get("thesis"):
                    thesis_by_key[(aid, code, side)] = _clean_reason(pl.get("thesis"), bspec, names)
                if side == "BUY":
                    for r in (pl.get("rejected_candidates") or []):
                        if isinstance(r, dict) and r.get("ts_code"):
                            rc = str(r["ts_code"]).strip().upper()
                            _track_cd(rc, td)
                            rejects.append({"agent_id": aid, "agent_name": aname, "ts_code": rc, "trade_date": td, "sim_time": tm, "reason": _clean_reason(r.get("reason") or "性价比不及首选标的", bspec, names)})
            elif et == "CANDIDATE_REJECT" and code:
                _track_cd(code, td)
                rejects.append({"agent_id": aid, "agent_name": aname, "ts_code": code, "trade_date": td, "sim_time": tm, "reason": _clean_reason(pl.get("reason") or "主动放弃出手", bspec, names)})

        for f in v_fills:
            code, side, td, tm = f["ts_code"], f["side"], f["trade_date"], f["sim_time"]
            _track_cd(code, td)
            rec = {
                "agent_id": aid, "agent_name": aname, "ts_code": code, "trade_date": td, "sim_time": tm,
                "price": f["price"], "qty": f["qty"], "stop_loss_1r": f.get("stop_loss_1r"),
                "thesis": thesis_by_key.get((aid, code, side)) or ("真实买入成交" if side == "BUY" else "真实卖出成交"),
            }
            (buys if side == "BUY" else sells).append(rec)

    base_map, latest_map = _ALPHA._resolve_prices(ctx, code_dates) if code_dates else ({}, {})
    end_close_map = {c: float(px) for (c, d), px in base_map.items() if end_d8 and d == end_d8 and px and px > 0}
    for c, px in latest_map.items():
        if c not in end_close_map and px and px > 0:
            end_close_map[c] = float(px)

    ledger_by_agent = {
        str(b["agent_id"]): _compute_stock_pnl_ledger(b, fills_by_agent.get(str(b["agent_id"])) or [], end_close_map)
        for b in seat_bundles
    }

    def _post_ret(code: str, td: str, ref_px: float | None = None) -> float | None:
        bpx = ref_px if (ref_px is not None and ref_px > 0) else base_map.get((code, td))
        epx = base_map.get((code, end_d8)) if (end_d8 and (code, end_d8) in base_map) else latest_map.get(code)
        return round((epx / bpx - 1.0) * 100.0, 2) if (bpx and bpx > 0 and epx and epx > 0) else None

    def _enrich_side(base_side: dict[str, Any], code: str, *, default_zero: bool = False) -> dict[str, Any]:
        aid = str(base_side["agent_id"])
        b = bundle_by_agent.get(aid) or {}
        st_m = (ledger_by_agent.get(aid) or {}).get(code)
        out = {**base_side, "chibi_skin": str(b.get("chibi_skin") or ""), "theme_color": str(b.get("theme_color") or ""), "slot_idx": int(b.get("slot_idx") or 0)}
        if st_m is not None:
            out.update({
                "net_pnl": st_m["net_pnl"], "_contrib_raw": st_m["contrib_raw"],
                "account_contribution_pct": st_m["account_contribution_pct"],
                "stock_return_pct": st_m["stock_return_pct"], "peak_position_pct": st_m["peak_position_pct"],
                "filled_qty": st_m["filled_qty"],
            })
        elif default_zero:
            out.update({"net_pnl": 0.0, "_contrib_raw": 0.0, "account_contribution_pct": 0.0, "stock_return_pct": 0.0, "peak_position_pct": 0.0, "filled_qty": 0})
        return out

    alerts: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    head_on_pairs: set[tuple[str, str, str]] = set()

    # 1) 反手对狙（物理接盘）
    for b in buys:
        for s in sells:
            if b["agent_id"] == s["agent_id"] or b["ts_code"] != s["ts_code"] or _day_gap(b["trade_date"], s["trade_date"]) > 2:
                continue
            anchor_d = max(b["trade_date"], s["trade_date"])
            pair_k = tuple(sorted((b["agent_id"], s["agent_id"])))
            dedup = f"head_on|{b['ts_code']}|{pair_k[0]}|{pair_k[1]}" if is_campaign else f"head_on|{b['ts_code']}|{anchor_d}|{b['agent_id']}|{s['agent_id']}"
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)
            head_on_pairs.add((b["ts_code"], pair_k[0], pair_k[1]))
            sname, ret = _ALPHA.stock_name_of(b["ts_code"], names), _post_ret(b["ts_code"], anchor_d, b["price"] or s["price"])
            sides = [
                _enrich_side({"role": "买入接棒", "role_tone": "up", "agent_id": b["agent_id"], "agent_name": b["agent_name"], "price": b["price"], "reason": b["thesis"]}, b["ts_code"]),
                _enrich_side({"role": "卖出兑现", "role_tone": "down", "agent_id": s["agent_id"], "agent_name": s["agent_name"], "price": s["price"], "reason": s["thesis"]}, s["ts_code"]),
            ]
            c_state, win_id, c_badge, delta_pct, sides = _adjudicate_sides(sides, is_settled=is_settled)
            if not is_campaign:
                if ret is not None and ret >= 0.35:
                    verdict, tone, badge = f"对狙后上涨 {ret:+.2f}%：买方「{b['agent_name']}」接盘吃肉，卖方「{s['agent_name']}」卖飞下车", "up", f"买方胜 ({ret:+.2f}%)"
                elif ret is not None and ret <= -0.35:
                    verdict, tone, badge = f"对狙后回落 {ret:+.2f}%：卖方「{s['agent_name']}」精准逃顶，买方「{b['agent_name']}」高位接飞刀", "down", f"卖方胜 ({ret:+.2f}%)"
                else:
                    verdict, tone, badge = "多空当面换手交锋，后续涨跌尚未拉开差距", "warn", "胜负未分"
            else:
                win_name = next((x["agent_name"] for x in sides if x["agent_id"] == win_id), "")
                tone, badge = ("up" if c_state == "gold_crown" else ("accent" if c_state == "silver_shield" else "warn")), c_badge
                verdict = (
                    f"全周期净值贡献决胜：「{win_name}」盈利胜出（领先 +{delta_pct:.2f}%）" if c_state == "gold_crown"
                    else (f"双亏避险决胜：「{win_name}」铁血止损少亏 +{delta_pct:.2f}%" if c_state == "silver_shield"
                          else ("双方账户净值贡献差距不足 0.05%，势均力敌" if c_state == "tie" else "副本推演进行中，完赛收盘后按净值贡献裁决"))
                )
            icon, cat_lbl = CROSSFIRE_CATEGORIES["head_on"]
            alerts.append({
                "id": dedup, "category": "head_on", "icon": icon, "category_label": cat_lbl,
                "trade_date": _fmt_d8(anchor_d), "sort_key": f"{anchor_d}_{b['sim_time'] or '15:00'}_4",
                "ts_code": b["ts_code"], "stock_name": sname, "tone": tone, "verdict_badge": badge,
                "verdict": verdict, "post_ret_pct": ret, "crown_state": c_state,
                "winner_agent_id": win_id, "lead_delta_pct": delta_pct, "sides": sides,
            })

    # 2) 弃子打脸（真实成交买入 vs 明确 CANDIDATE_REJECT）
    for b in buys:
        for r in rejects:
            if b["agent_id"] == r["agent_id"] or b["ts_code"] != r["ts_code"] or _day_gap(b["trade_date"], r["trade_date"]) > 3:
                continue
            anchor_d = max(b["trade_date"], r["trade_date"])
            dedup = f"reject_slap|{b['ts_code']}|{b['agent_id']}|{r['agent_id']}" if is_campaign else f"reject_slap|{b['ts_code']}|{anchor_d}|{b['agent_id']}|{r['agent_id']}"
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)
            sname, ret = _ALPHA.stock_name_of(b["ts_code"], names), _post_ret(b["ts_code"], b["trade_date"] or anchor_d, b["price"])
            sides = [
                _enrich_side({"role": "真实买入", "role_tone": "up", "agent_id": b["agent_id"], "agent_name": b["agent_name"], "price": b["price"], "reason": b["thesis"]}, b["ts_code"]),
                _enrich_side({"role": "明确淘汰", "role_tone": "warn", "agent_id": r["agent_id"], "agent_name": r["agent_name"], "price": None, "reason": r["reason"]}, r["ts_code"], default_zero=True),
            ]
            c_state, win_id, c_badge, delta_pct, sides = _adjudicate_sides(sides, is_settled=is_settled)
            if not is_campaign:
                if ret is not None and ret >= 0.5:
                    verdict, tone, badge = f"「{b['agent_name']}」捡起弃子后涨 {ret:+.2f}%，反向打脸「{r['agent_name']}」的淘汰判断", "up", f"买方打脸 ({ret:+.2f}%)"
                elif ret is not None and ret <= -0.5:
                    verdict, tone, badge = f"「{r['agent_name']}」果断弃选成功避雷，「{b['agent_name']}」强上后跌 {ret:+.2f}%", "down", f"淘汰避雷 ({ret:+.2f}%)"
                else:
                    verdict, tone, badge = "两宠选股审美正面分歧，静待市场给出终局裁判", "warn", "审美博弈"
            else:
                r_pnl = float(next((x.get("net_pnl") or 0.0 for x in sides if x["agent_id"] == r["agent_id"]), 0.0))
                shield_txt = (
                    f"「{r['agent_name']}」果断弃选零伤避雷，较买方少亏 +{delta_pct:.2f}%" if abs(r_pnl) < 1e-6
                    else f"「{r['agent_name']}」拒绝追高避开深套，全周期较买方少亏 +{delta_pct:.2f}%"
                )
                tone, badge = ("up" if c_state == "gold_crown" else ("accent" if c_state == "silver_shield" else "warn")), c_badge
                verdict = (
                    f"「{b['agent_name']}」真实建仓盈利贡献 +{delta_pct:.2f}%，实力打脸「{r['agent_name']}」的弃选" if c_state == "gold_crown"
                    else (shield_txt if c_state == "silver_shield"
                          else ("买方净值贡献微幅波动不足 0.05%，双方审美打平" if c_state == "tie" else "副本推演进行中，完赛收盘后揭晓审美胜负"))
                )
            icon, cat_lbl = CROSSFIRE_CATEGORIES["reject_slap"]
            alerts.append({
                "id": dedup, "category": "reject_slap", "icon": icon, "category_label": cat_lbl,
                "trade_date": _fmt_d8(anchor_d), "sort_key": f"{anchor_d}_{b['sim_time'] or '15:00'}_3",
                "ts_code": b["ts_code"], "stock_name": sname, "tone": tone, "verdict_badge": badge,
                "verdict": verdict, "post_ret_pct": ret, "crown_state": c_state,
                "winner_agent_id": win_id, "lead_delta_pct": delta_pct, "sides": sides,
            })

    # 3) 同票交锋 / 同票抱团
    traders_by_code: dict[str, list[dict[str, Any]]] = {}
    for b in seat_bundles:
        aid, aname = str(b["agent_id"]), str(b["name"])
        pos_by_c = {str(p.get("ts_code") or "").upper(): p for p in (b.get("positions") or []) if isinstance(p, dict) and int(p.get("qty") or 0) > 0}
        if is_campaign:
            for code, st_m in (ledger_by_agent.get(aid) or {}).items():
                if st_m["buy_filled_qty"] <= 0 and st_m["open_qty"] <= 0:
                    continue
                pos = pos_by_c.get(code) or {}
                traders_by_code.setdefault(code, []).append({
                    "agent_id": aid, "agent_name": aname,
                    "price": st_m["entry_price"] or _sf(pos.get("avg_cost")),
                    "pnl_pct": st_m["stock_return_pct"], "stop_loss_1r": st_m["stop_loss_1r"],
                    "reason": thesis_by_key.get((aid, code, "BUY")) or f"全周期成交 {st_m['filled_qty']} 股",
                })
        else:
            for code, pos in pos_by_c.items():
                traders_by_code.setdefault(code, []).append({
                    "agent_id": aid, "agent_name": aname, "price": _sf(pos.get("avg_cost")),
                    "pnl_pct": _sf(pos.get("pnl_pct")), "stop_loss_1r": _sf(pos.get("stop_loss_1r")), "reason": "",
                })

    for code, holders in traders_by_code.items():
        aids = sorted({h["agent_id"] for h in holders})
        if len(aids) < 2 or (len(aids) == 2 and (code, aids[0], aids[1]) in head_on_pairs):
            continue
        dedup, sname = f"co_hold|{code}|{'_'.join(aids)}", _ALPHA.stock_name_of(code, names)
        sides = [
            _enrich_side({
                "role": "同票参战" if is_campaign else "同车持仓", "role_tone": "accent",
                "agent_id": h["agent_id"], "agent_name": h["agent_name"], "price": h["price"],
                "reason": h["reason"] or (
                    f"成本 {h['price'] or '—'} · 浮盈 {h['pnl_pct']:+.2f}%" + (f" · 1R止损 {h['stop_loss_1r']}" if h.get("stop_loss_1r") else "")
                    if h.get("pnl_pct") is not None else f"1R止损 {h.get('stop_loss_1r') or '未设'}"
                ),
            }, code)
            for h in holders
        ]
        c_state, win_id, c_badge, delta_pct, sides = _adjudicate_sides(sides, is_settled=is_settled)
        sides.sort(key=lambda s: float(s.get("account_contribution_pct") or 0.0), reverse=True)
        if not is_campaign:
            stops = sorted((h["stop_loss_1r"], h["agent_name"]) for h in holders if h.get("stop_loss_1r"))
            if len(stops) >= 2 and stops[0][0] and stops[0][0] > 0:
                sp = round((stops[-1][0] / stops[0][0] - 1.0) * 100.0, 2)
                verdict, badge = f"{len(holders)} 宠同车共持，1R 止损防线相差 {sp:.2f}%（「{stops[-1][1]}」防线更高先撤退，「{stops[0][1]}」防线更宽扛震荡）", f"防线错位 {sp:.1f}%"
            else:
                verdict, badge = f"{len(holders)} 只宠物英雄所见略同同时持仓，注意拥挤踩踏风险", f"{len(holders)}宠共持"
            tone = "accent"
        else:
            win_name = next((x["agent_name"] for x in sides if x["agent_id"] == win_id), "")
            tone, badge = ("up" if c_state == "gold_crown" else ("accent" if c_state == "silver_shield" else "warn")), c_badge
            verdict = (
                f"{len(sides)} 宠同票对决：「{win_name}」以净值贡献 {sides[0]['account_contribution_pct']:+.2f}% 摘得大金冠（领先第二名 +{delta_pct:.2f}%）" if c_state == "gold_crown"
                else (f"{len(sides)} 宠同票逆风局：「{win_name}」严格控仓止损少亏 +{delta_pct:.2f}%，获授铁血避险银盾" if c_state == "silver_shield"
                      else ("同票净值贡献差距不足 0.05%，本票握手言和" if c_state == "tie" else f"{len(sides)} 宠同票交锋进行中，完赛后按账户净值贡献发冠"))
            )
        icon, cat_lbl = ("🤝", "同票抱团 · 防线错位") if not is_campaign else CROSSFIRE_CATEGORIES["co_hold"]
        alerts.append({
            "id": dedup, "category": "co_hold", "icon": icon, "category_label": cat_lbl,
            "trade_date": _fmt_d8(end_d8) if is_campaign and end_d8 else "当前持仓",
            "sort_key": f"99999999_5_{code}" if is_campaign else f"99999999_2_{code}",
            "ts_code": code, "stock_name": sname, "tone": tone, "verdict_badge": badge,
            "verdict": verdict, "post_ret_pct": None, "crown_state": c_state,
            "winner_agent_id": win_id, "lead_delta_pct": delta_pct, "sides": sides,
        })

    # 4) 草丛撞车（实盘哨兵蹲守同一标的或板块）
    if not is_campaign:
        stalkers: dict[str, list[dict[str, Any]]] = {}
        for b in seat_bundles:
            for r in (b.get("wake_rules") or []):
                if not isinstance(r, dict) or r.get("enabled") is False or str(r.get("type") or r.get("rule_type") or "") == "schedule_time":
                    continue
                if tgt := str(r.get("ts_code") or r.get("sector") or "").strip():
                    rt = str(r.get("type") or r.get("rule_type") or "")
                    stalkers.setdefault(tgt.upper(), []).append({
                        "agent_id": str(b["agent_id"]), "agent_name": str(b["name"]), "target": tgt,
                        "is_code": bool(r.get("ts_code")), "rule_label": _STYLE.RULE_TYPE_CN.get(rt, "盘中哨兵"),
                        "note": str(r.get("note") or r.get("reason") or ""),
                    })
        for key, group in stalkers.items():
            uniq_agents = {g["agent_id"]: g for g in group}
            if len(uniq_agents) < 2:
                continue
            rows = list(uniq_agents.values())
            is_code, ts_c = rows[0]["is_code"], (key if rows[0]["is_code"] else "")
            t_name = _ALPHA.stock_name_of(ts_c, names) if is_code else rows[0]["target"]
            icon, cat_lbl = CROSSFIRE_CATEGORIES["sentinel_clash"]
            alerts.append({
                "id": f"sentinel_clash|{key}", "category": "sentinel_clash", "icon": icon, "category_label": cat_lbl,
                "trade_date": "盘中待命", "sort_key": f"99999998_1_{key}", "ts_code": ts_c, "stock_name": t_name,
                "tone": "warn", "verdict_badge": f"{len(rows)}宠同蹲",
                "verdict": f"{len(rows)} 只宠物的哨兵同时锁定「{t_name}」，异动触发瞬间将上演同屏抢跑",
                "post_ret_pct": None, "crown_state": "in_progress", "winner_agent_id": "", "lead_delta_pct": 0.0,
                "sides": [{"role": g["rule_label"], "role_tone": "warn", "agent_id": g["agent_id"], "agent_name": g["agent_name"], "price": None, "reason": g["note"] or f"蹲守 {t_name} 异动破壁"} for g in rows],
            })

    alerts.sort(key=lambda x: str(x.get("sort_key") or ""), reverse=True)
    summary = {
        "total": len(alerts),
        "head_on": sum(1 for a in alerts if a["category"] == "head_on"),
        "reject_slap": sum(1 for a in alerts if a["category"] == "reject_slap"),
        "co_hold": sum(1 for a in alerts if a["category"] == "co_hold"),
        "sentinel_clash": sum(1 for a in alerts if a["category"] == "sentinel_clash"),
    }
    return {"summary": summary, "items": alerts[:30]}
