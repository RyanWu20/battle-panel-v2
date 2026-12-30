# -*- coding: utf-8 -*-
"""fupan_v3/metrics_blocks.py · AMV 真实交易日历持续天数与 MA10 缺口、250日情绪标尺、5日序列与 paper_blocks 兼容块。"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .board_matcher import match_boards_in_text
from .config import FupanConfig, _fmt_num, _fmt_pct, _read_json, _ro_connect


def compute_amv_metrics_and_days(
    d8: str,
    regime: Optional[dict],
    index_db: Path,
) -> Dict[str, Any]:
    """修复旧版依赖 turnover_series limit 24 导致 AMV 满 12 天后永久锁死在『第12天』，并补全 MA10 缺口。"""
    if not isinstance(regime, dict):
        return {
            "amv": None, "ma10": None, "pct": None, "state": "—", "state_days": None,
            "days_label": "当日", "switched": False, "ma10_diff_yi": None, "ma10_gap_pct": None,
        }

    amv_v = float(regime["amv"]) if regime.get("amv") is not None else None
    ma10_v = float(regime["ma10"]) if regime.get("ma10") is not None else None
    pct_v = float(regime["pct"]) if regime.get("pct") is not None else None
    st_v = str(regime.get("state") or "—")

    diff_yi = round(amv_v - ma10_v, 2) if (amv_v is not None and ma10_v is not None) else None
    gap_pct = round((amv_v / ma10_v - 1.0) * 100.0, 2) if (amv_v is not None and ma10_v and abs(ma10_v) > 1e-9) else None

    explicit_days = regime.get("state_days") or regime.get("days")
    n_days: Optional[int] = None
    if isinstance(explicit_days, (int, float)) and int(explicit_days) > 0:
        n_days = int(explicit_days)
    elif isinstance(explicit_days, str) and explicit_days.strip():
        m = re.search(r"(\d+)", explicit_days)
        n_days = int(m.group(1)) if m else None

    sw_raw = str(((regime.get("last_switch") or {}).get("date")) or "").replace("-", "")
    if n_days is None and len(sw_raw) == 8 and sw_raw.isdigit():
        con = _ro_connect(index_db)
        if con is not None:
            try:
                row = con.execute("SELECT COUNT(DISTINCT date) FROM index_daily WHERE date >= ? AND date <= ?", (sw_raw, d8)).fetchone()
                if row and int(row[0]) > 0:
                    n_days = int(row[0])
            except sqlite3.Error:
                pass
            finally:
                con.close()

    days_label = str(explicit_days) if (isinstance(explicit_days, str) and "第" in explicit_days) else (f"第{n_days}天" if n_days else "当日")
    return {
        "amv": amv_v, "ma10": ma10_v, "pct": pct_v, "state": st_v,
        "switch_date": sw_raw or None, "state_days": n_days, "days_label": days_label,
        "switched": bool(regime.get("switched") or n_days == 1),
        "ma10_diff_yi": diff_yi, "ma10_gap_pct": gap_pct,
    }


def all_trading_dates_asc(index_db: Path, end_d8: Optional[str] = None) -> List[str]:
    con = _ro_connect(index_db)
    if con is None:
        return []
    try:
        rows = (
            con.execute("SELECT DISTINCT date FROM index_daily WHERE date <= ? ORDER BY date ASC", (end_d8,)).fetchall()
            if end_d8 else con.execute("SELECT DISTINCT date FROM index_daily ORDER BY date ASC").fetchall()
        )
        return [str(r[0]) for r in rows if r and r[0]]
    except sqlite3.Error:
        return []
    finally:
        con.close()


def compute_panic_250d(target8: str, panic_doc: Optional[dict]) -> Tuple[str, dict]:
    if not isinstance(panic_doc, dict):
        return "250日分位尺：缺（`panic_breadth.json`）", {}
    series = [r for r in (panic_doc.get("series") or []) if isinstance(r, dict) and str(r.get("date") or "") <= target8]
    if not series:
        return "250日分位尺：缺当日行", {}
    cur = series[-1]
    if str(cur.get("date") or "") != target8:
        return f"250日分位尺：⚠过期（最新={cur.get('date')}）", {"stale": cur.get("date")}
    win = series[-250:]

    def _q(key: str) -> Optional[float]:
        v = cur.get(key)
        vals = [float(x[key]) for x in win if x.get(key) is not None] if v is not None else []
        return round(sum(1 for x in vals if x <= float(v)) / len(vals) * 100.0, 1) if vals else None

    q_ld, q_up, q_med = _q("limit_down_pct"), _q("up_pct"), _q("median_pct")
    panic_val = cur.get("panic")
    if panic_val is None and q_ld is not None and q_up is not None:
        panic_val = round((q_ld + (100.0 - q_up)) / 2.0, 1)
    state = cur.get("state") or (
        "冰点" if (panic_val or 0) >= 80 else ("偏冷" if (panic_val or 0) >= 60 else ("偏暖" if (panic_val or 0) <= 35 else "中性"))
    )
    return (
        f"250日分位尺：恐慌={panic_val}({state})｜跌停分位={q_ld}%｜上涨家数分位={q_up}%｜中位数分位={q_med}%",
        {"panic": panic_val, "state": state, "q_limit_down": q_ld, "q_up": q_up, "q_median": q_med, "median_pct": cur.get("median_pct")},
    )


def build_5d_and_ledger(
    d8: str,
    cfg: FupanConfig,
    board_dict: Dict[str, dict],
    amv_metrics: Dict[str, Any],
    panic_doc: Optional[dict] = None,
) -> Tuple[List[dict], List[dict], List[dict]]:
    seq5: List[dict] = []
    con_idx, con_tr = _ro_connect(cfg.index_db), _ro_connect(cfg.track_db)
    panic_med = {str(r["date"]).replace("-", ""): r.get("median_pct") for r in ((panic_doc or {}).get("series") or []) if isinstance(r, dict) and r.get("date")}
    try:
        dates5, sh_map, amt_map = [], {}, {}
        if con_idx is not None:
            dates5 = [r[0] for r in con_idx.execute("SELECT DISTINCT date FROM index_daily WHERE date<=? ORDER BY date DESC LIMIT 5", (d8,)).fetchall()]
            for d, c, cl, tv in con_idx.execute(
                "SELECT date, code, c, turnover FROM index_daily WHERE code IN ('000001.SH','399001.SZ') AND date<=? ORDER BY date DESC LIMIT 20", (d8,),
            ).fetchall():
                if tv is not None:
                    amt_map[d] = amt_map.get(d, 0.0) + float(tv) / 1e8
                if c == "000001.SH" and cl is not None:
                    sh_map[d] = float(cl)
        sent_map: Dict[str, dict] = {}
        if con_tr is not None:
            con_tr.row_factory = sqlite3.Row
            tcols = {r[1] for r in con_tr.execute("PRAGMA table_info(sentiment)").fetchall()}
            up_col = "up_cnt" if "up_cnt" in tcols else ("up_count" if "up_count" in tcols else "NULL AS up_cnt")
            med_col = "median_pct" if "median_pct" in tcols else "NULL AS median_pct"
            for r in con_tr.execute(
                f"SELECT trade_date, zt_total, dt_total, {up_col}, {med_col} FROM sentiment WHERE trade_date<=? AND ts='close' ORDER BY trade_date DESC LIMIT 5", (d8,),
            ).fetchall():
                sent_map[str(r["trade_date"])] = dict(r)
        for d in dates5:
            s = sent_map.get(d) or {}
            med_v = panic_med.get(d) if panic_med.get(d) is not None else s.get("median_pct")
            seq5.append({
                "date": d, "sh_close": round(sh_map[d], 2) if d in sh_map else None,
                "amt_yi": round(amt_map[d], 1) if d in amt_map else None,
                "zt": int(round(float(s["zt_total"]))) if s.get("zt_total") is not None else None,
                "dt": int(round(float(s["dt_total"]))) if s.get("dt_total") is not None else None,
                "median_pct": med_v,
            })
    except sqlite3.Error:
        pass
    finally:
        for c in (con_idx, con_tr):
            if c:
                c.close()

    ledger_doc, _ = _read_json(cfg.panel_dir / "hyp_ledger.json")
    raw_records = [r for r in (ledger_doc or []) if isinstance(r, dict)] if isinstance(ledger_doc, list) else []
    pending: List[dict] = []
    for rec in raw_records:
        if rec.get("status") != "pending":
            continue
        text_all = f"{rec.get('claim', '')} {rec.get('test', '')}"
        hint_parts: List[str] = []
        for bname in match_boards_in_text(text_all, board_dict, max_hits=2):
            binfo = board_dict[bname]
            fp_note = f"（{binfo['false_pos_tag']}）" if binfo.get("false_pos_tag") else ""
            hint_parts.append(
                f"{bname}：涨幅 {_fmt_pct(binfo.get('pct'))}，份额日变 {_fmt_num(binfo.get('d1'), 3, True)} 个百分点{fp_note}，主力 {_fmt_num(binfo.get('flow_yi'), 1, True)} 亿"
            )
        if re.search(r"AMV|活跃市值|十日均线|MA10", text_all, re.IGNORECASE) and amv_metrics.get("amv") is not None:
            ma_s = (
                f"，MA10 {_fmt_num(amv_metrics['ma10'], 1)} 亿（缺口 {_fmt_num(amv_metrics['ma10_diff_yi'], 1, True)} 亿 / {_fmt_pct(amv_metrics['ma10_gap_pct'], 2)}）"
                if amv_metrics.get("ma10") is not None else ""
            )
            hint_parts.append(f"AMV 收盘 {_fmt_num(amv_metrics['amv'], 1)} 亿（{_fmt_pct(amv_metrics.get('pct'), 2)}）{ma_s}")
        pending.append({
            "id": rec.get("id"), "raised": rec.get("raised"), "due": rec.get("due"),
            "claim": rec.get("claim"), "test": rec.get("test"), "prefill_actual": "；".join(hint_parts),
        })
    pending.sort(key=lambda x: str(x.get("due") or "99999999"))
    return seq5, pending, raw_records


def build_paper_blocks_data(
    amv_m: Dict[str, Any],
    breadth: Optional[dict],
    cap: Optional[dict],
    idx_data: dict,
    sent_cur: Optional[dict],
    amt_today_yi: Optional[float],
    amt_prev_yi: Optional[float],
    fund_doc: Optional[dict],
    etf_min_doc: Optional[dict],
    fund_note: str,
    panic_metrics: Optional[dict] = None,
) -> Dict[str, Any]:
    def _opt_int(v: Any) -> Optional[int]:
        try:
            return None if v in (None, "") else int(round(float(v)))
        except (TypeError, ValueError):
            return None

    st_v = amv_m.get("state") or "—"
    br_ratio = ((breadth or {}).get("market") or {}).get("ratio")
    br_str = f"多头占比 {float(br_ratio) * 100:.1f}%" if br_ratio is not None else "多头占比 —"
    zt, dt_n = _opt_int((sent_cur or {}).get("zt_total")), _opt_int((sent_cur or {}).get("dt_total"))
    up_n = _opt_int((sent_cur or {}).get("up_cnt") if (sent_cur or {}).get("up_cnt") is not None else (sent_cur or {}).get("up_count"))
    dn_n = _opt_int((sent_cur or {}).get("down_cnt") if (sent_cur or {}).get("down_cnt") is not None else (sent_cur or {}).get("down_count"))
    med = (sent_cur or {}).get("median_pct")
    if med is None and isinstance(panic_metrics, dict):
        med = panic_metrics.get("median_pct")
    amt_diff = f"{(amt_today_yi / amt_prev_yi - 1) * 100:+.1f}%" if (amt_today_yi and amt_prev_yi and amt_prev_yi > 0) else ""
    cap_pct = (cap or {}).get("final_pct")
    cap_str = f"总仓上限 {float(cap_pct):.0f}%（{st_v}态闸门）" if cap_pct is not None else "总仓上限 —"

    ma10_seg = (
        f" ｜ MA10 {_fmt_num(amv_m['ma10'], 1)}（偏离 {_fmt_pct(amv_m['ma10_gap_pct'], 2)}）"
        if amv_m.get("ma10") is not None and amv_m.get("ma10_gap_pct") is not None else ""
    )
    key_metrics_line = (
        f"**关键数**：AMV {_fmt_num(amv_m.get('amv'), 1)} 亿（{_fmt_pct(amv_m.get('pct'), 2)}）{ma10_seg}"
        f" ｜ 结构={st_v}（{amv_m.get('days_label') or '当日'}） ｜ {br_str}"
        f" ｜ 涨停 {zt if zt is not None else '—'} · 跌停 {dt_n if dt_n is not None else '—'}"
        f" ｜ 两市 {_fmt_num(amt_today_yi, 0)} 亿（{amt_diff or '—'}）"
        f" ｜ 全A上涨 {up_n if up_n is not None else '—'} 家 · 中位数 {_fmt_pct(med, 2)} ｜ {cap_str}"
    )

    dt_blk = (fund_doc or {}).get("dragon_team") or {}
    lev_blk = (fund_doc or {}).get("leverage") or {}
    fb_blk = (fund_doc or {}).get("flow_buckets") or {}
    broad_yi = dt_blk.get("broad_net_yi") if isinstance(dt_blk, dict) else None
    lev_s0 = (lev_blk.get("series") or [{}])[0] if isinstance(lev_blk, dict) and isinstance(lev_blk.get("series"), list) and lev_blk.get("series") else {}
    margin_chg = lev_s0.get("delta_vs_prev_yi") if lev_s0.get("delta_vs_prev_yi") is not None else (lev_blk.get("margin_chg_yi") if isinstance(lev_blk, dict) else None)
    margin_bal, margin_dt = lev_s0.get("rzye_yi"), lev_s0.get("date") or ""
    fb_s0 = (fb_blk.get("series") or [{}])[0] if isinstance(fb_blk, dict) and isinstance(fb_blk.get("series"), list) and fb_blk.get("series") else {}
    super_yi = fb_s0.get("super_large_yi") if fb_s0.get("super_large_yi") is not None else (fb_blk.get("super_yi") if isinstance(fb_blk, dict) else None)
    big_yi = fb_s0.get("large_yi") if fb_s0.get("large_yi") is not None else (fb_blk.get("big_yi") if isinstance(fb_blk, dict) else None)
    mid_yi = fb_s0.get("medium_yi") if fb_s0.get("medium_yi") is not None else (fb_blk.get("mid_yi") if isinstance(fb_blk, dict) else None)
    small_yi = fb_s0.get("small_yi") if fb_s0.get("small_yi") is not None else (fb_blk.get("small_yi") if isinstance(fb_blk, dict) else None)
    min_grade = ((etf_min_doc or {}).get("protection") or {}).get("grade") or "无"

    lev_tail = f"融资余额 {_fmt_num(margin_bal, 1)} 亿，" if margin_bal is not None else ""
    lev_tag = f"前一交易日 · {margin_dt}" if margin_dt else "前一交易日"
    sec02_lines = [
        "### 0.2 资金主体三层（宽基指数基金 / 两融 / 散户主力四档）", "",
        f"- **宽基指数基金**：官方份额净申购 {_fmt_num(broad_yi, 2, True)} 亿份，盘中分钟共振判级 `{min_grade}`" + (f"（{fund_note}）" if fund_note else ""),
        f"- **两融（{lev_tag}）**：{lev_tail}日变动 {_fmt_num(margin_chg, 2, True)} 亿",
        f"- **散户主力四档**：超大单 {_fmt_num(super_yi, 1, True)} 亿 / 大单 {_fmt_num(big_yi, 1, True)} 亿 / 中单 {_fmt_num(mid_yi, 1, True)} 亿 / 小单 {_fmt_num(small_yi, 1, True)} 亿",
    ]
    sec03_lines = ["### 0.3 宽基指数全景", "", "| 指数 | 昨收 | 开盘 | 最高 | 最低 | 收盘 | 涨跌幅 | 振幅 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    index_rows_clean: List[dict] = []
    for code, info in ((idx_data or {}).get("rows") or {}).items():
        if info.get("miss"):
            sec03_lines.append(f"| {info.get('name', code)} | — | — | — | — | — | — | — |")
        else:
            index_rows_clean.append({"code": code, **{k: info.get(k) for k in ("name", "prev_c", "o", "h", "l", "c", "chg", "amp")}})
            sec03_lines.append(
                f"| {info['name']} | {_fmt_num(info.get('prev_c'), 2)} | {_fmt_num(info.get('o'), 2)} "
                f"| {_fmt_num(info.get('h'), 2)} | {_fmt_num(info.get('l'), 2)} | {_fmt_num(info.get('c'), 2)} "
                f"| {_fmt_pct(info.get('chg'), 2)} | {_fmt_pct(info.get('amp'), 2, False)} |"
            )

    return {
        "key_metrics_line": key_metrics_line,
        "section_02_md": "\n".join(sec02_lines),
        "section_03_md": "\n".join(sec03_lines),
        "kpi_struct": {
            "breadth_ratio_pct": round(float(br_ratio) * 100.0, 1) if br_ratio is not None else None,
            "zt": zt, "dt": dt_n, "up_count": up_n, "down_count": dn_n, "median_pct": med,
            "amt_today_yi": amt_today_yi, "amt_diff_pct_str": amt_diff,
            "cap_pct": float(cap_pct) if cap_pct is not None else None,
        },
        "funds_struct": {
            "broad_net_yi": broad_yi, "min_grade": min_grade, "fund_note": fund_note,
            "margin_bal_yi": margin_bal, "margin_chg_yi": margin_chg, "margin_date": margin_dt,
            "super_yi": super_yi, "big_yi": big_yi, "mid_yi": mid_yi, "small_yi": small_yi,
        },
        "index_rows": index_rows_clean,
    }
