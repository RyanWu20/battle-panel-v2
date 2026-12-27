# -*- coding: utf-8 -*-
"""2026-12-27 派发/蜈蚣/套牢/分级换手新标签在 score/hints_map 中的映射与去重测试。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import paths  # noqa: E402
from app.core.contract import PluginContext, load_manifest  # noqa: E402
from app.plugins.score import backend as score_backend  # noqa: E402

PLUGIN_DIR = Path(__file__).resolve().parents[1]


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(score_backend.register(PluginContext(load_manifest(PLUGIN_DIR))), prefix="/api/p/score")
    return TestClient(app)


def test_new_hygiene_risk_and_benign_tags_in_hints_map(tmp_path, monkeypatch):
    out = tmp_path / "panel_v2"
    (out / "score").mkdir(parents=True)
    monkeypatch.setattr(paths, "OUT_DIR", out)
    score_backend._HINTS_CACHE.update(key=None, map=None)
    score_backend._PAYLOAD_CACHE.update(key=None, doc=None)

    payload = {
        "meta": {"asof": "2026-12-25", "generated_at": "2026-12-27 02:30:00"},
        "rows": [
            {
                "code6": "603162", "name": "海通发展", "score": 52.0, "grade": "C", "rank": 100,
                "rev_cannon_cool_30d": True, "dist_cool_20d": True,
                "risk_flags": ["反向重炮30d冷却", "高位派发20d冷却", "高位天量派发"],
                "advisory_flags": ["上方重套牢"],
            },
            {
                "code6": "000002", "name": "高位蜈蚣测试", "score": 61.0, "grade": "B", "rank": 50,
                "is_centipede": True, "is_centipede_habit": True, "centipede_label": "高位蜈蚣出货",
                "risk_flags": ["高位蜈蚣出货"], "advisory_flags": ["高位换手过热"],
            },
            {
                "code6": "000003", "name": "低位激活测试", "score": 82.0, "grade": "A", "rank": 10,
                "above_lt": True, "dim_ywl_trend": 75.0,
                "risk_flags": [], "advisory_flags": ["低位换手激活"],
            },
            {
                "code6": "000004", "name": "旧快照兼容", "score": 60.0, "grade": "B", "rank": 60,
                "is_centipede": True, "risk_flags": ["蜈蚣图"], "advisory_flags": [],
            },
        ],
    }
    (out / "score" / "latest.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    body = _client().get("/api/p/score/hints_map").json()
    assert body["ok"] is True and body["available"] is True
    m = body["map"]

    # 1) 反向重炮30d + 派发冷却20d + 高位天量派发（bad 档 tier=0）
    ht_alerts = [a[1] for a in m["603162"][2]]
    assert m["603162"][0] == 0
    assert "反向重炮30d" in ht_alerts and "派发冷却20d" in ht_alerts and "高位天量派发" in ht_alerts

    # 2) 高位蜈蚣出货不再重复挂旧「蜈蚣图」标签，且高位换手过热作为 warn 保留
    c_alerts = [(a[0], a[1]) for a in m["000002"][2]]
    assert ("bad", "高位蜈蚣出货") in c_alerts
    assert all(lbl != "蜈蚣图" for _, lbl in c_alerts)
    assert ("warn", "高位换手过热") in c_alerts

    # 3) 低位换手激活不进 bad/warn，作为良性亮点展示
    assert m["000003"][2] == []
    assert "低位换手激活" in m["000003"][3]
    assert m["000003"][0] >= 3

    # 4) 旧快照 is_centipede=True 依然正常兼容显示「蜈蚣图」
    assert ("bad", "蜈蚣图") in [(a[0], a[1]) for a in m["000004"][2]]


def test_four_overlapping_tag_families_deduplicated_in_hints_map(tmp_path, monkeypatch):
    """Stage 2 四大家族标签去重回归：派发冷却 / 分级换手 / 低位激活豁免换手偏躁 / 重套牢抑制阻力较薄。"""
    out = tmp_path / "panel_v2"
    (out / "score").mkdir(parents=True)
    monkeypatch.setattr(paths, "OUT_DIR", out)
    score_backend._HINTS_CACHE.update(key=None, map=None)
    score_backend._PAYLOAD_CACHE.update(key=None, doc=None)

    payload = {
        "meta": {"asof": "2026-12-25", "generated_at": "2026-12-27 03:10:00"},
        "rows": [
            # 1) 派发冷却家族：反向重炮30d 生效时吸收旧「出货冷却期」「高位长阴」；高位天量派发吸收「天量派发」「换手偏躁」「换手过热」
            {
                "code6": "603162", "name": "海通发展", "score": 48.0, "grade": "C", "rank": 500,
                "rev_cannon_cool_30d": True, "p02_s1_cool_20d": True,
                "risk_flags": ["反向重炮30d冷却", "高位放量长阴", "高位天量派发", "天量换手派发", "换手发散>=38%"],
                "advisory_flags": ["换手过热"],
            },
            # 2) 低位换手激活家族：不误挂「换手偏躁」，展示正面亮点「低位换手激活」
            {
                "code6": "000101", "name": "低位激活", "score": 81.0, "grade": "A", "rank": 20,
                "above_lt": True, "dim_ywl_trend": 78.0,
                "risk_flags": ["换手发散>=38%"],
                "advisory_flags": ["低位换手激活"],
            },
            # 3) 上方重套牢家族：禁止同时挂出矛盾亮点「阻力较薄」
            {
                "code6": "000102", "name": "重套牢测试", "score": 74.0, "grade": "A", "rank": 80,
                "above_lt": True, "dim_ywl_trend": 75.0,
                "overhead_high": True,
                "sector_tags": ["上方阻力薄"],
                "strat_tags": {"B1": ["上方阻力薄"]},
                "risk_flags": [],
                "advisory_flags": ["上方重套牢"],
            },
        ],
    }
    (out / "score" / "latest.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    m = _client().get("/api/p/score/hints_map").json()["map"]

    ht_lbls = [a[1] for a in m["603162"][2]]
    assert "反向重炮30d" in ht_lbls and "高位天量派发" in ht_lbls
    for redundant in ("出货冷却期", "高位长阴", "天量派发", "换手偏躁", "换手过热"):
        assert redundant not in ht_lbls, f"应吸收冗余旧标签 {redundant}: {ht_lbls}"

    act_lbls = [a[1] for a in m["000101"][2]]
    assert "换手偏躁" not in act_lbls
    assert "低位换手激活" in m["000101"][3]

    ov_lbls = [a[1] for a in m["000102"][2]]
    assert "上方重套牢" in ov_lbls
    assert "阻力较薄" not in m["000102"][3]


def test_stock_score_engine_suppresses_thin_overhead_tag_when_overhead_high():
    """引擎源头同样拦截 overhead_high 与「上方阻力薄」的自相矛盾。"""
    import importlib.util

    sp = importlib.util.spec_from_file_location("_sse_ov_test", str(ROOT / "tools" / "stock_score_engine.py"))
    sse = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(sse)
    cfg = sse.load_config()
    feats = {
        "v5_base": 82.0, "inner_base": 82.0, "above_lt": True, "dim_ywl_trend": 72.0,
        "f02_wave_stage": 1, "f05_overhang_turn": 5.0, "ml_is_sa": True,
        "mcap_tier": sse.MCAP_TIER_LARGE_CORE, "not_doubled_60d": True, "rs_in_sec_rank": 0.70,
        "overhead_high": True,
    }
    res = sse.compute_v5_row_scores(feats, cfg)
    assert "上方阻力薄" not in res["sector_tags"]
    for sk, tags in res["strat_tags"].items():
        assert "上方阻力薄" not in tags, sk
