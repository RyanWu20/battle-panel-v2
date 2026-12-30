# -*- coding: utf-8 -*-
"""fupan_v3/board_matrix.py · 三大防呆判据、全量板块字典（含历史SQLite降级）、v3攻防矩阵与持仓选股R3排雷。"""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .calendar_events import is_rebalance_calendar_day
from .config import FupanConfig, _code6, _fmt_num, _fmt_pct, _ro_connect, _v3_cn, ensure_legacy_tools_syspath

_RE_REBALANCE_KW = re.compile(r"样本股调整|指数调仓|成分股调整|MSCI|富时罗素|沪深300.*调整|中证500.*调整")


def classify_down_day_d1_trap(pct: Optional[float], d1: Optional[float], resid: Optional[float] = None) -> Optional[str]:
    """防呆 1：下跌日 d1 > 0 换手残差虚正拦截。"""
    if pct is None or d1 is None:
        return None
    if pct < 0 and d1 > 0:
        return "[⚠分母抗跌]" if (resid is not None and resid <= 0) else "[⚠虚正·下跌换手分歧]"
    return None


def compute_guardrails(
    d8: str,
    fund_doc: Optional[dict],
    etf_min_doc: Optional[dict],
    board_dict: Dict[str, dict],
    news_texts: Sequence[str],
    *,
    trading_dates_asc: Optional[Sequence[str]] = None,
) -> List[str]:
    """计算三大确定性防呆硬标签（供简报顶部与 pack.json 消费）。"""
    tags: List[str] = []
    false_pos = [b["name"] for b in board_dict.values() if b.get("level") == "L2" and b.get("false_pos_tag")]
    if false_pos:
        sample = "、".join(false_pos[:5]) + ("等" if len(false_pos) > 5 else "")
        tags.append(
            f"[⚠虚正·下跌换手分歧] 行业板块共 {len(false_pos)} 个下跌日份额微正板块（{sample}），"
            f"已硬性移出正面进攻/潜伏榜，严禁误判资金吸金"
        )

    broad_net_yi = None
    if isinstance(fund_doc, dict) and isinstance(fund_doc.get("dragon_team"), dict):
        dt_blk = fund_doc["dragon_team"]
        broad_net_yi = dt_blk.get("broad_net_yi") if dt_blk.get("broad_net_yi") is not None else dt_blk.get("net_yi")
    s2_hit, min_grade, s6_cnt = False, "无", 0
    if isinstance(etf_min_doc, dict):
        prot = etf_min_doc.get("protection") or {}
        if isinstance(prot, dict):
            min_grade = str(prot.get("grade") or prot.get("level") or "无")
            s2_hit = bool(prot.get("s2_hit") or prot.get("hit") or min_grade not in ("无", "none", ""))
            s6_cnt = int(prot.get("s6_count") or prot.get("tail30_ge40_count") or 0)
            if not s6_cnt and isinstance(prot.get("items"), list):
                s6_cnt = sum(1 for it in prot["items"] if float(it.get("tail30") or 0) >= 0.40)
        struct = etf_min_doc.get("structure") or {}
        if not s6_cnt and isinstance(struct, dict):
            items = struct.get("broad") or struct.get("items") or []
            if isinstance(items, list):
                s6_cnt = sum(1 for it in items if float(it.get("tail30") or 0) >= 0.40)

    l2_flows = [float(b["flow_yi"]) for b in board_dict.values() if b.get("level") == "L2" and b.get("flow_yi") is not None]
    min_l2_flow = min(l2_flows) if l2_flows else 0.0
    if broad_net_yi is not None and float(broad_net_yi) > 0 and (not s2_hit or min_grade in ("无", "none", "")):
        msg = f"[左侧配置申购·未达盘中护盘放量门槛·禁判国家队护盘] 宽基净申购 {float(broad_net_yi):+.2f}亿，分钟判级={min_grade}"
        if min_l2_flow <= -15.0:
            msg += f"；叠加行业主力大额砸盘（最大单板块 {min_l2_flow:+.1f}亿）→ [⚠宽基申购与行业主力砸盘剪刀差]"
        tags.append(msg)

    cal_hit, cal_reason = is_rebalance_calendar_day(d8, trading_dates_asc=trading_dates_asc)
    news_rebal = any(_RE_REBALANCE_KW.search(str(t)) for t in (news_texts or ()))
    if (s6_cnt >= 5 and not s2_hit) or cal_hit or news_rebal:
        why = []
        if s6_cnt >= 5 and not s2_hit:
            why.append(f"宽基尾盘30分钟成交占比超40%达{s6_cnt}只且未达盘中护盘门槛")
        if cal_hit:
            why.append(cal_reason)
        if news_rebal:
            why.append("快讯/公告含样本调整关键词")
        tags.append(f"[⚠尾盘被动调仓/交割放量嫌疑·禁判增量抢筹] {'；'.join(why)}")
    return tags


def _load_board_flow_map(cfg: FupanConfig, target_dash: str) -> Dict[str, float]:
    con = _ro_connect(cfg.amv_db)
    if con is None:
        return {}
    try:
        rows = con.execute("SELECT board_code, flow_main FROM board_flow WHERE date=? AND flow_main IS NOT NULL", (target_dash,)).fetchall()
        return {str(c): round(float(v) / 1e4, 2) for c, v in rows}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def _load_sector_d1_d5(cfg: FupanConfig, target_dash: str) -> Dict[str, dict]:
    con = _ro_connect(cfg.amv_db)
    if con is None:
        return {}
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(sector_daily)").fetchall()}
        code_col = "code" if "code" in cols else "board_code"
        sel_cols = [code_col, "share", "d1", "d5"] + [c for c in ("resid", "name", "level", "pct") if c in cols]
        out: Dict[str, dict] = {}
        for row in con.execute(f"SELECT {', '.join(sel_cols)} FROM sector_daily WHERE date=?", (target_dash,)).fetchall():
            rmap = dict(zip(sel_cols, row))
            out[str(rmap[code_col])] = {
                "share": float(rmap["share"]) * 100.0 if rmap.get("share") is not None else None,
                "d1": float(rmap["d1"]) * 100.0 if rmap.get("d1") is not None else None,
                "d5": float(rmap["d5"]) * 100.0 if rmap.get("d5") is not None else None,
                "resid": float(rmap["resid"]) if rmap.get("resid") is not None else None,
                "name": str(rmap.get("name") or ""),
                "level": str(rmap.get("level") or ""),
                "pct": float(rmap["pct"]) if rmap.get("pct") is not None else None,
            }
        return out
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def build_board_dict(
    cfg: FupanConfig,
    target_dash: str,
    sector_temp_doc: Optional[dict],
    v3_doc: Optional[dict],
) -> Dict[str, dict]:
    """构建全量板块检索字典（当历史回放拦截未来 sector_temp_latest.json 时自动从 amv_board.db 历史行回填）。"""
    flow_map = _load_board_flow_map(cfg, target_dash)
    sd_map = _load_sector_d1_d5(cfg, target_dash)
    v3_by_code = (v3_doc or {}).get("by_code") or {}
    v3_by_name = {str(v.get("name") or ""): v for v in v3_by_code.values() if isinstance(v, dict) and v.get("name")}

    out: Dict[str, dict] = {}
    boards = (sector_temp_doc or {}).get("boards") or []
    if not boards and sd_map:
        boards = [
            {"code": code, "name": info.get("name") or code, "level": info.get("level") or "L2", "pct": info.get("pct")}
            for code, info in sd_map.items()
            if info.get("name")
        ]

    for b in boards:
        if not isinstance(b, dict) or not b.get("name"):
            continue
        code, name, level = str(b.get("code") or ""), str(b.get("name") or ""), str(b.get("level") or "")
        sd = sd_map.get(code) or {}
        pct = b.get("pct") if b.get("pct") is not None else (b.get("chg_pct") if b.get("chg_pct") is not None else sd.get("pct"))
        pct_f = float(pct) if pct is not None else None
        d1 = sd.get("d1")
        if d1 is None and b.get("weight_delta") is not None:
            d1 = round(float(b["weight_delta"]) * 100.0, 4)
        amv_pct = float(b["amv_pct"]) if b.get("amv_pct") is not None else None
        v3_info = v3_by_code.get(code) or v3_by_name.get(name) or {}

        rec = {
            "code": code, "name": name, "level": level, "state": str(b.get("state") or ""),
            "pct": round(pct_f, 2) if pct_f is not None else None,
            "d1": round(d1, 4) if d1 is not None else None,
            "d5": round(sd["d5"], 4) if sd.get("d5") is not None else None,
            "amv_pct": round(amv_pct, 2) if amv_pct is not None else None,
            "flow_yi": flow_map.get(code),
            "v3_grade": str(v3_info.get("grade") or ""),
            "v3_state": str(v3_info.get("state") or ""),
            "v3_label": str(v3_info.get("label") or ""),
            "false_pos_tag": classify_down_day_d1_trap(pct_f, d1, sd.get("resid")),
        }
        if name not in out or level == "L2":
            out[name] = rec
    return out


def _board_contrib_note(cfg: FupanConfig, board_code: str, target_dash: str) -> str:
    if not board_code:
        return ""
    con_amv, con_ths = _ro_connect(cfg.amv_db), _ro_connect(cfg.ths_db)
    if con_amv is None or con_ths is None:
        for c in (con_amv, con_ths):
            if c:
                c.close()
        return ""
    try:
        ensure_legacy_tools_syspath(cfg.tools_dir)
        import amv_contrib  # noqa: PLC0415
        mem = [r[0] for r in con_ths.execute("SELECT stock_code FROM board_member WHERE board_code=?", (board_code,)).fetchall()]
        dates = [r[0] for r in con_amv.execute("SELECT DISTINCT date FROM stock_amv WHERE date<=? ORDER BY date DESC LIMIT 2", (target_dash,)).fetchall()]
        if not mem or len(dates) < 2:
            return ""
        parts = amv_contrib.board_parts(con_amv, mem, dates[1], dates[0])
        if isinstance(parts, dict) and isinstance(top := (parts.get("top") or parts.get("leaders") or []), list) and top:
            nm, sh = top[0].get("name") or top[0].get("code") or "", top[0].get("share") or top[0].get("pct")
            if nm and sh is not None:
                return f"首位贡献 {nm}({float(sh):.0f}%·{'单票驱动' if abs(float(sh)) >= 35 else '梯队普涨'})"
        return ""
    except Exception:  # noqa: BLE001
        return ""
    finally:
        con_amv.close()
        con_ths.close()


def build_v3_and_matrix(
    cfg: FupanConfig,
    target_dash: str,
    v3_doc: Optional[dict],
    board_dict: Dict[str, dict],
) -> Tuple[str, str, Dict[str, Any]]:
    v3_lines: List[str] = []
    v3_meta = (v3_doc or {}).get("meta") or {}
    v3_asof = str(v3_meta.get("asof") or "")
    mkt_state3 = str(v3_meta.get("mkt_state3") or "—")
    macro_themes = (v3_doc or {}).get("macro_themes") or []
    by_code = (v3_doc or {}).get("by_code") or {}
    parasite_n = v3_meta.get("parasite_filtered") or v3_meta.get("parasites_filtered") or sum(
        1 for v in by_code.values() if isinstance(v, dict) and v.get("is_parasite")
    )
    broken_list = [
        v.get("name") for v in by_code.values()
        if isinstance(v, dict) and str(v.get("grade") or "") == "C" and "BROKEN" in str(v.get("state") or "").upper()
    ][:6]

    if not v3_doc:
        v3_lines.append("- **主线周期雷达**：缺（主线快照未就绪或历史回放防未来拦截）")
    else:
        stale_tag = "" if v3_asof == target_dash else f"〔⚠过期:{v3_asof}〕"
        v3_lines.append(
            f"- **主线周期雷达**{stale_tag}：大盘多空周期为「{mkt_state3}」，收敛宏主题 **{len(macro_themes)}** 条"
            + (f"，拦截寄生概念 **{parasite_n}** 个" if parasite_n else "")
            + (f"；真破位（C级·破位走坏）：{'、'.join(broken_list)}" if broken_list else "")
        )
        for th in macro_themes[:6]:
            tname, tg = th.get("theme_name") or th.get("core_l2") or "—", th.get("theme_grade") or "—"
            stage = _v3_cn(th.get("lifecycle_cn") or th.get("lifecycle_stage") or "—")
            warn = " `[⚠拥挤预警]`" if str(th.get("lifecycle_stage") or "") == "CROWDED_WARN" else ""
            b_info = board_dict.get(str(th.get("core_l2") or "")) or {}
            conflict = f" `[⚠主线周期滞后·当日主力出逃{b_info['flow_yi']:+.1f}亿]`" if (
                b_info.get("flow_yi") is not None and b_info["flow_yi"] <= -15.0 and (b_info.get("pct") or 0) < -1.0
            ) else ""
            v3_lines.append(f"  - **{tname}**（{tg}级 · {stage} · {_fmt_pct(th.get('theme_pct'), 2)}）{warn}{conflict}")

    l2_list = [b for b in board_dict.values() if b.get("level") == "L2" and b.get("pct") is not None]
    ignites = sorted([b for b in l2_list if (b["pct"] or 0) > 0 and (b.get("d1") or 0) > 0], key=lambda x: ((x.get("d1") or 0), (x.get("flow_yi") or 0)), reverse=True)[:3]
    used_codes = {b["code"] for b in ignites}
    outflows = sorted(
        [
            b for b in l2_list
            if b["code"] not in used_codes and (
                ((b["pct"] or 0) <= -0.5 and ((b.get("amv_pct") or 0) > 0 or (b.get("d1") or 0) > 0))
                or ((b["pct"] or 0) < 0 and (b.get("d1") or 0) < 0) or bool(b.get("false_pos_tag"))
            )
        ],
        key=lambda x: (x.get("flow_yi") if x.get("flow_yi") is not None else 0.0, x.get("d1") or 0.0),
    )[:4]
    used_codes.update(b["code"] for b in outflows)
    lurks = sorted(
        [b for b in l2_list if b["code"] not in used_codes and 0.0 <= (b["pct"] or -99) < 1.2 and (b.get("d1") or 0) > 0 and not b.get("false_pos_tag")],
        key=lambda x: (x.get("d5") if x.get("d5") is not None else (x.get("d1") or 0.0)), reverse=True,
    )[:3]

    contrib_notes = {c: _board_contrib_note(cfg, c, target_dash) for c in [b["code"] for b in ignites[:2]] + [b["code"] for b in outflows[:1]]}

    def _row_entry(bucket: str, b: dict, idx: int) -> dict:
        notes = [b["false_pos_tag"]] if b.get("false_pos_tag") else []
        if bucket == "真共振点火" and idx == 0 and b.get("v3_grade") in ("C", "D", ""):
            notes.append("[⚠主线周期滞后·首日拐点待次日确认]")
        elif bucket == "虚火/出逃" and b.get("v3_grade") in ("S", "A", "B") and (b.get("flow_yi") or 0) <= -15.0:
            notes.append("[⚠主线周期滞后·当日主力出逃]")
        if cn := contrib_notes.get(b["code"]):
            notes.append(cn)
        return {
            "bucket": bucket, "name": b["name"], "pct": b["pct"], "d1": b.get("d1"), "d5": b.get("d5"),
            "flow_yi": b.get("flow_yi"),
            "v3": f"{b.get('v3_grade') or 'D'}级·{_v3_cn(b.get('v3_label') or b.get('v3_state') or '观察')}",
            "note": " ".join(notes) if notes else "—",
        }

    matrix_rows = (
        [_row_entry("真共振点火", b, i) for i, b in enumerate(ignites)]
        + [_row_entry("虚火/出逃", b, i) for i, b in enumerate(outflows)]
        + [_row_entry("冷门真潜伏", b, i) for i, b in enumerate(lurks)]
    )
    md_lines = ["| 阵营 | 行业板块 | 涨幅 | 份额日变(百分点) | 主力净额(亿) | 主线评级 | 冲突/驱动注记 |", "|---|---|---:|---:|---:|---|---|"]
    for r in matrix_rows[:10]:
        md_lines.append(f"| {r['bucket']} | {r['name']} | {_fmt_pct(r['pct'], 2)} | {_fmt_num(r['d1'], 3, True)} | {_fmt_num(r['flow_yi'], 2, True)} | {r['v3']} | {r['note']} |")
    if not matrix_rows:
        md_lines.append("| — | 今日无有效行业板块数据 | — | — | — | — | — |")

    return "\n".join(v3_lines), "\n".join(md_lines), {
        "mkt_state3": mkt_state3, "v3_asof": v3_asof, "macro_themes": macro_themes[:6], "matrix_rows": matrix_rows[:10],
    }


def _is_repo_code(c6: str) -> bool:
    return bool(c6) and (c6 == "888880" or c6.startswith(("204", "1318")))


def build_selection_risk_qa(
    target_dash: str,
    sel_doc: Optional[dict],
    v3_doc: Optional[dict],
    score_doc: Optional[dict],
    dna_doc: Optional[dict],
    account_doc: Optional[dict],
    watchlist_doc: Optional[dict] = None,
    sel_pool_doc: Optional[dict] = None,
    real_pos_doc: Optional[dict] = None,
) -> Tuple[str, List[dict]]:
    v3_by_name = {str(v["name"]): v for v in ((v3_doc or {}).get("by_code") or {}).values() if isinstance(v, dict) and v.get("name")}
    v3_stock = (v3_doc or {}).get("stock_summary") or {}

    score_by_c6: Dict[str, dict] = {}
    if score_doc and str(((score_doc.get("meta") or {}).get("asof")) or "") == target_dash:
        rows = score_doc.get("rows") or []
        score_by_c6 = (
            {_code6(k): v for k, v in rows.items() if isinstance(v, dict)}
            if isinstance(rows, dict)
            else {_code6(v.get("code") or v.get("code6")): v for v in rows if isinstance(v, dict)}
        )
    dna_events = ((dna_doc or {}).get("events") or {}) if str(((dna_doc or {}).get("meta") or {}).get("asof") or "") == target_dash else {}

    sel_by_c6: Dict[str, dict] = {}
    for g in (sel_doc or {}).get("groups") or []:
        if isinstance(g, dict):
            for r in g.get("rows") or []:
                if isinstance(r, dict) and (c6 := _code6(r.get("code6") or r.get("code"))):
                    sel_by_c6.setdefault(c6, r)

    mmdd = target_dash.replace("-", "")[4:8]
    targets: List[dict] = []
    seen: set[str] = set()

    def _add_target(raw_code: Any, raw_name: Any, src_label: str) -> None:
        c6 = _code6(raw_code)
        if not c6 or len(c6) != 6 or not c6.isdigit() or _is_repo_code(c6) or c6 in seen:
            return
        seen.add(c6)
        sr = sel_by_c6.get(c6) or {}
        ml = sr.get("mainline") or {}
        targets.append({
            "code6": c6, "name": str(raw_name or sr.get("name") or c6), "src": src_label,
            "pct": sr.get("pct"), "v2_g": str(ml.get("g") or ""), "v2_sn": str(ml.get("sn") or ""),
        })

    for h in (account_doc or {}).get("positions") or (account_doc or {}).get("holdings") or []:
        if isinstance(h, dict):
            try:
                if h.get("qty") is not None and float(h["qty"]) <= 0:
                    continue
            except (TypeError, ValueError):
                pass
            _add_target(h.get("code") or h.get("ts_code"), h.get("name"), "持仓")

    wl_groups = [g for g in ((watchlist_doc or {}).get("groups") or []) if isinstance(g, dict)]
    wl_items = [it for it in ((watchlist_doc or {}).get("items") or []) if isinstance(it, dict)]
    hold_gids = {str(g.get("id") or "") for g in wl_groups if str(g.get("kind") or "stock") == "stock" and str(g.get("name") or "").strip() == "持仓"}
    for it in wl_items:
        if str(it.get("kind") or "stock") == "stock" and str(it.get("group") or "") in hold_gids:
            _add_target(it.get("code"), it.get("name"), "持仓")

    if isinstance(real_pos_doc, dict) and str(real_pos_doc.get("status") or "").upper() != "DISCONNECTED":
        if str((real_pos_doc.get("meta") or {}).get("trade_date") or real_pos_doc.get("trade_date") or "") == target_dash:
            for h in real_pos_doc.get("positions") or []:
                if isinstance(h, dict) and float(h.get("qty") or 0) > 0:
                    _add_target(h.get("code") or h.get("ts_code"), h.get("name"), "持仓")

    mmdd_gids = {str(g.get("id") or "") for g in wl_groups if str(g.get("kind") or "stock") == "stock" and str(g.get("name") or "").strip() == mmdd}
    if mmdd_gids:
        for it in wl_items:
            if str(it.get("kind") or "stock") == "stock" and str(it.get("group") or "") in mmdd_gids:
                _add_target(it.get("code"), it.get("name"), "选股池")
    elif isinstance(sel_pool_doc, dict) and isinstance(sel_pool_doc.get("pools"), dict):
        for it in ((sel_pool_doc["pools"].get(target_dash) or {}).get("items")) or []:
            if isinstance(it, dict):
                _add_target(it.get("code"), it.get("name"), "选股池")

    enriched: List[dict] = []
    downgrade_n, r3_hits = 0, []
    grade_rank = {"S": 4, "A": 3, "B": 2, "C": 1, "D": 0, "": 0}

    for t in targets:
        c6, v2_g, v2_sn = t["code6"], t["v2_g"], t["v2_sn"]
        v3_sec = v3_by_name.get(v2_sn) if v2_sn else None
        if v3_sec is None and (sn := str((v3_stock.get(c6) or {}).get("role_sector_name") or "")):
            v3_sec = v3_by_name.get(sn)
        v3_g = str((v3_sec or {}).get("grade") or "D") if v3_doc else v2_g
        override_tag = ""
        if v2_g and v3_g and v2_g != v3_g:
            if grade_rank.get(v3_g, 0) < grade_rank.get(v2_g, 0):
                downgrade_n += 1
            override_tag = f"[旧评{v2_g}级→主线{v3_g}级]"

        sc = score_by_c6.get(c6) or {}
        r3_tox, drift = sc.get("dna_r3_tox"), bool(sc.get("dna_drift_alarm"))
        r3_tag = ""
        if r3_tox is not None:
            rt = float(r3_tox)
            if rt >= 0.90:
                r3_tag = f"[🚨恶庄风险{rt:.2f}]"
                r3_hits.append(f"{t['name']}({c6}·恶庄风险={rt:.2f})")
            elif rt >= 0.80:
                r3_tag = f"[⚠高危庄股{rt:.2f}]"
                r3_hits.append(f"{t['name']}({c6}·高危庄股={rt:.2f})")
        if drift:
            r3_tag = (r3_tag + "[⚠股性漂移]").strip()

        enriched.append({
            "code6": c6, "name": t["name"], "src": t["src"], "v2_g": v2_g, "v2_sn": v2_sn, "v3_g": v3_g,
            "override_tag": override_tag, "dna_r3_tox": round(float(r3_tox), 4) if r3_tox is not None else None,
            "dna_drift_alarm": drift, "dna_events_n": len(dna_events.get(c6) or []),
            "stealth_dist": False, "tags": " ".join(x for x in (override_tag, r3_tag) if x),
        })

    n_hold = sum(1 for x in enriched if x["src"] == "持仓")
    n_pool = sum(1 for x in enriched if x["src"] == "选股池")
    if not enriched:
        return f"- **持仓池与当日选股池体检**：今日持仓池 0 只、当日选股池（{mmdd}）0 只，空池无需排雷。", enriched
    if len(enriched) <= 6:
        parts = []
        for x in enriched:
            g_lbl = x["v3_g"] or "—"
            risk_txt = x["tags"] if x["tags"] else f"主线{g_lbl}级 · ✓排雷干净"
            parts.append(f"{x['name']}({x['code6']})[{x['src']} · {risk_txt}]")
        return (
            f"- **持仓池与当日选股池体检**：持仓 {n_hold} 只 · 当日选股池（{mmdd}）{n_pool} 只"
            f"（恶庄风险告警 {len(r3_hits)}）—— " + "；".join(parts),
            enriched,
        )
    lines = [
        f"- **持仓池与当日选股池体检**：持仓 {n_hold} 只 · 当日选股池（{mmdd}）{n_pool} 只（主线降级 {downgrade_n} · 恶庄风险告警 {len(r3_hits)}），明细见下表。",
        "", "| 标的 | 代码 | 来源 | 主线评级 | 排雷结论 |", "|---|---|---|---|---|",
    ]
    for x in enriched:
        lines.append(f"| {x['name']} | {x['code6']} | {x['src']} | {x['v3_g'] or '—'}级 | {x['tags'] or '✓ 排雷干净'} |")
    return "\n".join(lines), enriched
