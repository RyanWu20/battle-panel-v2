# -*- coding: utf-8 -*-
"""Sector v3.0 确定性数学与三层 PIT 防穿越单测（Package D · T0 七大硬锚点全覆盖，<= 400 行）。"""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, Optional

import pytest

from app.core import paths as core_paths
from app.plugins.concept import pit_tiers
from app.plugins.sector import backend as sector_backend, crowding_v3, flow as sector_flow, migration as sector_migration

HAS_REAL_DBS = all(
    (core_paths.DATA_DIR / fn).is_file()
    for fn in ("amv_board.db", "track_pool.db", "ths_board.db", "stock_names.json")
)
requires_real_dbs = pytest.mark.skipif(not HAS_REAL_DBS, reason="需要本地只读实库 amv_board/track_pool/ths_board")


class _SimStub:
    def __init__(self, replay: bool = False, watermark: str = "") -> None:
        self._replay = replay
        self._wm = watermark

    def is_replay(self) -> bool:
        return self._replay

    def daily_watermark(self) -> str:
        return self._wm


class _ReadOnlyCtx:
    """轻量只读 PluginContext 替身：严格以 URI mode=ro 打开真实或临时截断库，零写盘副作用。"""

    def __init__(
        self,
        db_overrides: Optional[Dict[str, Path]] = None,
        sim: Optional[_SimStub] = None,
    ) -> None:
        self._dbs = {
            "amv_board.db": core_paths.DATA_DIR / "amv_board.db",
            "track_pool.db": core_paths.DATA_DIR / "track_pool.db",
            "ths_board.db": core_paths.DATA_DIR / "ths_board.db",
        }
        if db_overrides:
            self._dbs.update(db_overrides)
        self.sim = sim or _SimStub(False, "")
        self._cache: Dict[str, Dict[str, Any]] = {}

    def db_read(self, name: str) -> sqlite3.Connection:
        p = self._dbs[name]
        uri = "file:%s?mode=ro" % str(p).replace("\\", "/")
        con = sqlite3.connect(uri, uri=True)
        con.row_factory = sqlite3.Row
        return con

    def json_read(self, name: str) -> Any:
        if name == "stock_names":
            return json.loads((core_paths.DATA_DIR / "stock_names.json").read_text(encoding="utf-8"))
        raise FileNotFoundError(name)

    def text_dir(self, name: str) -> Path:
        if name == "concept_tracking":
            return core_paths.SUMMER_DIR / "概念追踪"
        raise FileNotFoundError(name)

    def panel_json(self, name: str) -> Any:
        p = core_paths.PANEL_DIR / f"{name}.json"
        if not p.is_file():
            raise FileNotFoundError(name)
        return json.loads(p.read_text(encoding="utf-8"))

    def cache_read(self, name: str) -> Dict[str, Any]:
        if name not in self._cache:
            raise FileNotFoundError(name)
        return json.loads(json.dumps(self._cache[name]))

    def cache_write(self, name: str, payload: Dict[str, Any]) -> Path:
        self._cache[name] = json.loads(json.dumps(payload))
        return Path(name + ".json")

    def lib(self, name: str) -> Any:
        return type("_Lib", (), {"compute_regime": staticmethod(lambda d, v: {"state": ["多"] * len(v)}), "compute_row": staticmethod(lambda a, p: {"tag": "同步"})})()


@pytest.fixture(autouse=True)
def _reset_v3_caches() -> None:
    crowding_v3.clear_caches()
    sector_migration._MIG_CACHE.clear()
    sector_migration._VAL_CACHE.clear()


@requires_real_dbs
def test_anchor_1_optical_module_false_cold_intercepted() -> None:
    """锚点 1：886033.TI 在 2026-12-25 的 P750 > 40（约 55.8），必须判为 HIGH_COOLING，严禁判为 TRUE_COLD。"""
    ctx = _ReadOnlyCtx()
    with ctx.db_read("amv_board.db") as conn:
        v3 = crowding_v3.build_board_v3_map(ctx, conn, "2026-12-25", ["886033.TI"])["886033.TI"]
    assert v3["p750"] is not None and v3["p750"] > 40.0, f"P750 失真: {v3}"
    assert abs(v3["p750"] - 55.8) < 3.0
    assert v3["crowd_state"] == crowding_v3.STATE_HIGH_COOLING, f"应判高位降温: {v3}"
    assert v3["crowd_state"] != crowding_v3.STATE_TRUE_COLD
    assert v3["crowd_state_cn"] == "高位降温"


@requires_real_dbs
def test_anchor_2_pv_bear_bounce_false_hot_intercepted() -> None:
    """锚点 2：885531.TI（光伏概念）在 2023-11-06..2023-11-15 长熊微弹期间 S_dual < 82，严禁误判 TRUE_HOT。"""
    ctx = _ReadOnlyCtx()
    with ctx.db_read("amv_board.db") as conn:
        tds = [
            str(r[0])
            for r in conn.execute(
                "SELECT date FROM daily_total WHERE date >= '2023-11-06' AND date <= '2023-11-15' ORDER BY date"
            ).fetchall()
        ]
        assert len(tds) >= 6
        for ds in tds:
            v3 = crowding_v3.build_board_v3_map(ctx, conn, ds, ["885531.TI"])["885531.TI"]
            assert v3["s_dual"] is not None and v3["s_dual"] < 82.0, f"{ds} S_dual 越界: {v3}"
            assert v3["crowd_state"] != crowding_v3.STATE_TRUE_HOT, f"{ds} 误报真极热: {v3}"


@requires_real_dbs
def test_anchor_3_tfc_and_accelink_clue_stability() -> None:
    """锚点 3：300394.SZ（天孚通信）与 002281.SZ（光迅科技）在 2021-09-01..2026-12-25 各抽样期均稳定归为 CLUE。"""
    ctx = _ReadOnlyCtx()
    sample_dates = ("2021-09-01", "2022-05-10", "2023-09-15", "2024-09-15", "2025-09-15", "2026-12-25")
    for asof in sample_dates:
        doc = pit_tiers.build_chain_pit_tiers(ctx, "光通信CPO", asof=asof, with_returns=False)
        assert doc["available"] is True, (asof, doc)
        for ts_code in ("300394.SZ", "002281.SZ"):
            st = doc["by_code"][ts_code]
            assert st["tier"] == pit_tiers.TIER_CLUE, f"{ts_code} @ {asof} 偏离 CLUE: {st}"


@requires_real_dbs
def test_anchor_4_huilv_zero_lookahead_exact_transition() -> None:
    """锚点 4：001267.SZ（汇绿生态）上市前 UNLISTED -> 2025-08-26 披露当日 PERIPHERAL -> 2025-08-27 生效跃迁 CORE（单行 max < 100%）。"""
    ctx = _ReadOnlyCtx()
    d_pre_ipo = pit_tiers.build_chain_pit_tiers(ctx, "光通信CPO", asof="2021-11-16", with_returns=False)
    assert d_pre_ipo["by_code"]["001267.SZ"]["tier"] == pit_tiers.TIER_UNLISTED

    d_ann_day = pit_tiers.build_chain_pit_tiers(ctx, "光通信CPO", asof="2025-08-26", with_returns=False)
    s_ann = d_ann_day["by_code"]["001267.SZ"]
    assert s_ann["tier"] == pit_tiers.TIER_PERIPHERAL, f"披露当日盘中/收盘前严禁提前入核: {s_ann}"
    assert s_ann["direct_max_pct"] == 0.0

    d_eff_day = pit_tiers.build_chain_pit_tiers(ctx, "光通信CPO", asof="2025-08-27", with_returns=False)
    s_eff = d_eff_day["by_code"]["001267.SZ"]
    assert s_eff["tier"] == pit_tiers.TIER_CORE, f"ann_date+1 应精确跃迁 CORE: {s_eff}"
    assert 35.0 <= s_eff["direct_max_pct"] < 100.0, f"严禁跨维度多行重复求和: {s_eff}"
    assert abs(s_eff["direct_max_pct"] - 38.62) < 1.0


@requires_real_dbs
def test_anchor_5_ifrs15_generic_midyear_inherits_annual() -> None:
    """锚点 5：688082.SH（盛美上海）与 688120.SH（华海清科）在 2026-09-15 自动跳过 IFRS-15 笼统中报继承 2025 年报 CORE。"""
    ctx = _ReadOnlyCtx()
    with ctx.db_read("track_pool.db") as con:
        for c6 in ("688082", "688120"):
            gen_rows = con.execute(
                "SELECT is_generic_ifrs15 FROM fina_mainbz_pit WHERE code6=? AND report_date='20260630' AND dim_type!='地区'",
                (c6,),
            ).fetchall()
            assert gen_rows and all(int(r[0]) == 1 for r in gen_rows), f"{c6} 2026H1 应标为通用会计科目期"

    doc = pit_tiers.build_chain_pit_tiers(ctx, "国产DUV光刻机量产", asof="2026-09-15", with_returns=False)
    assert doc["available"] is True
    for ts_code in ("688082.SH", "688120.SH"):
        st = doc["by_code"][ts_code]
        assert st["tier"] == pit_tiers.TIER_CORE, f"{ts_code} 中报不应掉池: {st}"
        assert st["rep"] == "20251231"
        assert st["direct_max_pct"] >= 20.0

    # 参股映射子标与新建《光纤光缆》词典联通核验
    zj = doc["by_code"]["600895.SH"]
    assert zj["tier"] == pit_tiers.TIER_CLUE and zj["sub_tag"] == "参股映射"
    fiber = pit_tiers.build_chain_pit_tiers(ctx, "光纤光缆", asof="2026-12-25", with_returns=True)
    assert fiber["available"] is True and fiber["counts"]["CORE"] >= 10


def test_anchor_6_single_leader_trap_and_four_keep_two_cut_redlines(tmp_path: Path) -> None:
    """锚点 6：总净流入 +5000 万、榜首 +8000 万 -> ex_top1=-3000 <= 0，触发 single_leader_trap=True & is_golden_zone=False；兼验四留两砍红线。"""
    gate_trap = crowding_v3.evaluate_ex_top1_gate(
        amv_peer_pct=88.0,
        crowd_state=crowding_v3.STATE_NORMAL,
        flow_main_1d=5000.0,
        top1_flow_wan=8000.0,
        flow_main_inflow_ratio=0.55,
    )
    assert gate_trap["ex_top1_wan"] == -3000.0
    assert gate_trap["single_leader_trap"] is True
    assert gate_trap["is_single_leader_trap"] is True
    assert gate_trap["is_golden_zone"] is False

    gate_gold = crowding_v3.evaluate_ex_top1_gate(
        amv_peer_pct=88.0,
        crowd_state=crowding_v3.STATE_NORMAL,
        flow_main_1d=12000.0,
        flow_main_ex_top1_1d=4500.0,
        flow_main_inflow_ratio=0.52,
    )
    assert gate_gold["single_leader_trap"] is False
    assert gate_gold["is_golden_zone"] is True

    # 真极热一票否决主升黄金区；无真 L2 自动降级 OHLCV代理
    gate_hot = crowding_v3.evaluate_ex_top1_gate(
        amv_peer_pct=92.0, crowd_state=crowding_v3.STATE_TRUE_HOT, flow_main_1d=12000.0, flow_main_ex_top1_1d=4500.0, flow_main_inflow_ratio=0.52
    )
    assert gate_hot["is_golden_zone"] is False
    gate_proxy = crowding_v3.evaluate_ex_top1_gate(
        amv_peer_pct=80.0, crowd_state=crowding_v3.STATE_NORMAL, flow_calc_1d=3.0e8, flow_calc_ex_top1_1d=1.2e8, flow_calc_inflow_ratio=0.48
    )
    assert gate_proxy["flow_source"] == "OHLCV代理" and gate_proxy["is_golden_zone"] is True
    # P1-2 防跨源拼接：flow_main_1d 缺失时严禁拿 flow_calc_1d>0 配 L2 ex_top1<=0 误判单股独舞或冒充 L2
    gate_nomix = crowding_v3.evaluate_ex_top1_gate(
        amv_peer_pct=80.0, crowd_state=crowding_v3.STATE_NORMAL,
        flow_main_1d=None, flow_main_ex_top1_1d=-500.0, flow_main_inflow_ratio=0.20,
        flow_calc_1d=3.0e8, flow_calc_ex_top1_1d=1.2e8, flow_calc_inflow_ratio=0.50,
    )
    assert gate_nomix["flow_source"] == "OHLCV代理" and gate_nomix["single_leader_trap"] is False
    # P1-1 PIT 流通股本边界：有股本事件股票在首事件前 (pos < 0) 必须返回 0.0（严禁回退未来 float_anchor）
    import importlib.util, numpy as np
    bmu_p = core_paths.SUMMER_DIR / "工具" / "board_metrics_update.py"
    if bmu_p.is_file():
        spec_b = importlib.util.spec_from_file_location("_bmu_pit_test", str(bmu_p))
        mod_b = importlib.util.module_from_spec(spec_b)  # type: ignore[arg-type]
        spec_b.loader.exec_module(mod_b)  # type: ignore[union-attr]
        ev_pair = (np.array([20240601, 20250601], dtype=np.int64), np.array([1.2e8, 2.0e8], dtype=np.float64))
        assert mod_b.resolve_pit_fsh(ev_pair, 9.9e8, 20230501) == 0.0, "首事件前 pos<0 严禁泄漏未来 float_anchor"
        assert mod_b.resolve_pit_fsh(ev_pair, 9.9e8, 20240801) == 1.2e8
        assert mod_b.resolve_pit_fsh(None, 3.5e8, 20230501) == 3.5e8

    # 砍 1 红线：TRUE_COLD 严禁出现抄底引导文案；跨 2025-08-27 close 跳变一律用 pct 复利
    cold_tip = crowding_v3.STATE_TIPS[crowding_v3.STATE_TRUE_COLD]
    assert "非左侧买点" in cold_tip and "抄底" not in cold_tip

    db_p = tmp_path / "jump.db"
    con = sqlite3.connect(str(db_p))
    con.execute("CREATE TABLE daily_total(date TEXT PRIMARY KEY, total REAL)")
    con.execute("CREATE TABLE sector_daily(date TEXT, level TEXT, code TEXT, amv REAL, PRIMARY KEY(date, level, code))")
    con.execute("CREATE TABLE board_flow(date TEXT, board_code TEXT, close REAL, pct REAL, flow_calc REAL, flow_main REAL)")
    con.executemany("INSERT INTO daily_total VALUES(?,?)", [("2025-08-26", 1e12), ("2025-08-27", 1.02e12)])
    con.executemany("INSERT INTO sector_daily VALUES(?,?,?,?)", [("2025-08-26", "L2", "881101.TI", 1e10), ("2025-08-27", "L2", "881101.TI", 1.03e10)])
    con.executemany("INSERT INTO board_flow VALUES(?,?,?,?,?,?)", [("2025-08-26", "881101.TI", 20.0, 0.5, 1e8, 1000.0), ("2025-08-27", "881101.TI", 48000.0, 1.25, 1e8, 1500.0)])
    con.commit()
    con.row_factory = sqlite3.Row
    fl = sector_flow._board_flow(con, "2025-08-27", 1, "L2", {"881101.TI"})
    con.close()
    assert fl["real_pct"]["881101.TI"] == 1.25, f"跨 2025-08-27 严禁读跳变 close 算涨跌: {fl}"


@requires_real_dbs
def test_anchor_7_simreplay_time_veil_physical_truncation_equivalence(tmp_path: Path) -> None:
    """锚点 7：对 asof='2025-08-26'，全量库带 asof / SimReplay 水位查询与物理删去 >2025-08-26 数据后的结果逐字段完全一致。"""
    asof_iso, asof_d8 = "2025-08-26", "20250826"
    full_ctx = _ReadOnlyCtx()
    replay_ctx = _ReadOnlyCtx(sim=_SimStub(replay=True, watermark=asof_iso))
    broken_replay_ctx = _ReadOnlyCtx(sim=_SimStub(replay=True, watermark=""))

    # SimReplay 水位缺失必须 fail-closed；显式未来 date 在 SimReplay 下必须夹紧至回放水位且不丢去首列
    fail_doc = pit_tiers.build_chain_pit_tiers(broken_replay_ctx, "光通信CPO", asof=asof_iso)
    assert fail_doc["available"] is False and fail_doc.get("fail_closed") is True
    for fn in (
        lambda: sector_migration.build_migration_panel(broken_replay_ctx, date=asof_iso, level="L2", win=3),
        lambda: sector_backend.build_rank(broken_replay_ctx, "2026-12-25", "L2", 1),
        lambda: sector_backend.build_board_flow(broken_replay_ctx, "2026-12-25", 1, "L2"),
    ):
        with pytest.raises(Exception):
            fn()
    rk_clamped = sector_backend.build_rank(replay_ctx, "2026-12-25", "L2", 1)
    bf_clamped = sector_backend.build_board_flow(replay_ctx, "2026-12-25", 1, "L2")
    assert rk_clamped["date"] == asof_iso and rk_clamped["n"] > 0
    assert bf_clamped["date"] == asof_iso and len(bf_clamped["flow_ex_top1_yi"]) > 0

    # 1) 三层 PIT 产业链池（光通信CPO 全候选股 + 1d/5d 前复权收益对账）全量库 vs SimReplay vs 物理截断库
    pit_full = pit_tiers.build_chain_pit_tiers(full_ctx, "光通信CPO", asof=asof_iso, with_returns=True)
    pit_sim = pit_tiers.build_chain_pit_tiers(replay_ctx, "光通信CPO", asof="2026-12-25", with_returns=True)
    assert pit_full == pit_sim

    cands_c6 = sorted(pit_full["by_code6"].keys())
    cands_ts = [pit_tiers.to_ts_code(c) for c in cands_c6]
    test_boards = ["ALL", "886033.TI", "885531.TI", "881101.TI", "884229.TI", "886084.TI"]

    trunc_amv = tmp_path / "amv_trunc.db"
    with sqlite3.connect(str(trunc_amv)) as dst, full_ctx.db_read("amv_board.db") as src:
        src.row_factory = None
        dst.execute("CREATE TABLE daily_total(date TEXT PRIMARY KEY, total REAL)")
        dst.executemany("INSERT INTO daily_total VALUES(?,?)", src.execute("SELECT date, total FROM daily_total WHERE date <= ?", (asof_iso,)).fetchall())
        dst.execute("CREATE TABLE sector_meta(level TEXT, code TEXT, name TEXT, l1 TEXT, exclude INTEGER, is_unmap INTEGER, ord INTEGER)")
        dst.executemany("INSERT INTO sector_meta VALUES(?,?,?,?,?,?,?)", src.execute("SELECT level, code, name, l1, exclude, is_unmap, ord FROM sector_meta").fetchall())
        ph_b = ",".join("?" * len(test_boards))
        dst.execute("CREATE TABLE sector_daily(date TEXT, level TEXT, code TEXT, name TEXT, amv REAL, share REAL, rank INTEGER, PRIMARY KEY(date, level, code))")
        dst.executemany(
            "INSERT INTO sector_daily VALUES(?,?,?,?,?,?,?)",
            src.execute(f"SELECT date, level, code, name, amv, share, rank FROM sector_daily WHERE date >= '2021-01-01' AND date <= ? AND code IN ({ph_b})", (asof_iso, *test_boards)).fetchall(),
        )
        dst.execute(
            "CREATE TABLE board_flow(date TEXT, board_code TEXT, pct REAL, amt REAL, float_turnover REAL, "
            "flow_main REAL, flow_main_ex_top1 REAL, flow_main_inflow_ratio REAL, flow_calc REAL, flow_calc_ex_top1 REAL, flow_calc_inflow_ratio REAL, PRIMARY KEY(date, board_code))"
        )
        dst.executemany(
            "INSERT INTO board_flow VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            src.execute(
                f"SELECT date, board_code, pct, amt, float_turnover, flow_main, flow_main_ex_top1, flow_main_inflow_ratio, "
                f"flow_calc, flow_calc_ex_top1, flow_calc_inflow_ratio FROM board_flow WHERE date >= '2021-01-01' AND date <= ? AND board_code IN ({ph_b})",
                (asof_iso, *test_boards),
            ).fetchall(),
        )
        dst.commit()

    trunc_tk = tmp_path / "track_trunc.db"
    with sqlite3.connect(str(trunc_tk)) as dst, full_ctx.db_read("track_pool.db") as src:
        src.row_factory = None
        ph6, phts = ",".join("?" * len(cands_c6)), ",".join("?" * len(cands_ts))
        dst.execute(
            "CREATE TABLE fina_mainbz_pit(code6 TEXT, ts_code TEXT, report_date TEXT, ann_date TEXT, eff_trade_date TEXT, "
            "dim_type TEXT, item_rank INTEGER, item_name TEXT, rev_ratio_pct REAL, is_generic_ifrs15 INTEGER)"
        )
        dst.executemany(
            "INSERT INTO fina_mainbz_pit VALUES(?,?,?,?,?,?,?,?,?,?)",
            src.execute(
                f"SELECT code6, ts_code, report_date, ann_date, eff_trade_date, dim_type, item_rank, item_name, rev_ratio_pct, is_generic_ifrs15 "
                f"FROM fina_mainbz_pit WHERE code6 IN ({ph6}) AND eff_trade_date <= ?",
                (*cands_c6, asof_iso),
            ).fetchall(),
        )
        dst.execute("CREATE TABLE kline(ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL, PRIMARY KEY(ts_code, trade_date))")
        dst.executemany(
            "INSERT INTO kline VALUES(?,?,?,?,?,?,?,?)",
            src.execute(f"SELECT ts_code, trade_date, open, high, low, close, vol, amount FROM kline WHERE ts_code IN ({phts}) AND trade_date <= ?", (*cands_ts, asof_d8)).fetchall(),
        )
        if src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='factor'").fetchone():
            dst.execute("CREATE TABLE factor(ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL, PRIMARY KEY(ts_code, trade_date))")
            dst.executemany(
                "INSERT INTO factor VALUES(?,?,?,?)",
                src.execute(f"SELECT ts_code, trade_date, qfq_scale, qfq_offset FROM factor WHERE ts_code IN ({phts}) AND trade_date <= ?", (*cands_ts, asof_d8)).fetchall(),
            )
        if src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='corp_action'").fetchone():
            dst.execute("CREATE TABLE corp_action(ts_code TEXT, event_date INTEGER, m REAL, c REAL)")
            dst.executemany(
                "INSERT INTO corp_action VALUES(?,?,?,?)",
                src.execute(f"SELECT ts_code, event_date, m, c FROM corp_action WHERE ts_code IN ({phts}) AND event_date <= ?", (*cands_ts, int(asof_d8))).fetchall(),
            )
        dst.commit()

    trunc_ctx = _ReadOnlyCtx(db_overrides={"amv_board.db": trunc_amv, "track_pool.db": trunc_tk})
    pit_trunc = pit_tiers.build_chain_pit_tiers(trunc_ctx, "光通信CPO", asof=asof_iso, with_returns=True)
    assert pit_full == pit_trunc, "PIT 三层归类与收益对账在全量库 vs 物理截断库间出现未来数据泄漏差异"

    # 2) 双锚拥挤度 + 去首位排雷引擎全量库 vs 物理截断库逐字段一致
    q_boards = [b for b in test_boards if b != "ALL"]
    crowding_v3.clear_caches()
    with full_ctx.db_read("amv_board.db") as c_full:
        v3_full = crowding_v3.build_board_v3_map(full_ctx, c_full, asof_iso, q_boards)
        # P1-4 同长度同首尾不同中间成员严禁缓存碰撞串池
        m_a = crowding_v3.build_board_v3_map(full_ctx, c_full, asof_iso, ["881101.TI", "884229.TI", "886084.TI"])
        m_b = crowding_v3.build_board_v3_map(full_ctx, c_full, asof_iso, ["881101.TI", "885531.TI", "886084.TI"])
        assert set(m_a.keys()) == {"881101.TI", "884229.TI", "886084.TI"}
        assert set(m_b.keys()) == {"881101.TI", "885531.TI", "886084.TI"}
    crowding_v3.clear_caches()
    with trunc_ctx.db_read("amv_board.db") as c_trunc:
        v3_trunc = crowding_v3.build_board_v3_map(trunc_ctx, c_trunc, asof_iso, q_boards)
    assert v3_full == v3_trunc, f"双锚水位与去首位排雷出现未来函数差异: {v3_full} vs {v3_trunc}"
