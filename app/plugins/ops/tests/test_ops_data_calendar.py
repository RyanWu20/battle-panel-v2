# -*- coding: utf-8 -*-
"""后台数据完整度日历：按层判定、只对不完整交易日开放补数、补数命令与串行锁。"""
from __future__ import annotations

import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core import paths as core_paths  # noqa: E402
from app.plugins.ops import data_calendar as dc  # noqa: E402
from app.plugins.ops import ops_run as plugin_ops_run  # noqa: E402
from tools import ops_runner as core_ops_run  # noqa: E402

NOW = datetime(2026, 12, 21, 22, 0, 0)  # 周一收盘后


class _Ctx:
    def __init__(self, tmp: Path, *, kline: dict, amv: list, news: dict, panic: list) -> None:
        self.tmp, self._panic = tmp, panic
        con = sqlite3.connect(tmp / "track_pool.db")
        con.execute("create table kline (ts_code text, trade_date text)")
        for d, n in kline.items():
            con.executemany("insert into kline values (?, ?)", [(f"{i:06d}.SZ", d) for i in range(n)])
        con.commit(); con.close()
        con = sqlite3.connect(tmp / "amv_board.db")
        con.execute("create table daily_total (date text, total real)")
        con.executemany("insert into daily_total values (?, 1.0)", [(f"{d[:4]}-{d[4:6]}-{d[6:]}",) for d in amv])
        con.commit(); con.close()
        con = sqlite3.connect(tmp / "news.db")
        con.execute("create table news_raw (uid text, trade_date text)")
        for d, n in news.items():
            con.executemany("insert into news_raw values (?, ?)", [(f"{d}-{i}", d) for i in range(n)])
        con.commit(); con.close()

    def db_read(self, name: str) -> sqlite3.Connection:
        if not (self.tmp / name).is_file():
            raise FileNotFoundError(name)
        return sqlite3.connect(self.tmp / name)

    def panel_json(self, name: str) -> dict:
        assert name == "panic_breadth"
        return {"series": [{"date": d} for d in self._panic]}


@pytest.fixture()
def ctx(tmp_path: Path) -> _Ctx:
    # 12-14 完整；12-15 缺 AMV 与恐慌；12-16 起行情/AMV/恐慌/快讯全缺；12-17 完整；12-18 只有行情；12-21 完整
    full = ["20261214", "20261217", "20261221"]
    return _Ctx(
        tmp_path,
        kline={"20261214": 100, "20261215": 100, "20261217": 100, "20261218": 100, "20261221": 100, "20261216": 0},
        amv=full,
        news={d: 3 for d in full + ["20261215"]},
        panic=full,
    )


def _by_date(doc: dict) -> dict:
    return {d["date"]: d for d in doc["days"]}


def test_calendar_states_per_layer(ctx: _Ctx) -> None:
    days = _by_date(dc.build_calendar(ctx, "2026-12", now=NOW))
    assert days["20261214"]["state"] == "complete"
    assert days["20261215"]["state"] == "partial" and days["20261215"]["layers"] == {"kline": True, "amv": False, "panic": False, "news": True}
    assert days["20261216"]["state"] == "missing"
    assert days["20261218"]["state"] == "partial" and days["20261218"]["layers"]["kline"] is True
    assert days["20261221"]["state"] == "complete"
    assert days["20261219"]["state"] == "rest"
    assert days["20261222"]["state"] == "future"


def test_calendar_ignores_days_before_layer_history(ctx: _Ctx) -> None:
    days = _by_date(dc.build_calendar(ctx, "2026-12", now=NOW))
    # 库里最早行情是 12-14：此前不是「缺失」，而是无历史
    assert days["20261201"]["layers"] == {"kline": None, "amv": None, "panic": None, "news": None}
    assert days["20261201"]["state"] == "none"


def test_calendar_today_before_close_is_pending_not_missing(ctx: _Ctx) -> None:
    days = _by_date(dc.build_calendar(ctx, "2026-12", now=datetime(2026, 12, 22, 10, 0)))
    assert days["20261222"]["state"] == "pending"


def test_calendar_missing_db_layer_is_not_counted(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, kline={"20261221": 50}, amv=["20261221"], news={"20261221": 1}, panic=["20261221"])
    (tmp_path / "news.db").unlink()
    day = _by_date(dc.build_calendar(ctx, "2026-12", now=NOW))["20261221"]
    assert day["layers"]["news"] is None and day["state"] == "complete"


def test_calendar_rejects_bad_month(ctx: _Ctx) -> None:
    with pytest.raises(ValueError):
        dc.build_calendar(ctx, "2026-13", now=NOW)


def test_cn_market_holidays_are_rest_not_missing(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, kline={"20260930": 100, "20261008": 100}, amv=[], news={}, panic=[])
    days = _by_date(dc.build_calendar(ctx, "2026-10", now=NOW))
    assert {d: days[d]["state"] for d in ("20261001", "20261002", "20261003", "20261005", "20261007")} == {d: "rest" for d in ("20261001", "20261002", "20261003", "20261005", "20261007")}
    assert days["20261008"]["state"] == "complete" and days["20261009"]["state"] == "missing"


def test_holiday_with_kline_data_is_treated_as_trading_day(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, kline={"20260930": 100, "20261001": 100}, amv=[], news={}, panic=[])
    assert _by_date(dc.build_calendar(ctx, "2026-10", now=NOW))["20261001"]["state"] == "complete"


def test_trade_clock_wins_unless_degraded(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, kline={"20260930": 100}, amv=[], news={}, panic=[])
    closed_8th = lambda day: day.strftime("%Y%m%d") != "20261008"  # noqa: E731
    ctx.trade_clock = SimpleNamespace(is_trading_day=closed_8th, degraded=lambda: {"active": False})
    assert _by_date(dc.build_calendar(ctx, "2026-10", now=NOW))["20261008"]["state"] == "rest"
    ctx.trade_clock = SimpleNamespace(is_trading_day=closed_8th, degraded=lambda: {"active": True})   # 降级 → 改用内置休市表
    days = _by_date(dc.build_calendar(ctx, "2026-10", now=NOW))
    assert days["20261008"]["state"] == "missing" and days["20261001"]["state"] == "rest"


def test_recent_days_are_last_five_trading_days(ctx: _Ctx) -> None:
    rec = dc.recent_days(ctx, now=NOW)
    assert [d["date"] for d in rec] == ["20261215", "20261216", "20261217", "20261218", "20261221"]
    assert [d["state"] for d in rec] == ["partial", "missing", "complete", "partial", "complete"]


def test_recent_days_cross_month_and_skip_holidays(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, kline={"20260930": 100, "20261008": 100, "20261009": 100}, amv=[], news={}, panic=[])
    rec = dc.recent_days(ctx, now=datetime(2026, 10, 9, 20, 0))
    assert [d["date"] for d in rec] == ["20260930", "20261008", "20261009"]   # 国庆休市日被跳过，只有 3 个有结论的交易日


def test_2027_sse_weekday_holidays_are_rest_not_missing(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, kline={"20261231": 100}, amv=["20261231"], news={"20261231": 3, "20270101": 8}, panic=["20261231"])
    now = datetime(2027, 1, 1, 22, 0)
    jan = _by_date(dc.build_calendar(ctx, "2027-01", now=now))
    assert jan["20270101"]["state"] == "rest"
    assert jan["20270104"]["state"] == "future"
    rec = dc.recent_days(ctx, now=now)
    assert "20270101" not in [d["date"] for d in rec]
    closed = {
        "2027-02": ("20270205", "20270208", "20270209", "20270210", "20270211", "20270212"),
        "2027-04": ("20270405",),
        "2027-05": ("20270503", "20270504", "20270505"),
        "2027-06": ("20270609",),
        "2027-09": ("20270915",),
        "2027-10": ("20271001", "20271004", "20271005", "20271006", "20271007"),
    }
    open_days = {
        "2027-02": ("20270204", "20270215"),
        "2027-04": ("20270406",),
        "2027-05": ("20270506",),
        "2027-06": ("20270610",),
        "2027-09": ("20270916",),
        "2027-10": ("20271008",),
    }
    later = datetime(2027, 12, 31, 22, 0)
    for month, days in closed.items():
        got = _by_date(dc.build_calendar(ctx, month, now=later))
        assert {d: got[d]["state"] for d in days} == {d: "rest" for d in days}
        assert all(got[d]["state"] != "rest" for d in open_days[month])


class _FakeRun:
    def __init__(self, result: dict | None = None) -> None:
        self.calls: list[list[str]] = []
        self.result = result or {"ok": True, "started": True}

    def run_data_sync(self, dates: list[str]) -> dict:
        self.calls.append(list(dates))
        return self.result

    def script_busy(self, name: str) -> bool:
        return False

    def data_sync_progress(self) -> dict:
        return {"queue": [], "current": None, "done": ["20261218"], "failed": []}

    def data_generation(self) -> dict:
        return {"seq": 0, "at": "", "reason": "", "busy": False, "refresh": {"active": False, "phase": "", "step": "", "done": [], "failed": []}}

    def start_refresh_all(self) -> dict:
        self.calls.append(["refresh_all"])
        return self.result


def _client(ctx: _Ctx, fake: _FakeRun, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    real = dc.build_calendar
    monkeypatch.setattr(dc, "build_calendar", lambda c, month="", now=None: real(c, month, now=NOW))
    router = APIRouter()
    dc.register_routes(router, ctx, fake)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app)


def test_sync_only_for_incomplete_trading_days(ctx: _Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRun()
    c = _client(ctx, fake, monkeypatch)
    assert c.post("/api/ops/data_sync", json={"date": "20261221"}).status_code == 409   # 已完整
    assert c.post("/api/ops/data_sync", json={"date": "20261219"}).status_code == 409   # 周末
    assert c.post("/api/ops/data_sync", json={"date": "20261222"}).status_code == 409   # 未来
    assert c.post("/api/ops/data_sync", json={"date": "2026-12"}).status_code == 400    # 非法
    assert c.post("/api/ops/data_sync", json={}).status_code == 400                      # 没选日期
    assert fake.calls == []
    ok = c.post("/api/ops/data_sync", json={"date": "2026-12-18"})
    assert ok.status_code == 200 and ok.json() == {"ok": True, "dates": ["20261218"], "started": True}
    assert fake.calls == [["20261218"]]
    assert len(c.get("/api/ops/data_calendar?month=2026-12").json()["recent"]) == 5
    assert c.get("/api/ops/data_calendar?month=2026-12").json()["sync"] == {
        "queue": [], "current": None, "done": ["20261218"], "failed": [], "busy": False,
        "refresh": {"active": False, "phase": "", "step": "", "done": [], "failed": []}, "generation": 0,
    }
    assert c.get("/api/ops/data_generation").json()["seq"] == 0
    started = c.post("/api/ops/refresh_all")
    assert started.status_code == 200 and started.json() == {"ok": True, "started": True} and fake.calls[-1] == ["refresh_all"]


def test_sync_multi_select_is_all_or_nothing(ctx: _Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRun()
    c = _client(ctx, fake, monkeypatch)
    res = c.post("/api/ops/data_sync", json={"dates": ["20261218", "20261215", "20261218"]})
    assert res.status_code == 200 and res.json()["dates"] == ["20261215", "20261218"] and fake.calls == [["20261215", "20261218"]]   # 排序 + 去重
    bad = c.post("/api/ops/data_sync", json={"dates": ["20261215", "20261221"]})   # 夹着一个已完整日 → 整批拒绝
    assert bad.status_code == 409 and "20261221" in bad.json()["detail"] and len(fake.calls) == 1


def test_sync_busy_is_conflict(ctx: _Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(ctx, _FakeRun({"ok": False, "reason": "busy"}), monkeypatch)
    assert c.post("/api/ops/data_sync", json={"date": "20261215"}).status_code == 409


def test_data_sync_script_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(core_paths, "WS", tmp_path)
    cmd, cwd, timeout = core_ops_run.check_script("data_sync:20261218")
    assert "daily_update.py" in cmd[1] and cmd[cmd.index("--date") + 1] == "20261218" and timeout == 1800   # 无工作区脚本 → 退回 daily_update
    plat = tmp_path / "platform/scripts/update_panel_trade_dates.py"
    plat.parent.mkdir(parents=True)
    plat.write_text("", encoding="utf-8")
    cmd, cwd, _ = core_ops_run.check_script("data_sync:20200102")
    assert cmd[1] == str(plat) and cmd[cmd.index("--steps") + 1] == "market,news,amv,panic" and cwd == str(tmp_path)
    latest = dc.latest_trade_date8(core_ops_run.datetime.now().date())
    cmd, _, _ = core_ops_run.check_script(f"data_sync:{latest}")
    assert cmd[cmd.index("--steps") + 1].endswith("sentiment,six,mainline,live")
    with pytest.raises(ValueError):
        core_ops_run.check_script("data_sync:2026-12-18")


def test_holiday_sync_of_latest_trade_date_includes_live_steps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class _Jan1(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 1, 22, 0, 0)

    monkeypatch.setattr(core_paths, "WS", tmp_path)
    monkeypatch.setattr(core_ops_run, "datetime", _Jan1)
    plat = tmp_path / "platform/scripts/update_panel_trade_dates.py"
    plat.parent.mkdir(parents=True)
    plat.write_text("", encoding="utf-8")
    latest_cmd, _, _ = core_ops_run.check_script("data_sync:20261231")
    holiday_cmd, _, _ = core_ops_run.check_script("data_sync:20261230")
    assert latest_cmd[latest_cmd.index("--steps") + 1].endswith("sentiment,six,mainline,live")
    assert holiday_cmd[holiday_cmd.index("--steps") + 1] == "market,news,amv,panic"


def test_run_data_sync_runs_dates_in_order_and_tracks_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_invoke(args, timeout_s, ctx=None):
        calls.append(list(args))
        if args[0] == "script" and args[1].endswith("20261216"):
            return {"ok": True, "result": {"ok": False, "returncode": 2}}
        return {"ok": True, "result": {"ok": True, "returncode": 0}}

    monkeypatch.setattr(plugin_ops_run, "_invoke_runner", fake_invoke)
    monkeypatch.setattr(plugin_ops_run, "_active_ctx", lambda ctx=None: None)
    monkeypatch.setattr(plugin_ops_run, "_latest_trade_date", lambda: "20990101")
    started = plugin_ops_run.run_data_sync(["20261215", "20261216", "20261217"])
    assert started == {"ok": True, "started": True, "dates": ["20261215", "20261216", "20261217"]}
    deadline = time.time() + 5
    while plugin_ops_run.script_busy("data_sync") and time.time() < deadline:
        time.sleep(0.02)
    prog = plugin_ops_run.data_sync_progress()
    assert prog["done"] == ["20261215", "20261217"] and prog["failed"] == ["20261216"] and prog["current"] is None
    assert [c[1] for c in calls if c[0] == "script"] == ["data_sync:20261215", "data_sync:20261216", "data_sync:20261217"]


def test_run_data_sync_rejects_when_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_ops_run, "_invoke_runner", lambda *a, **k: {"ok": True, "result": {"ok": True}})
    monkeypatch.setattr(plugin_ops_run, "_active_ctx", lambda ctx=None: None)
    lock = threading.Lock()
    monkeypatch.setitem(plugin_ops_run._SCRIPT_LOCKS, "data_sync", lock)
    lock.acquire()
    try:
        assert plugin_ops_run.script_busy("data_sync") is True
        assert plugin_ops_run.run_data_sync(["20261215"])["reason"] == "busy"
        assert plugin_ops_run.start_refresh_all()["reason"] == "busy"
        with pytest.raises(ValueError):
            plugin_ops_run.run_data_sync([])
    finally:
        lock.release()


def _wait_sync_idle() -> None:
    deadline = time.time() + 5
    while (plugin_ops_run.script_busy("data_sync") or plugin_ops_run.data_generation()["busy"]) and time.time() < deadline:
        time.sleep(0.02)


def test_refresh_chain_puts_daxiao_last_and_bumps_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    seq_at_call: list[int] = []

    def fake_invoke(args, timeout_s, ctx=None):
        calls.append(list(args))
        seq_at_call.append(plugin_ops_run.data_generation()["seq"])
        return {"ok": True, "result": {"ok": True}}

    monkeypatch.setattr(plugin_ops_run, "_invoke_runner", fake_invoke)
    monkeypatch.setattr(plugin_ops_run, "_active_ctx", lambda ctx=None: None)
    monkeypatch.setattr(plugin_ops_run, "_selection_session_open", lambda: False)
    before = plugin_ops_run.data_generation()["seq"]
    plugin_ops_run.run_refresh_chain(None, "manual")
    assert [c[1] for c in calls] == [
        "thermometer_refresh", "valuation_refresh", "perfect_chart_refresh", "score_refresh", "selection_refresh", "etf_snapshot_refresh", "ops_snapshot", "concept_prep_refresh", "daxiao_refresh",
    ]
    assert calls[-3][0] == "action" and calls[-2][0] == "script" and calls[-1][0] == "script"
    assert seq_at_call[-1] == before + 1
    assert plugin_ops_run.data_generation()["seq"] == before + 2
    assert plugin_ops_run.data_generation()["refresh"]["active"] is False


def test_historical_sync_notifies_pages_without_refresh_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_invoke(args, timeout_s, ctx=None):
        calls.append(list(args))
        return {"ok": True, "result": {"ok": True}}

    monkeypatch.setattr(plugin_ops_run, "_invoke_runner", fake_invoke)
    monkeypatch.setattr(plugin_ops_run, "_active_ctx", lambda ctx=None: None)
    monkeypatch.setattr(plugin_ops_run, "_latest_trade_date", lambda: "20261218")
    before = plugin_ops_run.data_generation()["seq"]
    assert plugin_ops_run.run_data_sync(["20261215"])["ok"] is True
    _wait_sync_idle()
    assert [c[1] for c in calls if c[0] == "script"] == ["data_sync:20261215"]
    assert plugin_ops_run.data_generation()["seq"] == before + 1
    assert plugin_ops_run.data_generation()["reason"] == "data_sync"


def test_latest_day_sync_runs_refresh_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_invoke(args, timeout_s, ctx=None):
        calls.append(list(args))
        return {"ok": True, "result": {"ok": True}}

    monkeypatch.setattr(plugin_ops_run, "_invoke_runner", fake_invoke)
    monkeypatch.setattr(plugin_ops_run, "_active_ctx", lambda ctx=None: None)
    monkeypatch.setattr(plugin_ops_run, "_latest_trade_date", lambda: "20261218")
    before = plugin_ops_run.data_generation()["seq"]
    assert plugin_ops_run.run_data_sync(["20261218"])["ok"] is True
    _wait_sync_idle()
    scripts = [c[1] for c in calls if c[0] in ("script", "action")]
    assert scripts[0] == "data_sync:20261218"
    assert scripts[-2:] == ["concept_prep_refresh", "daxiao_refresh"] and "thermometer_refresh" in scripts and "score_refresh" in scripts and "etf_snapshot_refresh" in scripts
    assert plugin_ops_run.data_generation()["seq"] == before + 2


def test_daxiao_refresh_command_uses_live_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(core_paths, "DATA_DIR", tmp_path / "panel_data")
    monkeypatch.setattr(core_paths, "OUT_DIR", tmp_path / "panel_data" / "panel_v2")
    cmd, cwd, timeout = core_ops_run.check_script("daxiao_refresh")
    assert cmd[1].endswith("tools/daxiao/jzz_build.py")
    assert cmd[cmd.index("--data-dir") + 1] == str(tmp_path / "panel_data")
    assert cmd[cmd.index("--out") + 1] == str(tmp_path / "panel_data" / "panel_v2" / "daxiao")
    assert cmd[cmd.index("--date") + 1] == dc.latest_trade_date8()
    assert timeout == 1800 and cwd.endswith("battle-panel-v2")


def test_refresh_chain_uses_live_selection_while_session_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_ops_run, "_selection_session_open", lambda: True)
    names = [name for _label, _kind, name, _timeout in plugin_ops_run.refresh_chain()]
    assert names[3] == "score_refresh" and names[4] == "selection_live_refresh" and names[5] == "etf_snapshot_refresh" and names[-2:] == ["concept_prep_refresh", "daxiao_refresh"]


def test_postclose_refresh_commands_use_live_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(core_paths, "DATA_DIR", tmp_path / "panel_data")
    monkeypatch.setattr(core_paths, "PANEL_DIR", tmp_path / "panel_data" / "panel")
    monkeypatch.setattr(core_paths, "OUT_DIR", tmp_path / "panel_data" / "panel_v2")
    score, _, score_timeout = core_ops_run.check_script("score_refresh")
    assert score[1].endswith("tools/stock_score_engine.py")
    assert score[score.index("--out") + 1] == str(tmp_path / "panel_data" / "panel_v2" / "score") and score_timeout == 600
    sel, _, sel_timeout = core_ops_run.check_script("selection_refresh")
    etf, _, etf_timeout = core_ops_run.check_script("etf_snapshot_refresh")
    assert sel[1].endswith("tools/selection_engine.py") and "--live" not in sel
    assert sel[sel.index("--data-dir") + 1] == str(tmp_path / "panel_data")
    assert sel[sel.index("--panel-dir") + 1] == str(tmp_path / "panel_data" / "panel") and sel_timeout == 240
    assert etf[1].endswith("tools/data_sources/build_etf_snapshot.py")
    assert etf[etf.index("--panel-dir") + 1] == str(tmp_path / "panel_data" / "panel") and etf_timeout == 300
    concept, _, concept_timeout = core_ops_run.check_script("concept_prep_refresh")
    assert concept[concept.index("--prep-only")] == "--prep-only" and "--align-all-a" in concept and concept_timeout == 120


def test_refresh_all_busy_is_conflict(ctx: _Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _client(ctx, _FakeRun({"ok": False, "reason": "busy"}), monkeypatch)
    assert c.post("/api/ops/refresh_all").status_code == 409
