# -*- coding: utf-8 -*-
"""tools/data_sources/build_inst_holdings.py · 同步 2020Q1–最新季报买方机构持仓与股性财报底座至 track_pool.db。

数据源优先级（零付费 API、零硬编码强依赖）：
  1. 本地通达信专业财务缓存 `vipdoc/cw/gpcwYYYYMMDD.{dat,zip}`（毫秒级离线直解）；
  2. 缺期或无本地客户端时，自动回退 `eltdx.financial.open_calc_client()` 从通达信计算服拉取 `tdxfin/gpcwYYYYMMDD.zip`。

严守大 A PIT 三条铁律：
  - 剔除 `FINVALUE(275)` 一般法人与 `280` 特殊法人（大股东产业资本），仅汇总真正买方机构
    （公募 255 + 社保 257 + QFII 249 + 险资 253 + 年金 263 + 券商 251 + 私募 259 + 北向 326）；
  - 双轨披露日：`stock_ann_date = FINVALUE(314)` 为上市公司财报披露日，
    `eff_ann_date = max(stock_ann_date, 公募法定披露截止日)` 杜绝早发财报偷看季末跨基金汇总；
  - 单期横截面内独立计算百分位秩 `inst_q_rank`（0..100），彻底消除 Q1/Q3 前十大重仓与 Q2/Q4 全持仓的季度锯齿。
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._common import default_data_dir, log, norm_d8, today_d8, utf8_stdout  # noqa: E402

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS inst_holding_pit (
    ts_code TEXT NOT NULL,
    report_date TEXT NOT NULL,
    stock_ann_date TEXT NOT NULL,
    eff_ann_date TEXT NOT NULL,
    is_full_report INTEGER NOT NULL,
    free_float_shares REAL NOT NULL,
    fund_shares REAL NOT NULL,
    long_inst_shares REAL NOT NULL,
    qfii_north_shares REAL NOT NULL,
    buyside_ff_pct REAL NOT NULL,
    long_ff_pct REAL NOT NULL,
    inst_q_rank REAL NOT NULL,
    roe_ttm REAL,
    rev_yoy REAL,
    net_yoy REAL,
    ocf_ttm REAL,
    np_ttm REAL,
    book_equity REAL,
    payout_ratio REAL,
    PRIMARY KEY (ts_code, report_date)
);
CREATE INDEX IF NOT EXISTS idx_inst_holding_pit_eff ON inst_holding_pit(eff_ann_date);
"""


def fund_statutory_deadline(rep8: str) -> str:
    y, md = int(rep8[:4]), rep8[4:8]
    if md == "0331":
        return f"{y:04d}0424"
    if md == "0630":
        return f"{y:04d}0831"
    if md == "0930":
        return f"{y:04d}1028"
    return f"{y + 1:04d}0331"


def target_report_periods(start_year: int, end_d8: str) -> List[str]:
    hi = norm_d8(end_d8) or today_d8()
    end_y = int(hi[:4])
    out: List[str] = []
    for y in range(int(start_year), end_y + 1):
        for md in ("0331", "0630", "0930", "1231"):
            rep = f"{y:04d}{md}"
            # 季报至少在报告期末结束后才可能开始披露
            if rep < hi:
                out.append(rep)
    return out


def discover_local_cw_dir(explicit: Optional[str] = None) -> Optional[Path]:
    cands: List[Path] = []
    if explicit:
        cands.append(Path(explicit).expanduser())
    if env_home := os.environ.get("TDX_HOME"):
        eh = Path(env_home).expanduser()
        cands.extend([eh / "vipdoc" / "cw", eh / "zd_zyb" / "vipdoc" / "cw"])
    try:
        from eltdx import offline as _off  # noqa: PLC0415
        if detected := _off.detect_tdx_home():
            dh = Path(detected)
            cands.extend([dh / "vipdoc" / "cw", dh / "zd_zyb" / "vipdoc" / "cw"])
    except Exception:  # noqa: BLE001
        pass
    for drv in ("C:/new_tdx_zyb/zd_zyb", "C:/new_tdx", "D:/new_tdx_zyb/zd_zyb", "D:/new_tdx"):
        cands.append(Path(drv) / "vipdoc" / "cw")
    for p in cands:
        if p.is_dir():
            return p.resolve()
    return None


def _pct_rank_positive(vals: Sequence[float]) -> List[float]:
    n = len(vals)
    if n == 0:
        return []
    indexed = sorted(enumerate(vals), key=lambda kv: kv[1])
    out = [0.0] * n
    denom = float(max(1, n - 1))
    i = 0
    while i < n:
        j = i + 1
        v = indexed[i][1]
        while j < n and abs(indexed[j][1] - v) <= 1e-12:
            j += 1
        avg_rk = 0.5 * float(i + j - 1) / denom * 100.0
        for k in range(i, j):
            orig_idx = indexed[k][0]
            out[orig_idx] = 0.0 if v <= 0.0 else round(avg_rk, 4)
        i = j
    return out


def _decode_ann_d8(raw_v314: float, rep8: str) -> str:
    iv = int(round(float(raw_v314 or 0.0)))
    if 19900101 <= iv <= 20991231:
        s = f"{iv:08d}"
    elif 100101 <= iv <= 991231:
        s = f"20{iv:06d}"
    else:
        return ""
    return s if (len(norm_d8(s)) == 8 and s > rep8) else ""


def parse_period_records(records: Iterable[Any], rep8: str) -> List[Tuple[Any, ...]]:
    dl = fund_statutory_deadline(rep8)
    is_full = 1 if rep8[4:8] in ("0630", "1231") else 0
    dedup: Dict[str, Tuple[float, ...]] = {}
    for r in records:
        c6 = str(getattr(r, "code", "") or "").strip()
        fl = getattr(r, "fields", ())
        if len(c6) != 6 or not c6.isdigit() or c6[:2] not in ("00", "30", "60", "68") or len(fl) < 337:
            continue
        ts_code = f"{c6}.{'SH' if c6[:2] in ('60', '68') else 'SZ'}"
        if _decode_ann_d8(fl[313], rep8):
            dedup[ts_code] = fl

    staged: List[Tuple[str, str, str, float, float, float, float, float, float, float, float, float, float, float, float]] = []
    bs_list: List[float] = []
    for ts_code in sorted(dedup):
        fl = dedup[ts_code]
        s_ann = _decode_ann_d8(fl[313], rep8)
        f_sh = float(fl[265]) if float(fl[265] or 0.0) > 1e4 else float(fl[238] or 0.0)
        if not s_ann or f_sh <= 1e4:
            continue
        eff_ann = max(s_ann, dl)
        fund_sh = max(0.0, float(fl[254] or 0.0))
        long_nat_sh = max(0.0, float(fl[256] or 0.0)) + max(0.0, float(fl[252] or 0.0)) + max(0.0, float(fl[262] or 0.0)) + max(0.0, float(fl[283] or 0.0)) * 1e4
        long_buy_sh = max(0.0, float(fl[256] or 0.0)) + max(0.0, float(fl[252] or 0.0)) + max(0.0, float(fl[262] or 0.0))
        qn_sh = max(0.0, float(fl[248] or 0.0)) + max(0.0, float(fl[325] or 0.0)) + max(0.0, float(fl[250] or 0.0)) + max(0.0, float(fl[258] or 0.0))
        bs_pct = min(100.0, max(0.0, (fund_sh + long_buy_sh + qn_sh) / f_sh * 100.0))
        lg_pct = min(100.0, max(0.0, long_nat_sh / f_sh * 100.0))

        np_ttm = float(fl[275] or 0.0)
        eq_tot = float(fl[71] or 0.0)
        eq_book = float(fl[270] or 0.0)
        denom_eq = eq_tot if eq_tot > 1e5 else eq_book
        roe_raw = (np_ttm / denom_eq * 100.0) if denom_eq > 1e5 else float(fl[280] or fl[196] or 0.0)
        roe_ttm = max(-200.0, min(200.0, roe_raw))
        rev_yoy = max(-100.0, min(500.0, float(fl[182] or 0.0)))
        yoy_rep, yoy_ded = float(fl[183] or 0.0), float(fl[190] or 0.0)
        raw_ny = min(yoy_rep, yoy_ded) if abs(yoy_ded) > 1e-6 else yoy_rep
        net_yoy = max(-200.0, min(800.0, raw_ny))
        ocf_ttm = float(fl[306] or 0.0)
        payout = max(0.0, min(200.0, float(fl[336] or 0.0)))

        staged.append((ts_code, s_ann, eff_ann, f_sh, fund_sh, long_nat_sh, qn_sh, bs_pct, lg_pct, roe_ttm, rev_yoy, net_yoy, ocf_ttm, np_ttm, eq_book, payout))
        bs_list.append(bs_pct)

    q_ranks = _pct_rank_positive(bs_list)
    rows_out: List[Tuple[Any, ...]] = []
    for item, qrk in zip(staged, q_ranks):
        (ts_code, s_ann, eff_ann, f_sh, fund_sh, lg_sh, qn_sh, bs_pct, lg_pct, roe_ttm, rev_yoy, net_yoy, ocf_ttm, np_ttm, eq_book, payout) = item
        rows_out.append((
            ts_code, rep8, s_ann, eff_ann, is_full,
            round(f_sh, 2), round(fund_sh, 2), round(lg_sh, 2), round(qn_sh, 2),
            round(bs_pct, 4), round(lg_pct, 4), qrk,
            round(roe_ttm, 4), round(rev_yoy, 4), round(net_yoy, 4),
            round(ocf_ttm, 2), round(np_ttm, 2), round(eq_book, 2), round(payout, 4),
        ))
    return rows_out


def sync_inst_holdings(
    db_path: Path, *, cw_dir: Optional[Path] = None, start_year: int = 2020, end_d8: str = "", offline_only: bool = False,
) -> Dict[str, Any]:
    from eltdx.offline import read_history_financial  # noqa: PLC0415

    t0 = time.perf_counter()
    periods = target_report_periods(start_year, end_d8 or today_d8())
    local_dir = cw_dir if (cw_dir and cw_dir.is_dir()) else discover_local_cw_dir()
    loaded: Dict[str, List[Tuple[Any, ...]]] = {}
    missing_reps: List[str] = []

    for rep8 in periods:
        recs: List[Any] = []
        if local_dir is not None:
            for ext in (".dat", ".zip"):
                fp = local_dir / f"gpcw{rep8}{ext}"
                if fp.is_file() and fp.stat().st_size > 4096:
                    try:
                        recs = read_history_financial(fp)
                        if len(recs) >= 500:
                            break
                    except Exception:  # noqa: BLE001
                        recs = []
        rows = parse_period_records(recs, rep8) if recs else []
        if len(rows) >= 500:
            loaded[rep8] = rows
        else:
            missing_reps.append(rep8)

    remote_fetched: List[str] = []
    if missing_reps and not offline_only:
        try:
            from eltdx.financial import download_records, list_archive_files, open_calc_client  # noqa: PLC0415
            with open_calc_client(timeout=10.0) as cli:
                arch_map = {a.filename: a.filesize for a in list_archive_files(cli)}
                for rep8 in missing_reps:
                    zname = f"gpcw{rep8}.zip"
                    if arch_map.get(zname, 0) > 10000:
                        recs = download_records(cli, f"tdxfin/{zname}")
                        rows = parse_period_records(recs, rep8)
                        if len(rows) >= 500:
                            loaded[rep8] = rows
                            remote_fetched.append(rep8)
        except Exception as exc:  # noqa: BLE001
            log(f"[build_inst_holdings] 计算服补拉提示: {type(exc).__name__}: {exc}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    total_rows = 0
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        conn.executescript(SCHEMA_SQL)
        sql = (
            "INSERT OR REPLACE INTO inst_holding_pit VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        )
        with conn:
            for rep8 in sorted(loaded):
                conn.executemany(sql, loaded[rep8])
                total_rows += len(loaded[rep8])
    finally:
        conn.close()

    elapsed = round(time.perf_counter() - t0, 2)
    summary = {
        "ok": True, "db_path": str(db_path), "periods_synced": sorted(loaded),
        "remote_fetched": remote_fetched, "total_rows": total_rows, "elapsed_sec": elapsed,
    }
    log(f"[build_inst_holdings] 已同步 {len(loaded)} 个季度 ({total_rows} 行, 远程补齐={remote_fetched}) -> {db_path} ({elapsed}s)")
    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser(description="同步 PIT 买方机构持仓与股性财报底座至 track_pool.db")
    ap.add_argument("--data-dir", default=str(default_data_dir()))
    ap.add_argument("--db", default="")
    ap.add_argument("--tdx-cw-dir", default="")
    ap.add_argument("--start-year", type=int, default=2020)
    ap.add_argument("--end-period", default="")
    ap.add_argument("--offline-only", action="store_true")
    args = ap.parse_args(argv)
    db_fp = Path(args.db).expanduser().resolve() if args.db else (Path(args.data_dir).expanduser().resolve() / "track_pool.db")
    cw_fp = Path(args.tdx_cw_dir).expanduser().resolve() if args.tdx_cw_dir else None
    sync_inst_holdings(db_fp, cw_dir=cw_fp, start_year=args.start_year, end_d8=args.end_period, offline_only=args.offline_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
