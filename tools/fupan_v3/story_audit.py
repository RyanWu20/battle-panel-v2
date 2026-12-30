# -*- coding: utf-8 -*-
"""fupan_v3/story_audit.py · 故事台账首跑冷启动、阶段 A 量化体检与防一日游反抽提名器（<=450L）。"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .board_matcher import match_boards_in_text
from .config import FupanConfig, _dash, _fmt_num, _fmt_pct, _norm_date8, _read_json, _ro_connect

STAGE_TTL_DEFAULTS: Dict[str, int] = {"INCUBATE": 5, "MAIN_UP": 10, "DIVERGE": 4, "FADE": 3}
STAGE_CN: Dict[str, str] = {
    "INCUBATE": "观察孵化",
    "MAIN_UP": "主升期",
    "DIVERGE": "高位分歧",
    "FADE": "退潮观察",
    "ARCHIVED": "已证伪归档",
}
STAGE_RANK: Dict[str, int] = {"MAIN_UP": 4, "DIVERGE": 3, "INCUBATE": 2, "FADE": 1}
MAX_ACTIVE_STORIES = 5
MAX_ARCHIVED_STORIES = 30


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}"
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def snapshot_dir_for(ledger_path: Path) -> Path:
    return ledger_path.parent / ".story_snapshots"


def _normalize_triggers(raw: Any, board_name: str = "核心板块") -> Dict[str, str]:
    default_t = {
        "price": f"{board_name}核心中军多数跌破20日均线且3日不收回",
        "flow": f"{board_name}连续2个交易日收跌且份额日变d1与主力净流同步转负",
        "thesis": f"{board_name}核心产业催化证伪或高标集中暴雷跌停",
    }
    if isinstance(raw, dict):
        return {
            "price": str(raw.get("price") or raw.get("价格") or default_t["price"]).strip()[:88],
            "flow": str(raw.get("flow") or raw.get("资金") or default_t["flow"]).strip()[:88],
            "thesis": str(raw.get("thesis") or raw.get("逻辑") or default_t["thesis"]).strip()[:88],
        }
    if isinstance(raw, (list, tuple)) and raw:
        vals = [str(x).strip()[:88] for x in raw if str(x).strip()]
        return {
            "price": vals[0] if len(vals) >= 1 else default_t["price"],
            "flow": vals[1] if len(vals) >= 2 else default_t["flow"],
            "thesis": vals[2] if len(vals) >= 3 else default_t["thesis"],
        }
    return default_t


def _empty_strikes() -> Dict[str, Dict[str, Any]]:
    return {k: {"active": False, "date": None, "reason": None, "source": None} for k in ("A", "B", "C")}


def _count_strikes(strikes: Dict[str, Dict[str, Any]]) -> int:
    return sum(1 for k in ("A", "B", "C") if bool((strikes.get(k) or {}).get("active")))


def _next_story_id(ledger: dict, d8: str) -> str:
    prefix = f"ST-{d8}-"
    max_n = 0
    for pool_k in ("active", "archived"):
        for rec in ledger.get(pool_k) or []:
            sid = str((rec or {}).get("id") or "")
            if sid.startswith(prefix):
                try:
                    max_n = max(max_n, int(sid[len(prefix) :]))
                except ValueError:
                    pass
    return f"{prefix}{max_n + 1}"


def _empty_ledger(d8: str) -> Dict[str, Any]:
    return {
        "schema_version": "1.0",
        "updated_asof": d8,
        "last_applied_trade_date": "",
        "config": {
            "max_active": MAX_ACTIVE_STORIES,
            "max_archived_kept": MAX_ARCHIVED_STORIES,
            "ttl_defaults": dict(STAGE_TTL_DEFAULTS),
        },
        "active": [],
        "archived": [],
        "event_milestone_suggestions": [],
    }


def load_story_ledger(path: Path, d8: str = "") -> Dict[str, Any]:
    doc, _ = _read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("active"), list):
        return _empty_ledger(_norm_date8(d8) if d8 else dt.date.today().strftime("%Y%m%d"))
    doc.setdefault("archived", [])
    doc.setdefault("event_milestone_suggestions", [])
    doc.setdefault("last_applied_trade_date", "")
    return doc


def _prev_board_d1_map(amv_db: Path, target_dash: str) -> Dict[str, Dict[str, float]]:
    con = _ro_connect(amv_db)
    if con is None:
        return {}
    try:
        dates = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT date FROM sector_daily WHERE date < ? ORDER BY date DESC LIMIT 1",
                (target_dash,),
            ).fetchall()
        ]
        if not dates:
            return {}
        cols = {r[1] for r in con.execute("PRAGMA table_info(sector_daily)").fetchall()}
        ccol = "code" if "code" in cols else "board_code"
        has_nm = "name" in cols
        q = f"SELECT {ccol}, d1, d5" + (", name" if has_nm else "") + " FROM sector_daily WHERE date=?"
        out: Dict[str, Dict[str, float]] = {}
        for row in con.execute(q, (dates[0],)).fetchall():
            rec = {
                "d1": float(row[1]) * 100.0 if row[1] is not None else 0.0,
                "d5": float(row[2]) * 100.0 if row[2] is not None else 0.0,
            }
            out[str(row[0])] = rec
            if has_nm and row[3]:
                out[str(row[3])] = rec
        return out
    except Exception:  # noqa: BLE001
        return {}
    finally:
        con.close()


def ensure_cold_start(
    d8: str,
    cfg: FupanConfig,
    v3_doc: Optional[dict],
    board_dict: Dict[str, dict],
    *,
    persist: bool = True,
) -> Dict[str, Any]:
    """首次运行若 story_ledger.json 不存在，从 v3 宏主题 + 近 20 交易日活跃周度事件台账只读冷启动（3-5条）。"""
    c8 = _norm_date8(d8)
    target_dt = dt.datetime.strptime(c8, "%Y%m%d").date()
    if cfg.story_ledger_path.is_file():
        return load_story_ledger(cfg.story_ledger_path, c8)

    ledger = _empty_ledger(c8)
    seen_names: set[str] = set()

    for th in ((v3_doc or {}).get("macro_themes") or [])[:5]:
        if not isinstance(th, dict):
            continue
        tg = str(th.get("theme_grade") or "").upper()
        tname = str(th.get("theme_name") or th.get("core_l2") or "").strip()
        cl2 = str(th.get("core_l2") or tname).strip()
        lc = str(th.get("lifecycle_stage") or "").upper()
        if tg not in ("S", "A", "B") or not tname or tname in seen_names or "BROKEN" in lc:
            continue
        stage = "DIVERGE" if (lc == "CROWDED_WARN" or bool(th.get("crowd_warn"))) else (
            "MAIN_UP" if (tg in ("S", "A") and lc in ("MAIN_UP", "ACCELERATING", "ESTABLISHED")) else "INCUBATE"
        )
        cboards = match_boards_in_text(f"{tname} {cl2}", board_dict, explicit_boards=[cl2, tname], max_hits=2) or [cl2]
        mids = [
            {"code6": str(m.get("code6") or m.get("code") or "")[:6], "name": str(m.get("name") or "")}
            for m in (th.get("core_mids") or [])[:4]
            if isinstance(m, dict) and (m.get("name") or m.get("code6"))
        ]
        sid = _next_story_id(ledger, c8)
        seen_board = cboards[0]
        seen_names.update([tname, seen_board])
        ledger["active"].append({
            "id": sid, "name": tname, "source_origin": "v3_macro", "event_ledger_ref": None,
            "stage": stage, "born_date": c8, "stage_entered_date": c8,
            "age_days": 1, "days_in_stage": 1, "ttl_left": STAGE_TTL_DEFAULTS[stage],
            "last_confirmed_date": c8, "core_boards": cboards[:2], "core_mids": mids,
            "core_thesis": f"{tname}处于主线周期{tg}级共振（核心行业：{seen_board}），容量中军与行业活跃份额维持正向定价",
            "falsify_triggers": _normalize_triggers(None, seen_board),
            "strikes": _empty_strikes(), "strike_count": 0, "linked_hids": [],
            "latest_progress": f"冷启动建档：{tg}级宏主题，当日涨跌 {_fmt_pct(th.get('theme_pct'), 2)}",
            "last_metrics": {},
            "history": [{"date": c8, "op": "cold_start", "stage_from": "NEW", "stage_to": stage, "note": "首跑从v3宏主题自动建档"}],
        })
        if len(ledger["active"]) >= MAX_ACTIVE_STORIES:
            break

    if len(ledger["active"]) < MAX_ACTIVE_STORIES and cfg.event_ledger_dir.is_dir():
        for ep in sorted(p for p in cfg.event_ledger_dir.glob("*.json") if not p.name.startswith("_")):
            if len(ledger["active"]) >= MAX_ACTIVE_STORIES:
                break
            edoc, _ = _read_json(ep)
            if not isinstance(edoc, dict) or str(edoc.get("状态") or "").strip() == "已消退":
                continue
            last_prog = str(edoc.get("最近进展日") or "")[:10]
            try:
                prog_dt = dt.date.fromisoformat(last_prog)
            except ValueError:
                continue
            if (target_dt - prog_dt).days > 32 or prog_dt > target_dt:
                continue
            ename = str(edoc.get("主题") or edoc.get("名称") or "").strip()
            if not ename or ename in seen_names:
                continue
            cboards = match_boards_in_text(f"{ename} {edoc.get('名称') or ''} {edoc.get('concept_slug') or ''}", board_dict, max_hits=2)
            if any(cb in seen_names for cb in cboards):
                continue
            status_cn = str(edoc.get("状态") or "").strip()
            b0 = board_dict.get(cboards[0]) if cboards else None
            if status_cn == "待观察" and b0 and (b0.get("d5") or 0.0) < -0.15 and (b0.get("pct") or 0.0) < -1.5:
                continue
            stage = "DIVERGE" if status_cn == "待观察" else "INCUBATE"
            mids = [
                {"code6": str(x.get("code") or "")[:6], "name": str(x.get("name") or "")}
                for x in (edoc.get("关联标的") or [])[:3]
                if isinstance(x, dict) and x.get("name")
            ]
            b_label = cboards[0] if cboards else ename
            sid = _next_story_id(ledger, c8)
            seen_names.update([ename, *cboards])
            ledger["active"].append({
                "id": sid, "name": ename, "source_origin": "event_ledger", "event_ledger_ref": ep.name,
                "stage": stage, "born_date": c8, "stage_entered_date": c8,
                "age_days": 1, "days_in_stage": 1, "ttl_left": STAGE_TTL_DEFAULTS[stage],
                "last_confirmed_date": last_prog.replace("-", ""),
                "core_boards": cboards[:2] if cboards else [ename], "core_mids": mids,
                "core_thesis": str(edoc.get("一句话结论") or f"{ename}产业催化持续跟踪").strip()[:80],
                "falsify_triggers": _normalize_triggers(None, b_label),
                "strikes": _empty_strikes(), "strike_count": 0, "linked_hids": [],
                "latest_progress": f"周度事件台账种子导入（{status_cn}，最近进展 {last_prog}）",
                "last_metrics": {},
                "history": [{"date": c8, "op": "cold_start", "stage_from": "NEW", "stage_to": stage, "note": f"导入 {ep.name}"}],
            })

    if persist:
        _atomic_write_json(cfg.story_ledger_path, ledger)
    return ledger


def stage_a_audit_and_nominate(
    d8: str,
    cfg: FupanConfig,
    board_dict: Dict[str, dict],
    v3_doc: Optional[dict],
    news_items: Sequence[dict],
    hyp_records: Sequence[dict],
    *,
    persist_cold_start: bool = True,
) -> Dict[str, Any]:
    """阶段 A：对每条活跃故事做确定性量化体检，并提名 <=3 条新候选（严格拦截一日游反抽直封主升）。"""
    c8 = _norm_date8(d8)
    ledger = ensure_cold_start(c8, cfg, v3_doc, board_dict, persist=persist_cold_start)
    prev_sd = _prev_board_d1_map(cfg.amv_db, _dash(c8))

    v3_themes = {
        str(t.get("core_l2") or t.get("theme_name") or ""): t
        for t in ((v3_doc or {}).get("macro_themes") or [])
        if isinstance(t, dict)
    }
    hyp_by_id = {str(r.get("id")): r for r in (hyp_records or ()) if isinstance(r, dict) and r.get("id")}

    audits: Dict[str, Dict[str, Any]] = {}
    active_board_set: set[str] = set()

    for st in ledger.get("active") or []:
        sid = str(st.get("id") or "")
        cboards = [str(x) for x in (st.get("core_boards") or []) if str(x)]
        active_board_set.update([str(st.get("name") or ""), *cboards])

        binfo = next((board_dict[bn] for bn in cboards if bn in board_dict), None)
        if binfo is None:
            matched = match_boards_in_text(str(st.get("name") or ""), board_dict, max_hits=1)
            binfo = board_dict.get(matched[0]) if matched else {}
        binfo = binfo or {}

        th_info = next((v3_themes[k] for k in [st.get("name"), *cboards] if k and k in v3_themes), {})
        pct, d1, d5, flow_yi = binfo.get("pct"), binfo.get("d1"), binfo.get("d5"), binfo.get("flow_yi")
        fp_d1 = bool(binfo.get("false_pos_tag"))
        crowd_warn = bool(th_info.get("crowd_warn") or str(th_info.get("lifecycle_stage") or "") == "CROWDED_WARN")
        mids = th_info.get("core_mids") or st.get("core_mids") or []
        mids_total = len(mids)
        mids_above = sum(
            1 for m in mids
            if isinstance(m, dict) and (m.get("bias_ma20") is None or float(m.get("bias_ma20") or 0.0) >= 0.0)
        )

        closed_h = [
            hyp_by_id[str(h)]
            for h in (st.get("linked_hids") or [])
            if str(h) in hyp_by_id and hyp_by_id[str(h)].get("status") in ("hit", "miss")
        ]
        miss_streak = len(closed_h) >= 2 and all(x.get("status") == "miss" for x in closed_h[-2:])
        prev_d1 = (prev_sd.get(binfo.get("code") or "") or prev_sd.get(binfo.get("name") or "") or {}).get("d1")

        signals: List[str] = []
        if fp_d1:
            signals.append("FALSE_POSITIVE_D1")
        if (pct or 0.0) > 0 and (d1 or 0.0) > 0 and not fp_d1 and not crowd_warn:
            if (mids_total > 0 and (mids_above / mids_total) >= 0.5) or (mids_total == 0 and (d5 or 0.0) > 0):
                signals.append("CONFIRMED_UP")
        if (mids_total >= 2 and mids_above / mids_total < 0.5) or miss_streak:
            signals.append("AUTO_STRIKE_A")
        if (
            ((pct or 0.0) <= -2.2 and (flow_yi or 0.0) <= -8.0)
            or ((pct or 0.0) < 0 and (d1 or 0.0) < 0 and prev_d1 is not None and prev_d1 < 0)
            or ((d5 is not None and float(d5) <= -0.25) and (pct or 0.0) < -1.0)
        ):
            signals.append("AUTO_STRIKE_B")
        if (crowd_warn and ((pct or 0.0) < 0 or fp_d1)) or (
            st.get("stage") == "INCUBATE" and int(st.get("days_in_stage") or 0) >= 3 and "CONFIRMED_UP" not in signals
        ):
            signals.append("AUTO_STRIKE_C")
        if int(st.get("ttl_left") or 0) <= 2:
            signals.append("TTL_NEAR_EXPIRY")

        audits[sid] = {
            "id": sid, "name": st.get("name"), "stage": st.get("stage"),
            "stage_cn": STAGE_CN.get(str(st.get("stage")), "观察"),
            "ttl_left": st.get("ttl_left"), "strike_count": st.get("strike_count", 0),
            "board": binfo.get("name") or (cboards[0] if cboards else "—"),
            "pct": pct, "d1": d1, "d5": d5, "flow_yi": flow_yi,
            "v3_grade": binfo.get("v3_grade") or th_info.get("theme_grade") or "D",
            "crowd_score": th_info.get("crowd_score"), "crowd_warn": crowd_warn,
            "false_positive_d1": fp_d1, "mids_above_ma20": mids_above, "mids_total": mids_total,
            "signals": signals,
        }

    priced_u1_boards = {
        bn
        for it in (news_items or ())
        if it.get("priced_status") == "PRICED_IN" and "U1" in str(it.get("kind") or "")
        for bn in (it.get("boards") or [])
    }
    recently_archived = {str(a.get("name") or "") for a in (ledger.get("archived") or [])[-10:] if isinstance(a, dict)}

    candidates: List[Dict[str, Any]] = []
    for th in ((v3_doc or {}).get("macro_themes") or []):
        if not isinstance(th, dict):
            continue
        tname = str(th.get("theme_name") or th.get("core_l2") or "").strip()
        cl2 = str(th.get("core_l2") or tname).strip()
        tg = str(th.get("theme_grade") or "").upper()
        if not tname or tg not in ("S", "A", "B") or tname in active_board_set or cl2 in active_board_set or tname in recently_archived:
            continue
        bi = board_dict.get(cl2) or {}
        prev_b = prev_sd.get(bi.get("code") or "") or prev_sd.get(cl2) or {}
        two_day_up = (bi.get("pct") or 0.0) > 0 and (bi.get("d1") or 0.0) > 0 and (prev_b.get("d1") or 0.0) > 0
        allow_main = bool(tg in ("S", "A") and two_day_up and (bi.get("d5") or 0.0) > 0 and not bool(th.get("crowd_warn")))
        candidates.append({
            "name": tname, "core_boards": [cl2], "channel": f"v3_{tg}级宏主题",
            "pct": bi.get("pct", th.get("theme_pct")), "d1": bi.get("d1"), "d5": bi.get("d5"), "flow_yi": bi.get("flow_yi"),
            "two_day_confirmed": two_day_up, "has_u1_catalyst": cl2 in priced_u1_boards,
            "max_allowed_stage": "MAIN_UP" if allow_main else "INCUBATE",
            "reason": "连续吸金+主线S/A共振，准入主升" if allow_main else "首日或拥挤待验，上限锁死观察孵化(TTL=5)",
        })
        active_board_set.update([tname, cl2])

    l2_ignites = sorted(
        [
            b for b in board_dict.values()
            if b.get("level") == "L2" and (b.get("pct") or 0.0) > 0.6 and (b.get("d1") or 0.0) > 0.03
            and not b.get("false_pos_tag") and b["name"] not in active_board_set and b["name"] not in recently_archived
        ],
        key=lambda x: ((x.get("d1") or 0.0), (x.get("flow_yi") or 0.0)),
        reverse=True,
    )
    for b in l2_ignites[:4]:
        if len(candidates) >= 3:
            break
        prev_b = prev_sd.get(b.get("code") or "") or prev_sd.get(b["name"]) or {}
        two_day_up = (prev_b.get("d1") or 0.0) > 0 and (b.get("d5") or 0.0) > 0
        has_cat = b["name"] in priced_u1_boards
        allow_main = bool(two_day_up and (has_cat or b.get("v3_grade") in ("S", "A")))
        candidates.append({
            "name": b["name"], "core_boards": [b["name"]],
            "channel": "连续2日真金催化" if two_day_up else "单日点火反抽观察",
            "pct": b.get("pct"), "d1": b.get("d1"), "d5": b.get("d5"), "flow_yi": b.get("flow_yi"),
            "two_day_confirmed": two_day_up, "has_u1_catalyst": has_cat,
            "max_allowed_stage": "MAIN_UP" if allow_main else "INCUBATE",
            "reason": "连续>=2日d1>0且d5>0配U1催化，准入主升" if allow_main else "单日超跌反抽或5日份额未转正，上限硬锁观察孵化(INCUBATE, TTL=5)",
        })

    md_lines: List[str] = ["## 七、活跃故事台账与证伪进度（阶段B在 ops.json[\"story_ops\"] 输出动作，禁改已锁证伪线）"]
    if not ledger.get("active"):
        md_lines.append("- 当前无活跃故事。")
    else:
        for st in ledger["active"]:
            sid = st["id"]
            au = audits.get(sid) or {}
            sigs = "、".join(au.get("signals") or []) or "平稳"
            trigs = st.get("falsify_triggers") or {}
            t_short = trigs.get("price", "") if isinstance(trigs, dict) else (trigs[0] if trigs else "")
            md_lines.append(
                f"- `{sid}` **{st['name']}**〔{STAGE_CN.get(st['stage'], st['stage'])} · 剩余{st.get('ttl_left')}天 · 记振{st.get('strike_count', 0)}/3〕："
                f"今日 {au.get('board')} {_fmt_pct(au.get('pct'))} / d1={_fmt_num(au.get('d1'), 3, True)} / 主力={_fmt_num(au.get('flow_yi'), 1, True)}亿"
                f"｜信号：`{sigs}`｜锁定证伪线：{t_short[:42]}"
            )
    if candidates:
        md_lines.append("- **潜在新故事提名（一日游防呆已拦截）**：")
        for c in candidates[:3]:
            md_lines.append(
                f"  - **{c['name']}**（{_fmt_pct(c.get('pct'))} / d1={_fmt_num(c.get('d1'), 3, True)} / d5={_fmt_num(c.get('d5'), 3, True)} / 主力={_fmt_num(c.get('flow_yi'), 1, True)}亿）"
                f" → 准入上限：**{STAGE_CN.get(c['max_allowed_stage'], c['max_allowed_stage'])}**（{c['reason']}）"
            )

    return {
        "active_snapshot": copy.deepcopy(ledger.get("active") or []),
        "audits": audits,
        "candidates": candidates[:3],
        "brief_md": "\n".join(md_lines),
    }
