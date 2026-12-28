# -*- coding: utf-8 -*-
"""tools/selection_top30.py · 精选Top30 三维气象路由、PIT 完美图融合与四维连续加权（纯标准库）。

实证依据：zg-selection 2022–2026 全市场「策略 × AMV三态(多/震/空) × 主线强弱」三维条件回测：
  1. 取消个股打分 S/A 固定 +100 阶跃断层，改为四维连续加权（满分 100 + 结构/共振/D类稀缺徽章）：
     0.35 × 个股净分 + 0.25 × 同战法提纯完美图分(PIT 核验 asof<=signal_date) + 0.25 × 主线分 + 0.15 × RS20分；
  2. 全战法按 AMV 三态 × L2 广度动态路由：
     - AMV多 / L2广度≥50%：放行 B1类三段连正战法（B2[仅S/A主线]、单针[S/A/B]）+ A类砖形图 + 提纯后 B1/B3；
     - AMV震（偏多/偏空且广度<50%）：主力 A类砖形图 + 高完美图/主线 B1，暂停三段连负的单针与非主线 B2；
     - AMV空：双向主线门控硬拦「空×强主线(S/A)」高位补跌飞刀与 B2 追高，仅留砖形图与高完美图防守低吸；
  3. 同步剔除低波死鱼、D级劣分、V1/V2 否决与完美图硬脏图旗标，杜绝「⚠ 好看的陷阱」混入精选池。
"""
from __future__ import annotations

from collections import defaultdict
import contextlib
import datetime as dt
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from tools._common import read_json, ro_connect
from tools.selection_hygiene import is_20cm_code
from tools.selection_spatial import evaluate_candidate_spatial_for_top30, load_pit_style_pool_map

ADVISORY_ONLY_FLAGS = frozenset(("上方重套牢", "高位换手过热", "低位换手激活"))
GROUP_TO_PC_RULER: Dict[str, str] = {"B1": "B1", "B2": "B2", "B3": "B3", "砖形图": "BRICK", "单针": "NEEDLE"}


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _norm_d8(s: Any) -> str:
    raw = str(s or "").strip().replace("-", "").replace("/", "")[:8]
    return raw if (len(raw) == 8 and raw.isdigit()) else ""


def normalize_amv_state3(amv_state: str) -> str:
    st = str(amv_state or "").strip()
    if st == "多":
        return "多"
    if st == "空":
        return "空"
    if st in ("偏多", "偏空", "震", "震荡"):
        return "震"
    return ""


def recommended_strats_summary(state3: str, breadth_l2: Optional[float]) -> Tuple[str, str]:
    is_bull = (state3 == "多") or (breadth_l2 is not None and breadth_l2 >= 0.50)
    if is_bull:
        return "B2(主线)/单针/砖/提纯B1", "顺风进攻：主战 B2(S/A主线)、单针、砖形图及主线高完美图 B1/B3"
    if state3 == "震":
        return "砖形图/高完美图B1", "震荡精选：主战 A类砖形图 + 强主线/高完美图 B1（暂停震荡连负的单针与非主线 B2）"
    if state3 == "空":
        return "砖形图/低位高完美图", "逆风防守：主战砖形图与高完美图低位企稳（硬拦空×S/A高位主线补跌飞刀与 B2 追高）"
    return "精纯四维优选", "按净分×完美图×主线×RS20四维连续加权优选"


def compute_l2_breadth_pit(data_dir: Path, signal_date: str) -> Optional[float]:
    """严格因果计算截至 signal_date 的非排除 L2 二级行业 AMV >= MA10 占比 ∈ [0, 1]。"""
    d8 = _norm_d8(signal_date)
    amv_db = Path(data_dir) / "amv_board.db"
    if not d8 or not amv_db.is_file():
        return None
    d_end = dt.date(int(d8[:4]), int(d8[4:6]), int(d8[6:8]))
    d_start_s = (d_end - dt.timedelta(days=65)).strftime("%Y-%m-%d")
    d_end_s = d_end.strftime("%Y-%m-%d")
    try:
        with contextlib.closing(ro_connect(amv_db)) as con:
            tbls = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "sector_daily" not in tbls:
                return None
            excl = (
                {str(r[0]) for r in con.execute("SELECT code FROM sector_meta WHERE COALESCE(exclude, 0)=1")}
                if "sector_meta" in tbls else set()
            )
            # 严格先筛 date 范围以命中 PRIMARY KEY(date, level, code)
            rows = con.execute(
                "SELECT code, date, amv FROM sector_daily WHERE date>=? AND date<=? AND level='L2' AND amv IS NOT NULL ORDER BY code, date",
                (d_start_s, d_end_s),
            ).fetchall()
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    by_code: Dict[str, List[Tuple[str, float]]] = defaultdict(list)
    last_d = ""
    for code, ds, amv_v in rows:
        cs = str(code)
        if cs not in excl:
            ds_s = str(ds)[:10]
            by_code[cs].append((ds_s, float(amv_v)))
            if ds_s > last_d:
                last_d = ds_s
    if not last_d:
        return None
    bull = tot = 0
    for seq in by_code.values():
        if len(seq) >= 10 and seq[-1][0] == last_d:
            tot += 1
            ma10 = sum(x[1] for x in seq[-10:]) / 10.0
            if seq[-1][1] >= ma10:
                bull += 1
    return round(bull / float(tot), 4) if tot >= 10 else None


def load_pit_perfect_chart_map(out_dir: Path, signal_date: str) -> Tuple[Dict[str, Dict[str, Any]], str, bool]:
    """只读加载完美图快照，严格执行 asof <= signal_date 防穿越门禁（超期自动 fail-closed）。"""
    sig_d8 = _norm_d8(signal_date)
    pc_dir = Path(out_dir) / "perfect_chart"
    candidates = [pc_dir / f"hist_{sig_d8}.json", pc_dir / "latest.json"] if sig_d8 else [pc_dir / "latest.json"]
    for path in candidates:
        if not path.is_file():
            continue
        doc = read_json(path)
        if not isinstance(doc, dict):
            continue
        asof_raw = str((doc.get("meta") or {}).get("asof") or doc.get("asof") or "")
        asof_d8 = _norm_d8(asof_raw)
        if not asof_d8 or (sig_d8 and asof_d8 > sig_d8):
            continue
        rows = doc.get("rows")
        if not isinstance(rows, list) or not rows:
            continue
        by_c6 = {
            str(r.get("code6") or str(r.get("ts_code") or "").split(".")[0]).zfill(6): r
            for r in rows if isinstance(r, dict) and (r.get("code6") or r.get("ts_code"))
        }
        if by_c6:
            return by_c6, asof_raw, True
    return {}, "", False


def match_pc_for_strats(pc_rec: Optional[Dict[str, Any]], strats: Sequence[str]) -> Tuple[Optional[float], str, str]:
    """取候选股在当前命中战法尺子上的最佳提纯完美图匹配分。"""
    if not isinstance(pc_rec, dict):
        return None, "", ""
    rulers = pc_rec.get("rulers") if isinstance(pc_rec.get("rulers"), dict) else {}
    best_sc, best_sk = -1.0, ""
    for g in strats:
        rk = GROUP_TO_PC_RULER.get(str(g), "")
        r_obj = rulers.get(rk) if rk else None
        if isinstance(r_obj, dict) and r_obj.get("score") is not None:
            sc = float(r_obj["score"])
            if sc > best_sc:
                best_sc, best_sk = sc, rk
    if best_sc <= 0.0 and pc_rec.get("best_score") is not None:
        best_sc = float(pc_rec["best_score"])
        best_sk = str(pc_rec.get("best_strategy") or "")
    if best_sc < 0.0:
        return None, "", ""
    grade = "S" if best_sc >= 85.0 else ("A" if best_sc >= 75.0 else ("B" if best_sc >= 65.0 else ("C" if best_sc >= 50.0 else "D")))
    return round(best_sc, 1), grade, best_sk


def has_blocking_trap_or_dirty(
    score_rec: Optional[Dict[str, Any]],
    pc_rec: Optional[Dict[str, Any]],
    hygiene_flags: Sequence[str],
    sc_grade: str,
) -> bool:
    """剔除低波死鱼、D级劣分、V1/V2 硬否决与非提示类脏图旗标，确保 Top30 零『好看的陷阱』。"""
    if str(sc_grade or "").upper() == "D":
        return True
    if any(str(f) not in ADVISORY_ONLY_FLAGS for f in (hygiene_flags or ())):
        return True
    if isinstance(pc_rec, dict) and any(str(f) not in ADVISORY_ONLY_FLAGS for f in (pc_rec.get("dirty_flags") or ())):
        return True
    if isinstance(score_rec, dict):
        if score_rec.get("is_dead_fish") or score_rec.get("p02_hard_red"):
            return True
        if str(score_rec.get("pos_tag") or "") in ("O", "X") or str(score_rec.get("action_tag") or "") in ("O", "X"):
            return True
        rflags = set(str(x) for x in (score_rec.get("risk_flags") or ()))
        if "低波死鱼" in rflags:
            return True
        if any(str(v).startswith(("V1", "V2")) for v in (score_rec.get("veto_reason") or ())):
            return True
    return False


def detect_d_class_rare_badges(
    opens: Sequence[float], highs: Sequence[float], lows: Sequence[float],
    closes: Sequence[float], vols: Sequence[float], sigs: Sequence[str], code: str = "",
) -> List[str]:
    """因果检测 D 类极稀缺高胜率结构事件：重炮紫砖 (P35_BRICK) 与 重炮单针 (P35_NEEDLE)。"""
    n = len(closes)
    sig_set = set(sigs or ())
    has_zp = "ZHU_P" in sig_set
    has_nd = bool(sig_set & {"A_GOLD", "B_WHITE"})
    if n < 22 or not (has_zp or has_nd):
        return []
    mult = 1.5 if is_20cm_code(code) else 1.0
    idx = n - 1
    bull_pillars: List[int] = []
    for t in range(max(1, idx - 18), idx):
        pc, pv = closes[t - 1], vols[t - 1]
        if pc <= 0 or pv <= 0:
            continue
        ret = (closes[t] / pc - 1.0) * 100.0
        rng = max(highs[t] - lows[t], 1e-8)
        up_sh = (highs[t] - max(opens[t], closes[t])) / rng
        if closes[t] > opens[t] and ret >= 4.2 * mult and (vols[t] / pv) >= 1.50 and up_sh < 0.30:
            bull_pillars.append(t)
    if len(bull_pillars) < 2:
        return []
    cannon_ok = False
    for j in range(len(bull_pillars) - 1, 0, -1):
        t2 = bull_pillars[j]
        for i in range(j - 1, -1, -1):
            t1 = bull_pillars[i]
            if not (2 <= (t2 - t1) <= 10):
                continue
            mid_v = sum(vols[t1 + 1 : t2]) / float(t2 - t1 - 1)
            box_lo = min(opens[t1], lows[t1])
            box_mid = 0.5 * (max(closes[t1], closes[t2]) + box_lo)
            if (
                mid_v <= 0.85 * min(vols[t1], vols[t2])
                and min(lows[t1 + 1 : idx + 1]) >= box_lo * 0.99
                and closes[idx] >= box_mid
            ):
                cannon_ok = True
                break
        if cannon_ok:
            break
    if not cannon_ok:
        return []
    out: List[str] = []
    if has_zp:
        out.append("重炮紫砖")
    if has_nd:
        out.append("重炮单针")
    return out


def filter_top30_strats_by_regime(
    t1_buy: Sequence[str],
    *,
    state3: str,
    breadth_l2: Optional[float],
    ml_g: str,
    sc_val: float,
    pc_score: Optional[float],
    has_pc_snap: bool,
    rare_badges: Sequence[str],
) -> List[str]:
    """按 AMV 三态 × L2 广度与主线双向门控过滤可进入精选Top30的战法。"""
    mg = str(ml_g or "D").upper()
    if mg == "C" or not t1_buy:
        return []
    pc_v = float(pc_score) if pc_score is not None else 50.0
    has_res = len(t1_buy) >= 2
    has_rare = bool(rare_badges)
    is_bull = (state3 == "多") or (breadth_l2 is not None and breadth_l2 >= 0.50)

    if is_bull:
        out: List[str] = []
        for g in t1_buy:
            if g == "B2" and mg in ("S", "A"):
                out.append(g)
            elif g == "单针" and (mg in ("S", "A", "B") or (has_pc_snap and pc_v >= 75.0) or has_rare):
                out.append(g)
            elif g == "砖形图" and (mg in ("S", "A", "B") or (not has_pc_snap) or pc_v >= 65.0 or has_rare):
                out.append(g)
            elif g in ("B1", "B3"):
                if not has_pc_snap:
                    if mg in ("S", "A") or has_res or sc_val >= 75.0:
                        out.append(g)
                elif (mg in ("S", "A") and (pc_v >= 60.0 or has_res)) or (mg == "B" and pc_v >= 75.0) or (pc_v >= 85.0 and sc_val >= 70.0) or has_rare:
                    out.append(g)
        return out

    if state3 == "震":
        out = []
        for g in t1_buy:
            if g == "B2":
                continue
            if g == "单针" and has_rare:
                out.append(g)
            elif g == "砖形图" and ((not has_pc_snap) or pc_v >= 55.0 or sc_val >= 65.0):
                out.append(g)
            elif g in ("B1", "B3"):
                if not has_pc_snap and (mg in ("S", "A", "B") or sc_val >= 72.0):
                    out.append(g)
                elif has_pc_snap and ((mg in ("S", "A") and pc_v >= 60.0) or pc_v >= 70.0 or (has_res and pc_v >= 60.0)):
                    out.append(g)
        return out

    if state3 == "空":
        # 双向主线门控：AMV空头硬拦 S/A 高位强主线补跌飞刀（三维回测空×强主线全战法负超额）
        if mg in ("S", "A"):
            return []
        out = []
        for g in t1_buy:
            if g == "B2":
                continue
            if g == "砖形图" and ((not has_pc_snap) or pc_v >= 58.0 or (sc_val >= 68.0 and pc_v >= 50.0)):
                out.append(g)
            elif g in ("B1", "B3", "单针"):
                if not has_pc_snap and (sc_val >= 70.0 or has_res):
                    out.append(g)
                elif has_pc_snap and (pc_v >= 68.0 or (has_res and pc_v >= 58.0) or (mg == "B" and pc_v >= 60.0 and sc_val >= 70.0)):
                    out.append(g)
        return out

    # state3 未知（如最小单测沙盒）：保持无前视基础准入，有完美图时拦截 D主线+D完美图裸 B1
    if not has_pc_snap:
        return list(t1_buy)
    return [g for g in t1_buy if (pc_v >= 60.0 or mg in ("S", "A") or (has_res and pc_v >= 55.0))]


def compute_top30_rank_score(
    *,
    sc_val: float,
    pc_score: Optional[float],
    has_pc_snap: bool,
    ml_g: str,
    state3: str,
    rs_20d: Optional[float],
    structure_type: str,
    eligible_strats: Sequence[str],
    rare_badges: Sequence[str],
    spatial_bonus: float = 0.0,
) -> float:
    """四维连续加权（满分 100 底座 + 结构/共振/D类稀缺事件 + 空间共振控权微调 <=6分），消除 +100 阶跃断层。"""
    mg = str(ml_g or "D").upper()
    s_clean = _clamp(float(sc_val), 0.0, 100.0)
    s_pc = _clamp(float(pc_score) if (has_pc_snap and pc_score is not None) else 50.0, 0.0, 100.0)
    if state3 == "空":
        s_ml = {"B": 68.0, "D": 48.0}.get(mg, 48.0)
    else:
        s_ml = {"S": 95.0, "A": 82.0, "B": 62.0, "D": 40.0}.get(mg, 40.0)
    s_rs = _clamp(50.0 + 2.5 * float(rs_20d), 10.0, 95.0) if rs_20d is not None else 50.0
    base_100 = 0.35 * s_clean + 0.25 * s_pc + 0.25 * s_ml + 0.15 * s_rs
    bonus = (
        (3.0 if structure_type == "真N型回踩" else 0.0)
        + (4.0 if len(eligible_strats) >= 2 else 0.0)
        + (6.0 if rare_badges else 0.0)
        + _clamp(float(spatial_bonus or 0.0), 0.0, 6.0)
    )
    return round(base_100 + bonus, 3)


__all__ = [
    "ADVISORY_ONLY_FLAGS", "GROUP_TO_PC_RULER", "normalize_amv_state3", "recommended_strats_summary",
    "compute_l2_breadth_pit", "load_pit_perfect_chart_map", "match_pc_for_strats", "has_blocking_trap_or_dirty",
    "detect_d_class_rare_badges", "filter_top30_strats_by_regime", "compute_top30_rank_score",
    "load_pit_style_pool_map", "evaluate_candidate_spatial_for_top30",
]
