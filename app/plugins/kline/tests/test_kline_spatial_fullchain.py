# -*- coding: utf-8 -*-
"""Full-chain unit & PIT anti-lookahead tests: Spatial Resonance across Selection -> K-line -> Watchlist."""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.core import paths as core_paths
from app.core import sim_clock as sc
from app.core.contract import _HOOKS, PluginContext, load_manifest
from app.plugins.kline import backend as K_BE
from app.plugins.kline import spatial_badge as K_SB
from app.plugins.watchlist import quotes as WL_Q
from app.plugins.watchlist import store as WL_S
from app.shared.spatial_resonance_pit import (
    evaluate_top30_spatial_decision,
    summarize_spatial_micro_badge,
)
from tools.data_sources.build_inst_holdings import SCHEMA_SQL
from tools.selection_spatial import enrich_selection_snapshot_doc

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
HOST_JS = HERE.parent / "frontend" / "v2" / "host.js"
CHATTER_RE = re.compile(r"(?:GO-\d|VETO-\d|\bG[1-4](?:_SINGLE)?\b|\+\d+(?:\.\d+)?分)")


def _node_bin() -> str | None:
    if exe := shutil.which("node"):
        return exe
    for cand in (r"C:\Program Files\nodejs\node.exe", "/usr/local/bin/node", "/usr/bin/node"):
        if Path(cand).exists():
            return cand
    return None


def _sp_stub(**kw: Any) -> Dict[str, Any]:
    base = {
        "group": "G2", "regime": "BOX_RANGE", "pair_state": "BOX_OSCILLATION", "direction": "neutral",
        "hit_box_lower": False, "hit_chan_lower": False, "hit_boll_lower": False,
        "hit_ma_fast": False, "hit_ma_slow": False, "hit_chip": False, "hit_chip_pure": False,
        "hit_skel_static": False, "g4_reason": "", "chip_peak": 20.35, "atr14": 0.55,
        "close_t": 20.5, "lower_rail": 20.10, "lower_outer": 19.80,
    }
    base.update(kw)
    return base


def test_ssot_micro_badge_labels_zero_chatter_and_host_js_redline() -> None:
    cases = [
        (_sp_stub(group="G3", hit_box_lower=True, hit_skel_static=True, hit_chip=True), ["B1"], "whitehorse", "震", "★白马双共振", "up"),
        (_sp_stub(group="G3", hit_box_lower=True, hit_skel_static=True, hit_chip=True), ["B1"], "dividend", "震", "★红利双共振", "up"),
        (_sp_stub(group="G1_SINGLE", regime="SLOPE_CHANNEL", hit_chan_lower=True, hit_skel_static=True), ["B2"], "hotmoney", "多", "★通道底起爆", "up"),
        (_sp_stub(group="G1_SINGLE", hit_chip=True, hit_chip_pure=True), ["B2"], "hotmoney", "多", "★筹码峰起爆", "up"),
        (_sp_stub(group="G1_SINGLE", hit_chip=True, hit_chip_pure=True), ["B2"], "growth", "多", "★成长筹码峰", "accent"),
        (_sp_stub(group="G3", hit_box_lower=True, hit_skel_static=True, hit_chip=True), ["砖形图"], "hotmoney", "震", "★双轨筹码托底", "accent"),
        (_sp_stub(group="G2"), ["B2"], "hotmoney", "多", "半空追高禁", "warn"),
        (_sp_stub(group="G4", g4_reason="rail_breakdown"), ["B1"], "whitehorse", "震", "破轨压制禁", "warn"),
    ]
    for sp, strats, pool, st3, exp_lbl, exp_tone in cases:
        dec = {**evaluate_top30_spatial_decision(sp, eligible_strats=strats, style_pool=pool, state3=st3), **sp}
        mb = summarize_spatial_micro_badge(dec)
        assert mb is not None and mb["active"] is True
        assert mb["label"] == exp_lbl
        assert mb["tone"] == exp_tone
        assert CHATTER_RE.search(mb["tip"]) is None, f"Developer chatter leaked in tip: {mb['tip']}"

    neutral_dec = evaluate_top30_spatial_decision(_sp_stub(group="G2"), eligible_strats=["B1"], style_pool="whitehorse", state3="震")
    assert summarize_spatial_micro_badge(neutral_dec) is None

    # Redline: kline/frontend/v2/host.js (598L) must remain untouched and <= 600 lines
    host_src = HOST_JS.read_text(encoding="utf-8")
    assert len(host_src.splitlines()) == 598
    assert "spatial" not in host_src.lower()


def test_selection_post_enrich_and_kline_watchlist_pit_fullchain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    n = 147
    dates8: List[str] = []
    cur = dt.date(2025, 5, 1)
    while len(dates8) < n:
        if cur.weekday() < 5:
            dates8.append(cur.strftime("%Y%m%d"))
        cur += dt.timedelta(days=1)
    early_d8, sig_d8 = dates8[90], dates8[-1]
    sig_dash = f"{sig_d8[:4]}-{sig_d8[4:6]}-{sig_d8[6:]}"

    def _wh_box_chip_seq() -> List[Tuple[str, float, float, float, float, float]]:
        out: List[Tuple[str, float, float, float, float, float]] = []
        for i, d8 in enumerate(dates8):
            ph = math.sin(((i + 3) * 2.0 * math.pi) / 14.0)
            c = round(20.0 + 1.05 * ph, 3)
            v = 3.5e7 if c <= 19.3 else 6.0e6
            out.append((d8, round(c - 0.05 * ph, 3), round(c + 0.25, 3), round(c - 0.25, 3), c, v))
        return out

    def _midair_b2_seq() -> List[Tuple[str, float, float, float, float, float]]:
        out: List[Tuple[str, float, float, float, float, float]] = []
        p = 14.0
        for i, d8 in enumerate(dates8):
            if i < n - 45:
                p = 14.0 + (0.14 if i % 2 == 0 else -0.13)
                out.append((d8, p - 0.05, p + 0.09, p - 0.09, p, 3.0e7))
            elif i < n - 9:
                p = round(p * 1.015, 4)
                out.append((d8, p * 0.990, p * 1.006, p * 0.988, p, 1.2e7))
            elif i < n - 1:
                p = round(p * 0.993, 4)
                out.append((d8, p * 1.003, p * 1.008, p * 0.997, p, 5.5e6))
            else:
                op, cl = round(p * 1.001, 4), round(p * 1.052, 4)
                out.append((d8, op, round(cl * 1.002, 4), round(op * 0.998, 4), cl, 1.6e7))
        return out

    data_dir = tmp_path / "data"
    panel_dir = data_dir / "panel"
    state_dir = tmp_path / "panel_v2"
    panel_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "_cache").mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(data_dir / "track_pool.db")) as con:
        con.executescript(
            "CREATE TABLE kline (ts_code TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, vol REAL, amount REAL);"
            "CREATE TABLE factor (ts_code TEXT, trade_date TEXT, qfq_scale REAL, qfq_offset REAL, PRIMARY KEY(ts_code, trade_date));"
            "CREATE TABLE float_anchor (ts_code TEXT PRIMARY KEY, float_shares REAL);"
            "CREATE TABLE corp_action (ts_code TEXT, event_date INTEGER, m REAL, c REAL, PRIMARY KEY(ts_code, event_date));"
            + SCHEMA_SQL
        )
        wh_seq, b2_seq = _wh_box_chip_seq(), _midair_b2_seq()
        for ts, seq in (("600001.SH", wh_seq), ("300002.SZ", b2_seq), ("600003.SH", wh_seq), ("000001.SZ", wh_seq)):
            con.executemany("INSERT INTO kline VALUES(?,?,?,?,?,?,?,?)", [(ts, d8, o, h, l, c, v, c * v) for (d8, o, h, l, c, v) in seq])
            con.executemany("INSERT INTO factor VALUES(?,?,1.0,0.0)", [(ts, d8) for (d8, *_r) in seq])
            con.execute("INSERT INTO float_anchor VALUES(?, ?)", (ts, 200000000.0 if ts == "300002.SZ" else 600000000.0))
        con.executemany(
            "INSERT INTO inst_holding_pit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                ("600001.SH", "20250630", "20250715", "20250720", 0, 6e8, 1.5e8, 0, 0, 25.0, 5.0, 88.0, 18.5, 14.0, 15.0, 9e8, 8e8, 5e9, 25.0),
                ("300002.SZ", "20250630", "20250715", "20250720", 0, 6e8, 6.0e6, 0, 0, 1.0, 0.0, 12.0, 6.0, 5.0, 4.0, -1e8, 5e7, 1e9, 0.0),
                ("600003.SH", "20250630", "20250715", "20250720", 0, 6e8, 1.8e8, 0, 0, 30.0, 0.0, 92.0, 12.0, 32.0, 38.0, 5e8, 6e8, 4e9, 10.0),
                ("000001.SZ", "20250630", "20250715", "20250720", 0, 6e8, 1.2e8, 0, 0, 20.0, 18.0, 65.0, 9.0, 8.0, 9.0, 7e8, 6e8, 6e9, 55.0),
                # Same-day announcement on sig_d8 must stay invisible under strict `< sig_d8` rule
                ("300002.SZ", "20250930", sig_d8, sig_d8, 0, 6e8, 3.0e8, 0, 0, 50.0, 10.0, 99.0, 26.0, 15.0, 18.0, 12e8, 10e8, 5e9, 30.0),
            ],
        )
        con.commit()

    for db_name, ddl in (
        ("amv_board.db", "CREATE TABLE daily_total(date TEXT, amv REAL); CREATE TABLE stock_amv(stock TEXT, date TEXT, amv REAL); CREATE TABLE stock_state(stock TEXT, date TEXT, alive REAL); CREATE TABLE stock_flow(stock_code TEXT, date TEXT, main_flow REAL); CREATE TABLE sector_meta(code TEXT, level TEXT, name TEXT); CREATE TABLE sector_daily(level TEXT, code TEXT, date TEXT, amv REAL); CREATE TABLE board_flow(board_code TEXT, date TEXT, pct REAL);"),
        ("ths_board.db", "CREATE TABLE board(code TEXT, name TEXT, sw_level INT); CREATE TABLE board_member(board_code TEXT, stock TEXT);"),
        ("ths_index.db", "CREATE TABLE dummy(id INT);"),
        ("buy_signal.db", "CREATE TABLE stock_signal(stock TEXT PRIMARY KEY, daily_sigs TEXT, weekly_sigs TEXT); CREATE TABLE etf_signal(etf TEXT PRIMARY KEY, daily_sigs TEXT);"),
    ):
        with sqlite3.connect(str(data_dir / db_name)) as c2:
            c2.executescript(ddl)
            if db_name == "buy_signal.db":
                c2.executemany("INSERT INTO stock_signal VALUES(?,?,?)", [("600001.SH", "B1_Y", ""), ("300002.SZ", "B2", "")])
            c2.commit()

    (data_dir / "stock_names.json").write_text(json.dumps({"600001.SH": "白马真龙", "300002.SZ": "游资悬空", "000001.SZ": "中性观察"}, ensure_ascii=False), encoding="utf-8")
    (panel_dir / "amv_regime_latest.json").write_text(json.dumps({"state": "多", "asof": sig_dash}, ensure_ascii=False), encoding="utf-8")
    (panel_dir / "amv_mainline_latest.json").write_text("{}", encoding="utf-8")
    (panel_dir / "risk_badges_latest.json").write_text("{}", encoding="utf-8")
    (panel_dir / "watchlist_quotes.json").write_text("{}", encoding="utf-8")
    (panel_dir / "focus_levels.json").write_text("{}", encoding="utf-8")
    (panel_dir / "watchlist.json").write_text(
        json.dumps({
            "groups": [{"id": "stock_default", "name": "自选", "kind": "stock", "order": 1}],
            "items": [
                {"kind": "stock", "code": "600001.SH", "name": "白马真龙", "group": "stock_default", "groups": ["stock_default"], "order": 1, "added_at": sig_dash},
                {"kind": "stock", "code": "300002.SZ", "name": "游资悬空", "group": "stock_default", "groups": ["stock_default"], "order": 2, "added_at": sig_dash},
                {"kind": "stock", "code": "000001.SZ", "name": "中性观察", "group": "stock_default", "groups": ["stock_default"], "order": 3, "added_at": sig_dash},
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    # 1. Test P0 post-enrichment on raw selection_snapshot_builder document
    snap_doc: Dict[str, Any] = {
        "asof": {"signal_date": sig_dash},
        "groups": [
            {
                "key": "精选Top30", "count": 2,
                "top30_meta": {"weights": "4d_continuous_v1", "state": "多"},
                "rows": [
                    {"code": "300002.SZ", "name": "游资悬空", "top30_score": 88.0, "top30_rank": 1, "top30_strats": ["B2"], "badges": [{"label": "B2", "cls": "b2", "desc": "B2"}]},
                    {"code": "600001.SH", "name": "白马真龙", "top30_score": 83.0, "top30_rank": 2, "top30_strats": ["B1"], "badges": [{"label": "B1·阳强", "cls": "y", "desc": "B1"}]},
                ],
            },
            {"key": "B1", "count": 1, "rows": [{"code": "600001.SH", "name": "白马真龙", "zg_tier": 1, "zg_buy_hint": "可执行", "badges": [{"label": "B1·阳强", "cls": "y", "desc": "B1"}]}]},
            {"key": "B2", "count": 1, "rows": [{"code": "300002.SZ", "name": "游资悬空", "zg_tier": 1, "zg_buy_hint": "可执行", "badges": [{"label": "B2", "cls": "b2", "desc": "B2"}]}]},
        ],
    }
    enrich_selection_snapshot_doc(snap_doc, data_dir=data_dir, panel_dir=panel_dir)
    raw_json = json.dumps(snap_doc, ensure_ascii=False, allow_nan=False)
    (panel_dir / "selection_latest.json").write_text(raw_json, encoding="utf-8")

    t30 = snap_doc["groups"][0]
    assert t30["top30_meta"]["weights"] == "4d_continuous_v2_spatial"
    assert t30["top30_meta"]["spatial_vetoed_count"] == 1
    assert [r["code"] for r in t30["rows"]] == ["600001.SH"]
    assert t30["rows"][0]["spatial_resonance"]["bonus"] >= 3.0
    assert snap_doc["groups"][2]["rows"][0]["zg_tier"] == 2

    # 2. Test P1 K-line /spatial/{ts_code} & /skeleton/{ts_code} + SimReplay PIT clamping
    monkeypatch.setattr(core_paths, "db_path", lambda name: data_dir / name)
    monkeypatch.setattr(core_paths, "panel_path", lambda name: panel_dir / f"{name}.json")
    monkeypatch.setattr(core_paths, "json_path", lambda name: data_dir / f"{name}.json")
    monkeypatch.setattr(core_paths, "misc_writable", lambda name: state_dir / f"{name}.json")
    monkeypatch.setattr(core_paths, "OUT_DIR", state_dir)
    K_SB.clear_spatial_badge_cache()
    k_manifest = load_manifest(ROOT / "app" / "plugins" / "kline")
    k_ctx = PluginContext(k_manifest)
    prev_hooks = dict(_HOOKS)
    try:
        app = FastAPI()
        app.include_router(K_BE.register(k_ctx), prefix="/api/p/kline")
        client = TestClient(app)

        r_boost = client.get("/api/p/kline/spatial/600001.SH").json()
        assert r_boost["ok"] is True and r_boost["source"] == "selection_snapshot"
        assert r_boost["spatial_badge"]["active"] is True and r_boost["spatial_badge"]["label"].startswith("★白马")
        assert CHATTER_RE.search(r_boost["spatial_badge"]["tip"]) is None

        r_veto = client.get("/api/p/kline/spatial/300002.SZ").json()
        assert r_veto["spatial_badge"]["active"] is True and r_veto["spatial_badge"]["label"] == "半空追高禁"

        # 2b. Verify 1:1 DB fallback parity (without selection_latest.json) matches cross-sectional V1.7 style_pool & verdict
        (panel_dir / "selection_latest.json").unlink()
        K_SB.clear_spatial_badge_cache()
        r_db_boost = K_SB.build_spatial_badge(k_ctx, "600001.SH", asof=sig_d8, strats_hint=["B1"])
        r_db_veto = K_SB.build_spatial_badge(k_ctx, "300002.SZ", asof=sig_d8, strats_hint=["B2"])
        assert r_db_boost["source"] == "track_pool_pit"
        assert r_db_boost["spatial_resonance"]["style_pool"] == t30["rows"][0]["spatial_resonance"]["style_pool"]
        assert r_db_boost["spatial_badge"] == r_boost["spatial_badge"]
        assert r_db_veto["source"] == "track_pool_pit"
        assert r_db_veto["spatial_badge"] == r_veto["spatial_badge"]
        (panel_dir / "selection_latest.json").write_text(raw_json, encoding="utf-8")
        K_SB.clear_spatial_badge_cache()

        r_neutral = client.get("/api/p/kline/spatial/000001.SZ").json()
        assert r_neutral["spatial_badge"] is None

        r_skel = client.get(f"/api/p/kline/skeleton/600001.SH?period=d&asof={early_d8}").json()
        assert r_skel["ok"] is True and r_skel["asof"].replace("-", "") <= early_d8
        assert "spatial_badge" in r_skel and "spatial_resonance" in r_skel

        # SimReplay at early_d8 must bypass selection_latest.json (sig_d8) and never leak future VETO-1 on sig_d8
        monkeypatch.setattr(sc, "is_replay", lambda: True)
        monkeypatch.setattr(sc, "get_sim_context", lambda: SimpleNamespace(is_replay=True, as_of_date=early_d8, daily_watermark=early_d8, session_id="s1", reveal_stage="postclose"))
        K_SB.clear_spatial_badge_cache()
        r_sim = client.get(f"/api/p/kline/spatial/300002.SZ?asof={sig_d8}").json()
        assert r_sim["sim_replay"] is True
        assert r_sim["source"] != "selection_snapshot"
        assert r_sim["asof"].replace("-", "") <= early_d8

        # 3. Test P2 Watchlist consuming kline.spatial_badges hook cleanly
        monkeypatch.setattr(sc, "is_replay", lambda: False)
        K_SB.clear_spatial_badge_cache()
        WL_Q._store._CACHE.clear()
        wl_manifest = load_manifest(ROOT / "app" / "plugins" / "watchlist")
        wl_ctx = PluginContext(wl_manifest)
        wl_payload = WL_Q._build_watchlist(wl_ctx)
        by_code = {it["code"]: it for it in wl_payload["items"] if it["kind"] == "stock"}

        assert by_code["600001.SH"]["spatial_badge"]["label"].startswith("★白马")
        assert by_code["300002.SZ"]["spatial_badge"]["label"] == "半空追高禁"
        assert all(b["label"] != "半空追高禁" for b in by_code["300002.SZ"]["badges"])
        assert "spatial_badge" not in by_code["000001.SZ"]
    finally:
        _HOOKS.clear()
        _HOOKS.update(prev_hooks)
        K_SB.clear_spatial_badge_cache()
        WL_Q._store._CACHE.clear()


def test_kline_topbar_and_watchlist_card_micro_badge_node_runtime() -> None:
    node = _node_bin()
    if not node:
        pytest.skip("node binary unavailable")

    script = r"""
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith('/web/')) return nextResolve(pathToFileURL(path.resolve('./app' + specifier)).href, context);
    return nextResolve(specifier, context);
  },
});
const { createKlineStore } = await import('./app/plugins/kline/frontend/v2/store.js?v=0.9.80');
const { createDataCache } = await import('./app/plugins/kline/frontend/v2/data_cache.js?v=0.9.80');
const { createHostChrome } = await import('./app/plugins/kline/frontend/v2/host_chrome.js?v=0.9.80');
const { createHostAddons } = await import('./app/plugins/kline/frontend/v2/host_addons.js?v=0.9.80');
const { stockCardHtml, listTableHtml, summaryBarHtml } = await import('./app/plugins/watchlist/frontend/render.js');
const { hitBadges, zgTags, hintTip } = await import('./app/plugins/selection/frontend/cells.js');
const { stockCardHtml: selStockCardHtml } = await import('./app/plugins/selection/frontend/cards.js');

// Minimal DOM for createHostChrome + createHostAddons
class Cls { constructor(e) { this.e = e; this.s = new Set(); } add(...x) { x.forEach((v) => v && this.s.add(v)); } remove(...x) { x.forEach((v) => this.s.delete(v)); } toggle(v, f) { const on = f !== undefined ? !!f : !this.s.has(v); if (on) this.s.add(v); else this.s.delete(v); return on; } contains(v) { return this.s.has(v); } }
class El {
  constructor(tag, doc) { this.tagName = tag.toUpperCase(); this.ownerDocument = doc; this.children = []; this.dataset = {}; this.attributes = {}; this.style = { setProperty() {} }; this.classList = new Cls(this); this.hidden = false; this.textContent = ''; this.title = ''; this._html = ''; }
  set className(v) { this._cn = String(v || ''); this.classList.s = new Set(this._cn.split(/\s+/).filter(Boolean)); }
  get className() { return [...this.classList.s].join(' '); }
  set innerHTML(h) {
    this._html = String(h || ''); this.children = [];
    const re = /<(div|header|aside|section|button|span|input|canvas|i)\b([^>]*)>/gi; let m;
    while ((m = re.exec(this._html)) !== null) {
      const c = new El(m[1], this.ownerDocument), ar = /([a-zA-Z0-9_-]+)(?:="([^"]*)")?/g; let am;
      while ((am = ar.exec(m[2] || '')) !== null) {
        const k = am[1], v = am[2] ?? '';
        if (k === 'class') c.className = v; else if (k === 'hidden') c.hidden = true;
        else if (k.startsWith('data-')) { c.dataset[k.slice(5).replace(/-([a-z])/g, (_, x) => x.toUpperCase())] = v; c.attributes[k] = v; }
        else c.attributes[k] = v;
      }
      c.parentNode = this; this.children.push(c);
    }
  }
  get innerHTML() { return this._html; }
  appendChild(c) { if (!c) return c; c.parentNode = this; this.children.push(c); return c; }
  insertBefore(c) { return this.appendChild(c); }
  append(...ns) { ns.forEach((n) => n && typeof n === 'object' && this.appendChild(n)); }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentNode = null; }
  setAttribute(k, v) { this.attributes[k] = String(v); if (k.startsWith('data-')) this.dataset[k.slice(5).replace(/-([a-z])/g, (_, x) => x.toUpperCase())] = String(v); }
  removeAttribute(k) { delete this.attributes[k]; if (k.startsWith('data-')) delete this.dataset[k.slice(5).replace(/-([a-z])/g, (_, x) => x.toUpperCase())]; }
  addEventListener() {} removeEventListener() {} contains() { return false; }
  _match(p) {
    const am = p.match(/\[([a-zA-Z0-9_-]+)(?:="([^"]*)")?\]/);
    if (am && (this.attributes[am[1]] === undefined || (am[2] !== undefined && this.attributes[am[1]] !== am[2]))) return false;
    const cm = [...p.matchAll(/\.([a-zA-Z0-9_-]+)/g)].map((x) => x[1]);
    if (cm.length && !cm.every((c) => this.classList.contains(c))) return false;
    const tm = p.match(/^([a-zA-Z0-9]+)/);
    if (tm && this.tagName !== tm[1].toUpperCase()) return false;
    return !!(am || cm.length || tm);
  }
  querySelectorAll(sel) { const out = [], walk = (n) => { for (const c of n.children) { if (sel.split(',').some((s) => c._match(s.trim()))) out.push(c); walk(c); } }; walk(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
const win = { addEventListener() {}, removeEventListener() {}, requestAnimationFrame: (fn) => setTimeout(fn, 0) };
const doc = { defaultView: win, createElement: (t) => new El(t, doc), getElementById: () => null, addEventListener() {}, removeEventListener() {} };
doc.head = new El('head', doc); doc.body = new El('body', doc);

const spatialCalls = [];
const dc = createDataCache(async (url) => {
  if (String(url).includes('/api/p/kline/spatial/')) {
    spatialCalls.push(String(url));
    if (url.includes('600001.SH')) {
      const hist = url.includes('asof=20261215');
      return { ok: true, json: async () => ({ ok: true, spatial_badge: hist ? null : { active: true, kind: 'boost', tone: 'up', label: '★白马双共振', tip: '机构白马池命中骨架下沿与筹码峰共振 · 下沿 19.45 / 筹码峰 19.60' } }) };
    }
    if (url.includes('300002.SZ')) {
      return { ok: true, json: async () => ({ ok: true, spatial_badge: { active: true, kind: 'veto', tone: 'warn', label: '半空追高禁', tip: '高换手游资股处于中空悬空带触发 B2 追高' } }) };
    }
    return { ok: true, json: async () => ({ ok: true, spatial_badge: null }) };
  }
  return { ok: true, json: async () => ({ ok: true, items: [], events: [], alerts: [] }) };
}, { isTrading: () => false });

const store = createKlineStore({ storage: { getItem: () => null, setItem: () => {} }, remoteSync: false });
const chrome = createHostChrome(store, dc, { doc });
const addons = createHostAddons({ store, chrome, candleChart: { getLcHandle: () => ({ bars: [] }) }, overlays: {}, dataCache: dc });
const tick = () => new Promise((r) => setTimeout(r, 15));

// 1. Open boosted stock -> renders single topbar micro-badge with data-tone="up"
store.openStock({ code: '600001.SH', name: '白马真龙', period: 'd' });
await tick();
assert.equal(chrome.els.metaBadge.hidden, false);
assert.equal(chrome.els.metaBadge.textContent, '★白马双共振');
assert.equal(chrome.els.metaBadge.dataset.tone, 'up');
assert.ok(chrome.els.metaBadge.title.includes('筹码峰'));

// 2. Historical intradayDate -> causal ?asof=20261215 clears badge when inactive on that date
store.set({ intradayDate: '20261215' });
await tick();
assert.ok(spatialCalls.some((u) => u.includes('600001.SH?asof=20261215')));
assert.equal(chrome.els.metaBadge.hidden, true);

// 3. Switch to vetoed stock -> renders data-tone="warn"
store.switchStock('300002.SZ', '游资悬空');
await tick();
assert.equal(chrome.els.metaBadge.hidden, false);
assert.equal(chrome.els.metaBadge.textContent, '半空追高禁');
assert.equal(chrome.els.metaBadge.dataset.tone, 'warn');

// 4. Blind mask hides spatial badge, while still honoring custom Dojo headerMeta.badge
chrome.setBlindMask(true, { name: '盲测标的', code: '', badge: '双盲 · 加载中' });
addons.setBlindMask(true);
assert.equal(chrome.els.metaBadge.hidden, false);
assert.equal(chrome.els.metaBadge.textContent, '双盲 · 加载中');
assert.equal(chrome.els.metaBadge.dataset.tone, undefined);

chrome.setBlindMask(true, { name: '盲测标的', code: '' });
assert.equal(chrome.els.metaBadge.hidden, true);

chrome.setBlindMask(false, null);
addons.setBlindMask(false);
await tick();
assert.equal(chrome.els.metaBadge.hidden, false);
assert.equal(chrome.els.metaBadge.textContent, '半空追高禁');

// 5. Switch to neutral stock -> silently hidden
store.switchStock('000001.SZ', '平安银行');
await tick();
assert.equal(chrome.els.metaBadge.hidden, true);
assert.equal(chrome.els.metaBadge.textContent, '');
addons.destroy();
chrome.destroy();

// 6. Watchlist card & list micro-badge rendering + muteBuy down-weighting + summaryBarHtml buy-count isolation
const S = { group: '__all__', mode: 'eod', filter: '', q: '', sort: { key: 'order', dir: 'asc' }, levels: { '600826.SH': { level_type: 'YELLOW', price: 12.5, distance_pct: -3.2, effective: false } }, eod: new Map(), live: new Map(), data: { groups: [] } };
const itBoost = { code: '600001.SH', name: '白马真龙', groups: [], quote: { price: 20.1, change_pct: 1.5 }, badges: [{ label: 'B1', desc: 'B1转强' }], spatial_badge: { active: true, kind: 'boost', tone: 'up', label: '★白马双共振', tip: '骨架与筹码峰双共振' } };
const itMutedBoost = { code: '600826.SH', name: '破线白马', groups: [], quote: { price: 12.1, change_pct: -2.1 }, badges: [{ label: 'B1', desc: 'B1转强' }], spatial_badge: { active: true, kind: 'boost', tone: 'accent', label: '★红利筹码峰', tip: '筹码主峰托底' } };
const itVeto = { code: '605338.SH', name: '破轨样本', groups: [], quote: { price: 15.2, change_pct: -1.2 }, badges: [], spatial_badge: { active: true, kind: 'veto', tone: 'warn', label: '破轨压制禁', tip: '空头压制带破外轨' } };
const itNeutral = { code: '000001.SZ', name: '平安银行', groups: [], quote: { price: 11.2, change_pct: 0.2 }, badges: [] };

const cardBoost = stockCardHtml(S, itBoost);
assert.ok(cardBoost.includes('wl-bd is-sp is-sp-up') && cardBoost.includes('★白马双共振'));
const rowMuted = listTableHtml(S, [itMutedBoost], false);
assert.ok(rowMuted.includes('wl-bd is-sp is-muted') && rowMuted.includes('空间共振信号已降权'));
const cardVeto = stockCardHtml({ ...S, levels: { '605338.SH': { level_type: 'YELLOW', price: 16, distance_pct: -5, effective: false } } }, itVeto);
assert.ok(cardVeto.includes('wl-bd is-sp is-sp-veto') && !cardVeto.includes('is-sp-veto is-muted'), 'veto warning must remain legible even when level is broken');
const cardNeutral = stockCardHtml(S, itNeutral);
assert.ok(!cardNeutral.includes('is-sp'));
const sumHtml = summaryBarHtml(S, [itBoost, itVeto, itNeutral], false);
assert.ok(sumHtml.includes('买点 <b>1</b>'), `veto item without buy badges must not inflate 买点 count: ${sumHtml}`);

// 7. Selection frontend zero-chatter check on hitBadges, zgTags, hintTip & stockCardHtml
const chatterRe = /(?:GO-\d|VETO-\d|\bG[1-4](?:_SINGLE)?\b|\+\d+(?:\.\d+)?分|精选Top30)/;
const selRowBoost = { code: '600001.SH', code6: '600001', name: '白马真龙', zg_tier: 1, zg_buy_hint: '可执行', badges: [{ label: '★白马双共振', cls: 'r', desc: 'GO-2：白马双共振（骨架下沿×120日筹码主峰同踩，+6分）' }], spatial_resonance: { vetoed: false, bonus: 6.0, group: 'G3', badges: [{ label: '★白马双共振' }] } };
const selRowVeto = { code: '300002.SZ', code6: '300002', name: '游资悬空', zg_tier: 2, zg_buy_hint: '【降级观察】VETO-1：游资弹性池 B2 处于 G2 半空悬空追高，移出精选Top30降为观察 ｜ 原提示', badges: [{ label: '半空追高禁', cls: 'w', desc: 'VETO-1：游资弹性池 B2 处于 G2 半空悬空追高' }], spatial_resonance: { vetoed: true, veto_badge: '半空追高禁', veto_reason: 'VETO-1：游资弹性池 B2 处于 G2 半空悬空追高（命中 G4 负共振陷阱），移出精选Top30降为观察', group: 'G2' } };
const selS = { group: '精选Top30', poolSet: new Set(), livePct: {}, score: { state: 'none' }, hints: { state: 'none' }, stratScores: {} };
for (const piece of [hitBadges(selRowBoost), hitBadges(selRowVeto), zgTags(selRowVeto), hintTip(selRowBoost, selS), hintTip(selRowVeto, selS), selStockCardHtml(selRowBoost, selS, () => false), selStockCardHtml(selRowVeto, selS, () => false)]) {
  assert.equal(chatterRe.test(piece), false, `Selection UI leaked developer chatter: ${piece}`);
}
console.log('SPATIAL_FULLCHAIN_NODE_OK');
""".strip()

    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    assert "SPATIAL_FULLCHAIN_NODE_OK" in (proc.stdout or "")
