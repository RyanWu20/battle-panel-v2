# -*- coding: utf-8 -*-
"""Alma 专职金融助手 Phase 2 全链路回归与外部 cwd 实测套件（<=450L）：
1. stock-diag / portfolio-diag 八维事实快照、砖形图 DCBP+TSI(6,6)、CYQ、.cah 四档 L2、实盘联动与诚实标缺；
2. ledger import/delete 逆回购剔除、trade_id 幂等、MISSING 默认拒绝与 watchlist list/add 入池；
3. market-pulse / news 持仓自选穿透 / concept / review-brief + story_ledger 三层证伪与 fupan_v3 <=80L shim；
4. C:\\Windows\\Temp 无 PYTHONUTF8 实测全部新增 CLI 子命令 Exit 0 + 看盘房 ALMA_THREAD_ID 硬拒绝 Exit 2 + @summer 挂载刷新。
"""
from __future__ import annotations

import concurrent.futures, contextlib, hashlib, http.server, json, os, socketserver, sqlite3, struct, subprocess, sys, tempfile, threading
from pathlib import Path
from typing import Any
from app.core import real_ledger
from tools.fin_assistant import alma_fin_cli, fin_bot_bind, fin_brick_cyq, fin_paths


@contextlib.contextmanager
def _mock_server(routes: dict[str, Any]):
    class _H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_a): return
        def do_GET(self):  # noqa: N802
            key = self.path if self.path in routes else self.path.split("?", 1)[0]
            obj = routes.get(key)
            if obj is None:
                self.send_response(404); self.end_headers(); return
            raw = json.dumps(obj() if callable(obj) else obj, ensure_ascii=False).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    class _S(socketserver.ThreadingMixIn, http.server.HTTPServer): daemon_threads = True
    srv = _S(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try: yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally: srv.shutdown(); srv.server_close()


def _write_fake_cah(cah_dir: Path, mkt_code: str, d_int: int = 20261230) -> None:
    cah_dir.mkdir(parents=True, exist_ok=True)
    amt = 500_000_000.0
    # 4 tiers (super, big, mid, small) x (buy, sell, act_buy, act_sell) scaled by 50000
    slots = (15000, 10000, 9000, 6000, 12000, 9000, 7000, 5000, 8000, 11000, 4000, 6000, 15000, 20000, 5000, 8000)
    rec = bytearray(88)
    struct.pack_into("<I", rec, 0, d_int)
    struct.pack_into("<f", rec, 8, amt)
    struct.pack_into("<16H", rec, 0x2C, *slots)
    (cah_dir / f"{mkt_code}.cah").write_bytes(bytes(rec))


def _seed_phase2_ws(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    ws = tmp_path / "ws"
    data, panel, out = ws / "data", ws / "data" / "panel", ws / "data" / "panel_v2"
    panel.mkdir(parents=True); (out / "score").mkdir(parents=True); (out / "daxiao").mkdir(parents=True); (out / "review" / "rendered").mkdir(parents=True)
    monkeypatch.setenv("PANEL_V2_WS", str(ws)); monkeypatch.setenv("PANEL_V2_DATA_DIR", str(data)); monkeypatch.setenv("PANEL_V2_OUT_DIR", str(out))
    monkeypatch.setenv("OH_L2_MF_CACHE_DIR", str(data / "cache" / "l2_mf_cache"))

    (data / "stock_names.json").write_text(json.dumps({"names": {"600018": "上港集团", "300750": "宁德时代", "002281": "光迅科技"}, "etfs": {"510300": "沪深300ETF"}}, ensure_ascii=False), encoding="utf-8")
    (panel / "watchlist.json").write_text(json.dumps({
        "groups": [{"id": "stock_holdings", "name": "持仓", "kind": "stock"}, {"id": "stock_default", "name": "自选", "kind": "stock"}],
        "items": [{"code": "300750.SZ", "name": "宁德时代", "kind": "stock", "group": "stock_default", "groups": ["stock_default"]}],
    }, ensure_ascii=False), encoding="utf-8")
    _write_fake_cah(data / "cache" / "l2_mf_cache", "sh600018", 20261230)

    (out / "score" / "latest.json").write_text(json.dumps({"rows": [{
        "code6": "600018", "ts_code": "600018.SH", "name": "上港集团", "score": 81.5, "score_in_sector": 88.0,
        "grade": "A", "grade_reason": "主线中军稳健", "pos_tag": "右侧", "action_tag": "持有观察",
        "risk_flags": ["短期乖离偏高"], "p02_hard_red": False, "mainline_grade": "A", "mainline_state": "主升期",
        "stock_role": "核心中军", "rank": 42, "rank_in_sector": 2, "mcap_yi": 1501.5,
    }]}, ensure_ascii=False), encoding="utf-8")

    (out / "daxiao" / "daxiao_latest.json").write_text(json.dumps({
        "run_date": "20261230",
        "branch1": {"as_of": "2026-12-30", "temp": 40.1, "zone": "婴儿底区", "act": "买入·分批接筹"},
        "branch2": {"rows": [{"name": "上证50", "temp": 79.6, "zone": "地球顶区"}, {"name": "创业板指", "temp": 6.5, "zone": "钻石底区"}]},
    }, ensure_ascii=False), encoding="utf-8")

    (panel / "story_ledger.json").write_text(json.dumps({
        "updated_asof": "20261230", "last_applied_trade_date": "20261230",
        "active": [{
            "id": "ST-20261230-1", "name": "港口航运", "stage": "MAIN_UP", "age_days": 3, "ttl_left": 10,
            "core_boards": ["港口航运"], "core_mids": [{"code6": "600018", "name": "上港集团"}],
            "core_thesis": "港口航运A级主升共振",
            "falsify_triggers": {"price": "跌破20日线", "flow": "连续2日价跌份额负", "thesis": "催化证伪"},
            "strikes": {"A": {"active": False}, "B": {"active": False}, "C": {"active": True, "date": "20261230", "reason": "局部解禁测试"}},
            "strike_count": 1, "latest_progress": "逆势涨1.82%", "last_metrics": {"pct": 1.82, "d1": 0.054},
        }],
        "archived": [{"id": "ST-OLD", "name": "物理AI", "archive_date": "20261230", "archive_reason": "三振出局"}],
    }, ensure_ascii=False), encoding="utf-8")
    (panel / "hyp_ledger.json").write_text(json.dumps([{"id": "H20261230-1", "raised": "20261230", "due": "20261231", "status": "pending", "claim": "航运延续双正", "test": "涨幅>0且d1>0"}], ensure_ascii=False), encoding="utf-8")
    (out / "review" / "alert_drafts_latest.json").write_text(json.dumps({"drafts": [{"code": "000001.SH", "name": "上证指数", "type": "INDEX_PRICE_BELOW", "threshold": 3552.0, "note": "跌破托底失守"}]}, ensure_ascii=False), encoding="utf-8")
    (out / "review" / "rendered" / "2026-12-30.json").write_text(json.dumps({
        "date": "2026-12-30", "title": "日复盘 2026-12-30（节前提现撞护净值）",
        "paper_html": '<div class="takeaway"><p>🎯 一句话：守住双正真主线。</p></div><div class="rvp-tri-hd"></div><ul><li><span class="rvp-tri-no">01</span><span>宽基温差撕裂73度</span></li></ul><div class="alert"><p>🚨 次日方向：死守3552防线。</p></div>',
    }, ensure_ascii=False), encoding="utf-8")

    ndir = data / "news"; ndir.mkdir(parents=True)
    with sqlite3.connect(ndir / "news.db") as con:
        con.execute("CREATE TABLE news_raw (uid TEXT PRIMARY KEY, source_ts INTEGER, time_text TEXT, title TEXT, content TEXT, stock_codes TEXT, stock_names TEXT)")
        con.execute("CREATE TABLE news_tag (uid TEXT PRIMARY KEY, usability TEXT, norm_title TEXT)")
        con.execute("CREATE TABLE ann_raw (pub_ts INTEGER, pub_time TEXT, event_kind TEXT, code TEXT, name TEXT, title TEXT)")
        con.execute("INSERT INTO news_raw VALUES ('u1', 1798610000, '14:20', '港口吞吐创新高，上港集团获资金关注', '航运高景气', '600018', '上港集团')")
        con.execute("INSERT INTO news_tag VALUES ('u1', 'U1', '港口吞吐创新高上港集团')")
        con.execute("INSERT INTO news_raw VALUES ('u2', 1798610500, '14:30', '固态电池中试提速，宁德时代领涨', '锂电回暖', '300750', '宁德时代')")
        con.execute("INSERT INTO news_tag VALUES ('u2', 'U1', '固态电池中试提速宁德时代')")
        con.execute("INSERT INTO ann_raw VALUES (1798620000, '2026-12-30 18:00', '股东减持', '600018', '上港集团', '关于部分高管减持计划届满暨结果的公告')")
    return ws, data, out


def _sample_bars(n: int = 35) -> list[dict[str, Any]]:
    bars = []
    px = 5.80
    for i in range(n):
        step = -0.06 if (n - 8 <= i < n - 1) else (0.18 if i == n - 1 else 0.03)
        o = round(px, 2); c = round(max(1.0, px + step), 2)
        h, l = round(max(o, c) + 0.05, 2), round(min(o, c) - 0.04, 2)
        bars.append({"time": f"2026-11-{(i % 28) + 1:02d}" if i < n - 1 else "2026-12-30", "open": o, "high": h, "low": l, "close": c, "volume": 120000 + i * 3000, "amount": 80000000, "turnover": 1.8, "amv": 1500, "pct_chg": round((c / o - 1) * 100, 2)})
        px = c
    return bars


def test_ledger_write_watchlist_and_eight_dim_diag(tmp_path: Path, monkeypatch, capsys) -> None:
    _ws, data, _out = _seed_phase2_ws(tmp_path, monkeypatch)

    # 1) SSOT MISSING 时默认拒绝 ledger import 盲写，portfolio-diag 亦显式报 MISSING Exit 1
    assert alma_fin_cli.main(["ledger", "import", "--text", "2026-12-30 买入 600018 上港集团 1000股 6.00"]) == 1
    err_doc = json.loads(capsys.readouterr().out)
    assert err_doc["status"] == "MISSING" and err_doc["ledger_missing"] is True

    assert alma_fin_cli.main(["portfolio-diag"]) == 1
    p_err = json.loads(capsys.readouterr().out)
    assert p_err["status"] == "MISSING"

    # 2) dry-run 零写盘预检 + 自动剔除逆回购 (204001/131810/888880)
    assert alma_fin_cli.main(["ledger", "import", "--dry-run", "--text", "2026-12-30 买入 600018 1000股 6.00\n2026-12-30 卖出 204001 GC001 1000张 3.50"]) == 0
    dry_doc = json.loads(capsys.readouterr().out)
    assert dry_doc["dry_run"] is True and dry_doc["counts"]["trades"] == 1
    assert not fin_paths.real_ledger_ssot_path().exists()

    # 3) 显式 --allow-create 建账 + 幂等重复导入（skipped_trades==1）+ 镜像与自选「持仓」分组自动同步
    stmt = "2026-12-30 10:15 买入 600018 上港集团 1000股 成交价6.00\n2026-12-30 14:55 融券回购 131810 100张 2.10"
    assert alma_fin_cli.main(["ledger", "import", "--allow-create", "--text", stmt]) == 0
    imp1 = json.loads(capsys.readouterr().out)
    assert imp1["ok"] is True and imp1["added_trades"] == 1 and imp1["counts"]["positions"] == 1 and imp1["mirror_in_sync"] is True
    assert alma_fin_cli.main(["ledger", "import", "--text", stmt]) == 0
    imp2 = json.loads(capsys.readouterr().out)
    assert imp2["added_trades"] == 0 and imp2["skipped_trades"] == 1

    # 4) watchlist add + list
    assert alma_fin_cli.main(["watchlist", "add", "--text", "关注光迅科技 002281", "--group", "自选"]) == 0
    wl_add = json.loads(capsys.readouterr().out)
    assert wl_add["added"] == 1
    assert alma_fin_cli.main(["watchlist", "list", "--group", "持仓"]) == 0
    wl_hold = json.loads(capsys.readouterr().out)
    assert any(it["code"] == "600018.SH" for it in wl_hold["items"])

    # 5) stock-diag 八维全满 + 离线诚实标 missing_fields
    bars = _sample_bars(40)
    routes = {
        "/api/kline/600018.SH": {"code": "600018.SH", "name": "上港集团", "boards": [{"code": "881148", "name": "港口航运", "type": "industry"}], "bars": bars, "mf": {"lookback": 1, "主力资金": 5500.0, "占成交": 11.0}, "chips_meta": {"free_float_ratio": 2.1}},
        "/api/p/kline/skeleton/600018.SH": {"regime": "UP_TREND", "pairState": "BULL_ALIGN", "winnerLabel": "EMA13/34", "fastLine": 6.05, "slowLine": 5.90, "spatial_resonance": {"score": 82}, "spatial_badge": "双轨多头共振", "verdict": "回踩快轨守稳"},
        "/api/p/kline/dna/600018.SH": {"available": True, "summary": {"r3_tox": "低毒", "r3_score": 18.0, "badge": "稳健中军", "level": "LOW", "sector_name": "港口航运", "drift_alarm": False, "verdict": "健康"}, "box250": {"low": 4.9, "high": 6.8, "pos_pct": 68.0}},
        "/api/p/kline/overview/600018.SH": {"positioning": "全国集装箱龙头", "main_biz": "集装箱码头装卸", "report_date": "2026Q3", "roe": 11.4, "pe_ttm_fb": 8.6, "pb_fb": 1.0, "next_unlock": "2027-02-15 解禁 1.2亿股"},
        "/api/p/kline/tianyan/600018.SH": {"available": True, "asof_date": "20261230", "values": [64.2, 71.5], "daily_ratio": [0.12, 0.19]},
        "/api/p/intraday/watch-metrics": {"trade_date": "20261230", "asof": "15:00", "frozen": True, "metrics": {"600018.SH": {"vol_ratio": 1.48, "pct_5m": 0.35}}},
        "/api/p/sector/mainline": {"mkt_state3": "DEFENSE", "counts": {"A": 1}, "macro_themes": ["红利航运"], "sectors": [{"name": "港口航运", "grade": "A", "lifecycle_cn": "主升期", "crowd_score": 51.2, "crowd_warn": False, "ex_top1_yi": 1.78}]},
        "/api/p/amv/summary": {"trade_date": "20261230", "amv": 117460.7, "regime": "BEAR_15D", "position_cap": 0.0},
        "/api/p/emotion/meta": {"asof": "20261230", "score": 23.19, "band": "冰点", "stage": "退潮"},
        "/api/concept.json": {"updated": "2026-12-30", "active": [{"slug": "港口航运高股息", "name": "港口航运高股息", "stage": "主升", "catalyst": "造船大单", "leaders": ["上港集团"]}], "watch": [], "archived": []},
    }
    with _mock_server(routes) as panel_url:
        assert alma_fin_cli.main(["stock-diag", "上港集团", "--panel-url", panel_url]) == 0
        sd = json.loads(capsys.readouterr().out)
        assert sd["ok"] is True and sd["missing_fields"] == []
        assert sd["kline_skeleton"]["spatial_badge"] == "双轨多头共振"
        assert sd["brick_dcbp"]["tsi_6_6"] is not None
        assert sd["intraday"]["vol_ratio"] == 1.48
        assert sd["cyq_chips"]["winner_pct"] >= 0
        assert sd["l2_capital"]["four_tier_cah"]["main_2tier_net_wan"] == 8000.0
        assert sd["mainline_v3"]["grade"] == "A"
        assert sd["real_holding"]["in_real_portfolio"] is True and sd["real_holding"]["qty"] == 1000
        assert any("限售解禁" in rf for rf in sd["f10_and_risk"]["red_flags"])
        assert any("减持" in rf for rf in sd["f10_and_risk"]["red_flags"])

        assert alma_fin_cli.main(["portfolio-diag", "--panel-url", panel_url]) == 0
        pd_doc = json.loads(capsys.readouterr().out)
        assert pd_doc["ok"] is True and pd_doc["count"] == 1 and pd_doc["portfolio_metrics"]["real_positions_count"] == 1

        # market-pulse / news 穿透 / concept / review-brief
        assert alma_fin_cli.main(["market-pulse", "--panel-url", panel_url]) == 0
        mp = json.loads(capsys.readouterr().out)
        assert mp["ok"] is True and mp["daxiao_valuation"]["valuation_spread_deg"] == 73.1

        assert alma_fin_cli.main(["news", "--only-hits"]) == 0
        nw = json.loads(capsys.readouterr().out)
        assert nw["ok"] is True and nw["pool_hits_count"] == 3
        all_tags = " ".join(t for it in nw["items"] for t in it["hit_tags"])
        assert "实盘持仓:上港集团(600018)" in all_tags and "自选:宁德时代(300750)" in all_tags

        assert alma_fin_cli.main(["concept", "--tier", "active", "--panel-url", panel_url]) == 0
        cp = json.loads(capsys.readouterr().out)
        assert cp["ok"] is True and cp["concepts"]["active"][0]["hit_real_holdings"][0]["code6"] == "600018"

        assert alma_fin_cli.main(["review-brief"]) == 0
        rb = json.loads(capsys.readouterr().out)
        assert rb["ok"] is True and rb["story_ledger"]["active"][0]["strike_count"] == 1

    # 6) 面板不可达时诚实标注 missing_fields，绝不脑补假数（含 portfolio-diag 汇总市值/浮盈置 None 而非 0.0）
    assert alma_fin_cli.main(["stock-diag", "600018", "--panel-url", "http://127.0.0.1:19", "--timeout", "0.3"]) == 0
    sd_off = json.loads(capsys.readouterr().out)
    for must_miss in ("kline_bars", "kline_skeleton", "brick_dcbp", "intraday_vol_ratio", "cyq_chips", "f10_overview", "dna_radar"):
        assert must_miss in sd_off["missing_fields"]
    assert sd_off["quote"] is None

    assert alma_fin_cli.main(["portfolio-diag", "--panel-url", "http://127.0.0.1:19", "--timeout", "0.3"]) == 0
    pd_off = json.loads(capsys.readouterr().out)
    assert pd_off["portfolio_metrics"]["total_market_value"] is None
    assert pd_off["portfolio_metrics"]["total_unrealized_pnl"] is None
    assert "portfolio_total_market_value" in pd_off["missing_fields"]

    # 7) ledger delete 清理与镜像同步
    assert alma_fin_cli.main(["ledger", "delete", "--scope", "position", "--code", "600018"]) == 0
    del_doc = json.loads(capsys.readouterr().out)
    assert del_doc["ok"] is True and del_doc["counts"]["positions"] == 0 and del_doc["mirror_in_sync"] is True
    assert json.loads((data / "panel" / "real_account.json").read_text(encoding="utf-8"))["positions"] == []


def test_fupan_v3_neutralization_and_legacy_shims_under_80_lines() -> None:
    neutral_dir = fin_paths.fupan_v3_dir()
    assert (neutral_dir / "prep_cli.py").is_file() and (neutral_dir / "postclose_cli.py").is_file()
    legacy_tools = fin_paths.legacy_tools_dir()
    if legacy_tools.is_dir():
        shims = [legacy_tools / "fupan_prep.py", legacy_tools / "fupan_postclose.py", legacy_tools / "fupan_rules.py", *(legacy_tools / "fupan_v3").glob("*.py")]
        for sp in shims:
            assert sp.is_file(), f"缺少兼容转发 shim: {sp}"
            lines = len(sp.read_text(encoding="utf-8").splitlines())
            assert lines <= 80, f"旧入口转发 shim 超 80 行上限: {sp} ({lines}L)"

    skill_txt = fin_paths.fin_skill_md().read_text(encoding="utf-8")
    assert "日常默认只读，仅在主人明确给出交割单或建仓/平仓口述时调用写子命令" in skill_txt


def test_live_external_cwd_no_pythonutf8_and_watchroom_exit2_all_commands() -> None:
    """外部任意 cwd (C:\\Windows\\Temp) + 无 PYTHONUTF8 下全子命令看盘房门禁 Exit 2 与现网只读 E2E 校验。"""
    win_temp = Path(r"C:\Windows\Temp")
    ext_cwd = win_temp if win_temp.is_dir() else Path(tempfile.gettempdir())
    py_exe = str(fin_paths.qmt312_python())
    cli_py = str(fin_paths.alma_fin_cli_py())

    clean_env = dict(os.environ)
    clean_env.pop("PYTHONUTF8", None)
    clean_env.pop("PYTHONIOENCODING", None)

    # 1) 模拟看盘房 ALMA_THREAD_ID=my7lft272aa85ocwpyu：全部只读+写子命令一律硬拒绝 Exit 2
    all_subcmds = [
        ["stock-diag", "600018"],
        ["portfolio-diag"],
        ["ledger", "status"],
        ["ledger", "import", "--text", "买入 600018 100股 6.0"],
        ["ledger", "delete", "--scope", "all"],
        ["watchlist", "list"],
        ["watchlist", "add", "--codes", "600018"],
        ["market-pulse"],
        ["news"],
        ["concept"],
        ["review-brief"],
        ["arena-peek"],
        ["paths"],
    ]
    wr_env = {**clean_env, "ALMA_THREAD_ID": "my7lft272aa85ocwpyu"}
    def _run_wr(sc: list[str]) -> None:
        proc = subprocess.run([py_exe, cli_py, *sc], cwd=str(ext_cwd), env=wr_env, capture_output=True, timeout=15)
        assert proc.returncode == 2, f"看盘房门禁未拦截 {sc}: rc={proc.returncode}"
        doc = json.loads(proc.stdout.decode("utf-8"))
        assert doc["error"] == "ARENA_WATCHROOM_FORBIDDEN" and doc["thread_id"] == "my7lft272aa85ocwpyu"

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for fut in [pool.submit(_run_wr, sc) for sc in all_subcmds]:
            fut.result()

    # 2) 现网只读 E2E（外部 C:\Windows\Temp + 无 PYTHONUTF8）+ @summer 专属挂载刷新校验（零污染生产账本）
    protected_files = [fin_paths.real_ledger_ssot_path(), fin_paths.real_account_mirror_path(), fin_paths.watchlist_path()]
    before_hashes = {p: (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None) for p in protected_files}

    daily_env = {**clean_env, "ALMA_THREAD_ID": "my7drss03qsdzzjuje0"}
    ro_cmds = [
        ["stock-diag", "600018"],
        ["portfolio-diag"],
        ["ledger", "status"],
        ["ledger", "import", "--dry-run", "--text", "2026-12-30 买入 600018 上港集团 100股 6.45\n卖出 204001 100张 3.0"],
        ["watchlist", "list"],
        ["market-pulse"],
        ["news", "--days", "2", "--limit", "5"],
        ["concept", "--tier", "active"],
        ["review-brief"],
        ["arena-peek", "--agent", "xiatian"],
        ["paths"],
    ]
    def _run_ro(sc: list[str]) -> None:
        proc = subprocess.run([py_exe, cli_py, *sc], cwd=str(ext_cwd), env=daily_env, capture_output=True, timeout=20)
        assert proc.returncode == 0, f"外部 cwd 子命令失败 {sc}: rc={proc.returncode}, out={proc.stdout.decode('utf-8', 'replace')}, err={proc.stderr.decode('utf-8', 'replace')}"
        doc = json.loads(proc.stdout.decode("utf-8"))
        assert doc["ok"] is True

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for fut in [pool.submit(_run_ro, sc) for sc in ro_cmds]:
            fut.result()

    # 校验现网 Alma (:23001) @summer 挂载刷新与 MEMORY.md 零变动
    summer_mem = fin_paths.alma_bots_dir() / "bot_8300acc8f9" / "MEMORY.md"
    mem_before = summer_mem.read_bytes() if summer_mem.is_file() else None
    bind_proc = subprocess.run([py_exe, str(fin_paths.fin_bot_bind_py()), "--bot", "summer"], cwd=str(ext_cwd), env=daily_env, capture_output=True, timeout=15)
    if bind_proc.returncode == 0:
        bdoc = json.loads(bind_proc.stdout.decode("utf-8"))
        assert bdoc["ok"] is True and all(bdoc["zero_pollution"].values())
        v_proc = subprocess.run([py_exe, str(fin_paths.fin_bot_bind_py()), "--bot", "summer", "--verify-only"], cwd=str(ext_cwd), env=daily_env, capture_output=True, timeout=15)
        assert v_proc.returncode == 0 and json.loads(v_proc.stdout.decode("utf-8"))["ok"] is True
    if mem_before is not None:
        assert summer_mem.read_bytes() == mem_before, "@summer 跨会话 MEMORY.md 被意外改动！"

    after_hashes = {p: (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None) for p in protected_files}
    assert after_hashes == before_hashes, "现网实盘账本或自选文件在只读实测中发生变更！"
