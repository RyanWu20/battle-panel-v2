# -*- coding: utf-8 -*-
"""fupan_v3/news_pipeline.py · 三段 epoch 独立配额快讯/公告提取 + 3x 跨源去重 + [LIHAO_FADE] 打标。

彻底根治旧版全局 LIMIT 60/40 无分段导致白天盘中快讯与隔夜公告 100% 被晚间流淹没的缺陷：
- Bucket A (OVERNIGHT · PRICED_IN): [T-1 15:00, T 09:25)
- Bucket B (INTRADAY  · PRICED_IN): [T 09:25,   T 15:00)
- Bucket C (POSTCLOSE · UNPRICED ): [T 15:00,   T 23:59:59]
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .board_matcher import evaluate_lihao_fade, infer_impact, match_boards_in_text
from .config import (
    SH_TZ,
    FupanConfig,
    _dash,
    _fmt_num,
    _fmt_pct,
    _norm_date8,
    _ro_connect,
    _trim_utf8,
    shanghai_epoch,
)

BUCKET_QUOTAS: Tuple[Tuple[str, str, str, int, int], ...] = (
    ("OVERNIGHT", "PRICED_IN", "已定价桶 A · 隔夜盘前（T-1 15:00 ~ T 09:25）", 14, 8),
    ("INTRADAY", "PRICED_IN", "已定价桶 B · 盘中实时（T 09:25 ~ 15:00）", 18, 6),
    ("POSTCLOSE", "UNPRICED", "未定价桶 C · 盘后增量（T 15:00 ~ 跑批，禁倒果为因解释白天涨跌）", 15, 11),
)

_CLEAN_RE = re.compile(r"[\W_]+", re.UNICODE)


def _norm_dedup_text(title: str, norm_col: Optional[str] = None) -> str:
    src = str(norm_col or title or "").strip().lower()
    src = re.sub(r"^(?:财联社|科创板日报|证券时报|东方财富|电报|快讯)\d*月?\d*日?[讯电][:：\s]*", "", src)
    return _CLEAN_RE.sub("", src)


def _bigrams(s: str) -> set[str]:
    if len(s) < 2:
        return {s} if s else set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _is_near_duplicate(norm_s: str, seen_prefixes: set[str], seen_grams: List[set[str]]) -> bool:
    if not norm_s:
        return True
    pfx = norm_s[:22]
    g = _bigrams(norm_s[:48])
    if pfx in seen_prefixes and len(norm_s) <= 24:
        return True
    if len(g) >= 4:
        thr = 0.58 if pfx in seen_prefixes else 0.74
        for prev_g in seen_grams:
            inter = len(g & prev_g)
            if inter > 0 and (inter / max(1, min(len(g), len(prev_g)))) >= thr:
                return True
    seen_prefixes.add(pfx)
    seen_grams.append(g)
    return False


def _fmt_epoch_hm(ts: Optional[int], fallback: str = "") -> str:
    if ts is not None:
        try:
            d = dt.datetime.fromtimestamp(int(ts), tz=SH_TZ)
            return d.strftime("%m-%d %H:%M")
        except (OSError, OverflowError, TypeError, ValueError):
            pass
    s = str(fallback or "").strip()
    m = re.search(r"(\d{2}-\d{2})[T\s](\d{2}:\d{2})", s)
    return f"{m.group(1)} {m.group(2)}" if m else s[:16]


def _prev_cal_d8(d8: str) -> str:
    d = dt.datetime.strptime(_norm_date8(d8), "%Y%m%d").date()
    step = 3 if d.weekday() == 0 else 1
    return (d - dt.timedelta(days=step)).strftime("%Y%m%d")


def _bucket_windows(d8: str, prev8: Optional[str]) -> Dict[str, Tuple[int, int]]:
    p8 = _norm_date8(prev8) if prev8 else _prev_cal_d8(d8)
    t_prev_1500 = shanghai_epoch(p8, 15, 0, 0)
    t_0925 = shanghai_epoch(d8, 9, 25, 0)
    t_1500 = shanghai_epoch(d8, 15, 0, 0)
    t_end = shanghai_epoch(d8, 23, 59, 59) + 1
    return {
        "OVERNIGHT": (t_prev_1500, t_0925),
        "INTRADAY": (t_0925, t_1500),
        "POSTCLOSE": (t_1500, t_end),
    }


def extract_three_bucket_news(
    d8: str,
    prev8: Optional[str],
    cfg: FupanConfig,
    board_dict: Optional[Dict[str, dict]] = None,
) -> Tuple[str, List[dict], List[str], Dict[str, Any]]:
    """按 source_ts / pub_ts 切三段独立 SQL 配额，先 3x 预拉再跨源去重截断，并自动交叉量价打标 [LIHAO_FADE]。"""
    c8 = _norm_date8(d8)
    d_iso = _dash(c8)
    bdict = board_dict or {}
    con = _ro_connect(cfg.news_db)
    if con is None:
        empty_meta = {"buckets": {"OVERNIGHT": 0, "INTRADAY": 0, "POSTCLOSE": 0}, "catalyst_vacuum_boards": []}
        return "# 候选消息包\n（`data/news/news.db` 缺失）\n", [], [], empty_meta

    try:
        con.row_factory = sqlite3.Row
        windows = _bucket_windows(c8, prev8)
        has_tag_tbl = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='news_tag'").fetchone())
        has_ann_tbl = bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ann_raw'").fetchone())
        tag_cols = {r[1] for r in con.execute("PRAGMA table_info(news_tag)").fetchall()} if has_tag_tbl else set()
        norm_expr = "t.norm_title" if "norm_title" in tag_cols else "''"

        seen_prefixes: set[str] = set()
        seen_grams: List[set[str]] = []
        bucket_items: Dict[str, List[dict]] = {k: [] for k, *_ in BUCKET_QUOTAS}
        all_items: List[dict] = []

        for bkey, priced_status, _btitle, n_quota, a_quota in BUCKET_QUOTAS:
            ts_lo, ts_hi = windows[bkey]
            try:
                if has_tag_tbl:
                    q_news = f"""
                        SELECT r.uid, r.source_ts, r.time_text, r.title, r.stock_names,
                               COALESCE(t.usability, 'U0') AS usability, {norm_expr} AS norm_title
                        FROM news_raw r
                        LEFT JOIN news_tag t ON t.uid = r.uid
                        WHERE r.source_ts >= ? AND r.source_ts < ?
                          AND COALESCE(t.usability, 'U0') IN ('U1', 'U2')
                        ORDER BY CASE COALESCE(t.usability, 'U0') WHEN 'U1' THEN 0 ELSE 1 END, r.source_ts DESC
                        LIMIT ?
                    """
                else:
                    q_news = """
                        SELECT uid, source_ts, time_text, title, stock_names, 'U1' AS usability, '' AS norm_title
                        FROM news_raw
                        WHERE source_ts >= ? AND source_ts < ?
                        ORDER BY source_ts DESC
                        LIMIT ?
                    """
                got_n = 0
                for r in con.execute(q_news, (ts_lo, ts_hi, n_quota * 3)).fetchall():
                    title = " ".join(str(r["title"] or "").split())
                    if not title:
                        continue
                    norm_s = _norm_dedup_text(title, r["norm_title"])
                    if _is_near_duplicate(norm_s, seen_prefixes, seen_grams):
                        continue
                    stocks = str(r["stock_names"] or "")[:30]
                    boards = match_boards_in_text(f"{title} {stocks}", bdict, max_hits=2)
                    imp = infer_impact(title)
                    is_fade, fade_tag = evaluate_lihao_fade(
                        impact=imp, priced_status=priced_status, matched_boards=boards, board_dict=bdict
                    )
                    rec = {
                        "bucket": bkey,
                        "priced_status": priced_status,
                        "kind": f"快讯/{r['usability'] or 'U1'}",
                        "time": _fmt_epoch_hm(r["source_ts"], r["time_text"]),
                        "source_ts": r["source_ts"],
                        "title": title[:96],
                        "stocks": stocks,
                        "boards": boards,
                        "impact": imp,
                        "lihao_fade": is_fade,
                        "fade_tag": fade_tag,
                    }
                    bucket_items[bkey].append(rec)
                    all_items.append(rec)
                    got_n += 1
                    if got_n >= n_quota:
                        break
            except sqlite3.Error:
                pass

            if has_ann_tbl and a_quota > 0:
                try:
                    q_ann = """
                        SELECT pub_ts, pub_time, event_kind, code, name, title
                        FROM ann_raw
                        WHERE pub_ts >= ? AND pub_ts < ? AND COALESCE(event_kind, '其他') != '其他'
                        ORDER BY pub_ts DESC
                        LIMIT ?
                    """
                    got_a = 0
                    for r in con.execute(q_ann, (ts_lo, ts_hi, a_quota * 3)).fetchall():
                        title = " ".join(str(r["title"] or "").split())
                        if not title:
                            continue
                        norm_s = _norm_dedup_text(f"{r['name'] or ''}{title}")
                        if _is_near_duplicate(norm_s, seen_prefixes, seen_grams):
                            continue
                        stocks = f"{r['name']}({r['code']})" if r["code"] else str(r["name"] or "")
                        boards = match_boards_in_text(f"{title} {stocks}", bdict, max_hits=2)
                        imp = infer_impact(f"{r['event_kind']} {title}")
                        is_fade, fade_tag = evaluate_lihao_fade(
                            impact=imp, priced_status=priced_status, matched_boards=boards, board_dict=bdict
                        )
                        rec = {
                            "bucket": bkey,
                            "priced_status": priced_status,
                            "kind": f"公告/{r['event_kind']}",
                            "time": _fmt_epoch_hm(r["pub_ts"], r["pub_time"]),
                            "source_ts": r["pub_ts"],
                            "title": title[:96],
                            "stocks": stocks[:30],
                            "boards": boards,
                            "impact": imp,
                            "lihao_fade": is_fade,
                            "fade_tag": fade_tag,
                        }
                        bucket_items[bkey].append(rec)
                        all_items.append(rec)
                        got_a += 1
                        if got_a >= a_quota:
                            break
                except sqlite3.Error:
                    pass

        priced_boards = {
            bn
            for bkey in ("OVERNIGHT", "INTRADAY")
            for it in bucket_items[bkey]
            for bn in (it.get("boards") or [])
        }
        l2_valid = [b for b in bdict.values() if b.get("level") == "L2" and b.get("pct") is not None]
        top_up = sorted(l2_valid, key=lambda x: float(x["pct"]), reverse=True)[:3]
        top_dn = sorted(l2_valid, key=lambda x: float(x["pct"]))[:3]
        vacuum: List[str] = []
        seen_vac: set[str] = set()
        for b in top_up + top_dn:
            if abs(float(b["pct"])) >= 2.5 and b["name"] not in priced_boards and b["name"] not in seen_vac:
                seen_vac.add(b["name"])
                vacuum.append(f"{b['name']}({_fmt_pct(b['pct'], 2)})")

        hdr = (
            f"# {d_iso} 三段分桶候选消息包（共 {len(all_items)} 条："
            f"隔夜 {len(bucket_items['OVERNIGHT'])} / 盘中 {len(bucket_items['INTRADAY'])} / 盘后 {len(bucket_items['POSTCLOSE'])}）\n"
        )
        if vacuum:
            hdr += f"> 催化真空提示（涨跌幅>=2.5%但本地已定价桶无对应快讯，阶段B可<=2次联网查证）：{'、'.join(vacuum)}\n"
        rem_budget = max(900, cfg.candidates_max_bytes - len(hdr.encode("utf-8")) - 64)
        bucket_shares = {"OVERNIGHT": 0.30, "INTRADAY": 0.38, "POSTCLOSE": 0.32}

        sec_chunks: List[str] = [hdr]
        idx_global = 0
        for bkey, _pstat, btitle, _nq, _aq in BUCKET_QUOTAS:
            rows = bucket_items[bkey]
            b_lines = [f"\n## 【{btitle}】（{len(rows)} 条）"]
            if not rows:
                b_lines.append("- （本时段无 U1/U2 快讯或重点公告）")
            else:
                for it in rows:
                    idx_global += 1
                    st = f" [{it['stocks']}]" if it["stocks"] else ""
                    bd = f" -> {'/'.join(it['boards'])}" if it.get("boards") else ""
                    ft = f" {it['fade_tag']}" if it.get("fade_tag") else ""
                    b_lines.append(f"{idx_global}. [{it['kind']} {it['time']}] {it['title']}{st}{bd}{ft}")
            sec_txt = _trim_utf8("\n".join(b_lines) + "\n", int(rem_budget * bucket_shares[bkey]), suffix="\n  （本桶余项按预算收束）\n")
            sec_chunks.append(sec_txt)

        cand_md = _trim_utf8("".join(sec_chunks), cfg.candidates_max_bytes)
        meta = {
            "buckets": {k: len(v) for k, v in bucket_items.items()},
            "lihao_fade_count": sum(1 for x in all_items if x.get("lihao_fade")),
            "catalyst_vacuum_boards": vacuum,
        }
        return cand_md, all_items, [it["title"] for it in all_items], meta
    finally:
        con.close()


def enrich_and_format_curated_news(
    curated: Sequence[dict],
    candidates: Sequence[dict],
    board_dict: Dict[str, dict],
) -> Tuple[List[dict], List[str], List[str]]:
    """回填精选消息的板块三数、区分『已定价 vs 盘后未定价』双桶，并自动补齐 [LIHAO_FADE] 打标。"""
    items_src: List[dict] = list(curated) if curated else []
    if not items_src and candidates:
        by_b: Dict[str, List[dict]] = {"OVERNIGHT": [], "INTRADAY": [], "POSTCLOSE": []}
        for c in candidates:
            by_b.setdefault(str(c.get("bucket") or "INTRADAY"), []).append(c)
        items_src = by_b.get("OVERNIGHT", [])[:4] + by_b.get("INTRADAY", [])[:5] + by_b.get("POSTCLOSE", [])[:4]
        if not items_src:
            items_src = list(candidates)[:12]

    cand_norm_list: List[Tuple[str, set[str], dict]] = []
    cand_exact: Dict[str, dict] = {}
    for c in candidates or ():
        nk = _norm_dedup_text(str(c.get("title") or ""))
        if nk:
            cand_exact.setdefault(nk, c)
            cand_norm_list.append((nk, _bigrams(nk[:48]), c))

    _POSTCLOSE_HINT_RE = re.compile(r"盘后|晚间|收盘后|今晚|夜盘|明日起|明日开盘")
    enriched: List[dict] = []
    priced_lines: List[str] = []
    unpriced_lines: List[str] = []

    for it in items_src[:15]:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()[:88]
        if not title:
            continue
        nk = _norm_dedup_text(title)
        matched_cand = cand_exact.get(nk)
        if matched_cand is None and nk:
            g_cur = _bigrams(nk[:48])
            best_sc, best_c = 0.0, None
            for _cnk, cg, cobj in cand_norm_list:
                if g_cur and cg:
                    sc = len(g_cur & cg) / max(1, min(len(g_cur), len(cg)))
                    if sc >= 0.68 and sc > best_sc:
                        best_sc, best_c = sc, cobj
            matched_cand = best_c or {}
        else:
            matched_cand = matched_cand or {}

        bucket = str(it.get("bucket") or matched_cand.get("bucket") or "").upper()
        pstat = str(it.get("priced_status") or matched_cand.get("priced_status") or "").upper()
        is_post_hint = bool(_POSTCLOSE_HINT_RE.search(f"{title} {it.get('note') or ''}"))
        if pstat not in ("PRICED_IN", "UNPRICED"):
            pstat = "UNPRICED" if (bucket == "POSTCLOSE" or is_post_hint) else "PRICED_IN"
        if not bucket:
            bucket = "POSTCLOSE" if pstat == "UNPRICED" else "INTRADAY"

        imp = infer_impact(title, it.get("impact"))
        boards = match_boards_in_text(
            f"{title} {it.get('note') or ''}",
            board_dict,
            explicit_boards=it.get("boards") or (),
            max_hits=2,
        )
        raw_boards = list(boards) if boards else [str(x) for x in (it.get("boards") or [])[:2] if str(x).strip()]
        is_fade, fade_tag = evaluate_lihao_fade(
            impact=imp, priced_status=pstat, matched_boards=raw_boards, board_dict=board_dict
        )

        b_tags: List[str] = []
        for bn in raw_boards[:2]:
            bi = board_dict.get(bn)
            if bi:
                fp_s = f"/{bi['false_pos_tag']}" if bi.get("false_pos_tag") else ""
                b_tags.append(
                    f"{bn}({_fmt_pct(bi.get('pct'))}/d1={_fmt_num(bi.get('d1'), 3, True)}/"
                    f"主力={_fmt_num(bi.get('flow_yi'), 1, True)}亿/v3:{bi.get('v3_grade') or 'D'}{fp_s})"
                )
            else:
                b_tags.append(bn)

        b_str = f" → {'；'.join(b_tags)}" if b_tags else ""
        fade_s = f" {fade_tag}" if fade_tag else ""
        note_s = f"（{str(it.get('note')).strip()[:48]}）" if it.get("note") else ""
        line = f"- [{imp}] {title}{note_s}{b_str}{fade_s}"
        if pstat == "UNPRICED":
            unpriced_lines.append(line)
        else:
            priced_lines.append(line)

        enriched.append({
            "title": title,
            "impact": imp,
            "bucket": bucket,
            "priced_status": pstat,
            "boards": raw_boards[:2],
            "note": str(it.get("note") or "").strip()[:80],
            "lihao_fade": is_fade,
            "fade_tag": fade_tag,
            "board_metrics_text": "；".join(b_tags),
        })

    return enriched, priced_lines, unpriced_lines
