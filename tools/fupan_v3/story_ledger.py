# -*- coding: utf-8 -*-
"""fupan_v3/story_ledger.py · 故事台账阶段 B 防挪球门校验与阶段 C 快照幂等回放引擎（<=450L）。"""
from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .config import FupanConfig, _fmt_num, _fmt_pct, _norm_date8, _read_json
from .story_audit import (
    MAX_ACTIVE_STORIES,
    MAX_ARCHIVED_STORIES,
    STAGE_CN,
    STAGE_RANK,
    STAGE_TTL_DEFAULTS,
    _atomic_write_json,
    _count_strikes,
    _empty_strikes,
    _next_story_id,
    _normalize_triggers,
    ensure_cold_start,
    load_story_ledger,
    snapshot_dir_for,
    stage_a_audit_and_nominate,
)

__all__ = [
    "MAX_ACTIVE_STORIES",
    "MAX_ARCHIVED_STORIES",
    "STAGE_CN",
    "STAGE_RANK",
    "STAGE_TTL_DEFAULTS",
    "apply_story_ops",
    "ensure_cold_start",
    "load_story_ledger",
    "snapshot_dir_for",
    "stage_a_audit_and_nominate",
]


_LEDGER_LOCK = threading.Lock()


def apply_story_ops(
    *,
    d8: str,
    ledger_path: Path,
    story_ops: Sequence[dict],
    pack: Optional[dict] = None,
    cfg: Optional[FupanConfig] = None,
    idempotent_same_day: bool = True,
) -> Dict[str, Any]:
    """阶段 C：基于 .story_snapshots/{YYYYMMDD}_pre.json 幂等回放 + 防挪球门校验 + TTL 自动衰减与归档。"""
    c8 = _norm_date8(d8)
    with _LEDGER_LOCK:
        return _apply_story_ops_locked(
            c8=c8, ledger_path=ledger_path, story_ops=story_ops,
            pack=pack, cfg=cfg, idempotent_same_day=idempotent_same_day,
        )


def _apply_story_ops_locked(
    *,
    c8: str,
    ledger_path: Path,
    story_ops: Sequence[dict],
    pack: Optional[dict],
    cfg: Optional[FupanConfig],
    idempotent_same_day: bool,
) -> Dict[str, Any]:
    snap_dir = snapshot_dir_for(ledger_path)
    pre_snap = snap_dir / f"{c8}_pre.json"
    warnings: List[str] = []
    replayed = False

    story_block = (pack or {}).get("story_pack") or {}
    audits: Dict[str, dict] = story_block.get("audits") or {}
    candidates_by_name: Dict[str, dict] = {
        str(c.get("name")): c for c in (story_block.get("candidates") or []) if isinstance(c, dict) and c.get("name")
    }

    if idempotent_same_day and pre_snap.is_file():
        base_doc, err = _read_json(pre_snap)
        if not isinstance(base_doc, dict) or not isinstance(base_doc.get("active"), list):
            raise RuntimeError(f"故事台账盘前快照损坏，拒绝非幂等二次扣减：{pre_snap} ({err})")
        if str(base_doc.get("last_applied_trade_date") or "") == c8:
            raise RuntimeError(f"故事台账盘前快照已被当日盘后状态污染（last_applied_trade_date={c8}）：{pre_snap}")
        ledger = base_doc
        replayed = True
    else:
        if not ledger_path.is_file() and cfg is not None:
            ledger = ensure_cold_start(c8, cfg, None, (pack or {}).get("board_dict") or {}, persist=False)
        else:
            ledger = load_story_ledger(ledger_path, c8)
            if str(ledger.get("last_applied_trade_date") or "") == c8:
                raise RuntimeError(f"当日故事台账已应用但缺少盘前快照 {pre_snap}，拒绝重复扣减 TTL")
        snap_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(pre_snap, copy.deepcopy(ledger))
        for old_p in sorted(snap_dir.glob("*_pre.json"))[:-10]:
            try:
                old_p.unlink()
            except OSError:
                pass

    ops_by_id: Dict[str, dict] = {}
    spawn_ops: List[dict] = []
    for raw_op in story_ops or ():
        if not isinstance(raw_op, dict):
            continue
        op_kind = str(raw_op.get("op") or "keep").strip().lower()
        if op_kind == "spawn":
            spawn_ops.append(raw_op)
        elif raw_op.get("id"):
            ops_by_id[str(raw_op["id"]).strip()] = raw_op

    next_active: List[dict] = []
    spawned_ids: List[str] = []
    archived_ids: List[str] = []

    prior_applied = str(ledger.get("last_applied_trade_date") or "")
    for st in ledger.get("active") or []:
        rec = copy.deepcopy(st)
        sid = str(rec.get("id") or "")
        old_stage = str(rec.get("stage") or "INCUBATE")
        born_today_seed = (str(rec.get("born_date") or "") == c8) and (prior_applied != c8)
        if born_today_seed:
            rec["age_days"] = max(1, int(rec.get("age_days") or 1))
            rec["days_in_stage"] = max(1, int(rec.get("days_in_stage") or 1))
            rec["ttl_left"] = int(rec.get("ttl_left") or STAGE_TTL_DEFAULTS.get(old_stage, 5))
        else:
            rec["age_days"] = int(rec.get("age_days") or 0) + 1
            rec["days_in_stage"] = int(rec.get("days_in_stage") or 0) + 1
            rec["ttl_left"] = int(rec.get("ttl_left") or STAGE_TTL_DEFAULTS.get(old_stage, 5)) - 1
        rec["falsify_triggers"] = _normalize_triggers(rec.get("falsify_triggers"), rec.get("name") or "核心板块")
        strikes = rec.setdefault("strikes", _empty_strikes())

        au = audits.get(sid) or {}
        auto_sigs = set(au.get("signals") or [])
        if au:
            rec["last_metrics"] = {
                k: au.get(k)
                for k in ("board", "pct", "d1", "d5", "flow_yi", "v3_grade", "crowd_score", "crowd_warn", "false_positive_d1", "mids_above_ma20", "mids_total")
            } | {"asof": c8}

        # 硬锁 ②：阶段 A 量化 AUTO_STRIKE 强制记振，模型写 keep 不可豁免
        strikes_added: List[str] = []
        for skey, sig_code, def_reason in (
            ("A", "AUTO_STRIKE_A", "核心中军跌破20日线或关联假设连续证伪"),
            ("B", "AUTO_STRIKE_B", "板块放量下跌且主力净流/份额同步转负"),
            ("C", "AUTO_STRIKE_C", "高位拥挤分歧或观察期迟迟未获资金确认"),
        ):
            if sig_code in auto_sigs and not (strikes.get(skey) or {}).get("active"):
                strikes[skey] = {"active": True, "date": c8, "reason": def_reason, "source": "stage_a_quant"}
                strikes_added.append(skey)

        uop = ops_by_id.get(sid) or {}
        op_kind = str(uop.get("op") or "auto_keep").strip().lower()

        # 硬锁 ①：严禁篡改建档时冻结的 core_thesis 与 falsify_triggers
        if any(uop.get(imm_k) is not None for imm_k in ("core_thesis", "falsify_triggers", "born_date")):
            warnings.append(f"IMMUTABLE_LOCKED:{sid}:已丢弃企图篡改冻结逻辑或证伪线的字段")

        if uop.get("latest_progress"):
            rec["latest_progress"] = str(uop["latest_progress"]).strip()[:120]
        elif au.get("pct") is not None:
            rec["latest_progress"] = (
                f"{c8} {au.get('board')} 涨跌 {_fmt_pct(au.get('pct'))}，d1 {_fmt_num(au.get('d1'), 3, True)}，主力 {_fmt_num(au.get('flow_yi'), 1, True)}亿"
            )
        for hid in uop.get("linked_hids") or ():
            hs = str(hid).strip()
            if hs and hs not in rec.setdefault("linked_hids", []):
                rec["linked_hids"].append(hs)

        if op_kind == "strike":
            sk = str(uop.get("strike_key") or "A").upper()
            sk = sk if sk in ("A", "B", "C") else "A"
            if not (strikes.get(sk) or {}).get("active"):
                strikes[sk] = {
                    "active": True,
                    "date": c8,
                    "reason": str(uop.get("strike_reason") or uop.get("latest_progress") or "阶段B语义记振")[:80],
                    "source": "stage_b_llm",
                }
                strikes_added.append(sk)

        confirmed_up = "CONFIRMED_UP" in auto_sigs and not strikes_added
        ck = str(uop.get("clear_strike") or "").upper()
        if ck in ("A", "B", "C"):
            cur_st = strikes.get(ck) or {}
            if cur_st.get("source") == "stage_a_quant":
                warnings.append(f"CLEAR_BLOCKED_QUANT_STRIKE:{sid}:{ck}:阶段A量化记振严禁豁免清除")
            elif op_kind in ("keep", "auto_keep"):
                warnings.append(f"CLEAR_BLOCKED_ON_KEEP:{sid}:{ck}:keep动作禁止顺手清除记振")
            elif confirmed_up and op_kind == "advance":
                strikes[ck] = {"active": False, "date": None, "reason": None, "source": None}

        scnt = _count_strikes(strikes)
        rec["strike_count"] = scnt
        new_stage = old_stage
        archive_reason: Optional[str] = None

        if op_kind == "invalidate":
            archive_reason = "invalidated"
        elif scnt >= 3:
            archive_reason = "three_strikes"
        else:
            if op_kind == "advance" and confirmed_up and "FALSE_POSITIVE_D1" not in auto_sigs:
                if old_stage in ("INCUBATE", "DIVERGE") and scnt == 0:
                    new_stage, rec["ttl_left"] = "MAIN_UP", STAGE_TTL_DEFAULTS["MAIN_UP"]
                elif old_stage == "MAIN_UP":
                    rec["ttl_left"] = min(STAGE_TTL_DEFAULTS["MAIN_UP"], rec["ttl_left"] + 2)
            elif op_kind == "advance" and not confirmed_up:
                warnings.append(f"ADVANCE_BLOCKED:{sid}:当日未获价量双正确认，禁止晋升")

            if confirmed_up and new_stage == old_stage and scnt == 0:
                rec["last_confirmed_date"] = c8
                rec["ttl_left"] = min(STAGE_TTL_DEFAULTS.get(new_stage, 5), rec["ttl_left"] + 2)

            if scnt >= 2 and new_stage in ("MAIN_UP", "DIVERGE", "INCUBATE"):
                new_stage, rec["ttl_left"] = "FADE", min(max(1, rec["ttl_left"]), STAGE_TTL_DEFAULTS["FADE"])
            elif scnt == 1 and new_stage == "MAIN_UP":
                new_stage, rec["ttl_left"] = "DIVERGE", min(max(1, rec["ttl_left"]), STAGE_TTL_DEFAULTS["DIVERGE"])

            if rec["ttl_left"] <= 0:
                if new_stage == "MAIN_UP":
                    new_stage, rec["ttl_left"] = "DIVERGE", STAGE_TTL_DEFAULTS["DIVERGE"]
                elif new_stage == "DIVERGE":
                    new_stage, rec["ttl_left"] = "FADE", STAGE_TTL_DEFAULTS["FADE"]
                else:
                    archive_reason = "ttl_expired"

        if archive_reason:
            archived_ids.append(sid)
            ledger.setdefault("archived", []).append({
                "id": sid, "name": rec.get("name"), "stage_at_archive": old_stage,
                "born_date": rec.get("born_date"), "archived_date": c8,
                "archive_reason": archive_reason, "core_thesis": rec.get("core_thesis"),
                "final_note": rec.get("latest_progress") or archive_reason,
            })
            continue

        if new_stage != old_stage:
            rec["stage"], rec["stage_entered_date"], rec["days_in_stage"] = new_stage, c8, 1
        rec.setdefault("history", []).append({
            "date": c8, "op": op_kind, "stage_from": old_stage, "stage_to": new_stage,
            "strikes_added": strikes_added, "signals": sorted(auto_sigs),
            "note": str(rec.get("latest_progress") or "")[:90],
        })
        rec["history"] = rec["history"][-20:]
        next_active.append(rec)

    existing_names = {str(x.get("name") or "") for x in next_active} | {
        b for x in next_active for b in (x.get("core_boards") or [])
    }
    for sp in spawn_ops:
        sname = str(sp.get("name") or "").strip()
        if not sname or sname in existing_names:
            continue
        thesis = str(sp.get("core_thesis") or "").strip()[:100]
        if not thesis:
            warnings.append(f"SPAWN_SKIPPED:{sname}:缺少core_thesis")
            continue
        cboards = [str(x).strip() for x in (sp.get("core_boards") or [sname]) if str(x).strip()][:2]
        cand_meta = candidates_by_name.get(sname) or next((candidates_by_name[b] for b in cboards if b in candidates_by_name), {})
        max_stage = str(cand_meta.get("max_allowed_stage") or "INCUBATE").upper()
        req_stage = str(sp.get("target_stage") or "INCUBATE").upper()
        req_stage = req_stage if req_stage in ("INCUBATE", "MAIN_UP") else "INCUBATE"
        if req_stage == "MAIN_UP" and max_stage != "MAIN_UP":
            req_stage = "INCUBATE"
            warnings.append(f"SPAWN_CLAMPED_TO_INCUBATE:{sname}:未满足连买>=2日双正或S/A主线门槛")

        ledger["active"] = next_active
        sid = _next_story_id(ledger, c8)
        next_active.append({
            "id": sid, "name": sname, "source_origin": "candidate_spawn", "event_ledger_ref": None,
            "stage": req_stage, "born_date": c8, "stage_entered_date": c8,
            "age_days": 1, "days_in_stage": 1, "ttl_left": STAGE_TTL_DEFAULTS[req_stage],
            "last_confirmed_date": c8, "core_boards": cboards,
            "core_mids": [x for x in (sp.get("core_mids") or []) if isinstance(x, dict)][:4],
            "core_thesis": thesis,
            "falsify_triggers": _normalize_triggers(sp.get("falsify_triggers"), cboards[0] if cboards else sname),
            "strikes": _empty_strikes(), "strike_count": 0,
            "linked_hids": [str(h) for h in (sp.get("linked_hids") or []) if str(h).strip()],
            "latest_progress": str(sp.get("latest_progress") or thesis)[:120],
            "last_metrics": {"asof": c8},
            "history": [{"date": c8, "op": "spawn", "stage_from": "NEW", "stage_to": req_stage, "note": thesis[:80]}],
        })
        spawned_ids.append(sid)
        existing_names.update([sname, *cboards])

    if len(next_active) > MAX_ACTIVE_STORIES:
        next_active.sort(
            key=lambda r: (
                STAGE_RANK.get(str(r.get("stage")), 0),
                -int(r.get("strike_count") or 0),
                int(r.get("ttl_left") or 0),
                str(r.get("last_confirmed_date") or ""),
            ),
            reverse=True,
        )
        for ev in next_active[MAX_ACTIVE_STORIES:]:
            archived_ids.append(str(ev.get("id")))
            ledger.setdefault("archived", []).append({
                "id": ev.get("id"), "name": ev.get("name"), "stage_at_archive": ev.get("stage"),
                "born_date": ev.get("born_date"), "archived_date": c8, "archive_reason": "evicted_by_cap",
                "core_thesis": ev.get("core_thesis"), "final_note": "活跃池满5条按优先级末位归档",
            })
        next_active = next_active[:MAX_ACTIVE_STORIES]

    ledger["active"] = next_active
    ledger["archived"] = (ledger.get("archived") or [])[-MAX_ARCHIVED_STORIES:]
    ledger["updated_asof"] = c8
    ledger["last_applied_trade_date"] = c8
    _atomic_write_json(ledger_path, ledger)

    return {
        "ok": True,
        "idempotent_replayed": replayed,
        "active_count": len(next_active),
        "spawned": spawned_ids,
        "archived": archived_ids,
        "warnings": warnings,
        "active": next_active,
    }
