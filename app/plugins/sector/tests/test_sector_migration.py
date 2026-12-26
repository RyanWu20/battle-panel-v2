# -*- coding: utf-8 -*-
"""sector v2.0 后端单测：migration_panel 分位跃迁、4x4 矩阵、board_flow.pct 断点免疫与 validity_60d PIT 零穿越审计。"""
from __future__ import annotations

import datetime as dt
import importlib.util
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

PLUGIN_DIR = Path(__file__).resolve().parents[1]
BACKEND_PY = PLUGIN_DIR / "backend.py"


@pytest.fixture(scope="module")
def backend_mod():
    spec = importlib.util.spec_from_file_location("sector_backend_mig_test", BACKEND_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def _reset_caches(backend_mod):
    backend_mod._migration.clear_caches()
    yield
    backend_mod._migration.clear_caches()


class _SimStub:
    def __init__(self, replay: bool = False, now_dt: dt.datetime | None = None, wm: str = "", rev: bool = False):
        self._replay = replay
        self._now = now_dt or dt.datetime(2026, 12, 10, 15, 30, 0)
        self._wm = wm
        self._rev = rev

    def is_replay(self) -> bool:
        return self._replay

    def effective_now(self) -> dt.datetime:
        return self._now

    def daily_watermark(self) -> str:
        return self._wm

    def is_revealed(self) -> bool:
        return self._rev

    def cache_scope(self, gran: str = "daily") -> str:
        if not self._replay:
            return "live"
        return f"replay:{self._now:%Y%m%d}:{self._wm}:{int(self._rev)}:{gran}"


class _MigCtx:
    def __init__(self, db_path: Path, sim: _SimStub | None = None):
        self._db_path = db_path
        self.sim = sim or _SimStub(False)
        self._libs: Dict[str, Any] = {}

    def db_read(self, name: str) -> sqlite3.Connection:
        if name != "amv_board.db":
            raise FileNotFoundError(name)
        conn = sqlite3.connect(f"file:{self._db_path.as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def lib(self, name: str) -> Any:
        if name in self._libs:
            return self._libs[name]
        from app.core import paths as core_paths

        p = core_paths.lib_path(name)
        if not p or not p.is_file():
            raise FileNotFoundError(name)
        spec = importlib.util.spec_from_file_location(f"_mig_lib_{name}", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self._libs[name] = m
        return m


def _build_synthetic_amv_db(db_path: Path, *, max_day_idx: int | None = None, poison_future: bool = False) -> List[str]:
    """构造 35 个交易日的 L2/L3/CONCEPT 合成库，含 2025-08-27 close 断层陷阱与 exclude/is_unmap 脏行。"""
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("CREATE TABLE daily_total(date TEXT PRIMARY KEY, total REAL NOT NULL)")
    cur.execute(
        "CREATE TABLE sector_meta(level TEXT, code TEXT, name TEXT, l1 TEXT, exclude INT, is_unmap INT, level_num INT, ord INT, PRIMARY KEY(level, code))"
    )
    cur.execute(
        "CREATE TABLE sector_daily(date TEXT, level TEXT, code TEXT, name TEXT, amv REAL, share REAL, rank INT, PRIMARY KEY(date, level, code))"
    )
    cur.execute(
        "CREATE TABLE board_flow(date TEXT, board_code TEXT, close REAL, pct REAL, flow_calc REAL, flow_main REAL, PRIMARY KEY(date, board_code))"
    )

    base_d = dt.date(2025, 8, 1)
    all_dates = [(base_d + dt.timedelta(days=i)).isoformat() for i in range(36)]
    used_dates = all_dates if max_day_idx is None else all_dates[: max_day_idx + 1]

    meta_rows = [
        ("L2", "881001.TI", "主升通信", "通信", 0, 0, 2, 1),
        ("L2", "881002.TI", "突围芯片", "电子", 0, 0, 2, 2),
        ("L2", "881003.TI", "潜伏算力", "计算机", 0, 0, 2, 3),
        ("L2", "881004.TI", "瓦解高位", "传媒", 0, 0, 2, 4),
        ("L2", "881005.TI", "常弱地产", "地产", 0, 0, 2, 5),
        ("L2", "881006.TI", "中游制造A", "机械", 0, 0, 2, 6),
        ("L2", "881007.TI", "中游制造B", "化工", 0, 0, 2, 7),
        ("L2", "881008.TI", "中游制造C", "轻工", 0, 0, 2, 8),
        ("L2", "881009.TI", "中游制造D", "纺服", 0, 0, 2, 9),
        ("L2", "BK9999", "未映射脏块", None, 1, 1, 2, 99),
        ("L3", "884001.TI", "三级光模块", "通信", 0, 0, 3, 1),
        ("L3", "884002.TI", "三级服务器", "计算机", 0, 0, 3, 2),
        ("L3", "884003.TI", "三级退潮股", "传媒", 0, 0, 3, 3),
        ("L3", "884004.TI", "三级传统煤", "煤炭", 0, 0, 3, 4),
        ("CONCEPT", "885001.TI", "CPO概念", "题材", 0, 0, None, 1),
        ("CONCEPT", "885002.TI", "低空经济", "题材", 0, 0, None, 2),
        ("CONCEPT", "885003.TI", "固态电池", "题材", 0, 0, None, 3),
        ("CONCEPT", "885004.TI", "边缘弱题材", "题材", 0, 0, None, 4),
    ]
    cur.executemany("INSERT INTO sector_meta VALUES(?,?,?,?,?,?,?,?)", meta_rows)

    sd_rows = []
    bf_rows = []
    cutoff_idx = 30  # 对应倒数第 6 日，后 5 日用于 4 日历史截断防剧透测试
    for i, d in enumerate(used_dates):
        cur.execute("INSERT INTO daily_total VALUES(?,?)", (d, (1.0 + i * 0.01) * 1e12))
        is_future_tail = poison_future and i > cutoff_idx
        for lv, code, name, _, excl, _, _, ord_n in meta_rows:
            if code == "881001.TI":
                sh = 0.02 + i * 0.0012
                pct = 3.2
                fm = 25000.0 + i * 400
            elif code == "881002.TI":
                # 在 i == cutoff_idx 当天从低分位猛跃至最高分位（new_main）
                sh = 0.015 + (0.045 if i >= cutoff_idx else -i * 0.0001)
                pct = 4.1 if i == cutoff_idx else 0.6
                fm = 48000.0 if i >= cutoff_idx else -3000.0
            elif code == "881003.TI":
                # 持续高分位但当日真实涨幅温和 0.8%（latent）
                sh = 0.022 + i * 0.0011
                pct = 0.8
                fm = 16000.0
            elif code == "881004.TI":
                # 前期高分位，在 i == cutoff_idx 骤然塌方（exit_main / 高位瓦解退潮）
                sh = (0.025 + i * 0.0010) if i < cutoff_idx else 0.004
                pct = -4.2 if i >= cutoff_idx else 1.5
                fm = -52000.0 if i >= cutoff_idx else 12000.0
            elif code == "881005.TI":
                sh = max(0.002, 0.03 - i * 0.0006)
                pct = -1.2
                fm = -15000.0
            elif code in ("881006.TI", "881007.TI", "881008.TI", "881009.TI"):
                sh = 0.018 - (ord_n - 5) * 0.0004 - i * 0.00005
                pct = -0.3
                fm = -2000.0
            elif code == "BK9999":
                sh, pct, fm = 0.50, 9.9, 999999.0
            else:
                # L3 / CONCEPT 按 ord_n 分化趋势，注意 CONCEPT 的绝对 share 故意放大 10 倍验证同层分位隔离
                mult = 10.0 if lv == "CONCEPT" else 1.0
                slope = (3 - ord_n) * 0.0005
                sh = max(0.002, (0.02 + i * slope) * mult)
                pct = (3 - ord_n) * 0.9
                fm = (3 - ord_n) * 8000.0

            if is_future_tail:
                # 注入未来剧毒暴涨/暴跌收益：若存在未来函数泄漏，统计均值会瞬间爆炸
                pct = 88.0 if ord_n % 2 == 1 else -75.0
                sh = sh * 3.0

            amv_val = sh * 1e12
            sd_rows.append((d, lv, code, name, amv_val, sh, ord_n))
            # 注入 2025-08-27 close 口径断层（close 骤降 100 倍，但 pct 保持真实连续！）
            fake_close = 12.0 if d >= "2025-08-27" else 1200.0
            if not excl:
                bf_rows.append((d, code, fake_close, pct, fm * 1e4, fm))

    cur.executemany("INSERT INTO sector_daily VALUES(?,?,?,?,?,?,?)", sd_rows)
    cur.executemany("INSERT INTO board_flow VALUES(?,?,?,?,?,?)", bf_rows)
    conn.commit()
    conn.close()
    return all_dates


def _make_client(backend_mod, ctx: _MigCtx) -> TestClient:
    app = FastAPI()
    app.include_router(backend_mod.register(ctx), prefix="/api/p/sector")
    return TestClient(app)


def test_migration_panel_peer_percentile_state_tags_and_4x4_matrix(tmp_path: Path, backend_mod) -> None:
    db_path = tmp_path / "amv_board.db"
    all_dates = _build_synthetic_amv_db(db_path)
    target_ds = all_dates[30]
    client = _make_client(backend_mod, _MigCtx(db_path))

    res = client.get("/api/p/sector/migration_panel", params={"date": target_ds, "level": "ALL", "win": 3})
    assert res.status_code == 200
    doc = res.json()
    assert doc["ok"] is True
    assert doc["date"] == target_ds
    # 9 valid L2 + 4 valid L3 + 4 valid CONCEPT = 17（BK9999 exclude=1 必须彻底剔除）
    assert doc["n"] == 17
    codes = {r["code"] for r in doc["rows"]}
    assert "BK9999" not in codes

    by_code = {r["code"]: r for r in doc["rows"]}
    # 验证信号标签：突围芯片 new_main、潜伏算力 latent、主升通信 keep_strong、瓦解高位 exit_main
    assert by_code["881002.TI"]["state_tag"] == "new_main"
    assert by_code["881002.TI"]["is_new_main"] is True
    assert by_code["881003.TI"]["state_tag"] == "latent"
    assert by_code["881003.TI"]["is_latent"] is True
    assert by_code["881001.TI"]["state_tag"] == "keep_strong"
    assert by_code["881004.TI"]["state_tag"] == "exit_main"
    assert len(by_code["881002.TI"]["trail_5d"]) == 5

    # 验证分层独立同层百分位：L2 最高分位与 CONCEPT 最高分位均为 100.0，不被 CONCEPT 10 倍量纲吞没
    l2_max = max(r["cur_pct"] for r in doc["rows"] if r["level"] == "L2")
    cp_max = max(r["cur_pct"] for r in doc["rows"] if r["level"] == "CONCEPT")
    assert l2_max == 100.0 and cp_max == 100.0

    # 验证 4x4 矩阵两套总和严格等于有效行数
    amv_sum = sum(sum(row) for row in doc["matrix_4x4"]["amv"])
    flow_sum = sum(sum(row) for row in doc["matrix_4x4"]["flow"])
    assert amv_sum == 17 and flow_sum == 17

    # 单层过滤验证
    res_l2 = client.get("/api/p/sector/migration_panel", params={"date": target_ds, "level": "L2", "win": 3}).json()
    assert res_l2["n"] == 9
    assert all(r["level"] == "L2" for r in res_l2["rows"])

    # 非法参数 400 校验
    assert client.get("/api/p/sector/migration_panel", params={"level": "BAD"}).status_code == 400
    assert client.get("/api/p/sector/migration_panel", params={"date": "not-a-date"}).status_code == 400


def test_validity_60d_pit_zero_lookahead_and_close_discontinuity_immunity(tmp_path: Path, backend_mod) -> None:
    """核心卡点 1 & 红线 4/5：4+ 日历史截断零剧透校验 + 2025-08-27 close 断层免疫校验。"""
    db_poison = tmp_path / "poison_full.db"
    db_trunc = tmp_path / "phys_trunc.db"
    all_dates = _build_synthetic_amv_db(db_poison, max_day_idx=None, poison_future=True)
    cutoff_idx = 30
    cutoff_ds = all_dates[cutoff_idx]
    _build_synthetic_amv_db(db_trunc, max_day_idx=cutoff_idx, poison_future=False)

    c_poison = _make_client(backend_mod, _MigCtx(db_poison))
    v_poison = c_poison.get("/api/p/sector/validity_60d", params={"date": cutoff_ds, "days": 25, "level": "IND"}).json()
    m_poison = c_poison.get("/api/p/sector/migration_panel", params={"date": cutoff_ds, "level": "ALL", "win": 3}).json()

    backend_mod._migration.clear_caches()
    c_trunc = _make_client(backend_mod, _MigCtx(db_trunc))
    v_trunc = c_trunc.get("/api/p/sector/validity_60d", params={"date": cutoff_ds, "days": 25, "level": "IND"}).json()
    m_trunc = c_trunc.get("/api/p/sector/migration_panel", params={"date": cutoff_ds, "level": "ALL", "win": 3}).json()

    # 1. 物理删库 vs 含未来剧毒库在 cutoff_ds 下结果必须 100% 逐字段相等（零剧透！）
    s_poison = c_poison.get("/api/p/sector/series", params={"code": "881001.TI", "days": 15, "period": 1, "date": cutoff_ds}).json()
    s_trunc = c_trunc.get("/api/p/sector/series", params={"code": "881001.TI", "days": 15, "period": 1, "date": cutoff_ds}).json()
    assert v_poison == v_trunc
    assert m_poison == m_trunc
    assert s_poison == s_trunc and s_poison["dates"][-1] == cutoff_ds

    # 2. 6 条白盒规则齐全，任何规则的 last_closed_signal_date + H 绝不超过 cutoff_ds
    assert len(v_poison["rules"]) == 6
    assert "board_flow.pct" in v_poison["disclaimer"]
    date_to_idx = {d: idx for idx, d in enumerate(all_dates)}
    for rule in v_poison["rules"]:
        for h_key, h_stat in rule["horizons"].items():
            h = int(h_key)
            assert h_stat["eval_days"] <= h_stat["signal_days"]
            if h_stat["last_closed_signal_date"] is not None:
                assert date_to_idx[h_stat["last_closed_signal_date"]] + h <= cutoff_idx
            # 3. 若误用 close_1/close_0-1，2025-08-27 断层(1200->12)会产生 -99% 假崩盘；pct 累乘均值必须在合理个位数区间
            if h_stat["bench_mean_pct"] is not None:
                assert -15.0 < h_stat["bench_mean_pct"] < 20.0


def test_sim_replay_watermark_clamps_future_date_queries(tmp_path: Path, backend_mod) -> None:
    """SimReplay 时光机回放态下，即便显式传入未来 date=2099-01-01，也严格夹紧到回放水位。"""
    db_path = tmp_path / "replay_amv.db"
    all_dates = _build_synthetic_amv_db(db_path, poison_future=True)
    replay_ds = all_dates[30]
    y, m, d = (int(x) for x in replay_ds.split("-"))

    # 盘中 10:30 未收盘（reveal=False）：日频底座必须停在 T-1（all_dates[29]）
    sim_intraday = _SimStub(replay=True, now_dt=dt.datetime(y, m, d, 10, 30, 0), rev=False)
    client_intra = _make_client(backend_mod, _MigCtx(db_path, sim=sim_intraday))
    v_intra = client_intra.get("/api/p/sector/validity_60d", params={"date": "2099-01-01", "days": 20}).json()
    assert v_intra["date"] == all_dates[29]

    # 收盘后 15:05：日频底座可推进至当日 all_dates[30]，但绝不泄露 all_dates[31..]
    sim_close = _SimStub(replay=True, now_dt=dt.datetime(y, m, d, 15, 5, 0), rev=True)
    client_close = _make_client(backend_mod, _MigCtx(db_path, sim=sim_close))
    m_close = client_close.get("/api/p/sector/migration_panel", params={"date": "2099-01-01"}).json()
    assert m_close["date"] == all_dates[30]
