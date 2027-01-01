# -*- coding: utf-8 -*-
"""自选池「入池以来（QFQ 前复权、严格 PIT）」后端计算与前端渲染/排序回归测试。"""
from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.plugins.watchlist import enrich as wl_enrich  # noqa: E402
from app.plugins.watchlist import store as wl_store  # noqa: E402


class _Ctx:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def db_read(self, name: str) -> sqlite3.Connection:
        if name != "track_pool.db":
            raise FileNotFoundError(name)
        return sqlite3.connect(str(self._db_path))


def _make_track_pool(tmp_path: Path) -> Path:
    db = tmp_path / "track_pool.db"
    conn = sqlite3.connect(str(db))
    conn.executescript(
        """
        CREATE TABLE kline (
            ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL,
            close REAL, vol REAL, amount REAL
        );
        CREATE TABLE factor (
            ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL
        );
        CREATE TABLE corp_action (
            ts_code TEXT, event_date INTEGER, m REAL, c REAL
        );
        """
    )
    # 600519.SH: 20261219 除权前 20.0 -> qfq_scale=0.5 复权至 10.0；20261224 收盘 12.0 (+20%)；20261226 未来日 99.0（不应泄露到 20261224 截点）
    rows_k = [
        ("600519.SH", "20261219", 20.0, 20.0, 20.0, 20.0, 100.0, 2000.0),
        ("600519.SH", "20261222", 11.0, 11.0, 11.0, 11.0, 100.0, 1100.0),
        ("600519.SH", "20261224", 12.0, 12.0, 12.0, 12.0, 100.0, 1200.0),
        ("600519.SH", "20261226", 99.0, 99.0, 99.0, 99.0, 100.0, 9900.0),
        # 000001.SZ: 当天新加入，收盘 10.5 -> 0.00%
        ("000001.SZ", "20261224", 10.5, 10.5, 10.5, 10.5, 100.0, 1050.0),
    ]
    rows_f = [
        ("600519.SH", "20261219", 0.5, 0.0),
        ("600519.SH", "20261222", 1.0, 0.0),
        ("600519.SH", "20261224", 1.0, 0.0),
        ("600519.SH", "20261226", 1.0, 0.0),
        ("000001.SZ", "20261224", 1.0, 0.0),
    ]
    conn.executemany("INSERT INTO kline VALUES (?,?,?,?,?,?,?,?)", rows_k)
    conn.executemany("INSERT INTO factor VALUES (?,?,?,?)", [(r[0], r[1], r[2], r[3]) for r in rows_f])
    conn.commit()
    conn.close()
    return db


def test_since_added_qfq_pit_and_edge_cases(tmp_path: Path) -> None:
    wl_store._reset_cache()
    db = _make_track_pool(tmp_path)
    ctx = _Ctx(db)
    stocks = [
        {"code": "600519.SH", "added_at": "2026-12-20 10:00:00"},  # 周末 -> PIT 取 20261219 复权价 10.0
        {"code": "000001.SZ", "added_at": "2026-12-24 09:35:00"},  # 当天新加入 -> 0.00%
        {"code": "300750.SZ", "added_at": ""},                     # 缺日期 -> 跳过
        {"code": "688981.SH", "added_at": "2026-12-25 10:00:00"},  # 晚于 cutoff 20261224 -> 拦截
    ]
    bases = wl_enrich._since_added_bases(ctx, stocks, "20261224")

    # 600519.SH: 严格截断在 20261224 (12.0)，不偷看 20261226 (99.0)，基准用 QFQ 10.0
    sa_mt = wl_enrich._resolve_since_added(bases.get("600519.SH"), {"price": 12.0})
    assert sa_mt == {"entry_date": "2026-12-19", "entry_price": 10.0, "curr_price": 12.0, "pct": 20.0}

    # 实时价覆盖
    sa_live = wl_enrich._resolve_since_added(bases.get("600519.SH"), {"price": 11.5})
    assert sa_live is not None and sa_live["pct"] == 15.0

    # 当天新加入 -> 0.0%
    sa_pa = wl_enrich._resolve_since_added(bases.get("000001.SZ"), {"price": 10.5})
    assert sa_pa == {"entry_date": "2026-12-24", "entry_price": 10.5, "curr_price": 10.5, "pct": 0.0}

    # 缺失日期与晚于截点均不伪造值
    assert wl_enrich._resolve_since_added(bases.get("300750.SZ"), {"price": 100.0}) is None
    assert wl_enrich._resolve_since_added(bases.get("688981.SH"), {"price": 50.0}) is None


def test_since_added_frontend_render_and_sort() -> None:
    node = shutil.which("node")
    if not node:
        return
    script = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const renderPath = path.resolve('app/plugins/watchlist/frontend/render.js');
const cssPath = path.resolve('app/plugins/watchlist/frontend/css.js');
const src = fs.readFileSync(renderPath, 'utf8');
assert.ok(src.includes('sinceAddedMeta'), 'render.js must export sinceAddedMeta');
assert.ok(src.includes("th('入池以来', 'since'"), 'list mode header must expose sortable 入池以来 column');
assert.ok(src.includes('wl-sa-cell') && src.includes('wl-sa-pct'), 'list mode rows must render wl-sa-cell');
const cssSrc = fs.readFileSync(cssPath, 'utf8');
assert.ok(cssSrc.includes('col.c-sa'), 'css.js must define col.c-sa');
assert.ok(!/#[0-9a-fA-F]{3,8}/.test(cssSrc), 'css.js must not contain hardcoded hex colors');
console.log('WL_SA_FE_OK');
""".strip()
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    assert "WL_SA_FE_OK" in (proc.stdout or "")
