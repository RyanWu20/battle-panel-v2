# -*- coding: utf-8 -*-
"""AMVSTK（amvstk-20260921）→ amv_board.db 冷批写入，接入工作台 amv_engine。

与 v9 `store.build_amv_db` 并列：默认工作台走本模块；`--engine v9` 仍用死筹递推。
复用 store 的装载 / schema / sector_temp 导出，核心递推只调 `amvstk.compute_series`。
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .amvstk import ALGO_VERSION, compute_series
from .store import (
    LEVEL_NUM_MAP,
    now_iso as _now_iso,
    _read_existing_meta,
    ensure_amv_schema,
    load_board_l1,
    load_boards,
    load_kline_and_float,
    write_sector_temp_from_db,
)

CALIBER_TAG = "AMVSTK 明文套件 2026-09-21（自由市值×AA^1.15）"
ENGINE_TAG = ALGO_VERSION


def _series_by_stock(
    dates: List[str],
    kline_by_date: Dict[str, Dict[str, Tuple[float, float]]],
    amount_by_date: Dict[str, Dict[str, float]],
    stocks: List[str],
) -> Dict[str, Tuple[List[str], List[float], List[float]]]:
    """stock → (dates, closes, amounts) 升序。缺 amount 的日跳过。"""
    out: Dict[str, Tuple[List[str], List[float], List[float]]] = {
        s: ([], [], []) for s in stocks
    }
    for d in dates:
        closes = kline_by_date.get(d) or {}
        amts = amount_by_date.get(d) or {}
        for s, (c, _vol) in closes.items():
            if s not in out:
                continue
            amt = amts.get(s)
            if amt is None or amt < 0 or c <= 0:
                continue
            ds, cs, as_ = out[s]
            ds.append(d)
            cs.append(float(c))
            as_.append(float(amt))
    return out


def _aggregate_boards(
    stock_rows: List[Tuple[str, str, float]],
    boards: Dict[str, Dict[str, Tuple[str, List[str]]]],
    day_sum: Dict[str, float],
) -> List[Tuple]:
    """生成 sector_daily 行（含 d1/d5/d20）。"""
    stock_boards: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)
    # (level, board_code, name)
    for level, bmap in boards.items():
        for bcode, (bname, members) in bmap.items():
            for s in members:
                stock_boards[s].append((level, bcode, bname))

    board_day: Dict[str, Dict[Tuple[str, str], float]] = defaultdict(
        lambda: defaultdict(float)
    )
    board_name: Dict[Tuple[str, str], str] = {}
    for d, c6, amv in stock_rows:
        for level, bcode, bname in stock_boards.get(c6, ()):
            key = (level, bcode)
            board_day[d][key] += amv
            board_name[key] = bname

    date_list = sorted(day_sum.keys())
    date_index = {d: i for i, d in enumerate(date_list)}
    share_hist: Dict[str, Dict[Tuple[str, str], float]] = {}
    rows: List[Tuple] = []

    for d in date_list:
        total = day_sum[d]
        if total <= 0:
            continue
        items = sorted(board_day[d].items(), key=lambda x: -x[1])
        # 按 level 分别排名
        by_level: Dict[str, List[Tuple[Tuple[str, str], float]]] = defaultdict(list)
        for key, amv in items:
            by_level[key[0]].append((key, amv))
        shares: Dict[Tuple[str, str], float] = {}
        for level, level_items in by_level.items():
            for rank, (key, amv) in enumerate(level_items, start=1):
                share = amv / total
                shares[key] = share
                rows.append(
                    (
                        d,
                        level,
                        key[1],
                        board_name.get(key, key[1]),
                        amv,
                        share,
                        rank,
                        None,
                        None,
                        None,
                    )
                )
        share_hist[d] = shares

    filled: List[Tuple] = []
    for row in rows:
        d, level, code, name, amv, share, rank, _, _, _ = row
        i = date_index[d]
        key = (level, code)

        def _diff(n: int) -> Optional[float]:
            j = i - n
            if j < 0:
                return None
            prev = share_hist.get(date_list[j], {}).get(key)
            if prev is None:
                return None
            return share - prev

        filled.append(
            (d, level, code, name, amv, share, rank, _diff(1), _diff(5), _diff(20))
        )
    return filled


def build_amvstk_db(
    data_dir: Path,
    panel_dir: Optional[Path] = None,
    *,
    full: bool = True,
    force_full: bool = False,
    asof: Optional[str] = None,
    dry_run: bool = False,
    log: Callable[[str], None] = print,
) -> Dict[str, Any]:
    """用 AMVSTK 全量构建 amv_board.db，并写 sector_temp_latest.json。

    增量：若已有 `engine` 含 `amvstk-` 且非 `--full`，目前仍全量重算（AA 需完整历史）；
    仅当 dates 为空时跳过。生产多年库护栏与 v9 相同。
    """
    amv_db = data_dir / "amv_board.db"
    ths_db = data_dir / "ths_board.db"
    track_db = data_dir / "track_pool.db"
    panel_out = panel_dir or (data_dir / "panel")

    existing_meta = _read_existing_meta(amv_db)
    existing_init = (existing_meta.get("init_date") or "").replace("-", "")[:8]
    if full and not force_full and existing_init and existing_init < "20100101":
        raise RuntimeError(
            f"检测到多年历史库（init_date={existing_meta.get('init_date')}），"
            f"拒绝执行 --full 覆盖 {amv_db}；如确需重建请加 --force-full。"
        )

    boards = load_boards(ths_db)
    if not boards.get("L2"):
        raise RuntimeError(f"ths_board.db 中无有效 L2 行业板块：{ths_db}")
    l1_map = load_board_l1(ths_db)

    dates, stocks, kline_by_date, float_shares, _prev, amount_by_date = load_kline_and_float(
        track_db, after_date_iso=None, up_to_date_iso=asof
    )
    if not float_shares:
        raise RuntimeError(f"track_pool.db 缺少有效 float_anchor：{track_db}")
    if not dates:
        if not dry_run and amv_db.is_file():
            write_sector_temp_from_db(amv_db, panel_out, asof=asof)
        return {
            "ok": True,
            "mode": "amvstk",
            "up_to_date": True,
            "dates_processed": 0,
            "latest_date": existing_meta.get("latest_date"),
            "amv_db": str(amv_db),
            "engine": ENGINE_TAG,
        }

    log(
        f"[amvstk_store] dates={len(dates)} stocks={len(stocks)} "
        f"L2={len(boards.get('L2', {}))} float={len(float_shares)}"
    )

    by_stock = _series_by_stock(dates, kline_by_date, amount_by_date, stocks)
    stock_rows: List[Tuple[str, str, float]] = []
    state_rows: List[Tuple[str, str, float, float]] = []
    day_sum: Dict[str, float] = defaultdict(float)
    n_ok = 0

    for c6, (ds, cs, amts) in by_stock.items():
        ff = float_shares.get(c6)
        if not ff or not ds:
            continue
        bars = compute_series(ds, cs, amts, ff)
        if not bars:
            continue
        n_ok += 1
        for b in bars:
            stock_rows.append((b.date, c6, b.active_mv))
            day_sum[b.date] += b.active_mv
        last = bars[-1]
        state_rows.append((c6, last.date, last.aa, ff))

    sector_rows = _aggregate_boards(stock_rows, boards, day_sum)
    date_list = sorted(day_sum.keys())

    summary = {
        "ok": True,
        "mode": "amvstk-full",
        "engine": ENGINE_TAG,
        "dates_processed": len(date_list),
        "first_date": date_list[0] if date_list else None,
        "latest_date": date_list[-1] if date_list else None,
        "stocks": n_ok,
        "stock_amv_rows": len(stock_rows),
        "sector_daily_rows": len(sector_rows),
        "daily_total_rows": len(date_list),
        "amv_db": str(amv_db),
    }
    log(
        f"[amvstk_store] stocks={n_ok} stock_rows={len(stock_rows)} "
        f"days={len(date_list)} sector_rows={len(sector_rows)}"
    )

    if dry_run:
        summary["dry_run"] = True
        return summary

    data_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(amv_db))
    try:
        con.execute("PRAGMA journal_mode=WAL")
        ensure_amv_schema(con)
        for tbl in (
            "daily_total",
            "sector_daily",
            "sector_meta",
            "stock_amv",
            "stock_state",
            "stock_top",
            "board_flow",
            "stock_flow",
        ):
            con.execute(f"DELETE FROM {tbl}")

        sector_meta_rows = []
        for level, bmap in boards.items():
            lvl_num = LEVEL_NUM_MAP.get(level, 2)
            for ord_i, bcode in enumerate(sorted(bmap.keys())):
                bname, _mems = bmap[bcode]
                sector_meta_rows.append(
                    (level, bcode, bname, l1_map.get(bcode), 0, 0, lvl_num, ord_i)
                )
        con.executemany(
            "INSERT OR REPLACE INTO sector_meta"
            "(level, code, name, l1, exclude, is_unmap, level_num, ord)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            sector_meta_rows,
        )
        con.executemany(
            "INSERT OR REPLACE INTO daily_total(date, total) VALUES(?, ?)",
            sorted(day_sum.items()),
        )
        con.executemany(
            "INSERT OR REPLACE INTO sector_daily"
            "(date, level, code, name, amv, share, rank, d1, d5, d20)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            sector_rows,
        )
        con.executemany(
            "INSERT OR REPLACE INTO stock_amv(date, stock, amv) VALUES(?, ?, ?)",
            stock_rows,
        )
        # alive 列复用存 AA；sh 存自由流通股本（便于日后增量）
        con.executemany(
            "INSERT OR REPLACE INTO stock_state(stock, date, alive, sh) VALUES(?, ?, ?, ?)",
            state_rows,
        )

        init_d = existing_meta.get("init_date") or (date_list[0] if date_list else "")
        meta_updates = {
            "engine": ENGINE_TAG,
            "caliber": CALIBER_TAG,
            "algo_version": ALGO_VERSION,
            "init_date": init_d,
            "first_date": date_list[0] if date_list else "",
            "latest_date": date_list[-1] if date_list else "",
            "days": str(len(date_list)),
            "stocks": str(n_ok),
            "l2_boards": str(len(boards.get("L2", {}))),
            "source": "track_pool.kline + float_anchor",
            "generator": "tools/amv_engine.py --engine amvstk",
            "built_at": _now_iso(),
        }
        con.executemany(
            "INSERT OR REPLACE INTO store_meta(key, value) VALUES(?, ?)",
            list(meta_updates.items()),
        )
        bad = con.execute(
            "SELECT t.date, t.total, s.s FROM daily_total t JOIN "
            "(SELECT date, SUM(amv) s FROM stock_amv GROUP BY date) s ON s.date=t.date "
            "WHERE ABS(t.total - s.s) > 1e-6 * MAX(t.total, 1)"
        ).fetchall()
        if bad:
            raise RuntimeError(f"daily_total 自洽失败: {bad[:3]}")
        con.commit()
    finally:
        con.close()

    sector_temp = write_sector_temp_from_db(amv_db, panel_out, asof=asof)
    summary["sector_temp"] = str(sector_temp) if sector_temp else None
    summary["dry_run"] = False
    log(f"[amvstk_store] wrote {amv_db} engine={ENGINE_TAG} latest={summary['latest_date']}")
    return summary
