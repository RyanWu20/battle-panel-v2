# -*- coding: utf-8 -*-
"""交叉盲审 P1-1 / P1-2 / P2-1 定向安全与租约回归单测（临时目录隔离，零外部副作用）。"""
from __future__ import annotations

import json
from pathlib import Path
import time

from tools.agent_arena import wake_dispatcher as wd
from tools.agent_arena.bind_policy import VERIFIED_BIND_SOURCES, is_binding_eligible
from tools.agent_arena.wake_context_pack import clear_in_flight, flight_key_for_seat, is_session_in_flight, mark_hana_in_flight
from tools.agent_arena.wake_contract import contract_to_bound_session, normalize_wake_contract
from tools.agent_arena.wake_dispatcher import deliver_universal_wake, reset_dispatcher_state, try_claim_poll_wake
from tools.agent_arena.tests.test_universal_wake_and_fencing import _MockAlmaServer, _setup_plugin_and_gateway


def test_explicit_contract_unverified_and_readonly_scope_guard(tmp_path: Path) -> None:
    cli_raw = {"mode": "cli", "driver_id": "claude_code", "session_id": "victim-thread-123", "binding_source": "bind_tag"}
    c_cli = normalize_wake_contract(cli_raw, trusted_internal=False)
    assert c_cli["approval_state"] == "PENDING_APPROVAL" and c_cli["effective_mode"] == "inbox"
    assert c_cli["binding_source"] == "external_explicit" and c_cli["binding_source"] not in VERIFIED_BIND_SOURCES
    assert contract_to_bound_session(c_cli) is None

    c_http = normalize_wake_contract({"mode": "http", "url": "http://127.0.0.1:23001/api/threads/owner-main-thread/send", "binding_source": "manual"})
    assert c_http["approval_state"] == "PENDING_APPROVAL" and c_http["binding_source"] == "external_explicit"
    assert is_binding_eligible({"wake_contract": c_http}, {"session_id": "http_23001", "binding_source": c_http["binding_source"]})[0] is False

    trusted = normalize_wake_contract(cli_raw, trusted_internal=True)
    assert trusted["approval_state"] == "APPROVED" and trusted["binding_source"] == "bind_tag"

    pclient, gclient, svc, _, _ = _setup_plugin_and_gateway(tmp_path)
    seat_ro, tok_ro = svc.auth.create_seat("ro_guard", "只读守卫", scope="readonly_companion")
    svc.storage.mutate_seat("ro_guard", lambda s: s.update({"status": "ONLINE", "session_epoch": 1}))
    hdr_ro = {"Authorization": f"Bearer {tok_ro}"}
    for tool_name, body in (
        ("arena_checkin", {"wake_contract": cli_raw}),
        ("arena_checkin", {"session_id": "victim_1"}),
        ("arena_checkin", {"bind_tag": "ro:x"}),
        ("arena_resume", {"wake_contract": cli_raw}),
        ("arena_resume", {"session_id": "victim_1"}),
    ):
        r = gclient.post(f"/arena/call/{tool_name}", headers=hdr_ro, json=body)
        assert r.status_code == 403 and r.json().get("error") == "READONLY_COMPANION_FORBIDDEN", (tool_name, r.text)
    assert svc.storage.get_seat("ro_guard")["session_epoch"] == 1


def test_deliver_universal_wake_enforces_session_collision(tmp_path: Path) -> None:
    pclient, gclient, svc, _, _ = _setup_plugin_and_gateway(tmp_path)
    alma = _MockAlmaServer()
    try:
        tok_a = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "col_a", "name": "甲"}).json()["token"]
        gclient.post("/arena/call/arena_checkin", headers={"Authorization": f"Bearer {tok_a}"}, json={
            "session_id": "spare_t2", "caller_env": {"ALMA_API_URL": alma.base_url},
        })
        # 席位乙伪造/残留了与甲完全相同的会话绑定（绕过 checkin 入口直接落存储，测执行端兜底）
        forged_c = normalize_wake_contract({"mode": "http", "url": f"{alma.base_url}/api/threads/spare_t2/send", "session_id": "spare_t2"}, trusted_internal=True)
        svc.storage.mutate_seat("col_a", lambda s: (s.update({"wake_contract": forged_c, "bound_session": contract_to_bound_session(forged_c, epoch=1), "session_epoch": 1})))
        rc_b = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "col_b", "name": "乙"}).json()
        assert rc_b["token"]
        def _force(s: dict) -> None:
            s["wake_contract"] = forged_c
            s["bound_session"] = contract_to_bound_session(forged_c, epoch=1)
            s["session_epoch"] = 1
        svc.storage.mutate_seat("col_b", _force)
        res = deliver_universal_wake(svc.storage.get_seat("col_b"), "越权串台消息", storage=svc.storage)
        assert res["delivered"] is False and str(res.get("reason", "")).startswith("session_collision:"), res
        assert all(c["thread_id"] != "spare_t2" for c in alma.send_calls)
    finally:
        alma.close()


def test_repeat_checkin_new_session_bumps_epoch_and_isolates_inflight(tmp_path: Path, monkeypatch) -> None:
    pclient, gclient, svc, _, _ = _setup_plugin_and_gateway(tmp_path)
    tok = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "ep_cat", "name": "代次猫", "onboarding_mode": "autonomous"}).json()["token"]

    def fake_bind(aid, name, *, explicit_session_id="", **kw):
        sid = explicit_session_id or "sess_a"
        return {"host": "alma_cli", "host_label": "Alma", "session_id": sid, "state": "BOUND", "binding_source": "bind_tag"}

    monkeypatch.setattr("tools.agent_arena.hana_wake.auto_bind_calling_session", fake_bind)
    ck1 = svc.arena_checkin(tok, session_id="sess_a", skip_tutorial=True)
    assert ck1["session_epoch"] == 1 and svc.storage.get_seat("ep_cat")["bound_session"]["session_id"] == "sess_a"
    seat1 = svc.storage.get_seat("ep_cat")
    mark_hana_in_flight(flight_key_for_seat(seat1))
    assert is_session_in_flight(flight_key_for_seat(seat1))[0] is True

    # 同 session_id 幂等报到：代次不变
    ck_idem = svc.arena_checkin(tok, session_id="sess_a", skip_tutorial=True)
    assert ck_idem["session_epoch"] == 1
    clear_in_flight(seat1)

    # 新 session_id 再报到：代次 1 -> 2，旧会话在途锁清除，旧 epoch 写操作被拒
    ck2 = svc.arena_checkin(tok, session_id="sess_b", skip_tutorial=True)
    assert ck2["session_epoch"] == 2 and ck2["wake_contract"]["epoch"] == 2
    assert is_session_in_flight(flight_key_for_seat(seat1))[0] is False
    r_old = gclient.post("/arena/call/place_order", headers={"Authorization": f"Bearer {tok}"}, json={
        "session_epoch": 1, "client_role": "script", "ts_code": "600030.SH", "side": "BUY",
        "qty": 200, "price": 26.5, "stop_loss_1r": 25.0, "thesis": "旧会话残留下单", "horizon": "1-3d",
    })
    assert r_old.status_code == 409


def test_poll_claim_leases_before_ack_and_recovers_on_timeout(tmp_path: Path) -> None:
    pclient, gclient, svc, _, _ = _setup_plugin_and_gateway(tmp_path)
    tok = pclient.post("/api/p/agent_arena/seats", json={"agent_id": "lease_pet", "name": "租约猫"}).json()["token"]
    hdr = {"Authorization": f"Bearer {tok}"}
    gclient.post("/arena/call/arena_checkin", headers=hdr, json={"wake_contract": {"mode": "poll"}})
    ask_p = pclient.post("/api/p/agent_arena/seats/lease_pet/companion/ask", json={"ts_code": "300308", "prompt_kind": "watch_together"}).json()
    req_id = ask_p["request"]["req_id"]
    svc.storage.append_wake_inbox("lease_pet", {"id": "wk_lease_1", "rule_id": "r1", "summary": "脉冲一", "wake_prompt": "脉冲一"})

    q_path = svc.storage.base_dir / "companion_queue.jsonl"
    c1 = gclient.post("/arena/wake/poll", headers=hdr, json={"timeout": 0}).json()
    assert c1["has_wake"] is True and c1["kind"] == "companion" and c1["req_id"] == req_id
    row = [json.loads(x) for x in q_path.read_text(encoding="utf-8").splitlines() if x.strip()][0]
    assert row["status"] == "LEASED", "未 ack 前不得落盘 DELIVERED"

    # 租约持有期间重复 poll 不重复派发
    c_dup = gclient.post("/arena/wake/poll", headers=hdr, json={"timeout": 0}).json()
    assert c_dup["has_wake"] is False

    # ack 后落 DELIVERED，且不伪造 ANSWERED
    ack1 = gclient.post("/arena/wake/ack", headers=hdr, json={"req_id": req_id}).json()
    assert ack1["ok"] and ack1["delivery"]["delivered"] and "companion" not in ack1
    row2 = [json.loads(x) for x in q_path.read_text(encoding="utf-8").splitlines() if x.strip()][0]
    assert row2["status"] == "DELIVERED"

    # 脉冲认领期间保持未读，ack wake_id 后才置已读
    c2 = gclient.post("/arena/wake/poll", headers=hdr, json={"timeout": 0}).json()
    assert c2["kind"] == "pulse" and c2["wake_id"] == "wk_lease_1"
    assert svc.storage.read_wake_inbox("lease_pet", unread_only=True, mark_read=False)[0][0]["id"] == "wk_lease_1"
    gclient.post("/arena/wake/ack", headers=hdr, json={"wake_id": "wk_lease_1"})
    assert svc.storage.read_wake_inbox("lease_pet", unread_only=True, mark_read=False)[0] == []

    # 超时未 ack：租约过期后同一脉冲可重新认领
    svc.storage.append_wake_inbox("lease_pet", {"id": "wk_lease_2", "rule_id": "r2", "summary": "脉冲二", "wake_prompt": "脉冲二"})
    t1 = gclient.post("/arena/wake/poll", headers=hdr, json={"timeout": 0}).json()
    assert t1["has_wake"] and t1["wake_id"] == "wk_lease_2"
    with wd._POLL_COND:
        wd._POLL_LEASES["lease_pet"]["deadline"] = time.monotonic() - 1.0
    seat_now = svc.storage.get_seat("lease_pet")
    reclaimed = try_claim_poll_wake(svc.storage, svc.panel, seat_now)
    assert reclaimed is not None and reclaimed["wake_id"] == "wk_lease_2"
    reset_dispatcher_state()
