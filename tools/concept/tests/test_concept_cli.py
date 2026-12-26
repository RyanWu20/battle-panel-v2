# -*- coding: utf-8 -*-
"""tools/concept/concept_cli.py 隔离单测（tmp_path，零生产写入、零真实进程拉起）。

覆盖：inspect 只读不改 state、add-active 全链路晋升+链位、撞码/非法总表/在线校验失败/无溯源卡回滚、
add-watch 补 .TI 与多空表头、update-card + rollback、locator 薄门牌行数硬约束。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from tools.agent_bridge._common import AgentBridgeError
from tools.agent_bridge.concept_validate import validate_concept_master_markdown
from tools.agent_bridge.locator import LOCATOR_MARKER, _build_thin_skill_md, install_thin_locator
from tools.concept import concept_cli as cli
from tools.concept.concept_io import FileLockTimeout, concept_process_lock, create_concept_snapshot

ROOT = Path(__file__).resolve().parents[3]
PANEL_SRC = ROOT / "examples" / "agent_skills" / "battle-panel"


def _card_md(name: str, *, with_source: bool = True) -> str:
    tl = (
        f"- **2026-12-26**：工信部发布支持文件（信源：工信部官网 编号：工信发〔2026〕12号 https://example.com/policy）"
        if with_source else "- **2026-12-26**：市场群聊传闻说有扶持政策（纯小作文无出处）"
    )
    return (
        f"# {name} — 概念概况\n\n"
        "## 1. 概念定位\n- **逻辑类型**：政策驱动\n\n"
        "## 2. 产业链链位\n上游材料 → 中游制造 → 下游应用\n\n"
        "## 3. 当前阶段判断\n> 2026-12-26 状态：**发酵·政策点火(1d)**\n\n"
        f"## 4. 时间线\n{tl}\n\n"
        "## 5. 核心标的池\n| 标的 | 代码 | 角色定位 | 业务含金量 |\n|---|---|---|---|\n| 中际旭创 | 300308.SZ | 容量中军 | 主业核心 |\n"
    )


def _seed(tmp_path: Path) -> tuple[Path, Path, Path]:
    ws, dd = tmp_path / "ws", tmp_path / "ws" / "data"
    cdir = ws / "夏天-activity" / "概念追踪"
    for p in (dd, cdir / "_data"):
        p.mkdir(parents=True, exist_ok=True)

    (dd / "stock_names.json").write_text(json.dumps({"names": {"300308": "中际旭创", "600001": "测试股份"}}, ensure_ascii=False), encoding="utf-8")
    con = sqlite3.connect(str(dd / "ths_board.db"))
    try:
        con.execute("CREATE TABLE concept (code TEXT, name TEXT)")
        con.execute("CREATE TABLE board (code TEXT, name TEXT)")
        con.executemany("INSERT INTO concept VALUES (?, ?)", [("886999.TI", "测试新题材"), ("886033.TI", "共封装光学(CPO)")])
        con.execute("INSERT INTO board VALUES (?, ?)", ("884229.TI", "半导体设备"))
        con.commit()
    finally:
        con.close()

    (cdir / "_data" / "concept_config.json").write_text(
        json.dumps({"schema_version": 1, "slug_sector_map": {"光通信CPO": "886033.TI"}, "name_code_aliases": {}, "watch_slug_aliases": {"国产算力": "domestic_compute"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (cdir / "_data" / "lifecycle_state.json").write_text(json.dumps({"items": {"光通信CPO": {"last_date": "20261225", "days_in_stage": 3}}}, ensure_ascii=False), encoding="utf-8")
    (cdir / "_data" / "watchlist_state.json").write_text(json.dumps({"items": {"domestic_compute": {"last_date": "20261225", "bear_days": 2}}}, ensure_ascii=False), encoding="utf-8")

    master = (
        "# 概念与催化总表\n\n> 最后更新：2026-12-25\n\n"
        "## 活跃概念（有明确催化 + 盘面响应）\n\n"
        "| 概念 | 当前阶段 | 逻辑类型 | 持续性 | 最近更新 | 下一个验证节点 | 核心标的 | 陈旧/停牌 |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| [光通信CPO](./光通信CPO/概况.md) | **主升·放量(3d)** | 产业趋势 | 中期 | 2026-12-25 | 中军订单交付 | 中际旭创 | 0 |\n\n"
        "> 保留这段周度摘要引用块不得被删\n\n"
        "### 上周预测与验证节点核销台账\n\n"
        "| 预测期 | 概念 | 核销结论 |\n|---|---|---|\n| 2026-12-19 | 光通信CPO | 兑现 |\n\n"
        "## 观察池（AMV 主线口径）\n\n"
        "| 方向 | AMV 参照板块（THS） | AMV 多空（12-25） | 待验证问题 |\n|---|---|---|---|\n"
        "| **算力新方向**（11-01 候选） | 测试新题材 886999.TI | **空** -1.0% | 等一手催化 |\n"
        "| 国产算力 | 华为昇腾 886058.TI | 空 | 等招标 |\n\n"
        "## 产业链链位映射\n\n"
        "| 概念 | 上游 | 本环节 | 下游 |\n|---|---|---|---|\n"
        "| 光通信CPO | 光芯片 | 光模块 | 算力 |\n"
        "| 量子安全 | 旧密码芯片 | 旧密码机 | 旧金融应用 |\n\n"
        "## 已归档\n\n"
        "| 概念 | 归档日期 | 说明 |\n|---|---|---|\n"
        "| [固态电池](./固态电池/概况.md) | 2026-10-30 | 催化结束 |\n"
    )
    (cdir / "概念与催化总表.md").write_text(master, encoding="utf-8")
    for slug in ("光通信CPO", "固态电池"):
        (cdir / slug).mkdir(parents=True, exist_ok=True)
        (cdir / slug / "概况.md").write_text(_card_md(slug), encoding="utf-8")
    return ws, dd, cdir


def _paths(dd: Path, cdir: Path) -> dict[str, str]:
    return {"ws": str(dd.parent), "data_dir": str(dd), "concept_dir": str(cdir), "date": "2026-12-26"}


def test_inspect_is_readonly_and_resolves_sector_and_stocks(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    state_files = [cdir / "_data" / n for n in ("lifecycle_state.json", "watchlist_state.json")]
    before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in state_files]
    out = cli.run_inspect(name="算力新方向", sector="886999", stocks="中际旭创,不存在股", **_paths(dd, cdir))
    after = [(p.read_bytes(), p.stat().st_mtime_ns) for p in state_files]
    assert out["ok"] and out["dry_run"] and out["state_files_unchanged"] and before == after
    assert out["in_watch"] and not out["in_active"] and not out["in_archived"]
    assert out["sector"]["exists"] is True and out["sector"]["name"] == "测试新题材" and out["sector"]["code"] == "886999.TI"
    assert out["stocks"][0]["ts_code"] == "300308.SZ" and out["unresolved_stocks"] == ["不存在股"]
    # 撞码提示
    out2 = cli.run_inspect(name="别的名字", sector="886033.TI", **_paths(dd, cdir))
    assert out2["sector"]["shared_with_slugs"] == ["光通信CPO"]


def test_add_active_promotes_from_watch_with_chain_and_config(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    draft = tmp_path / "draft.md"
    draft.write_text(_card_md("算力新方向"), encoding="utf-8")
    res = cli.run_add_active(
        name="算力新方向", slug="算力新方向", sector="886999.TI", stage="发酵·政策点火(1d)",
        logic="政策驱动", duration="中期", next_node="能否走出二连板", targets="中际旭创[容量中军·主业核心]",
        card_file=draft, chain_up="上游材料", chain_mid="核心制造", chain_down="下游应用",
        aliases=["宇树科技=688836.SH"], panel_url="", **_paths(dd, cdir),
    )
    assert res["ok"] and (cdir / "算力新方向" / "概况.md").is_file()
    cfg = json.loads((cdir / "_data" / "concept_config.json").read_text(encoding="utf-8"))
    assert cfg["slug_sector_map"]["算力新方向"] == "886999.TI"
    assert cfg["name_code_aliases"]["宇树科技"] == "688836.SH"
    md = (cdir / "概念与催化总表.md").read_text(encoding="utf-8")
    validate_concept_master_markdown(md, baseline_text="", concept_dir=cdir)
    assert "> 最后更新：2026-12-26" in md and "[算力新方向](./算力新方向/概况.md)" in md
    assert "| **发酵·政策点火(1d)** | 政策驱动 | 中期 | 2026-12-26 | 能否走出二连板 | 中际旭创[容量中军·主业核心] | 0 |" in md
    assert "| 算力新方向 | 上游材料 | 核心制造 | 下游应用 |" in md
    assert "保留这段周度摘要引用块不得被删" in md and "| 2026-12-19 | 光通信CPO | 兑现 |" in md
    watch_sec = md.split("## 观察池")[1].split("## 产业链链位映射")[0]
    assert "算力新方向" not in watch_sec and "国产算力" in watch_sec and "AMV 多空（12-25）" in watch_sec
    assert "光通信CPO" in md.split("## 观察池")[0]  # 原活跃行保留


def test_add_active_rollback_on_sector_conflict_and_invalid_master_and_panel_fail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, dd, cdir = _seed(tmp_path)
    cfg_p, m_p = cdir / "_data" / "concept_config.json", cdir / "概念与催化总表.md"
    draft = tmp_path / "draft.md"
    draft.write_text(_card_md("撞码新方向"), encoding="utf-8")
    c_before, m_before = cfg_p.read_bytes(), m_p.read_bytes()

    snap_root = cdir / "_data" / "snapshots"
    snaps_before = sorted(p.name for p in snap_root.iterdir()) if snap_root.is_dir() else []

    # A. 撞码 886033.TI（属光通信CPO）→ 预检在快照前拦截：零写入且零新增快照目录
    with pytest.raises(AgentBridgeError) as ei:
        cli.run_add_active(name="撞码新方向", sector="886033.TI", stage="发酵·点火(1d)", logic="政策", duration="短",
                           next_node="看承接", targets="中际旭创", card_file=draft, panel_url="", **_paths(dd, cdir))
    assert ei.value.code == "CONTRACT_VIOLATION" and not (cdir / "撞码新方向").exists()
    assert cfg_p.read_bytes() == c_before and m_p.read_bytes() == m_before
    snaps_after_a = sorted(p.name for p in snap_root.iterdir()) if snap_root.is_dir() else []
    assert snaps_after_a == snaps_before

    # B. 构造非法总表（另一活跃行阶段超长）→ ③ 已写配置与卡后⑤校验拦截 → 自动回滚且删干净新目录
    orig_md = m_p.read_text(encoding="utf-8")
    anchor_row = "| [光通信CPO](./光通信CPO/概况.md) | **主升·放量(3d)** | 产业趋势 | 中期 | 2026-12-25 | 中军订单交付 | 中际旭创 | 0 |"
    bad_row = anchor_row + "\n| [坏行](./光通信CPO/概况.md) | **退潮·超长特征描述超过十四字上限(9d)** | 逻辑 | 短期 | 2026-12-25 | 节点 | 中际旭创 | 0 |"
    bad_md = orig_md.replace(anchor_row, bad_row)
    m_p.write_text(bad_md, encoding="utf-8")
    bad_before = m_p.read_bytes()
    with pytest.raises(AgentBridgeError) as ei2:
        cli.run_add_active(name="总表坏行测试", slug="bad_master_case", sector="886999.TI", stage="发酵·点火(1d)", logic="政策",
                           duration="短", next_node="看承接", targets="中际旭创", card_file=draft, panel_url="", **_paths(dd, cdir))
    assert ei2.value.code == "CONTRACT_VIOLATION"
    assert not (cdir / "bad_master_case").exists()
    assert cfg_p.read_bytes() == c_before and m_p.read_bytes() == bad_before
    snaps_after_b = sorted(p.name for p in snap_root.iterdir()) if snap_root.is_dir() else []
    assert snaps_after_b == snaps_before  # 写后失败回滚后已删除失败快照目录

    # C. 面板在线校验抛错 → ③④⑤已写后自动回滚
    m_p.write_text(orig_md, encoding="utf-8")
    m_orig_bytes = m_p.read_bytes()

    def _boom(url: str, slug: str, timeout_s: float):
        raise AgentBridgeError("PANEL_VERIFY_FAILED", "模拟在线 sector_unresolved 非空")

    monkeypatch.setattr(cli, "_check_panel_online", _boom)
    with pytest.raises(AgentBridgeError) as ei3:
        cli.run_add_active(name="在线校验失败", slug="online_fail_case", sector="886999.TI", stage="发酵·点火(1d)", logic="政策",
                           duration="短", next_node="看承接", targets="中际旭创", card_file=draft, panel_url="http://127.0.0.1:9", **_paths(dd, cdir))
    assert ei3.value.code == "PANEL_VERIFY_FAILED"
    assert not (cdir / "online_fail_case").exists()
    assert cfg_p.read_bytes() == c_before and m_p.read_bytes() == m_orig_bytes
    snaps_after_c = sorted(p.name for p in snap_root.iterdir()) if snap_root.is_dir() else []
    assert snaps_after_c == snaps_before  # 在线校验失败快照同样不残留


def test_add_active_rejects_card_without_provenance(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    draft = tmp_path / "bad_draft.md"
    draft.write_text(_card_md("无信源概念", with_source=False), encoding="utf-8")
    cfg_p, m_p = cdir / "_data" / "concept_config.json", cdir / "概念与催化总表.md"
    c_before, m_before = cfg_p.read_bytes(), m_p.read_bytes()
    with pytest.raises(AgentBridgeError) as ei:
        cli.run_add_active(name="无信源概念", sector="886999.TI", stage="发酵·点火(1d)", logic="政策", duration="短",
                           next_node="看承接", targets="中际旭创", card_file=draft, panel_url="", **_paths(dd, cdir))
    assert ei.value.code == "CONTRACT_VIOLATION" and not (cdir / "无信源概念").exists()
    assert cfg_p.read_bytes() == c_before and m_p.read_bytes() == m_before
    assert not (cdir / "_data" / "snapshots").exists() or not list((cdir / "_data" / "snapshots").iterdir())


def test_add_watch_adds_ti_suffix_and_preserves_amv_header_and_cli_rollback(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    common = _paths(dd, cdir)
    res = cli.run_add_watch(name="氟化工观察", sectors="氟化工 884036 / 制冷剂 885xxx 885100", amv="**空** -2.1%", question="配额落地进度", watch_slug="fluorine_watch", **common)
    assert res["ok"] and "884036.TI" in res["sectors"] and "885100.TI" in res["sectors"] and ".TI.TI" not in res["sectors"]
    m_p = cdir / "概念与催化总表.md"
    md = m_p.read_text(encoding="utf-8")
    validate_concept_master_markdown(md, concept_dir=cdir)
    assert "| AMV 多空（12-25） |" in md and "氟化工 884036.TI" in md
    cfg = json.loads((cdir / "_data" / "concept_config.json").read_text(encoding="utf-8"))
    assert cfg["watch_slug_aliases"]["氟化工观察"] == "fluorine_watch"

    rb_args = {k: v for k, v in common.items() if k != "date"}
    # 手动 rollback 恢复最近一次 add-watch 快照
    rb = cli.run_rollback(**rb_args)
    assert rb["ok"] and "氟化工 884036.TI" not in m_p.read_text(encoding="utf-8")

    # update-card 合法增量 + rollback 恢复
    card_p = cdir / "光通信CPO" / "概况.md"
    old_card = card_p.read_text(encoding="utf-8")
    upd_draft = tmp_path / "upd_card.md"
    upd_draft.write_text(old_card + "\n- **2026-12-26**：新订单公告（信源：巨潮资讯 公告编号：2026-123）\n", encoding="utf-8")
    cli.run_update_card(slug="光通信CPO", card_file=upd_draft, **common)
    assert "2026-123" in card_p.read_text(encoding="utf-8")
    cli.run_rollback(**rb_args)
    assert card_p.read_text(encoding="utf-8") == old_card


def test_thin_locator_lines_and_marker_contract(tmp_path: Path) -> None:
    txt = _build_thin_skill_md("C:/tmp/locator.json", "C:/tmp/battle-panel", 8810)
    assert LOCATOR_MARKER in txt and len(txt.splitlines()) <= 30
    abs_cli = (ROOT / "tools" / "concept" / "concept_cli.py").as_posix()
    for kw in ("概念追踪", "新建概念", "观察池", "每日复盘", "个股随手问", abs_cli, "concept-tracker.md", "concept-sop.md"):
        assert kw in txt
    inst = install_thin_locator("claude_code", home_dir=tmp_path / "home", workspace_dir=tmp_path / "ws", port=8810)
    assert inst["skill_lines"] <= 30 and inst["locator_lines"] == 3
    bp_lines = (PANEL_SRC / "SKILL.md").read_text(encoding="utf-8").splitlines()
    assert len(bp_lines) <= 120
    for doc in ("concept-sop.md", "concept-tracker.md"):
        ref = (PANEL_SRC / "references" / doc).read_text(encoding="utf-8")
        assert "盘中口头关注与新建概念立项流程" in ref and "concept_cli.py" in ref


def _rb_args(dd: Path, cdir: Path) -> dict[str, str]:
    return {"ws": str(dd.parent), "data_dir": str(dd), "concept_dir": str(cdir)}


def test_h1_default_rollback_never_touches_prep_snapshots_or_states(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    rb_args = _rb_args(dd, cdir)
    wl_p, lc_p = cdir / "_data" / "watchlist_state.json", cdir / "_data" / "lifecycle_state.json"

    # 先产生一个合法 CLI 快照（较旧），再在之后建 prep 快照（更新，排第一位）
    cli.run_add_watch(name="观察甲", sectors="884229", amv="空", question="q", **rb_args, date="2026-12-26")
    snap_root = cdir / "_data" / "snapshots"
    prep = create_concept_snapshot([wl_p, lc_p, cdir / "概念与催化总表.md"], snap_root, reason="concept_prep:20261225", base_root=cdir)
    # prep 快照之后外部改 state 文件：若误回滚 prep 快照，这两处标记会被抹掉
    wl_p.write_text('{"sentinel": "KEEP_WL"}', encoding="utf-8")
    lc_p.write_text('{"sentinel": "KEEP_LC"}', encoding="utf-8")
    wl_sha, lc_sha = hashlib.sha256(wl_p.read_bytes()).hexdigest(), hashlib.sha256(lc_p.read_bytes()).hexdigest()

    rb = cli.run_rollback(**rb_args)
    assert rb["ok"] and rb["reason"].startswith("add-watch:") and rb["snapshot_id"] != prep["snapshot_id"]
    assert "观察甲" not in (cdir / "概念与催化总表.md").read_text(encoding="utf-8")
    assert hashlib.sha256(wl_p.read_bytes()).hexdigest() == wl_sha and hashlib.sha256(lc_p.read_bytes()).hexdigest() == lc_sha

    # 显式指定 prep 快照 ID 也拒绝（含 lifecycle/watchlist 非 CLI 管理文件）
    with pytest.raises(AgentBridgeError) as ei:
        cli.run_rollback(snapshot_id=prep["snapshot_id"], **rb_args)
    assert ei.value.code == "SNAPSHOT_SCOPE_FORBIDDEN"
    assert json.loads(wl_p.read_text(encoding="utf-8")) == {"sentinel": "KEEP_WL"}


def test_h1_no_cli_snapshot_and_third_party_sha_guard(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    rb_args = _rb_args(dd, cdir)
    # 只有 prep 快照时默认 rollback 报 NO_CLI_SNAPSHOT 拒绝猜测回滚
    create_concept_snapshot([cdir / "_data" / "lifecycle_state.json"], cdir / "_data" / "snapshots", reason="concept_prep:x")
    with pytest.raises(AgentBridgeError) as ei0:
        cli.run_rollback(**rb_args)
    assert ei0.value.code == "NO_CLI_SNAPSHOT"

    # 成功 CLI 快照记录 post_sha256 后，若被第三方手改文件，拒绝静默覆盖；--force 可强制
    m_p = cdir / "概念与催化总表.md"
    cli.run_add_watch(name="测试观察乙", sectors="884229", amv="空", question="q", **rb_args, date="2026-12-26")
    m_p.write_text(m_p.read_text(encoding="utf-8") + "\n> 第三方并发新增注释\n", encoding="utf-8")
    with pytest.raises(AgentBridgeError) as ei1:
        cli.run_rollback(**rb_args)
    assert ei1.value.code == "SNAPSHOT_CONFLICT" and "第三方并发新增注释" in m_p.read_text(encoding="utf-8")
    assert cli.run_rollback(force=True, **rb_args)["ok"] is True
    assert "第三方并发新增注释" not in m_p.read_text(encoding="utf-8")


def test_h2_unified_concept_lock_mutual_exclusion_across_names_and_dirs(tmp_path: Path) -> None:
    _, _, cdir = _seed(tmp_path)
    ddir = cdir / "_data"
    with concept_process_lock(ddir, name="concept_commit", timeout_s=0.5):
        # 不同调用方 name、传概念根目录或 _data 目录都必须互斥超时
        for nm, arg in (("concept_cli", ddir), ("concept_prep", cdir), ("concept_migrate", ddir), ("concept_cli", cdir)):
            with pytest.raises(FileLockTimeout):
                with concept_process_lock(arg, name=nm, timeout_s=0.1):
                    pass
    # 不再生成按调用方分裂的锁锚点文件，只共用统一概念写锁文件
    assert (ddir / ".concept_write.anchor.lock").is_file()
    assert not (ddir / ".concept_cli.anchor.lock").exists() and not (ddir / ".concept_commit.anchor.lock").exists()


def test_m1_m2_chain_match_by_slug_keep_label_and_preserve_none_cells(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    draft = tmp_path / "d.md"
    draft.write_text(_card_md("量子安全/后量子密码"), encoding="utf-8")
    cli.run_add_active(
        name="量子安全/后量子密码", slug="量子安全", sector="884229.TI", stage="发酵·链位更新(1d)", logic="政策",
        duration="中期", next_node="节点", targets="中际旭创", card_file=draft,
        chain_up=None, chain_mid="新中游|PQC", chain_down="", panel_url="", **_paths(dd, cdir),
    )
    md = (cdir / "概念与催化总表.md").read_text(encoding="utf-8")
    chain_sec = md.split("## 产业链链位映射")[1].split("## 已归档")[0]
    q_rows = [ln for ln in chain_sec.splitlines() if "量子安全" in ln]
    assert len(q_rows) == 1  # M1：按规范化 slug/展示名匹配原行，不新增第二行
    assert q_rows[0] == "| 量子安全 | 旧密码芯片 | 新中游／PQC | 旧金融应用 |"  # 保留概念列原文 + None/空串保留原值 + 竖线清洗

    # 新建链位行未传列填 —
    draft2 = tmp_path / "d2.md"
    draft2.write_text(_card_md("新链位方向"), encoding="utf-8")
    cli.run_add_active(
        name="新链位方向", sector="886999.TI", stage="发酵·新建链位(1d)", logic="事件", duration="短",
        next_node="节点", targets="中际旭创", card_file=draft2, chain_up="上游X", panel_url="", **_paths(dd, cdir),
    )
    assert "| 新链位方向 | 上游X | — | — |" in (cdir / "概念与催化总表.md").read_text(encoding="utf-8")


def test_m3_add_watch_uses_merged_aliases_without_rewriting_user_config(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    cfg_p = cdir / "_data" / "concept_config.json"
    cfg_before = cfg_p.read_bytes()
    rb_args = _rb_args(dd, cdir)
    # 未传 --watch-slug：用 merged 默认别名得到 semi_equip_mat，且不重写用户 JSON
    r1 = cli.run_add_watch(name="半导体设备材料", sectors="半导体设备 884229", amv="多", question="跟踪", **rb_args, date="2026-12-26")
    assert r1["watch_slug"] == "semi_equip_mat" and cfg_p.read_bytes() == cfg_before
    # 未传 --watch-slug 更新已有别名行也不产生重复行、不改配置
    r2 = cli.run_add_watch(name="国产算力", sectors="华为昇腾 886058", amv="多", question="新进展", **rb_args, date="2026-12-26")
    assert r2["watch_slug"] == "domestic_compute" and cfg_p.read_bytes() == cfg_before
    assert (cdir / "概念与催化总表.md").read_text(encoding="utf-8").count("| 国产算力 |") == 1
    # 显式传 --watch-slug 才覆盖
    r3 = cli.run_add_watch(name="国产算力", sectors="华为昇腾 886058", amv="多", question="改键", watch_slug="dc2", **rb_args, date="2026-12-26")
    assert r3["watch_slug"] == "dc2" and json.loads(cfg_p.read_text(encoding="utf-8"))["watch_slug_aliases"]["国产算力"] == "dc2"


def test_m4_add_watch_rejects_overlap_with_active(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    m_before = (cdir / "概念与催化总表.md").read_bytes()
    rb_args = _rb_args(dd, cdir)
    for nm in ("光通信CPO", "光通信 / CPO"):
        with pytest.raises(AgentBridgeError) as ei:
            cli.run_add_watch(name=nm, sectors="884229", amv="多", question="x", **rb_args, date="2026-12-26")
        assert ei.value.code == "WATCH_OVERLAP_ACTIVE"
    assert (cdir / "概念与催化总表.md").read_bytes() == m_before
    assert not (cdir / "_data" / "snapshots").exists()


def test_l1_sector_normalization_and_db_existence_rules(tmp_path: Path) -> None:
    _, dd, cdir = _seed(tmp_path)
    rb_args = _rb_args(dd, cdir)
    assert cli._norm_sector_code("885100.ti") == "885100.TI"
    for bad in ("999001.SH", "885100.ti.ti", "abc"):
        with pytest.raises(AgentBridgeError) as ei:
            cli._norm_sector_code(bad)
        assert ei.value.code == "INVALID_SECTOR_CODE"

    r = cli.run_add_watch(name="小写后缀观察", sectors="半导体 885100.ti", amv="多", question="q", **rb_args, date="2026-12-26")
    assert r["sectors"] == "半导体 885100.TI" and ".TI.ti" not in r["sectors"]
    with pytest.raises(AgentBridgeError):
        cli.run_add_watch(name="非TI后缀观察", sectors="半导体 999001.SH", amv="多", question="q", **rb_args, date="2026-12-26")

    draft = tmp_path / "l1.md"
    draft.write_text(_card_md("库内缺失测试"), encoding="utf-8")
    kw = dict(name="库内缺失测试", stage="发酵·测试(1d)", logic="政策", duration="短", next_node="节点", targets="中际旭创", card_file=draft, panel_url="", **rb_args, date="2026-12-26")
    with pytest.raises(AgentBridgeError) as ei88:
        cli.run_add_active(sector="886777.TI", **kw)
    assert ei88.value.code == "SECTOR_NOT_FOUND"
    # 999xxx 自建白名单码库内暂缺放行
    r999 = cli.run_add_active(sector="999099.TI", **kw)
    assert r999["ok"] and r999["sector"] == "999099.TI"
