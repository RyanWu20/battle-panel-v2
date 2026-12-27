# -*- coding: utf-8 -*-
"""tools/concept 全链路单元测试与边界回归套件。

覆盖清单：
1. concept_prep.py：跨源 asof mismatch 拦截与放行、周末/非交易日与同日双跑幂等保护、
   前复权 qfq 与陈旧/停牌隔离汇总、活跃池『一票多概念』重叠去重矩阵、880008 价格口径扣 β 超额与 MDD；
2. concept_validate.py：四表表头（含观察池『多空』）、状态机枚举与 <=14 字上限、下一验证节点 <=60 字、
   概况卡链接跨文件存在性、活跃/归档互斥、单概念卡催化溯源校验与行数缩水熔断；
3. concept_io.py：进程文件锁竞争、原子写、写前快照与一键回滚、上周预测核销台账与滚动胜率；
4. concept_migrate.py：总表历史周评与概况卡 §3 无损冷热归档、watchlist_state 稳定 slug 迁移与僵尸项清理、幂等重入；
5. render.py 与 ops 调度：HTML 白名单清洗防 XSS + 2 字股票『柳工』自动挂链 + 周五 20:30 concept_weekly 调度规则。
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core._file_io import FileLockTimeout  # noqa: E402
from app.plugins.concept import render  # noqa: E402
from app.plugins.ops import task_registry, task_scheduler  # noqa: E402
from tools.agent_bridge._common import AgentBridgeError  # noqa: E402
from tools.agent_bridge.commit import validate_task_output  # noqa: E402
from tools.agent_bridge.concept_validate import (  # noqa: E402
    validate_concept_card_markdown,
    validate_concept_master_markdown,
)
from tools.concept.concept_io import (  # noqa: E402
    concept_process_lock,
    create_concept_snapshot,
    rollback_concept_snapshot,
    summarize_prediction_ledger,
    upsert_prediction_records,
)
from tools.concept.concept_metrics import ConceptDateMismatchError  # noqa: E402
from tools.concept.concept_migrate import run_migration  # noqa: E402
from tools.concept.concept_prep import run_concept_prep  # noqa: E402
from tools.concept.concept_weekly_job import run_weekly_job  # noqa: E402


def _seed_concept_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    """构建完备隔离测试沙箱（含 track_pool.db qfq 行情、880008 序列、板块拥挤度、龙虎榜涨停池与概念库）。"""
    ws = tmp_path / "ws"
    dd = ws / "data"
    panel = dd / "panel"
    cdir = ws / "knowledge" / "概念追踪"
    ht_dir = dd / "cache"
    for p in (panel, cdir / "_data", ht_dir):
        p.mkdir(parents=True, exist_ok=True)

    # 30 个交易日日历（截至周五 20261225；20261226 为周六非交易日，下一交易日 20261228）
    trade_days: list[str] = []
    cur = dt.date(2026, 11, 16)
    while cur <= dt.date(2026, 12, 25):
        if cur.weekday() < 5:
            trade_days.append(cur.strftime("%Y%m%d"))
        cur += dt.timedelta(days=1)

    (dd / "stock_names.json").write_text(
        json.dumps(
            {
                "names": {
                    "300308": "中际旭创",
                    "300620": "光库科技",
                    "002222": "福晶科技",
                    "000528": "柳 工",
                    "600001": "停牌测试",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 880008 价格基准序列（故意在 index_flow 放不同 zc_pct 以确认不被误用）
    idx_pts = []
    for i, d8 in enumerate(trade_days):
        close = round(2000.0 + i * 5.0, 2)
        prev_c = round(2000.0 + max(0, i - 1) * 5.0, 2)
        pct = round((close / prev_c - 1.0) * 100, 3) if i > 0 else 0.0
        idx_pts.append({"date": f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}", "close": close, "pct": pct, "amount": 1.5e12})
    (panel / "index_880008_series.json").write_text(json.dumps({"points": idx_pts}, ensure_ascii=False), encoding="utf-8")
    (panel / "all_a_latest.json").write_text(
        json.dumps({"date": "2026-12-25", "close": idx_pts[-1]["close"], "pct": idx_pts[-1]["pct"], "amount": 1.5e12}, ensure_ascii=False),
        encoding="utf-8",
    )
    (panel / "sector_temp_latest.json").write_text(
        json.dumps(
            {
                "date": "2026-12-25",
                "sectors": [
                    {"code": "886033.TI", "name": "共封装光学(CPO)", "state": "空", "share_pctl_250d": 84.5, "turnover_share_pct": 3.2},
                    {"code": "886084.TI", "name": "光纤概念", "state": "多", "share_pctl_250d": 72.0, "turnover_share_pct": 1.8},
                    {"code": "886032.TI", "name": "固态电池", "state": "空", "share_pctl_250d": 41.0, "turnover_share_pct": 1.1},
                    {"code": "886058.TI", "name": "华为昇腾", "state": "空", "share_pctl_250d": 55.0},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (panel / "amv_mainline_v3_latest.json").write_text(
        json.dumps(
            {
                "meta": {"asof": "2026-12-25"},
                "by_code": {
                    "886033.TI": {"code": "886033.TI", "name": "共封装光学(CPO)", "amv_state": "空", "crowd_score": 84.5},
                    "886084.TI": {"code": "886084.TI", "name": "光纤概念", "amv_state": "多", "crowd_score": 72.0},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # ths_board.db
    con_b = sqlite3.connect(str(dd / "ths_board.db"))
    try:
        con_b.execute("CREATE TABLE concept (code TEXT, name TEXT)")
        con_b.executemany(
            "INSERT INTO concept VALUES (?, ?)",
            [
                ("886033.TI", "共封装光学(CPO)"),
                ("886084.TI", "光纤概念"),
                ("886032.TI", "固态电池"),
                ("886058.TI", "华为昇腾"),
            ],
        )
        con_b.commit()
    finally:
        con_b.close()

    # track_pool.db（含 qfq 复权因子 qfq_scale=0.5, qfq_offset=1.0 与一只停牌陈旧票 600001.SH）
    con_k = sqlite3.connect(str(dd / "track_pool.db"))
    try:
        con_k.execute(
            "CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, amount REAL)"
        )
        con_k.execute(
            "CREATE TABLE factor (ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL)"
        )
        for ts, base_raw, step_raw, stop_early in (
            ("300308.SZ", 200.0, 2.0, False),
            ("300620.SZ", 80.0, 1.5, False),  # 同时出现在 CPO 与 TFLN 中测试重叠去重
            ("002222.SZ", 60.0, -0.5, False),
            ("600001.SH", 20.0, 0.0, True),   # 停牌陈旧票：最后日期停在倒数第 5 天
        ):
            days_iter = trade_days[:-4] if stop_early else trade_days
            for idx_d, d8 in enumerate(days_iter):
                raw_c = base_raw + idx_d * step_raw
                con_k.execute(
                    "INSERT INTO kline VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (ts, d8, raw_c * 0.99, raw_c * 1.02, raw_c * 0.98, raw_c, 5.0e9),
                )
                con_k.execute("INSERT INTO factor VALUES (?, ?, ?, ?)", (ts, d8, 0.5, 1.0))
        con_k.commit()
    finally:
        con_k.close()

    # 涨停/炸板/龙虎榜快照
    (ht_dir / "hithink_20261225_limitup.json").write_text(
        json.dumps({"data": {"item": [{"ticker": "300620.SZ", "name": "光库科技", "continue_day_cnt": 2, "limit_up_reason": "薄膜铌酸锂"}]}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (ht_dir / "hithink_20261225_dragon.json").write_text(
        json.dumps({"data": {"item": [{"ticker": "300620.SZ", "name": "光库科技", "net_value": 1.25e8, "org_net_value": 0.45e8, "hot_money_net_value": 0.8e8}]}}, ensure_ascii=False),
        encoding="utf-8",
    )

    # 外置配置
    (cdir / "_data" / "concept_config.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "slug_sector_map": {"光通信CPO": "886033.TI", "薄膜铌酸锂TFLN": "886084.TI", "固态电池": "886032.TI"},
                "name_code_aliases": {"宇树科技": "688836.SH"},
                "watch_slug_aliases": {"国产算力": "domestic_compute"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    master = """# 概念与催化总表

> 最后更新：2026-12-25

## 活跃概念

| 概念 | 当前阶段 | 逻辑 | 持续性 | 最近更新 | 下一个验证节点 | 核心标的 |
|---|---|---|---|---|---|---|
| [光通信CPO](./光通信CPO/概况.md) | **主升·算力放量(3d)** | 1.6T光互连 | 中期 | 2026-12-25 | 中际旭创订单落地 | 中际旭创[容量中军·主业核心]、光库科技[情绪先锋·主业核心]、停牌测试 |
| [薄膜铌酸锂TFLN](./薄膜铌酸锂TFLN/概况.md) | **发酵·新品送样(2d)** | 薄膜调制器 | 中期 | 2026-12-25 | 光库科技客户验证 | 光库科技[容量中军·主业核心]、福晶科技[参股] |

## 观察池

| 方向 | 参照板块 | 多空 | 待验证 |
|---|---|---|---|
| 国产算力 | 华为昇腾 886058.TI | 空 | 910C招标放量 |

## 产业链链位映射

| 概念 | 上游 | 本环节 | 下游 |
|---|---|---|---|
| 光通信CPO | 光芯片（光库科技） | 光模块（中际旭创） | 算力中心 |

## 已归档

| 概念 | 说明 |
|---|---|
| [固态电池](./固态电池/概况.md) | 2026-11-20 破位归档；12-25 复检维持归档。 |
"""
    (cdir / "概念与催化总表.md").write_text(master, encoding="utf-8")
    for slug, body in (
        (
            "光通信CPO",
            "# 光通信CPO\n\n## 1. 一句话概念定位\n光互连。\n\n## 2. 产业链链位\n光模块。\n\n"
            "## 3. 当前阶段判断\n> 📅 **2026-12-25**：**主升(3d)**\n\n"
            "## 4. 时间线与催化\n- **2026-12-25**：新订单（信源：巨潮资讯 公告 2026-099）\n\n"
            "## 5. 核心标的池\n- 中际旭创\n- 光库科技\n- 停牌测试\n",
        ),
        ("薄膜铌酸锂TFLN", "# 薄膜铌酸锂TFLN\n\n## 1. 概念定义\nTFLN。\n\n## 2. 核心标的池\n- 光库科技\n- 福晶科技\n\n## 3. 当前阶段判断\n> 📅 **2026-12-25**：**发酵(2d)**\n\n## 4. 时间线与催化\n- **2026-12-25**：送样（信源：公司官微 https://example.com/news）\n"),
        ("固态电池", "# 固态电池\n\n## 2. 核心标的池\n- 福晶科技\n"),
    ):
        (cdir / slug).mkdir(parents=True, exist_ok=True)
        (cdir / slug / "概况.md").write_text(body, encoding="utf-8")

    return ws, dd, cdir


def test_concept_prep_asof_mismatch_stale_overlap_and_weekend_idempotency(tmp_path: Path) -> None:
    ws, dd, cdir = _seed_concept_fixture(tmp_path)

    # 1) 跨源 asof 不一致时默认显式阻断
    sec_p = dd / "panel" / "sector_temp_latest.json"
    orig_sec = json.loads(sec_p.read_text(encoding="utf-8"))
    sec_p.write_text(json.dumps({**orig_sec, "date": "2026-12-24"}, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConceptDateMismatchError):
        run_concept_prep(ws_dir=ws, data_dir=dd, concept_dir=cdir, date="20261225", dry_run=True)

    # allow_date_mismatch=True 时显式记录告警放行
    warn_rep = run_concept_prep(
        ws_dir=ws, data_dir=dd, concept_dir=cdir, date="20261225", allow_date_mismatch=True, dry_run=True
    )
    assert warn_rep["asof_check"]["ok"] is False and warn_rep["asof_check"]["warnings"]
    sec_p.write_text(json.dumps(orig_sec, ensure_ascii=False), encoding="utf-8")

    # 2) 正常交易日实跑：验证 qfq、stale 隔离汇总、5 大核心指标与一票多概念去重矩阵
    rep1 = run_concept_prep(ws_dir=ws, data_dir=dd, concept_dir=cdir, date="20261225", dry_run=False)
    assert rep1["ok"] is True and rep1["is_trading_day"] is True
    assert rep1["effective_trade_date"] == "20261225"
    assert rep1["compact_md_bytes"] <= 15000

    by_slug = {c["slug"]: c for c in rep1["active_metrics"]}
    cpo = by_slug["光通信CPO"]
    # CPO 含 3 只票，其中 600001.SH 为停牌陈旧票 -> stale_count == 1, valid_count == 2（绝不混入均值）
    assert cpo["stale_count"] == 1
    assert cpo["valid_count"] == 2
    assert cpo["zt_count"] == 1 and cpo["max_ladder"] == 2
    assert cpo["dragon_hits"] and cpo["dragon_hits"][0]["code6"] == "300620"
    assert cpo["excess_5d_beta"] is not None and cpo["mdd_60d"] is not None
    assert "| 光通信CPO |" in rep1["compact_md"]

    # 验证一票多概念重叠去重矩阵（300620 光库科技同时在 CPO 与 TFLN）
    ov = rep1["overlap_matrix"]
    assert ov["raw_stock_slots"] == 5
    assert ov["unique_stock_count"] == 4
    assert ov["duplicate_slots"] == 1
    assert ov["multi_concept_stocks"][0]["code6"] == "300620"
    assert ov["concept_overlap_pairs"][0]["shared_count"] == 1

    # 3) 同日二次运行 + 周六（2026-12-26）非交易日重跑：consec_bear 与 days_in_stage 必须严格幂等不误加 1
    wl_1 = json.loads((cdir / "_data" / "watchlist_state.json").read_text(encoding="utf-8"))
    lc_1 = json.loads((cdir / "_data" / "lifecycle_state.json").read_text(encoding="utf-8"))
    bear_1 = wl_1["items"]["domestic_compute"]["consec_bear"]
    days_1 = lc_1["items"]["光通信CPO"]["days_in_stage"]

    rep_same = run_concept_prep(ws_dir=ws, data_dir=dd, concept_dir=cdir, date="20261225", dry_run=False)
    rep_sat = run_concept_prep(ws_dir=ws, data_dir=dd, concept_dir=cdir, date="2026-12-26", dry_run=False)
    assert rep_same["is_trading_day"] is True
    assert rep_sat["is_trading_day"] is False and rep_sat["effective_trade_date"] == "20261225"

    wl_2 = json.loads((cdir / "_data" / "watchlist_state.json").read_text(encoding="utf-8"))
    lc_2 = json.loads((cdir / "_data" / "lifecycle_state.json").read_text(encoding="utf-8"))
    assert wl_2["items"]["domestic_compute"]["consec_bear"] == bear_1
    assert lc_2["items"]["光通信CPO"]["days_in_stage"] == days_1


def test_four_table_schema_and_card_provenance_validation(tmp_path: Path) -> None:
    _, _, cdir = _seed_concept_fixture(tmp_path)
    valid_master = (cdir / "概念与催化总表.md").read_text(encoding="utf-8")

    res = validate_concept_master_markdown(valid_master, baseline_text=valid_master, concept_dir=cdir)
    assert res["ok"] is True and res["active_count"] == 2

    # 观察池第三列漏掉『多空』简写成 AMV -> 阻断
    bad_watch = valid_master.replace("| 方向 | 参照板块 | 多空 | 待验证 |", "| 方向 | 参照板块 | AMV | 待验证 |")
    with pytest.raises(AgentBridgeError) as e_watch:
        validate_concept_master_markdown(bad_watch, concept_dir=cdir)
    assert "多空" in e_watch.value.message

    # 当前阶段超过 14 字 -> 阻断
    bad_len = valid_master.replace("**主升·算力放量(3d)**", "**主升·这是一个超过十四字上限的超长阶段描述(3d)**")
    with pytest.raises(AgentBridgeError) as e_stage:
        validate_concept_master_markdown(bad_len, concept_dir=cdir)
    assert "14" in e_stage.value.message

    # 当前阶段未命中显式枚举 -> 阻断
    bad_enum = valid_master.replace("**主升·算力放量(3d)**", "**万科收复·自由词**")
    with pytest.raises(AgentBridgeError):
        validate_concept_master_markdown(bad_enum, concept_dir=cdir)

    # 下一个验证节点超过 60 字 -> 阻断
    bad_node = valid_master.replace("中际旭创订单落地", "验证" * 35)
    with pytest.raises(AgentBridgeError) as e_node:
        validate_concept_master_markdown(bad_node, concept_dir=cdir)
    assert "60" in e_node.value.message

    # 跨文件链接指向不存在的 ./幽灵概念/概况.md -> 阻断
    bad_link = valid_master.replace("[薄膜铌酸锂TFLN](./薄膜铌酸锂TFLN/概况.md)", "[幽灵概念](./幽灵概念/概况.md)")
    with pytest.raises(AgentBridgeError) as e_fs:
        validate_concept_master_markdown(bad_link, concept_dir=cdir)
    assert "不存在" in e_fs.value.message

    # 活跃与已归档重复出现同一概念 -> 阻断
    bad_dup = valid_master.replace("[固态电池](./固态电池/概况.md)", "[光通信CPO](./光通信CPO/概况.md)")
    with pytest.raises(AgentBridgeError):
        validate_concept_master_markdown(bad_dup, concept_dir=cdir)

    # 行数暴跌熔断 CONTENT_SHRINK_GUARD
    long_baseline = valid_master + ("\n- 补充说明行" * 60)
    with pytest.raises(AgentBridgeError) as e_shrink:
        validate_task_output("concept_master", valid_master, baseline_text=long_baseline, concept_dir=cdir)
    assert e_shrink.value.code == "CONTENT_SHRINK_GUARD"

    # 单概念卡新增催化缺信源溯源 -> 阻断；补齐信源 -> 放行
    base_card = (cdir / "光通信CPO" / "概况.md").read_text(encoding="utf-8")
    no_src_card = base_card.replace(
        "## 5. 核心标的池",
        "- **2026-12-26**：听说某大厂下周要追加十万只光模块大单\n\n## 5. 核心标的池",
    )
    with pytest.raises(AgentBridgeError) as e_prov:
        validate_concept_card_markdown(no_src_card, baseline_text=base_card, target_id="光通信CPO")
    assert "信源" in e_prov.value.message

    ok_src_card = base_card.replace(
        "## 5. 核心标的池",
        "- **2026-12-26**：追加框架采购公告（信源：巨潮资讯 公告编号 2026-112）\n\n## 5. 核心标的池",
    )
    assert validate_concept_card_markdown(ok_src_card, baseline_text=base_card, target_id="光通信CPO")["ok"] is True


def test_lock_snapshot_rollback_and_prediction_ledger(tmp_path: Path) -> None:
    _, _, cdir = _seed_concept_fixture(tmp_path)

    # 1) 进程文件锁重入竞争超时保护
    with concept_process_lock(cdir / "_data", name="unit_lock", timeout_s=0.5):
        with pytest.raises(FileLockTimeout):
            with concept_process_lock(cdir / "_data", name="unit_lock", timeout_s=0.15):
                pass

    # 2) 写前快照 + 一键回滚
    master_p = cdir / "概念与催化总表.md"
    snap_root = cdir / "_data" / "snapshots"
    orig_master = master_p.read_text(encoding="utf-8")
    snap_info = create_concept_snapshot([master_p], snap_root, reason="before_bad_edit", base_root=cdir)
    master_p.write_text("# 被意外改坏的总表\n", encoding="utf-8")
    rb = rollback_concept_snapshot(snap_root, snap_info["snapshot_id"])
    assert rb["ok"] is True
    assert master_p.read_text(encoding="utf-8") == orig_master

    # 3) 上周预测核销台账与滚动胜率（延期不计入胜率分母）
    ledger_p = cdir / "_data" / "prediction_ledger.json"
    upsert_prediction_records(
        ledger_p,
        [
            {"predict_date": "2026-12-18", "verify_date": "2026-12-25", "concept": "量子安全", "predicted_node": "回流", "verdict": "兑现"},
            {"predict_date": "2026-12-18", "verify_date": "2026-12-25", "concept": "光通信CPO", "predicted_node": "守400", "verdict": "证伪"},
            {"predict_date": "2026-12-18", "verify_date": "2026-12-25", "concept": "固态电池", "predicted_node": "重激活", "verdict": "延期"},
        ],
    )
    doc_saved = json.loads(ledger_p.read_text(encoding="utf-8"))
    summary = summarize_prediction_ledger(doc_saved["records"])
    assert summary["rolling"]["hit"] == 1
    assert summary["rolling"]["miss"] == 1
    assert summary["rolling"]["defer"] == 1
    assert summary["rolling"]["win_rate"] == 0.5


def test_lossless_hot_cold_migration_and_idempotency(tmp_path: Path) -> None:
    _, dd, cdir = _seed_concept_fixture(tmp_path)

    # 注入历史冗长周评（总表）、多期 §3 判断（概况卡）与带空 codes 僵尸项的旧版 watchlist_state.json
    legacy_master = """# 概念与催化总表

> 最后更新：2026-12-25

## 活跃概念

| 概念 | 当前阶段 | 逻辑 | 持续性 | 最近更新 | 下一个验证节点 | 核心标的 |
|---|---|---|---|---|---|---|
| [光通信CPO](./光通信CPO/概况.md) | **源杰退潮·上游同跌** | 1.6T光互连 | 中期 | 2026-12-25 | 中际旭创订单落地 | 中际旭创、光库科技 |
| [薄膜铌酸锂TFLN](./薄膜铌酸锂TFLN/概况.md) | **光库崩落·破位加深** | 薄膜调制器 | 中期 | 2026-12-25 | 光库科技客户验证 | 光库科技、福晶科技 |

> **2026-12-25 周度判断**：最新一期摘要保留在总表。
> - 细项 A。

> **2026-12-18 周度判断**：这一段旧周评必须无损迁入 `_archive/weekly_notes/`。
> - 12-18 历史细节 ALPHA_1218_VERBATIM：全市场题材轮动加速，CPO 与高速铜缆出现高位分歧与巨量换手，中际旭创盘中回踩整数关口，源杰科技大单催化边际钝化。
> - 物理 AI 与人形机器人软硬劈叉，传动丝杠与减速器局部抱团，软件端资金流出明显，后续需盯紧主机厂量产定点公告而非二手研报转述。
> - 固态电池与光伏供给侧继续处于空头缩量消化期，破线率维持高位，未满足至少两只核心标的站上 60 日均线的复活门禁，维持归档不提前抢跑。

> **2026-12-11 周度判断**：更早一期旧周评 BETA_1211_VERBATIM。
> - 12-11 历史复盘长段落一：大消费扩内需受年末促消费预期拉动出现首板试盘，但板块整体成交占比仍低于过去一年中位水平，持续性有待元旦社零高频数据进一步验证。
> - 12-11 历史复盘长段落二：量子安全与抗量子密码 PQC 迎来政策试点催化，格尔软件与三未信安放量突破均线压制，成为弱势盘面中少数具备独立超额收益的细分支线。
> - 12-11 历史复盘长段落三：国产算力与服务器链条继续等待大厂资本开支与新一轮集采招标结果落地，连续多期处于多空平衡线下方，暂留观察池跟踪不盲目升格。

> **2026-12-04 周度判断**：月初存量博弈周评 GAMMA_1204_VERBATIM。
> - 12-04 历史复盘长段落一：AI 应用与算力硬件高低切换频繁，前期高标出现补跌而低位商业航天尝试情绪反包，全市场两百五十日拥挤分位回落至中枢下方。
> - 12-04 历史复盘长段落二：半导体设备与先进封装跟随晶圆厂扩产传闻脉冲异动，但缺乏正式招投标公告编号支撑，按题材纪律列为二手转述不予追高。
> - 12-04 历史复盘长段落三：医药创新药与CXO板块维持弱势横盘整理，成交额占全市场比例跌破百分之一，继续留在观察外围等待年报业绩预告窗口。

## 观察池

| 方向 | 参照板块 | AMV | 待验证 |
|---|---|---|---|
| 国产算力 | 华为昇腾 886058 | 空 | 910C招标放量 |

## 产业链链位映射

| 概念 | 上游 | 本环节 | 下游 |
|---|---|---|---|
| 光通信CPO | 光芯片（光库科技） | 光模块（中际旭创） | 算力中心 |

## 已归档

| 概念 | 说明 |
|---|---|
| [固态电池](./固态电池/概况.md) | 2026-11-20 破位归档。 |
"""
    (cdir / "概念与催化总表.md").write_text(legacy_master, encoding="utf-8")

    card_p = cdir / "光通信CPO" / "概况.md"
    card_p.write_text(
        "# 光通信CPO\n\n## 1. 概念定义\n光互连。\n\n## 2. 核心标的池\n- 中际旭创\n\n"
        "## 3. 当前阶段判断\n"
        "> 📅 **2026-12-25**：最新一期判断 NEW_1225。\n\n"
        "> 📅 **2026-12-18**：次新一期判断 PREV_1218。\n\n"
        "> 📅 **2026-12-11**：早期判断 OLD_1211_MUST_ARCHIVE。\n\n"
        "> 📅 **2026-12-04**：更早期判断 OLD_1204_MUST_ARCHIVE。\n\n"
        "## 4. 时间线与催化\n- **2026-12-25**：公告（信源：巨潮资讯 2026-099）\n",
        encoding="utf-8",
    )
    (cdir / "_data" / "watchlist_state.json").write_text(
        json.dumps(
            {
                "updated_asof": "20261225",
                "items": {
                    "国产算力（11-05 观察第2期...冗长旧键名）": {"name": "国产算力", "codes": ["886058.TI"], "states": ["空"], "all_bear": True, "consec_bear": 3, "last_date": "20261225"},
                    "僵尸旧项（10-21已处置）": {"name": "僵尸旧项", "codes": [], "consec_bear": 0},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    res = run_migration(cdir, data_dir=dd, keep_recent_card_notes=2, stale_by_slug={"光通信CPO": 1}, dry_run=False)
    assert res["ok"] is True
    assert Path(res["backup_dir"]).is_dir()
    assert res["master_tokens_after"] < res["master_tokens_before"]
    assert res["cards_tokens_after"] < res["cards_tokens_before"]
    assert len(res["purged_zombies"]) == 1

    # 验证无损归档：旧周评与旧卡片判断一字不丢
    weekly_arch = (cdir / "_archive" / "weekly_notes" / "weekly_2026-12-18.md").read_text(encoding="utf-8")
    assert "ALPHA_1218_VERBATIM" in weekly_arch
    card_arch = (cdir / "_archive" / "cards" / "光通信CPO_history.md").read_text(encoding="utf-8")
    assert "OLD_1211_MUST_ARCHIVE" in card_arch and "OLD_1204_MUST_ARCHIVE" in card_arch

    # 迁移后的总表直接通过全链路四表严苛校验！
    migrated_master = (cdir / "概念与催化总表.md").read_text(encoding="utf-8")
    assert validate_concept_master_markdown(migrated_master, concept_dir=cdir)["ok"] is True

    # 迁移后的 watchlist_state 使用稳定 slug 键且保留历史连续空头计数
    wl_after = json.loads((cdir / "_data" / "watchlist_state.json").read_text(encoding="utf-8"))
    assert "domestic_compute" in wl_after["items"]
    assert wl_after["items"]["domestic_compute"]["consec_bear"] == 3
    assert "僵尸旧项（10-21已处置）" not in wl_after["items"]

    # 幂等重入：二次执行迁移行数不变
    res2 = run_migration(cdir, data_dir=dd, keep_recent_card_notes=2, dry_run=False)
    assert res2["master_lines_after"] == res["master_lines_after"]
    assert res2["cards_lines_after"] == res["cards_lines_after"]


def test_render_xss_hardening_two_char_stock_and_friday_scheduler() -> None:
    n2c = lambda s: {"柳工": "000528.SZ", "中际旭创": "300308.SZ"}.get(s, "")
    dirty_md = (
        "# 标题\n\n"
        "关注柳工与中际旭创，`柳工` 在代码内不挂链。\n"
        "<svg/onload=alert(1)>\n"
        '<a href="JaVaScRiPt:alert(2)">点我</a>\n'
        '<iframe src="https://evil.example"></iframe>\n'
    )
    html = render.md_to_html(dirty_md, n2c)
    assert "onload" not in html.lower()
    assert "<svg" not in html.lower()
    assert "<iframe" not in html.lower()
    assert "javascript:" not in html.lower()
    assert html.count('data-open-kline="000528.SZ"') == 1
    assert "<code>柳工</code>" in html

    # 验证面板任务中心周五 20:30 concept_weekly 注册与触发窗口
    spec = task_registry.get_task_spec("concept_weekly")
    assert spec is not None and spec.auto_schedule_default is True
    cfg = task_scheduler.SCHEDULED_JOBS["concept_weekly"]
    assert cfg["enabled"] is True and cfg["weekdays"] == (4,) and cfg["start_hhmm"] == (20, 30)

    cst = task_scheduler.CST
    # 周四 20:40 -> 不跑
    ok_thu, reason_thu = task_scheduler.should_run("concept_weekly", cfg, dt.datetime(2026, 12, 24, 20, 40, tzinfo=cst), {})
    assert ok_thu is False and reason_thu == "weekend"
    # 周五 20:20 -> 未到窗口不跑
    ok_early, reason_early = task_scheduler.should_run("concept_weekly", cfg, dt.datetime(2026, 12, 25, 20, 20, tzinfo=cst), {})
    assert ok_early is False and reason_early == "before_window"
    # 周五 20:30 -> 准点触发
    ok_due, reason_due = task_scheduler.should_run("concept_weekly", cfg, dt.datetime(2026, 12, 25, 20, 30, tzinfo=cst), {})
    assert ok_due is True and reason_due == "due"


def test_prep_only_aligns_stale_all_a_from_thermometer_and_keeps_master(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws, dd, cdir = _seed_concept_fixture(tmp_path)
    panel = dd / "panel"
    raw = json.loads((panel / "index_880008_series.json").read_text(encoding="utf-8"))
    (panel / "index_880008_series.json").unlink()
    thermo = dd / "panel_v2" / "thermometer"
    thermo.mkdir(parents=True)
    (thermo / "index_880008_series.json").write_text(
        json.dumps({"series": raw.get("series") or raw.get("points")}, ensure_ascii=False), encoding="utf-8",
    )
    (panel / "all_a_latest.json").write_text(
        json.dumps({"date": "2026-12-21", "close": 1270.77}, ensure_ascii=False), encoding="utf-8",
    )
    master = cdir / "概念与催化总表.md"
    before = master.read_text(encoding="utf-8")
    monkeypatch.setenv("PANEL_V2_WS", str(ws))
    monkeypatch.setenv("PANEL_V2_DATA_DIR", str(dd))

    with pytest.raises(ConceptDateMismatchError):
        run_weekly_job(date="20261225", prep_only=True)

    res = run_weekly_job(date="20261225", prep_only=True, align_all_a=True)
    all_a = json.loads((panel / "all_a_latest.json").read_text(encoding="utf-8"))
    assert res["ok"] is True and res["mode"] == "prep_only" and res["effective_trade_date"] == "20261225"
    assert all_a["date"] == "2026-12-25" and all_a["source"] == "index_880008_series.json"
    assert master.read_text(encoding="utf-8") == before
    assert (cdir / "_data" / "concept_prep_latest.json").is_file()
