# -*- coding: utf-8 -*-
"""主线归属维度与股票池/名称/板块涨跌/AMV日期加载（profile 数据目录驱动）"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from .paths import log, ro, ts_code_of
from .primitives import is_hs_a_code6, pct_rank

def latest_amv_date() -> str:
    if ASOF_OVERRIDE:
        return ASOF_OVERRIDE
    conn = ro(DB_AMV)
    try:
        d = conn.execute("SELECT MAX(date) FROM stock_amv").fetchone()[0]
    finally:
        conn.close()
    return d or datetime.now().strftime("%Y-%m-%d")


def load_name_map() -> Dict[str, str]:
    p = STOCK_NAMES_JSON
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        names = raw.get("names") or {}
        return {k: v for k, v in names.items() if v}
    except (OSError, ValueError):
        return {}


def load_universe() -> pd.DataFrame:
    """加载沪深全 A 股票池（严格剔除北交所）。"""
    conn = ro(DB_THS)
    try:
        rows = conn.execute(
            "SELECT m.stock, b.code, b.name FROM board_member m "
            "JOIN board b ON b.code = m.board_code WHERE b.sw_level = 2 ORDER BY m.stock"
        ).fetchall()
    finally:
        conn.close()
    df = pd.DataFrame(rows, columns=["code6", "sector_code", "sector_name"])
    df = df.drop_duplicates("code6")
    df = df[df["code6"].map(is_hs_a_code6)].reset_index(drop=True)
    df["ts_code"] = df["code6"].map(ts_code_of)
    return df


def load_mainline_doc() -> Dict[str, Any]:
    """优先读主线 v3（与作战面板 sector/score 统一口径），缺失时回退 v2。"""
    for p, ver in ((MAINLINE_V3_JSON, "v3"), (MAINLINE_JSON, "v2")):
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and (doc.get("stock_summary") or doc.get("by_code")):
                doc["_loaded_ver"] = ver
                doc["_loaded_path"] = str(p)
                return doc
        except Exception as e:  # noqa: BLE001
            log("⚠ 读取主线产物失败(%s)：%r" % (p, e))
    log("⚠ 找不到主线产物 v3/v2，主线维度将填中性 50")
    return {}


def compute_mainline_dim(
    uni: pd.DataFrame, ml_doc: Dict[str, Any]
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """维度 1（主线势能 25%）+ 板块 C 级走坏元信息（2026-12-15 统一 v3 口径 + 拆分主行业 C vs 聚焦概念 C）。"""
    codes = uni["code6"].tolist()
    ssum = ml_doc.get("stock_summary") or {}
    by_code = ml_doc.get("by_code") or {}
    ml_ver = str(ml_doc.get("_loaded_ver") or "v2")

    all_ms = pd.Series(
        {c: (v.get("mainline_score") if v.get("mainline_score") is not None else np.nan)
         for c, v in by_code.items()}
    )
    all_ms_pct = pct_rank(all_ms).to_dict() if len(all_ms) >= MIN_XS else {}

    # 反向构建 个股 -> C级板块列表 & 总板块数（用于精确区分宽泛概念连坐 vs 聚焦概念走坏）
    c_boards_by_stock: Dict[str, List[Tuple[str, str, int, str]]] = {}
    tot_boards_by_stock: Dict[str, int] = {}
    for bcode, binfo in by_code.items():
        if not isinstance(binfo, dict):
            continue
        mems = binfo.get("members") or binfo.get("stocks") or []
        if not isinstance(mems, list):
            continue
        b_grade_i = str(binfo.get("grade") or "").upper()
        b_name_i = str(binfo.get("name") or bcode)
        b_lv_i = str(binfo.get("level") or "").upper()
        n_mem_i = int(binfo.get("n_members") or len(mems) or 0)
        for m in mems:
            mc6 = str(m).split(".")[0].strip()
            if not mc6:
                continue
            tot_boards_by_stock[mc6] = tot_boards_by_stock.get(mc6, 0) + 1
            if b_grade_i == "C":
                c_boards_by_stock.setdefault(mc6, []).append((bcode, b_name_i, n_mem_i, b_lv_i))

    rows = []
    for code6, sec_code in zip(codes, uni["sector_code"]):
        st = ssum.get(code6) or {}
        b_code = st.get("best_ml_code") or sec_code
        sec_info = by_code.get(b_code) or by_code.get(sec_code) or {}
        p_info = by_code.get(sec_code) or {}

        p_grade = str(st.get("primary_grade") or p_info.get("grade") or "D").upper()
        b_grade = str(st.get("best_ml_grade") or p_grade).upper()
        b_state = st.get("best_ml_state") or p_info.get("state") or "NON_MAINLINE"
        any_c = bool(st.get("any_broken_c"))

        ms_raw = sec_info.get("mainline_score")
        ms_val = float(ms_raw) if ms_raw is not None else 40.0
        d_pct = (
            float(all_ms_pct.get(b_code, 45.0))
            if (b_code in all_ms_pct and np.isfinite(all_ms_pct.get(b_code, np.nan)))
            else 45.0
        )

        if not ml_doc:
            dim_ml = np.nan
        elif b_grade == "S":
            base = 80.0 if b_state == "BENIGN_PULLBACK" else 88.0
            dim_ml = min(100.0, base + 0.12 * ms_val)
        elif b_grade == "A":
            base = 76.0 if b_state == "BENIGN_PULLBACK" else 80.0
            dim_ml = min(94.0, base + 0.12 * ms_val)
        elif b_grade == "B":
            dim_ml = min(72.0, 56.0 + 0.15 * ms_val)
        elif b_grade == "C":
            dim_ml = max(5.0, min(22.0, 8.0 + 0.12 * ms_val))
        else:
            dim_ml = min(56.0, 34.0 + 0.22 * d_pct)

        if p_grade == "C" and b_grade not in ("S", "A") and np.isfinite(dim_ml):
            dim_ml = min(dim_ml, 24.0)

        # 2026-12-15 Exp3 回测锁定：主行业走坏(C)才硬封顶；宽泛概念(>=150成分股)不再一票连坐，
        # 仅聚焦概念(<150成分股)或>=50%所属板块走坏且无 S/A/B 主线时给柔和扣分(-8)。
        c_list = c_boards_by_stock.get(code6) or []
        broken_c_names: List[str] = []
        if p_grade == "C":
            p_nm = str(st.get("primary_sector_name") or p_info.get("name") or sec_code)
            broken_c_names.append(p_nm)
        focused_c_hit = False
        for _bc, bnm, nmem, blv in c_list:
            if bnm not in broken_c_names:
                broken_c_names.append(bnm)
            if blv not in ("L2", "IND2", "INDUSTRY_L2") and 0 < nmem < 150:
                focused_c_hit = True
        tot_b = max(tot_boards_by_stock.get(code6, 0), 1)
        frac_c = len(c_list) / float(tot_b)
        if any_c and not broken_c_names:
            # stock_summary 标了 any_broken_c 但 by_code 未带 members 列表时的兜底
            for bc_raw in (st.get("broken_c_codes") or []):
                bi = by_code.get(bc_raw) or {}
                bnm = str(bi.get("name") or bc_raw)
                if bnm not in broken_c_names:
                    broken_c_names.append(bnm)
                nmem = int(bi.get("n_members") or 0)
                if 0 < nmem < 150:
                    focused_c_hit = True

        broken_primary = (p_grade == "C")
        broken_concept_soft = (not broken_primary) and (focused_c_hit or frac_c >= 0.50) and (b_grade not in ("S", "A", "B"))
        broken_cap = broken_primary

        rows.append({
            "code6": code6,
            "dim_mainline": round(float(dim_ml), 2) if np.isfinite(dim_ml) else np.nan,
            "mainline_grade": b_grade,
            "mainline_state": b_state,
            "mainline_label": st.get("best_ml_label") or "",
            "best_ml_code": b_code,
            "primary_grade": p_grade,
            "broken_cap": broken_cap,
            "broken_primary": broken_primary,
            "broken_concept_soft": broken_concept_soft,
            "broken_c_names": broken_c_names[:4],
            "mainline_ver": ml_ver,
            "role_label": st.get("role_label") or "",
            "days_in_pool": float(sec_info.get("days_in_pool") or 0.0),
        })

    df = pd.DataFrame(rows).set_index("code6")
    meta = {
        "asof": (ml_doc.get("meta") or {}).get("asof"),
        "amv_regime": ((ml_doc.get("meta") or {}).get("amv_regime") or {}).get("state"),
        "n_ssum": len(ssum),
        "ver": ml_ver,
    }
    return df, meta


def load_board_10d_returns(asof: str) -> Tuple[Dict[str, float], float]:
    """用 board_flow.pct 累乘算近 10 日板块涨幅与 ALL 全市场 10 日涨幅（严禁使用收盘断点列）。"""
    c_amv = ro(DB_AMV)
    try:
        dates = [
            r[0]
            for r in c_amv.execute(
                "SELECT date FROM daily_total WHERE date <= ? ORDER BY date DESC LIMIT 10",
                (asof,),
            )
        ]
        if not dates:
            return {}, 0.0
        d_lo, d_hi = dates[-1], dates[0]
        rows = c_amv.execute(
            "SELECT board_code, date, pct FROM board_flow WHERE date >= ? AND date <= ? ORDER BY board_code, date",
            (d_lo, d_hi),
        ).fetchall()
    finally:
        c_amv.close()

    by_b: Dict[str, List[float]] = {}
    for bc, _d, p in rows:
        if p is None or not np.isfinite(float(p)):
            continue
        by_b.setdefault(str(bc), []).append(float(p))

    ret10: Dict[str, float] = {}
    for bc, ps in by_b.items():
        if len(ps) < 5:
            continue
        acc = 1.0
        for p in ps:
            acc *= (1.0 + p / 100.0)
        ret10[bc] = (acc - 1.0) * 100.0
    all_ret10 = ret10.get("ALL", 0.0)
    return ret10, all_ret10


def load_board_daily_pct_20d(asof: str, lookback: int = 25) -> Dict[str, Dict[str, float]]:
    """只读加载各板块近 20–25 个交易日日涨跌幅（amv_board.db::board_flow.pct，供 F18 挨打日抗跌使用）。"""
    c_amv = ro(DB_AMV)
    try:
        dates = [
            r[0]
            for r in c_amv.execute(
                "SELECT date FROM daily_total WHERE date <= ? ORDER BY date DESC LIMIT ?",
                (asof, int(lookback)),
            )
        ]
        if not dates:
            return {}
        d_lo, d_hi = dates[-1], dates[0]
        rows = c_amv.execute(
            "SELECT board_code, date, pct FROM board_flow WHERE date >= ? AND date <= ?",
            (d_lo, d_hi),
        ).fetchall()
    finally:
        c_amv.close()

    out: Dict[str, Dict[str, float]] = {}
    for bc, dt, p in rows:
        if p is None:
            continue
        try:
            pf = float(p)
        except (TypeError, ValueError):
            continue
        if np.isfinite(pf):
            out.setdefault(str(bc), {})[str(dt)] = pf
    return out

from . import paths as _paths
_paths.register_module(sys.modules[__name__])
