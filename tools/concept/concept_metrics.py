# -*- coding: utf-8 -*-
"""tools/concept/concept_metrics.py · 概念追踪确定性只读量化计算核心。

铁律：
1. 强制 `TRACK_DATA_READONLY=1`，SQLite 一律 `?mode=ro` 只读打开。
2. 行情统一前复权 `qfq`（`round(raw * qfq_scale + qfq_offset, ndigits)`，禁止二次乘复权因子）。
3. 880008 全A基准统一取 `index_880008_series.json` + `all_a_latest.json` 价格口径，
   严禁混用 `index_flow_series_880008.json::zc_pct`（L2 主力资金净额比）。
4. 停牌/陈旧（`stale`）个股单列汇总并从当日/近5日均值中剔除，禁止静默稀释概念均值。
"""
from __future__ import annotations

import os

os.environ["TRACK_DATA_READONLY"] = "1"

import json  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
import sqlite3  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Mapping, Sequence  # noqa: E402

from app.shared.codes import suffix_of  # noqa: E402


class ConceptDateMismatchError(RuntimeError):
    """跨源 asof 日期不一致阻断异常。"""

    def __init__(self, target_date8: str, mismatches: dict[str, str], sources: dict[str, str]) -> None:
        detail = "；".join(f"{k}={v} (期望 {target_date8})" for k, v in mismatches.items())
        super().__init__(f"跨数据源 asof 日期不一致，已阻断混拼：{detail}")
        self.target_date8 = target_date8
        self.mismatches = mismatches
        self.sources = sources


def norm_date8(raw: Any) -> str:
    digits = "".join(ch for ch in str(raw or "").strip() if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def dash_date(date8: str) -> str:
    d = norm_date8(date8)
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 else str(date8 or "")


def code6_of(raw: Any) -> str:
    m = re.search(r"(\d{6})", str(raw or ""))
    return m.group(1) if m else ""


def ts_code_of(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    if re.fullmatch(r"\d{6}\.(?:SH|SZ|BJ)", s):
        return s
    c6 = code6_of(s)
    if not c6:
        return ""
    return f"{c6}.{suffix_of(c6) or 'SZ'}"


def price_decimals_of(ts_code: str) -> int:
    c6 = code6_of(ts_code)
    return 3 if c6.startswith(("5", "15", "16", "18")) else 2


def read_json_ro(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def connect_sqlite_ro(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return None
    try:
        return sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True, timeout=8.0)
    except sqlite3.Error:
        return None


def resolve_trading_calendar(data_dir: Path, up_to_date8: str = "") -> list[str]:
    """从 index_880008_series.json 或 track_pool.db 获取升序交易日历。"""
    dd = Path(data_dir).expanduser().resolve()
    dates: set[str] = set()
    s_doc = read_json_ro(dd / "panel_v2" / "thermometer" / "index_880008_series.json")
    if isinstance(s_doc, dict) and isinstance(s_doc.get("series"), list):
        for row in s_doc["series"]:
            if isinstance(row, dict) and (d8 := norm_date8(row.get("date"))):
                if not up_to_date8 or d8 <= up_to_date8:
                    dates.add(d8)
    if not dates and (con := connect_sqlite_ro(dd / "track_pool.db")) is not None:
        try:
            q = "SELECT DISTINCT trade_date FROM kline WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT 320" if up_to_date8 else "SELECT DISTINCT trade_date FROM kline ORDER BY trade_date DESC LIMIT 320"
            args = (up_to_date8,) if up_to_date8 else ()
            for (td,) in con.execute(q, args).fetchall():
                if d8 := norm_date8(td):
                    dates.add(d8)
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return sorted(dates)


def resolve_effective_trading_day(req_date: str | None, data_dir: Path) -> dict[str, Any]:
    """解析目标交易日：若传入周末/节假日，自动回落至最近已收盘交易日并标记 is_trading_day=False。"""
    dd = Path(data_dir).expanduser().resolve()
    req_d8 = norm_date8(req_date)
    cal = resolve_trading_calendar(dd)
    if not req_d8:
        if cal:
            eff = cal[-1]
            return {"requested_date": eff, "effective_trade_date": eff, "is_trading_day": True}
        for fn in ("all_a_latest.json", "sector_temp_latest.json", "amv_mainline_v3_latest.json"):
            doc = read_json_ro(dd / "panel" / fn)
            if isinstance(doc, dict):
                cand = norm_date8(doc.get("date") or (doc.get("meta") or {}).get("asof") or doc.get("asof"))
                if cand:
                    return {"requested_date": cand, "effective_trade_date": cand, "is_trading_day": True}
        raise FileNotFoundError(f"无法在 {dd.as_posix()} 探测任何有效交易日数据")

    if not cal:
        return {"requested_date": req_d8, "effective_trade_date": req_d8, "is_trading_day": True}
    le_dates = [d for d in cal if d <= req_d8]
    if not le_dates:
        return {"requested_date": req_d8, "effective_trade_date": req_d8, "is_trading_day": False}
    eff = le_dates[-1]
    return {
        "requested_date": req_d8,
        "effective_trade_date": eff,
        "is_trading_day": (eff == req_d8),
    }


def validate_cross_source_asof(
    target_date8: str,
    data_dir: Path,
    *,
    allow_mismatch: bool = False,
) -> dict[str, Any]:
    """跨源 asof 强校验：核对 --date 与 sector_temp_latest / all_a_latest / amv_mainline_v3_latest。"""
    dd = Path(data_dir).expanduser().resolve()
    panel_dir = dd / "panel"
    sources: dict[str, str] = {}
    specs = (
        ("sector_temp_latest.json", lambda d: d.get("date") or (d.get("meta") or {}).get("asof")),
        ("all_a_latest.json", lambda d: d.get("date") or d.get("trade_date")),
        ("amv_mainline_v3_latest.json", lambda d: (d.get("meta") or {}).get("asof") or d.get("date") or d.get("asof")),
    )
    for fn, extractor in specs:
        doc = read_json_ro(panel_dir / fn)
        if isinstance(doc, dict):
            d8 = norm_date8(extractor(doc))
            if d8:
                sources[fn] = d8

    mismatches = {k: v for k, v in sources.items() if v != target_date8}
    if mismatches and not allow_mismatch:
        raise ConceptDateMismatchError(target_date8, mismatches, sources)

    warnings = [f"{k} 日期为 {v}，与目标交易日 {target_date8} 不一致" for k, v in mismatches.items()]
    return {"ok": not mismatches, "target_date": target_date8, "sources": sources, "mismatches": mismatches, "warnings": warnings}


def load_benchmark_880008(data_dir: Path, eff_date8: str) -> dict[str, Any]:
    """读取 880008 全A指数价格序列（严禁使用 index_flow_series_880008.json 的 zc_pct 资金净额字段）。"""
    dd = Path(data_dir).expanduser().resolve()
    s_doc = (
        read_json_ro(dd / "panel_v2" / "thermometer" / "index_880008_series.json")
        or read_json_ro(dd / "panel" / "index_880008_series.json")
    )
    all_a = read_json_ro(dd / "panel" / "all_a_latest.json") or {}

    rows: list[tuple[str, float, float]] = []
    pts = (s_doc.get("series") or s_doc.get("points")) if isinstance(s_doc, dict) else None
    if isinstance(pts, list):
        for r in pts:
            if not isinstance(r, dict):
                continue
            d8 = norm_date8(r.get("date"))
            cl = r.get("close")
            amt = float(r.get("amount") or 0.0)
            if d8 and d8 <= eff_date8 and cl is not None and float(cl) > 0:
                rows.append((d8, float(cl), amt))
    rows.sort(key=lambda x: x[0])

    # 若 all_a_latest 有当日最新收盘且序列尚未合并，则按同口径价格补入
    aa_d8 = norm_date8(all_a.get("date"))
    aa_close = all_a.get("close")
    if aa_d8 == eff_date8 and aa_close is not None and float(aa_close) > 0:
        if not rows or rows[-1][0] < eff_date8:
            rows.append((eff_date8, float(aa_close), float(all_a.get("amount") or 0.0)))

    daily_ret: dict[str, float] = {}
    for i in range(1, len(rows)):
        prev_c, cur_c = rows[i - 1][1], rows[i][1]
        if prev_c > 0:
            daily_ret[rows[i][0]] = (cur_c - prev_c) / prev_c

    def _horizon_ret(step: int) -> float | None:
        if len(rows) > step and rows[-1 - step][1] > 0:
            return (rows[-1][1] - rows[-1 - step][1]) / rows[-1 - step][1]
        return None

    ret_1d = _horizon_ret(1)
    if ret_1d is None and aa_d8 == eff_date8 and all_a.get("pct") is not None:
        ret_1d = float(all_a["pct"]) / 100.0

    full_a_amount = rows[-1][2] if rows and rows[-1][0] == eff_date8 and rows[-1][2] > 0 else float(all_a.get("amount") or 0.0)
    return {
        "caliber": "880008_price_close",
        "asof": rows[-1][0] if rows else eff_date8,
        "close": rows[-1][1] if rows else (float(aa_close) if aa_close else None),
        "ret_1d": ret_1d,
        "ret_5d": _horizon_ret(5),
        "ret_20d": _horizon_ret(20),
        "full_a_amount": full_a_amount,
        "daily_returns": daily_ret,
        "up_count": all_a.get("up_count") if aa_d8 == eff_date8 else None,
        "down_count": all_a.get("down_count") if aa_d8 == eff_date8 else None,
    }


def _calc_mdd(prices: Sequence[float]) -> tuple[float | None, float | None]:
    if not prices:
        return None, None
    peak = prices[0]
    mdd = 0.0
    for p in prices:
        if p > peak:
            peak = p
        if peak > 0:
            dd = (p - peak) / peak
            if dd < mdd:
                mdd = dd
    max_60 = max(prices)
    dd_cur = ((prices[-1] - max_60) / max_60) if max_60 > 0 else None
    return round(mdd, 6), (round(dd_cur, 6) if dd_cur is not None else None)


def _calc_beta(asset_rets: Mapping[str, float], bench_rets: Mapping[str, float]) -> float:
    common = sorted(d for d in asset_rets if d in bench_rets)[-60:]
    if len(common) < 12:
        return 1.0
    xs = [bench_rets[d] for d in common]
    ys = [asset_rets[d] for d in common]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    var_x = sum((x - mx) ** 2 for x in xs)
    if var_x <= 1e-10:
        return 1.0
    cov_xy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    beta = cov_xy / var_x
    return round(max(0.2, min(2.5, beta)), 3)


def load_qfq_stock_metrics(
    track_db_path: Path,
    ts_codes: Sequence[str],
    eff_date8: str,
    *,
    min_window: int = 85,
    known_min_date8: str = "",
    need_market_amount_fallback: bool = True,
) -> tuple[dict[str, dict[str, Any]], float]:
    """批量只读查询前复权 K 线并计算单股指标 + 市场总成交兜底额。"""
    uniq_codes = sorted({ts_code_of(c) for c in ts_codes if ts_code_of(c)})
    out: dict[str, dict[str, Any]] = {}
    mkt_amount_fallback = 0.0
    if not uniq_codes:
        return out, mkt_amount_fallback
    con = connect_sqlite_ro(track_db_path)
    if con is None:
        return out, mkt_amount_fallback

    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "kline" not in tables:
            return out, mkt_amount_fallback
        has_factor = "factor" in tables
        factor_has_rows = False
        if has_factor:
            row_f = con.execute("SELECT 1 FROM factor LIMIT 1").fetchone()
            factor_has_rows = row_f is not None

        # 优先使用已知交易日历锚点，避免在大表 kline 上跑无 ts_code 前缀的全表 DISTINCT/SUM 扫描
        if known_min_date8:
            min_d8 = known_min_date8
        else:
            sample_ts = uniq_codes[0]
            d_rows = con.execute(
                "SELECT trade_date FROM kline WHERE ts_code = ? AND trade_date <= ? ORDER BY trade_date DESC LIMIT ?",
                (sample_ts, eff_date8, max(min_window, 70)),
            ).fetchall()
            if len(d_rows) < 10:
                d_rows = con.execute(
                    "SELECT DISTINCT trade_date FROM kline WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT ?",
                    (eff_date8, max(min_window, 70)),
                ).fetchall()
            min_d8 = str(d_rows[-1][0]) if d_rows else "00000000"

        if need_market_amount_fallback:
            amt_row = con.execute("SELECT SUM(amount) FROM kline WHERE trade_date = ?", (eff_date8,)).fetchone()
            if amt_row and amt_row[0]:
                mkt_amount_fallback = float(amt_row[0])

        kcols = {str(r[1]) for r in con.execute("PRAGMA table_info(kline)").fetchall()}
        vol_expr = "k.vol" if "vol" in kcols else "1.0"
        by_code_bars: dict[str, list[tuple[str, float, float, float, float]]] = {c: [] for c in uniq_codes}
        for i in range(0, len(uniq_codes), 400):
            chunk = uniq_codes[i : i + 400]
            ph = ",".join("?" for _ in chunk)
            if factor_has_rows:
                sql = (
                    f"SELECT k.ts_code, k.trade_date, k.high, k.close, {vol_expr}, k.amount, f.qfq_scale, f.qfq_offset "
                    f"FROM kline k LEFT JOIN factor f ON f.ts_code = k.ts_code AND f.trade_date = k.trade_date "
                    f"WHERE k.ts_code IN ({ph}) AND k.trade_date >= ? AND k.trade_date <= ? "
                    f"ORDER BY k.ts_code, k.trade_date ASC"
                )
            else:
                sql = (
                    f"SELECT k.ts_code, k.trade_date, k.high, k.close, {vol_expr}, k.amount, 1.0, 0.0 "
                    f"FROM kline k WHERE k.ts_code IN ({ph}) AND k.trade_date >= ? AND k.trade_date <= ? "
                    f"ORDER BY k.ts_code, k.trade_date ASC"
                )
            for ts, td, h_raw, c_raw, vol, amt, sc, off in con.execute(sql, (*chunk, min_d8, eff_date8)).fetchall():
                if c_raw is None or (factor_has_rows and (sc is None or off is None)):
                    continue
                nd = price_decimals_of(ts)
                scale, offset = float(sc), float(off)
                c_qfq = round(float(c_raw) * scale + offset, nd)
                h_qfq = round(float(h_raw if h_raw is not None else c_raw) * scale + offset, nd)
                if c_qfq <= 0:
                    continue
                by_code_bars.setdefault(ts, []).append((str(td), h_qfq, c_qfq, float(vol or 0.0), float(amt or 0.0)))

        for ts, bars in by_code_bars.items():
            if not bars:
                out[ts] = {"ts_code": ts, "code6": code6_of(ts), "error": "no_bars", "stale": True, "suspended": True}
                continue
            last_td, _, last_c, last_vol, last_amt = bars[-1]
            is_stale = last_td < eff_date8
            is_susp = is_stale or (last_vol <= 0.0)
            closes = [b[2] for b in bars]
            win60 = bars[-60:]
            closes60 = [b[2] for b in win60]
            mean60 = sum(closes60) / len(closes60)
            vs60 = (last_c / mean60 - 1.0) if mean60 > 0 else None
            r1 = ((closes[-1] / closes[-2] - 1.0) if len(closes) >= 2 and closes[-2] > 0 else None)
            r5 = ((closes[-1] / closes[-6] - 1.0) if len(closes) >= 6 and closes[-6] > 0 else None)
            r20 = ((closes[-1] / closes[-21] - 1.0) if len(closes) >= 21 and closes[-21] > 0 else None)
            mdd_60d, dd_high_60d = _calc_mdd(closes60)
            # 构造逐日收益率供概念级 beta 计算（排除停牌空缺日）
            d_rets: dict[str, float] = {}
            for j in range(1, len(bars)):
                if bars[j - 1][2] > 0 and bars[j][3] > 0:
                    d_rets[bars[j][0]] = bars[j][2] / bars[j - 1][2] - 1.0
            out[ts] = {
                "ts_code": ts,
                "code6": code6_of(ts),
                "last_date": last_td,
                "close": last_c,
                "amount": 0.0 if is_susp else last_amt,
                "stale": is_stale,
                "suspended": is_susp,
                "vs60": round(vs60, 6) if vs60 is not None else None,
                "broken": bool(vs60 is not None and vs60 < 0),
                "ret_1d": None if is_susp else (round(r1, 6) if r1 is not None else None),
                "ret_5d": None if is_stale else (round(r5, 6) if r5 is not None else None),
                "ret_20d": None if is_stale else (round(r20, 6) if r20 is not None else None),
                "last_bar_ret_1d": round(r1, 6) if r1 is not None else None,
                "mdd_60d": mdd_60d,
                "dd_from_high_60d": dd_high_60d,
                "daily_returns": d_rets,
            }
    finally:
        con.close()
    return out, mkt_amount_fallback


def load_board_crowding_map(data_dir: Path, eff_date8: str) -> dict[str, dict[str, Any]]:
    """读取板块温度 + amv_board.db::sector_daily 250 日份额分位数（拥挤度）。"""
    dd = Path(data_dir).expanduser().resolve()
    eff_dash = dash_date(eff_date8)
    st_doc = read_json_ro(dd / "panel" / "sector_temp_latest.json") or {}
    ml_doc = read_json_ro(dd / "panel" / "amv_mainline_v3_latest.json") or {}
    ml_by_code = ml_doc.get("by_code") if isinstance(ml_doc.get("by_code"), dict) else {}

    out: dict[str, dict[str, Any]] = {}
    for b in (st_doc.get("boards") or st_doc.get("rows") or []):
        if not isinstance(b, dict) or not (code := str(b.get("code") or "").strip()):
            continue
        ml = ml_by_code.get(code) if isinstance(ml_by_code, dict) else None
        out[code] = {
            "code": code,
            "name": str(b.get("name") or (ml or {}).get("name") or ""),
            "state": str(b.get("state") or (ml or {}).get("amv_state") or ""),
            "pct": b.get("pct"),
            "amv_pct": b.get("amv_pct"),
            "weight": b.get("weight"),
            "weight_delta": b.get("weight_delta"),
            "share_pctl_250d": (ml or {}).get("crowd_score"),
            "mainline_grade": (ml or {}).get("grade"),
            "mainline_score": (ml or {}).get("mainline_score") if isinstance(ml, dict) else None,
        }

    con = connect_sqlite_ro(dd / "amv_board.db")
    if con is not None:
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "sector_daily" in tables and out:
                d_rows = con.execute(
                    "SELECT DISTINCT date FROM sector_daily WHERE date <= ? ORDER BY date DESC LIMIT 250",
                    (eff_dash,),
                ).fetchall()
                if d_rows:
                    min_dash = str(d_rows[-1][0])
                    codes = list(out.keys())
                    hist: dict[str, list[tuple[str, float, float | None, float | None]]] = {}
                    for i in range(0, len(codes), 300):
                        chunk = codes[i : i + 300]
                        ph = ",".join("?" for _ in chunk)
                        for cd, dt_s, sh, d1, d5 in con.execute(
                            f"SELECT code, date, share, d1, d5 FROM sector_daily "
                            f"WHERE code IN ({ph}) AND date >= ? AND date <= ? ORDER BY code, date ASC",
                            (*chunk, min_dash, eff_dash),
                        ).fetchall():
                            if sh is not None:
                                hist.setdefault(str(cd), []).append((str(dt_s), float(sh), d1, d5))
                    for cd, arr in hist.items():
                        if not arr:
                            continue
                        cur_sh = arr[-1][1]
                        pctl = sum(1 for _, s, _, _ in arr if s <= cur_sh) / len(arr) * 100.0
                        ent = out.setdefault(cd, {"code": cd})
                        ent["share"] = round(cur_sh, 6)
                        ent["d1"] = round(float(arr[-1][2]), 6) if arr[-1][2] is not None else None
                        ent["d5"] = round(float(arr[-1][3]), 6) if arr[-1][3] is not None else ent.get("weight_delta")
                        ent["share_pctl_250d"] = round(pctl, 1)
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return out


def load_board_members_map(data_dir: Path, board_codes: Sequence[str]) -> dict[str, set[str]]:
    """从 ths_board.db 读取参照板块的 6 位成分股集合（辅助涨跌停与梯队匹配）。"""
    out: dict[str, set[str]] = {}
    uniq = sorted({str(c).strip() for c in board_codes if str(c or "").strip()})
    if not uniq:
        return out
    con = connect_sqlite_ro(Path(data_dir) / "ths_board.db")
    if con is None:
        return out
    try:
        ph = ",".join("?" for _ in uniq)
        for tbl, col in (("concept_member", "concept_code"), ("board_member", "board_code")):
            try:
                for bcode, stk in con.execute(f"SELECT {col}, stock FROM {tbl} WHERE {col} IN ({ph})", uniq).fetchall():
                    if c6 := code6_of(stk):
                        out.setdefault(str(bcode), set()).add(c6)
            except sqlite3.Error:
                continue
        # 兼容 custom_sector_member（999xxx 无 .TI 后缀）
        raw_999 = [c.split(".")[0] for c in uniq if c.startswith("999")]
        if raw_999:
            ph9 = ",".join("?" for _ in raw_999)
            try:
                for scode, stk in con.execute(f"SELECT sector_code, stock FROM custom_sector_member WHERE sector_code IN ({ph9})", raw_999).fetchall():
                    if c6 := code6_of(stk):
                        out.setdefault(f"{scode}.TI", set()).add(c6)
            except sqlite3.Error:
                pass
    finally:
        con.close()
    return out

