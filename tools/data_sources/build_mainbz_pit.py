# -*- coding: utf-8 -*-
"""tools/data_sources/build_mainbz_pit.py · 构建全市场 PIT 主营业务分部表 track_pool.db::fina_mainbz_pit。

四大 Step 1 实证铁律（写死防回退）：
  1. 绕开 CWServ.tdxf10_gg_comreq(["zygcfx", code6]) 仅回最近 8 期的服务端截断 Bug：
     直接扫描本地 vipdoc/cw/gpcw20201231..最新.{dat,zip} 的 FINVALUE(314)（索引 313）
     及 inst_holding_pit.stock_ann_date 生成全市场 (code6, report_date>=20201231) 清单（仅取 0630/1231，
     过滤 report_year >= ipo_year - 1），直连 TQLEX CWServ.tdxf10_gg_jyfx(["code6","zygc",rep])。
  2. 严格锁定生效日 eff_trade_date = max(next_trading_day(ann_date), first_trade_date)，零未来函数穿越。
  3. 优先复用 Step 1 已拉取的 6,104 期 TQLEX 原始缓存库，断点续传，每 500 股事务落库。
  4. 自动识别并标注 IFRS-15 笼统会计简表期（is_generic_ifrs15=1，如盛美上海/华海清科中报仅填“销售商品/
     客户合同产生的收入”），供下游 PIT 三层归类引擎自动回退继承最近已生效细粒度年报分部。
"""
from __future__ import annotations

import argparse
import bisect
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import sqlite3
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import requests
from eltdx.f10 import parse_tqlex_response
from eltdx.offline import read_history_financial

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._common import code6_to_full, default_data_dir, default_ws, fmt_d10, log, norm_d8, now_str, ro_connect, safe_float, table_exists, today_d8, utf8_stdout  # noqa: E402

TQLEX_IP_URL, TQLEX_HOST, TQLEX_ENTRY = "http://49.232.135.168:7615/TQLEX", "static.tdx.com.cn", "CWServ.tdxf10_gg_jyfx"
A_SHARE_PREFIXES = ("00", "30", "60", "68", "43", "83", "87", "92")
GENERIC_IFRS15_NAMES = frozenset({
    "销售商品", "商品销售", "商品销售收入", "产品销售", "产品销售收入", "提供劳务", "提供服务", "劳务收入", "服务收入",
    "客户合同产生的收入", "合同产生的收入", "与客户之间的合同产生的收入", "主营业务", "主营业务收入", "主营收入",
    "其他", "其他业务", "其他业务收入", "其他收入", "租赁", "租赁业务", "租赁收入", "房屋租赁", "补充", "合计", "内部抵销", "分部间抵销", "合并抵销",
})
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fina_mainbz_pit (
    code6 TEXT NOT NULL, ts_code TEXT NOT NULL, report_date TEXT NOT NULL, ann_date TEXT NOT NULL, eff_trade_date TEXT NOT NULL,
    dim_type TEXT NOT NULL, item_rank INTEGER NOT NULL, item_name TEXT NOT NULL,
    rev_wanyuan REAL, cost_wanyuan REAL, gross_margin_pct REAL, rev_ratio_pct REAL,
    is_generic_ifrs15 INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
    PRIMARY KEY (code6, report_date, dim_type, item_rank)
);
CREATE INDEX IF NOT EXISTS idx_mainbz_ts_eff ON fina_mainbz_pit(ts_code, eff_trade_date, report_date);
CREATE INDEX IF NOT EXISTS idx_mainbz_c6_eff ON fina_mainbz_pit(code6, eff_trade_date, report_date);
CREATE TABLE IF NOT EXISTS fina_mainbz_sync (
    code6 TEXT NOT NULL, report_date TEXT NOT NULL, ann_date TEXT NOT NULL, eff_trade_date TEXT NOT NULL,
    row_count INTEGER NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (code6, report_date)
);
"""
_TLS = threading.local()

def to_ts_code(c6: str) -> str: full = code6_to_full(c6); return f"{full[2:]}.{full[:2].upper()}"
def statutory_deadline_d8(rep8: str) -> str: y, md = int(rep8[:4]), rep8[4:8]; return f"{y:04d}0831" if md == "0630" else f"{y + 1:04d}0430"
def target_semi_annual_periods(start_year: int, end_d8: str) -> List[str]:
    raw = norm_d8(end_d8); hi, inc = (raw, raw.endswith(("0630", "1231"))) if raw else (today_d8(), False)
    return [p for y in range(int(start_year), int(hi[:4]) + 1) for md in ("0630", "1231") if "20201231" <= (p := f"{y:04d}{md}") and (p <= hi if inc else p < hi)]

def discover_vipdoc_dir(explicit: str = "") -> Optional[Path]:
    cands = [Path(explicit).expanduser()] if explicit else []
    if env_home := os.environ.get("TDX_HOME"):
        eh = Path(env_home).expanduser(); cands.extend([eh / "vipdoc", eh / "zd_zyb" / "vipdoc"])
    cands.extend(Path(drv) / "vipdoc" for drv in ("C:/new_tdx_zyb/zd_zyb", "C:/new_tdx", "D:/new_tdx_zyb/zd_zyb", "D:/new_tdx"))
    return next((p.resolve() for p in cands if p.is_dir()), None)

def load_trading_calendar_d8(data_dir: Path, db_path: Path) -> List[str]:
    amv_db = data_dir / "amv_board.db"
    if amv_db.is_file():
        with ro_connect(amv_db) as con:
            if table_exists(con, "daily_total") and len(cal := [d for r in con.execute("SELECT date FROM daily_total WHERE date >= '2019-01-01' ORDER BY date") if (d := norm_d8(r[0]))]) >= 200:
                return cal
    if db_path.is_file():
        with ro_connect(db_path) as con:
            if table_exists(con, "factor") and (cal := [d for r in con.execute("SELECT DISTINCT trade_date FROM factor WHERE ts_code IN ('000001.SZ','600519.SH') ORDER BY trade_date") if (d := norm_d8(r[0]))]):
                return cal
    return []


def load_ipo_first_dates(vipdoc_dir: Optional[Path], db_path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if vipdoc_dir and vipdoc_dir.is_dir():
        for mkt in ("sh", "sz", "bj"):
            lday = vipdoc_dir / mkt / "lday"
            if not lday.is_dir():
                continue
            for fp in lday.glob(f"{mkt}*.day"):
                c6 = fp.stem[len(mkt):]
                if len(c6) != 6 or not c6.isdigit() or not c6.startswith(A_SHARE_PREFIXES):
                    continue
                try:
                    if fp.stat().st_size >= 32:
                        with open(fp, "rb") as f:
                            d0 = struct.unpack("<I", f.read(4))[0]
                        if 19900101 <= d0 <= 20991231:
                            out[c6] = f"{d0:08d}"
                except OSError:
                    continue
    if db_path.is_file():
        with ro_connect(db_path) as con:
            if table_exists(con, "factor"):
                for tc, min_d in con.execute("SELECT ts_code, MIN(trade_date) FROM factor GROUP BY ts_code"):
                    c6 = str(tc or "").split(".")[0].zfill(6)
                    d8 = norm_d8(min_d)
                    if len(c6) == 6 and c6.isdigit() and d8 and c6 not in out:
                        out[c6] = d8
    return out


def _decode_v314_ann(raw_v: Any, rep8: str) -> str:
    iv = int(round(float(raw_v or 0.0)))
    s = f"{iv:08d}" if 19900101 <= iv <= 20991231 else (f"20{iv:06d}" if 100101 <= iv <= 991231 else "")
    return s if (len(s) == 8 and s.isdigit() and s > rep8) else ""


def build_ann_manifest(
    periods: Sequence[str],
    vipdoc_dir: Optional[Path],
    db_path: Path,
    cal_d8: Sequence[str],
    ipo_map: Dict[str, str],
    seed_keys: Iterable[Tuple[str, str]] = (),
) -> Dict[Tuple[str, str], Tuple[str, str]]:
    """生成 {(code6, report_date): (ann_date_iso, eff_trade_date_iso)} 清单。"""
    def _next_eff(ann8: str, c6: str) -> str:
        idx = bisect.bisect_right(cal_d8, ann8)
        eff8 = cal_d8[idx] if idx < len(cal_d8) else ann8
        if (ipo8 := ipo_map.get(c6)) and ipo8 > eff8:
            eff8 = ipo8
        return fmt_d10(eff8)

    raw_ann: Dict[Tuple[str, str], str] = {}
    cw_dir = (vipdoc_dir / "cw") if (vipdoc_dir and (vipdoc_dir / "cw").is_dir()) else None
    if cw_dir is not None:
        for rep in periods:
            for ext in (".dat", ".zip"):
                fp = cw_dir / f"gpcw{rep}{ext}"
                if not fp.is_file() or fp.stat().st_size <= 4096:
                    continue
                try:
                    recs = read_history_financial(fp)
                except Exception as exc:  # noqa: BLE001
                    log(f"[build_mainbz_pit] 跳过异常 gpcw{rep}{ext}: {exc}")
                    continue
                for r in recs:
                    c6 = str(getattr(r, "code", "") or "").strip().zfill(6)
                    fl = getattr(r, "fields", ())
                    if len(c6) != 6 or not c6.isdigit() or not c6.startswith(A_SHARE_PREFIXES) or len(fl) <= 313:
                        continue
                    if not (c6.startswith("920") or c6[:2] in ("00", "30", "60", "68", "43", "83", "87")):
                        continue
                    if s_ann := _decode_v314_ann(fl[313], rep):
                        raw_ann[(c6, rep)] = s_ann
                break

    if db_path.is_file():
        with ro_connect(db_path) as con:
            if table_exists(con, "inst_holding_pit"):
                for tc, rep, s_ann in con.execute(
                    "SELECT ts_code, report_date, stock_ann_date FROM inst_holding_pit "
                    "WHERE report_date >= '20201231' AND substr(report_date,5,4) IN ('0630','1231')"
                ):
                    c6 = str(tc or "").split(".")[0].zfill(6)
                    rep_s, ann_s = str(rep or ""), norm_d8(s_ann)
                    if (c6, rep_s) not in raw_ann and rep_s in periods and ann_s > rep_s:
                        raw_ann[(c6, rep_s)] = ann_s

    for c6, rep in seed_keys:
        if rep in periods and (c6, rep) not in raw_ann:
            raw_ann[(c6, rep)] = statutory_deadline_d8(rep)

    manifest: Dict[Tuple[str, str], Tuple[str, str]] = {}
    for (c6, rep), ann8 in raw_ann.items():
        ipo_y = int(ipo_map[c6][:4]) - 1 if c6 in ipo_map else 2020
        if int(rep[:4]) < ipo_y:
            continue
        manifest[(c6, rep)] = (fmt_d10(ann8), _next_eff(ann8, c6))
    return manifest


def _map_dim_type(n001: Any, n000: Any) -> str:
    s0 = str(n000 or "").strip()
    if n001 == 1 or "行业" in s0:
        return "行业"
    if n001 == 2 or "产品" in s0:
        return "产品"
    if n001 == 3 or "地区" in s0:
        return "地区"
    return "业务"


def parse_zygc_rows(
    c6: str,
    rep8: str,
    ann_iso: str,
    eff_iso: str,
    raw_rows: Sequence[Dict[str, Any]],
    ts_now: str,
) -> List[Tuple[Any, ...]]:
    ts = to_ts_code(c6)
    by_dim: Dict[str, List[Dict[str, Any]]] = {}
    non_geo_names: List[str] = []
    for r in raw_rows:
        item_name = str(r.get("N002") or "").strip()
        if not item_name:
            continue
        dim = _map_dim_type(r.get("N001"), r.get("N000"))
        ratio = safe_float(r.get("N004"), 0.0) or 0.0
        rev_yuan = safe_float(r.get("N003"))
        cost_yuan = safe_float(r.get("N005"))
        gm_pct = safe_float(r.get("N009"))
        if dim != "地区" and ratio > 0.0:
            non_geo_names.append(item_name)
        by_dim.setdefault(dim, []).append({
            "item_name": item_name,
            "rev_wanyuan": round(rev_yuan / 10000.0, 4) if rev_yuan is not None else None,
            "cost_wanyuan": round(cost_yuan / 10000.0, 4) if cost_yuan is not None else None,
            "gross_margin_pct": round(gm_pct, 4) if gm_pct is not None else None,
            "rev_ratio_pct": round(ratio, 4),
        })
    if not by_dim:
        return []
    is_gen = 1 if (not non_geo_names or all(nm in GENERIC_IFRS15_NAMES for nm in non_geo_names)) else 0
    out: List[Tuple[Any, ...]] = []
    for dim, items in by_dim.items():
        items.sort(key=lambda x: -(x["rev_ratio_pct"] or 0.0))
        for idx, it in enumerate(items, start=1):
            out.append((
                c6, ts, rep8, ann_iso, eff_iso, dim, idx, it["item_name"],
                it["rev_wanyuan"], it["cost_wanyuan"], it["gross_margin_pct"],
                it["rev_ratio_pct"], is_gen, ts_now,
            ))
    return out


def _get_sess() -> requests.Session:
    s = getattr(_TLS, "sess", None)
    if s is None:
        s = requests.Session()
        s.trust_env = False
        adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8)
        s.mount("http://", adapter)
        _TLS.sess = s
    return s


def fetch_tqlex_zygc(c6: str, rep8: str) -> List[Dict[str, Any]]:
    url = f"{TQLEX_IP_URL}?Entry={TQLEX_ENTRY}"
    body = {"Params": [c6, "zygc", rep8]}
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    hdrs = {"Host": TQLEX_HOST, "Content-Type": "application/json", "Connection": "keep-alive"}
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            resp = _get_sess().post(url, data=payload, headers=hdrs, timeout=5.0)
            raw = json.loads(resp.content.decode("utf-8-sig"))
            parsed = parse_tqlex_response(TQLEX_ENTRY, body, raw)
            return [dict(row) for row in parsed.result_sets[0].rows] if parsed.result_sets else []
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            _TLS.sess = None
            time.sleep(0.15 * (attempt + 1))
    raise RuntimeError(f"TQLEX {c6} {rep8} 失败: {last_err}")


def load_step1_seed_cache(seed_db: Path) -> Dict[Tuple[str, str], List[Dict[str, Any]]]:
    if not seed_db.is_file():
        return {}
    out: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    with ro_connect(seed_db) as con:
        if table_exists(con, "zygc_cache"):
            for c6, rep, rj in con.execute("SELECT code6, report_date, rows_json FROM zygc_cache"):
                try:
                    out[(str(c6).zfill(6), str(rep))] = json.loads(rj)
                except Exception:  # noqa: BLE001
                    continue
    return out


def sync_mainbz_pit(
    db_path: Path,
    *,
    data_dir: Path,
    vipdoc_dir: Optional[Path] = None,
    seed_cache_db: Optional[Path] = None,
    start_year: int = 2020,
    end_d8: str = "",
    max_workers: int = 8,
    commit_stocks: int = 500,
    force: bool = False,
    offline_only: bool = False,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    vdir = vipdoc_dir or discover_vipdoc_dir()
    cal_d8 = load_trading_calendar_d8(data_dir, db_path)
    if not cal_d8:
        raise RuntimeError("无法加载交易日历（amv_board.db::daily_total 与 track_pool.db::factor 均为空）")
    ipo_map = load_ipo_first_dates(vdir, db_path)
    periods = target_semi_annual_periods(start_year, end_d8 or today_d8())
    seed_path = seed_cache_db or (default_ws() / "OH-Works" / "临时文件" / "20261227_sector_v3_step1" / "20261227_tqlex_zygc_cache.sqlite")
    seed_map = load_step1_seed_cache(seed_path)
    manifest = build_ann_manifest(periods, vdir, db_path, cal_d8, ipo_map, seed_keys=seed_map.keys())
    log(f"[build_mainbz_pit] 目标期 {periods[0]}..{periods[-1]} | 候选(股,期)={len(manifest)} | Step1缓存={len(seed_map)} | IPO映射={len(ipo_map)}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=60000")
    conn.executescript(SCHEMA_SQL)

    done_pairs: set[Tuple[str, str]] = set()
    if not force:
        ann_fix, ts_fix = [], now_str()
        for r in conn.execute("SELECT code6, report_date, ann_date, eff_trade_date FROM fina_mainbz_sync"):
            k = (str(r[0]), str(r[1]))
            if k in manifest and (manifest[k][0] != str(r[2]) or manifest[k][1] != str(r[3])):
                ann_fix.append((manifest[k][0], manifest[k][1], ts_fix, k[0], k[1]))
            done_pairs.add(k)
        if ann_fix:
            with conn:
                conn.executemany("UPDATE fina_mainbz_pit SET ann_date=?, eff_trade_date=?, updated_at=? WHERE code6=? AND report_date=?", ann_fix)
                conn.executemany("UPDATE fina_mainbz_sync SET ann_date=?, eff_trade_date=?, updated_at=? WHERE code6=? AND report_date=?", ann_fix)
            log(f"[build_mainbz_pit] 已同步修正 {len(ann_fix)} 期新出炉真实披露日与生效日")

    ins_pit = "INSERT OR REPLACE INTO fina_mainbz_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    ins_sync = "INSERT OR REPLACE INTO fina_mainbz_sync VALUES (?,?,?,?,?,?)"
    ts_now = now_str()

    # 1) 优先直接消化 Step 1 已拉取的 6,104 期原始缓存
    seed_pit_rows: List[Tuple[Any, ...]] = []
    seed_sync_rows: List[Tuple[Any, ...]] = []
    seed_del_keys: List[Tuple[str, str]] = []
    for key, raw_rows in seed_map.items():
        if key in done_pairs or key not in manifest:
            continue
        ann_iso, eff_iso = manifest[key]
        parsed = parse_zygc_rows(key[0], key[1], ann_iso, eff_iso, raw_rows, ts_now)
        seed_del_keys.append(key)
        seed_pit_rows.extend(parsed)
        seed_sync_rows.append((key[0], key[1], ann_iso, eff_iso, len(parsed), ts_now))
        done_pairs.add(key)

    if seed_sync_rows:
        with conn:
            conn.executemany("DELETE FROM fina_mainbz_pit WHERE code6=? AND report_date=?", seed_del_keys)
            if seed_pit_rows:
                conn.executemany(ins_pit, seed_pit_rows)
            conn.executemany(ins_sync, seed_sync_rows)
        log(f"[build_mainbz_pit] 已复用 Step 1 缓存落库：{len(seed_sync_rows)} 期 / {len(seed_pit_rows)} 条分部行")

    # 2) 按股票分组剩余待拉取任务，每 commit_stocks (500) 股原子事务落库
    by_stock: Dict[str, List[str]] = {}
    for c6, rep in sorted(manifest):
        if (c6, rep) not in done_pairs:
            by_stock.setdefault(c6, []).append(rep)

    rem_stocks = sorted(by_stock)
    fetched_periods, fetched_rows, failed_periods = 0, 0, 0
    if rem_stocks and not offline_only:
        total_req = sum(len(by_stock[c]) for c in rem_stocks)
        log(f"[build_mainbz_pit] 开始补拉剩余 {len(rem_stocks)} 股 ({total_req} 期)，workers={max_workers}，每 {commit_stocks} 股事务落库…")
        for b_start in range(0, len(rem_stocks), commit_stocks):
            chunk_codes = rem_stocks[b_start : b_start + commit_stocks]
            chunk_tasks = [(c6, rep) for c6 in chunk_codes for rep in by_stock[c6]]
            pit_buf: List[Tuple[Any, ...]] = []
            sync_buf: List[Tuple[Any, ...]] = []
            del_buf: List[Tuple[str, str]] = []
            ts_chunk = now_str()
            with ThreadPoolExecutor(max_workers=max_workers) as ex:
                futs = {ex.submit(fetch_tqlex_zygc, c6, rep): (c6, rep) for c6, rep in chunk_tasks}
                for fut in as_completed(futs):
                    c6, rep = futs[fut]
                    ann_iso, eff_iso = manifest[(c6, rep)]
                    try:
                        raw_rows = fut.result()
                    except Exception as exc:  # noqa: BLE001
                        failed_periods += 1
                        if failed_periods <= 15:
                            log(f"[build_mainbz_pit] WARN {c6} {rep}: {exc}")
                        continue
                    parsed = parse_zygc_rows(c6, rep, ann_iso, eff_iso, raw_rows, ts_chunk)
                    del_buf.append((c6, rep))
                    pit_buf.extend(parsed)
                    sync_buf.append((c6, rep, ann_iso, eff_iso, len(parsed), ts_chunk))
                    fetched_periods += 1
                    fetched_rows += len(parsed)
            if sync_buf:
                with conn:
                    conn.executemany("DELETE FROM fina_mainbz_pit WHERE code6=? AND report_date=?", del_buf)
                    if pit_buf:
                        conn.executemany(ins_pit, pit_buf)
                    conn.executemany(ins_sync, sync_buf)
            done_stocks = min(b_start + commit_stocks, len(rem_stocks))
            log(
                f"[build_mainbz_pit] 进度 {done_stocks}/{len(rem_stocks)} 股 | "
                f"新增 {fetched_periods} 期 ({fetched_rows} 行) | 失败 {failed_periods} | {time.perf_counter() - t0:.1f}s"
            )

    tot_pit, tot_stocks, tot_gen = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT code6), COALESCE(SUM(CASE WHEN is_generic_ifrs15=1 THEN 1 ELSE 0 END), 0) FROM fina_mainbz_pit"
    ).fetchone()
    tot_sync = conn.execute("SELECT COUNT(*) FROM fina_mainbz_sync").fetchone()[0]
    conn.close()
    elapsed = round(time.perf_counter() - t0, 2)
    summary = {
        "ok": True, "db_path": str(db_path), "seed_reused_periods": len(seed_sync_rows),
        "fetched_periods": fetched_periods, "failed_periods": failed_periods,
        "total_synced_periods": int(tot_sync or 0), "total_pit_rows": int(tot_pit or 0),
        "distinct_stocks": int(tot_stocks or 0), "generic_ifrs15_rows": int(tot_gen or 0), "elapsed_sec": elapsed,
    }
    log(f"[build_mainbz_pit] 完成: {json.dumps(summary, ensure_ascii=False)}")
    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    utf8_stdout()
    ap = argparse.ArgumentParser(description="构建全市场 PIT 主营业务分部表 track_pool.db::fina_mainbz_pit")
    for flg, kw in (("--data-dir", {"default": str(default_data_dir())}), ("--db", {"default": ""}), ("--vipdoc-dir", {"default": ""}),
                    ("--seed-cache", {"default": ""}), ("--start-year", {"type": int, "default": 2020}), ("--end-period", {"default": ""}),
                    ("--max-workers", {"type": int, "default": 8}), ("--commit-stocks", {"type": int, "default": 500})):
        ap.add_argument(flg, **kw)
    ap.add_argument("--force", action="store_true"); ap.add_argument("--offline-only", action="store_true")
    args = ap.parse_args(argv)
    data_dir = Path(args.data_dir).expanduser().resolve()
    sync_mainbz_pit(
        Path(args.db).expanduser().resolve() if args.db else (data_dir / "track_pool.db"),
        data_dir=data_dir,
        vipdoc_dir=Path(args.vipdoc_dir).expanduser().resolve() if args.vipdoc_dir else None,
        seed_cache_db=Path(args.seed_cache).expanduser().resolve() if args.seed_cache else None,
        start_year=args.start_year, end_d8=args.end_period,
        max_workers=max(1, min(16, int(args.max_workers))), commit_stocks=max(50, int(args.commit_stocks)),
        force=bool(args.force), offline_only=bool(args.offline_only),
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
