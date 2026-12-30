# -*- coding: utf-8 -*-
"""概念追踪二期：内置单源技能、事件轴硬准入门槛、绑定专家强制新会话隔离、双触发与落盘直读单测。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.plugins.concept import md_parse
from tools.agent_bridge._common import AgentBridgeError
from tools.agent_bridge.alma_adapter import (
    AlmaBotAdapter,
    assert_fresh_isolated_session,
    probe_alma_host,
)
from tools.agent_bridge.commit import commit_run_output, compute_file_sha256
from tools.agent_bridge.registry import _sanitize_cli_args, validate_loopback_http_url
from tools.concept.concept_consts import DEFAULT_SLUG_SECTOR_MAP, STAGE_ENUMS
from tools.concept.event_gate import (
    evaluate_event_node,
    merge_and_gate_event_ledger,
    validate_card_timeline_additions,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class _FakeResp:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        return self._payload


# ---------------------------------------------------------------- 1. 单源内置技能与常量一致性


def test_single_source_skill_and_consts_parity() -> None:
    assert STAGE_ENUMS == ("发酵", "主升", "分歧", "退潮", "二波", "归档")
    assert tuple(md_parse.STAGE_ENUMS) == STAGE_ENUMS
    assert DEFAULT_SLUG_SECTOR_MAP["薄膜铌酸锂TFLN"] == "886084.TI"
    assert DEFAULT_SLUG_SECTOR_MAP["光通信CPO"] == "886033.TI"

    skill_refs = PROJECT_ROOT / "examples" / "agent_skills" / "battle-panel" / "references"
    for name in ("concept-tracker.md", "concept-sop.md", "event-axis-gate.md"):
        p = skill_refs / name
        assert p.is_file(), f"缺少内置概念追踪技能参考文档: {p}"
        assert len(p.read_text(encoding="utf-8").splitlines()) <= 600


# ---------------------------------------------------------------- 2. 事件轴硬准入门槛（去重/防旧闻/防假信源/对齐阶段）


def test_event_gate_admits_valid_hard_node_and_aligns_lifecycle() -> None:
    verdict = evaluate_event_node(
        {
            "date": "2026-12-30",
            "类型": "产业",
            "标题": "北美云厂追加 1.6T 光模块锁单",
            "事实": "中际旭创披露公告编号 2026-098，获北美头部客户 1.6T 光模块框架订单 35 亿元。",
            "影响": "上修 2027Q1 产线排产率至 95%",
            "来源": "巨潮资讯 公告编号：2026-098",
            "影响维度": "供需",
            "影响级别": "S",
            "信源级别": "一手公告",
            "变更理由": "一手大额锁单实质性扭转 2027Q1 1.6T 产能供需紧平衡边界",
            "切换后阶段": "主升",
        },
        expected_stage_enum="主升",
    )
    assert verdict["disposition"] == "admit_hard"

    mismatch = evaluate_event_node(
        {
            "date": "2026-12-30",
            "类型": "盘面",
            "标题": "阶段切换至二波",
            "事实": "板块放量突破前高切换为二波",
            "来源": "盘面复核",
            "影响维度": "阶段状态",
            "影响级别": "A",
            "信源级别": "一手公告",
            "变更理由": "龙头带动容量中军放量突破分歧区间正式进入二波",
            "切换后阶段": "二波",
        },
        expected_stage_enum="分歧",
    )
    assert mismatch["disposition"] == "reject"
    assert mismatch["reason_code"] == "LIFECYCLE_MISMATCH"


def test_event_gate_rejects_stale_rehash_self_cite_and_fake_primary() -> None:
    stale = evaluate_event_node(
        {
            "date": "2026-12-30",
            "类型": "公司",
            "标题": "自媒体重提上月订单",
            "事实": "回顾 2026-11-15 某公司曾签署合作备忘录。",
            "来源": "工信部官网 https://www.miit.gov.cn/a",
            "影响维度": "供需",
            "影响级别": "A",
            "信源级别": "官方文件",
            "变更理由": "订单改变明年产能供需格局与排产节奏",
        }
    )
    assert stale["disposition"] == "reject"
    assert stale["reason_code"] == "STALE_SOURCE_REHASH"

    self_cite = evaluate_event_node(
        {
            "date": "2026-12-30",
            "类型": "产业",
            "标题": "提价催化",
            "事实": "上游报价上调 15%",
            "来源": "见 概念与催化总表 备注",
            "影响维度": "定价",
            "影响级别": "A",
            "信源级别": "一手公告",
            "变更理由": "现货提价 15% 改变产业链毛利分配定价锚",
        }
    )
    assert self_cite["disposition"] == "reject"
    assert self_cite["reason_code"] == "SELF_CITATION_FORBIDDEN"

    fake_primary = evaluate_event_node(
        {
            "date": "2026-12-30",
            "类型": "公司",
            "标题": "某龙头大单",
            "事实": "市场传闻某龙头拿下大额海外合同",
            "来源": "微信群截图传闻",
            "影响维度": "供需",
            "影响级别": "A",
            "信源级别": "一手公告",
            "变更理由": "海外大单提升明年订单能见度与产能利用率",
        }
    )
    assert fake_primary["disposition"] == "reject"
    assert fake_primary["reason_code"] == "FAKE_PRIMARY_PROVENANCE"


def test_merge_and_gate_deduplicates_flashes_folds_rumors_and_drops_noise() -> None:
    existing = {
        "概念": "光通信CPO",
        "节点": [
            {
                "date": "2026-12-29",
                "类型": "公司",
                "标题": "中际旭创披露 35 亿元 1.6T 锁单",
                "事实": "中际旭创 300308 披露公告编号 2026-098，签署 35 亿元 1.6T 订单。",
                "来源": "巨潮资讯 公告编号：2026-098",
                "影响维度": "供需",
                "影响级别": "S",
                "信源级别": "一手公告",
                "变更理由": "一手大额锁单实质性扭转 2027Q1 1.6T 供需边界",
            }
        ],
    }
    candidates = [
        {
            "date": "2026-12-30",
            "类型": "公司",
            "标题": "媒体快讯：中际旭创获 35 亿元 1.6T 光模块锁单",
            "事实": "快讯转述中际旭创 300308 公告编号 2026-098，35 亿元 1.6T 订单落地。",
            "来源": "深交所 https://www.szse.cn/p/2026098",
            "影响维度": "供需",
            "影响级别": "S",
            "信源级别": "一手公告",
            "变更理由": "同一锁单事件的多源快讯重复播报验证去重归并",
        },
        {
            "date": "2026-12-30",
            "类型": "盘面",
            "标题": "板块缩量震荡",
            "事实": "今日随大盘回调，个股普跌，破线 2/5",
            "来源": "盘面观察",
            "信源级别": "二手转述",
        },
        {
            "date": "2026-12-30",
            "类型": "产业",
            "标题": "渠道调研称二线厂商跟进报价",
            "事实": "券商电话会转述二线厂商酝酿跟进调价 5%",
            "来源": "某卖方电话会纪要",
            "影响维度": "定价",
            "影响级别": "B",
            "信源级别": "二手转述",
        },
    ]
    out = merge_and_gate_event_ledger(existing, candidates, expected_stage_enum="主升", strict=True)
    assert out["summary"]["admitted_hard"] == 0
    assert out["summary"]["merged_duplicates"] == 1
    assert out["summary"]["dropped_noise"] == 1
    assert out["summary"]["folded_secondary"] == 1
    assert len(out["doc"]["节点"]) == 1
    assert len(out["doc"]["节点"][0]["同源快讯"]) == 1
    assert len(out["doc"]["折叠线索"]) == 1


def test_card_timeline_additions_gate() -> None:
    with pytest.raises(AgentBridgeError, match="内部自引"):
        validate_card_timeline_additions(
            ["- 2026-12-30：提价落地（来源：概念与催化总表）"],
            target_id="光通信CPO",
        )
    with pytest.raises(AgentBridgeError, match="流水账"):
        validate_card_timeline_additions(
            ["- 2026-12-30：常规周更，破线 1/4，缩量震荡（来源：盘面）"],
            target_id="光通信CPO",
        )


# ---------------------------------------------------------------- 3. Alma 绑定专家新会话隔离与防串台


def test_probe_alma_excludes_default_butler_and_sorts_summer_first(tmp_path: Path) -> None:
    (tmp_path / ".config" / "alma").mkdir(parents=True)
    bots_payload = [
        {"id": "b0", "slug": "alma", "name": "Alma 总管家", "isDefault": True, "enabled": True, "dmThreadId": "dm_alma"},
        {"id": "b1", "slug": "xiaoqiao", "name": "小乔", "isDefault": False, "enabled": True, "dmThreadId": "dm_xq"},
        {"id": "b2", "slug": "summer", "name": "夏天", "isDefault": False, "enabled": True, "dmThreadId": "dm_sum"},
        {"id": "b3", "slug": "disabled_bot", "name": "停用", "isDefault": False, "enabled": False},
    ]
    entry = {"id": "alma", "available": False}
    out = probe_alma_host(
        entry,
        home_dir=tmp_path,
        env={},
        http_get=lambda url, **kw: _FakeResp(200, bots_payload),
    )
    assert out["available"] is True
    assert [a["id"] for a in out["agents"]] == ["summer", "xiaoqiao"]


def test_fresh_session_isolation_blocks_dm_watchroom_and_reused_threads(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    old_run = runs_dir / "bp_old_001"
    old_run.mkdir(parents=True)
    (old_run / "run.json").write_text(json.dumps({"session_id": "thr_used_before"}), encoding="utf-8")

    data_dir = tmp_path / "data"
    arena_dir = data_dir / "panel_v2" / "agent_arena"
    arena_dir.mkdir(parents=True)
    (arena_dir / "registry.json").write_text(
        json.dumps({"agents": {"pet1": {"bound_session": {"thread_id": "thr_arena_pet"}}}}),
        encoding="utf-8",
    )

    with pytest.raises(AgentBridgeError, match="日常主聊天会话"):
        assert_fresh_isolated_session("dm_summer_main", dm_thread_id="dm_summer_main", runs_dir=runs_dir, data_dir=data_dir)
    with pytest.raises(AgentBridgeError, match=":8819"):
        assert_fresh_isolated_session("my7lft272aa85ocwpyu", runs_dir=runs_dir, data_dir=data_dir)
    with pytest.raises(AgentBridgeError, match=":8819"):
        assert_fresh_isolated_session("thr_arena_pet", runs_dir=runs_dir, data_dir=data_dir)
    with pytest.raises(AgentBridgeError, match="复用历史会话"):
        assert_fresh_isolated_session("thr_used_before", runs_dir=runs_dir, data_dir=data_dir)

    assert assert_fresh_isolated_session("thr_brand_new_001", dm_thread_id="dm_summer_main", runs_dir=runs_dir, data_dir=data_dir) == "thr_brand_new_001"


def test_alma_bot_adapter_dispatches_fresh_archived_thread_and_blocks_butler(tmp_path: Path) -> None:
    adapter = AlmaBotAdapter()
    run_dir = tmp_path / "runs" / "bp_20261230_test01"
    run_dir.mkdir(parents=True)
    run_doc = {"run_id": "bp_20261230_test01", "task_type": "concept_master", "output_path": str(run_dir / "output" / "out.md")}

    with pytest.raises(AgentBridgeError, match="总管家"):
        adapter.dispatch(run_doc, run_dir, bot_slug="alma")

    calls: list[tuple[str, str, Any]] = []

    def fake_http(method: str, url: str, **kw: Any) -> _FakeResp:
        calls.append((method, url, kw.get("json")))
        if method == "POST" and url.endswith("/api/bots/summer/ask"):
            return _FakeResp(200, {"run": {"threadId": "thr_fresh_9001"}})
        if method == "GET" and "/api/threads/thr_fresh_9001" in url:
            return _FakeResp(200, {"metadata": {"custom": 1}})
        if method == "PUT" and "/api/threads/thr_fresh_9001" in url:
            return _FakeResp(200, {"ok": True})
        raise AssertionError(f"Unexpected HTTP {method} {url}")

    updated = adapter.dispatch(
        run_doc,
        run_dir,
        bot_slug="summer",
        alma_url="http://127.0.0.1:23001",
        dm_thread_id="my7drss03qsdzzjuje0",
        http_request=fake_http,
    )
    assert updated["status"] == "RUNNING"
    assert updated["fresh_session"] is True
    assert updated["session_id"] == "thr_fresh_9001"
    put_calls = [c for c in calls if c[0] == "PUT"]
    assert len(put_calls) == 1
    assert put_calls[0][2]["skipUpdatedAt"] is True
    assert put_calls[0][2]["metadata"]["gtdStatus"] == "archived"


def test_registry_blocks_cli_resume_flags_and_forbidden_ports() -> None:
    with pytest.raises(AgentBridgeError):
        _sanitize_cli_args(["--resume", "abc"])
    with pytest.raises(AgentBridgeError):
        _sanitize_cli_args(["resume", "--last"])
    with pytest.raises(AgentBridgeError):
        validate_loopback_http_url("http://127.0.0.1:8819/api/chat")
    with pytest.raises(AgentBridgeError):
        validate_loopback_http_url("http://127.0.0.1:23001/api/bots/%61lma/ask")
    assert validate_loopback_http_url("http://127.0.0.1:23001/api/bots/summer/ask").endswith("/ask")


def test_redteam_cancelled_dispatch_never_resurrects_and_aborts_remote(tmp_path: Path) -> None:
    from tools.agent_bridge.runner import cancel_run

    adapter = AlmaBotAdapter()
    runs_dir = tmp_path / "runs"
    run_id = "bp_20261230_cancel_race"
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    run_doc = {"run_id": run_id, "status": "CREATED", "task_type": "concept_master", "output_path": str(run_dir / "output" / "draft.md")}
    (run_dir / "run.json").write_text(json.dumps(run_doc), encoding="utf-8")
    aborted_threads: list[str] = []

    def fake_http(method: str, url: str, **kw: Any) -> _FakeResp:
        if method == "POST" and url.endswith("/api/bots/summer/ask"):
            cancel_run(run_id, runs_dir=runs_dir, abort_live=True)
            return _FakeResp(200, {"run": {"threadId": "thr_race_001"}})
        return _FakeResp(200, {"ok": True})

    monkey_abort = adapter.abort
    adapter.abort = lambda r, **kw: aborted_threads.append(str(r.get("session_id") or ""))  # type: ignore[method-assign]
    try:
        out = adapter.dispatch(run_doc, run_dir, bot_slug="summer", alma_url="http://127.0.0.1:23001", runs_dir=runs_dir, http_request=fake_http)
    finally:
        adapter.abort = monkey_abort  # type: ignore[method-assign]
    assert out["status"] == "CANCELLED"
    assert aborted_threads == ["thr_race_001"]


def test_redteam_event_gate_hardening_against_date_spoof_and_slash_card() -> None:
    fake_date_anchor = evaluate_event_node({
        "date": "2026-12-30", "类型": "公司", "标题": "2026-12-30 某公司签大单",
        "事实": "2026-12-30 某公司拿下海外合同", "来源": "某自媒体消息",
        "影响维度": "供需", "影响级别": "A", "信源级别": "一手公告",
        "变更理由": "大额海外合同改变明年一季度产能供需格局",
    })
    assert fake_date_anchor["disposition"] == "reject"
    assert fake_date_anchor["reason_code"] == "FAKE_PRIMARY_PROVENANCE"

    spoof_origin = evaluate_event_node({
        "date": "2026-12-30", "origin_date": "2026-12-30", "类型": "公司",
        "标题": "旧订单重炒", "事实": "2026-10-01 某公司曾披露合作框架",
        "来源": "上交所 公告编号：2026-088", "影响维度": "供需", "影响级别": "A",
        "信源级别": "一手公告", "变更理由": "订单改变明年产能供需格局与排产节奏",
    })
    assert spoof_origin["disposition"] == "reject"
    assert spoof_origin["reason_code"] == "STALE_SOURCE_REHASH"

    no_stage = evaluate_event_node({
        "date": "2026-12-30", "类型": "盘面", "标题": "阶段切换", "事实": "龙头放量切换",
        "来源": "上交所 https://www.sse.com.cn/a", "影响维度": "阶段状态", "影响级别": "S",
        "信源级别": "一手公告", "变更理由": "龙头放量带动板块整体切换进入新阶段",
    }, expected_stage_enum="主升")
    assert no_stage["disposition"] == "reject"

    with pytest.raises(AgentBridgeError, match="YYYY-MM-DD"):
        validate_card_timeline_additions(["- 2026/12/31：某公司获百亿订单（来源：公告）"], target_id="光通信CPO")


# ---------------------------------------------------------------- 4. 原子提交（总表 + 事件轴 sidecar）与双触发落盘直读


def test_commit_run_atomically_gates_and_commits_event_updates_sidecar(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    concept_dir = ws / "夏天-activity" / "概念追踪"
    (concept_dir / "光通信CPO").mkdir(parents=True)
    (concept_dir / "光通信CPO" / "概况.md").write_text("# 光通信CPO\n", encoding="utf-8")
    target_md = concept_dir / "概念与催化总表.md"

    master_md = "\n".join([
        "# 概念与催化总表",
        "",
        "最后更新：2026-12-30",
        "",
        "## 活跃概念",
        "| 概念 | 当前阶段 | 逻辑 | 持续性 | 最近更新 | 下一个验证节点 | 核心标的 |",
        "|---|---|---|---|---|---|---|",
        "| [光通信CPO](./光通信CPO/概况.md) | 主升·第3天 | 1.6T放量 | 强 | 2026-12-30 | 2027Q1排产 | 中际旭创 |",
        "",
        "## 观察池",
        "| 方向 | 参照板块 | 多空状态 | 待验证问题 |",
        "|---|---|---|---|",
        "| 量子安全 | 885730.TI | 观察 | 招标落地 |",
        "",
        "## 产业链链位映射",
        "| 概念 | 上游 | 本环节 | 下游 |",
        "|---|---|---|---|",
        "| 光通信CPO | 光芯片 | 光模块 | 算力中心 |",
        "",
        "## 已归档",
        "| 概念 | 说明 |",
        "|---|---|",
        "| 旧题材A | 逻辑证伪归档 |",
        "",
    ])
    target_md.write_text(master_md, encoding="utf-8")
    base_sha = compute_file_sha256(target_md)

    data_dir = tmp_path / "data"
    run_id = "bp_20261230_120000_ab12cd"
    run_dir = data_dir / "panel_v2" / "agent_runs" / run_id
    (run_dir / "output").mkdir(parents=True)
    (run_dir / "output" / "draft.md").write_text(master_md, encoding="utf-8")
    (run_dir / "output" / "event_updates.json").write_text(
        json.dumps(
            {
                "updates": [
                    {
                        "event_id": "光通信CPO",
                        "concept_slug": "光通信CPO",
                        "nodes": [
                            {
                                "date": "2026-12-30",
                                "类型": "公司",
                                "标题": "中际旭创披露 35 亿元 1.6T 锁单",
                                "事实": "中际旭创披露公告编号 2026-098，签署 35 亿元 1.6T 订单。",
                                "影响": "锁定明年 Q1 产能",
                                "来源": "巨潮资讯 公告编号：2026-098",
                                "影响维度": "供需",
                                "影响级别": "S",
                                "信源级别": "一手公告",
                                "变更理由": "一手大额锁单实质性扭转 2027Q1 1.6T 供需紧平衡边界",
                                "切换后阶段": "主升",
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "task_type": "concept_master",
                "target_id": "master",
                "status": "RUNNING",
                "target_path": str(target_md),
                "base_sha256": base_sha,
                "workspace_dir": str(ws),
                "data_dir": str(data_dir),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    res = commit_run_output(run_id, workspace_dir=ws, data_dir=data_dir)
    assert res["ok"] is True
    assert res["status"] == "COMMITTED"
    assert res["event_gate_summary"]["admitted_hard"] == 1
    ev_file = ws / "夏天-activity" / "事件台账" / "光通信CPO.json"
    assert ev_file.is_file()
    ev_doc = json.loads(ev_file.read_text(encoding="utf-8"))
    assert len(ev_doc["节点"]) == 1
    assert ev_doc["节点"][0]["影响维度"] == "供需"


def test_ops_schedule_persistence_and_concept_weekly_direct_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.plugins.concept import backend as concept_backend
    from app.plugins.ops import task_runner, task_scheduler, task_store

    concept_root = tmp_path / "概念追踪"
    (concept_root / "_data").mkdir(parents=True)
    ledger_path = tmp_path / "task_ledger.json"

    monkeypatch.setattr(task_runner._paths, "text_dir", lambda key: concept_root if key == "concept_tracking" else None)

    class _DummyCtx:
        class sim:
            @staticmethod
            def is_replay() -> bool:
                return False

        @staticmethod
        def text_dir(key: str) -> Path | None:
            return concept_root if key == "concept_tracking" else None

    ctx = _DummyCtx()
    with pytest.raises(ValueError, match="总管家"):
        task_runner.configure_task_schedule(
            ctx, "concept_weekly", enabled=True, weekday=2, time_hm="21:15", requested_host="alma::alma", ledger_path=ledger_path
        )

    saved = task_runner.configure_task_schedule(
        ctx,
        "concept_weekly",
        enabled=True,
        weekday=2,
        time_hm="21:15",
        requested_host="alma::summer",
        ledger_path=ledger_path,
    )
    assert saved["ok"] is True
    ledger_doc = json.loads(ledger_path.read_text(encoding="utf-8"))
    eff = task_scheduler.effective_job_config(
        "concept_weekly", task_scheduler.SCHEDULED_JOBS["concept_weekly"], ledger_doc
    )
    assert eff["weekdays"] == (2,)
    assert eff["start_hhmm"] == (21, 15)
    assert eff["requested_host"] == "alma::summer"
    assert (concept_root / "_data" / "concept_weekly_schedule.json").is_file()

    task_runner._write_concept_status_seed("done", trigger="manual", host_id="alma::summer", detail="独立会话落盘完成")
    router = concept_backend.register(ctx)
    endpoint = next(r.endpoint for r in router.routes if getattr(r, "path", "") == "/concept.json")
    weekly_doc = endpoint(slug=None, pit_chain=None, asof=None, weekly=True)
    assert weekly_doc["ok"] is True
    assert weekly_doc["schedule"]["weekday"] == 2
    assert weekly_doc["schedule"]["time_hm"] == "21:15"
    assert weekly_doc["schedule"]["requested_host"] == "alma::summer"
    assert weekly_doc["status"]["status"] == "done"
    assert weekly_doc["status"]["fresh_session"] is True
    assert task_store.get_job_schedule("concept_weekly", path=ledger_path)["requested_host"] == "alma::summer"
