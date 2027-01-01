# -*- coding: utf-8 -*-
"""app/plugins/agent_arena/random_dungeon.py · 一键分层随机副本抽样、120日预热与防连抽开考引擎（零 import tools.*）。"""
from __future__ import annotations

import contextlib
import math
import random
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.contract import atomic_write_json_file, exclusive_lock
from app.shared.plugin_kit import load_sibling_module

try:
    import pyarrow.parquet as _pq
except Exception:  # pragma: no cover
    _pq = None

_STORE = load_sibling_module(__file__, __package__ or "", "agent_arena", "store")
_CAMP = load_sibling_module(__file__, __package__ or "", "agent_arena", "campaigns")
_SPEC = load_sibling_module(__file__, __package__ or "", "agent_arena", "spectate")
_COMP = load_sibling_module(__file__, __package__ or "", "agent_arena", "companion")

MIN_WARMUP_TRADING_DAYS = 120
RECENT_ANTI_REPEAT_K = 10
IDEMPOTENCY_TTL_SEC = 45.0

REGIME_META: dict[str, dict[str, str]] = {
    "tailwind_rally": {"label": "顺风主升", "tone": "up", "icon": "🔥"},
    "range_rotation": {"label": "震荡轮动", "tone": "accent", "icon": "🌊"},
    "headwind_drop": {"label": "急跌逆风", "tone": "down", "icon": "⛈️"},
    "ice_recovery": {"label": "冰点修复", "tone": "warn", "icon": "❄️"},
}
VALID_REGIME_FILTERS: tuple[str, ...] = ("random", "tailwind_rally", "range_rotation", "headwind_drop", "ice_recovery")

_PARQUET_RANGE_CACHE: dict[str, tuple[float, int, str, str]] = {}
_LAUNCH_IDEMP_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_LAUNCH_LOCK = threading.Lock()


def _d8(raw: Any) -> str:
    s = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return s[:8] if len(s) >= 8 else ""


def _fmt_d8(d8: str) -> str:
    return f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}" if len(d8) == 8 and d8.isdigit() else str(d8 or "")


def _sf(v: Any) -> float | None:
    if v is None or isinstance(v, bool) or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def classify_regime_metrics(ret_pct: float, mdd_pct: float, pre5_ret_pct: float) -> str:
    """按窗口累计收益 R、窗口内最大回撤 MDD（负值%）与前5日涨跌 R_pre5 归入四桶行情体制。"""
    if ret_pct <= -3.0 or mdd_pct <= -4.0:
        return "headwind_drop"
    if pre5_ret_pct <= -4.0 and ret_pct >= 1.5:
        return "ice_recovery"
    if ret_pct >= 2.5 and mdd_pct >= -2.5:
        return "tailwind_rally"
    return "range_rotation"


def compute_window_regime(closes: list[float], start_idx: int, length: int) -> dict[str, Any]:
    """基于日线基准收盘序列计算 [start_idx .. start_idx+length-1] 的 R / MDD / R_pre5 与体制标签。"""
    n = len(closes)
    if start_idx <= 0 or start_idx + length > n:
        return {"regime_tag": "range_rotation", "regime_label": "震荡轮动", "ret_pct": 0.0, "mdd_pct": 0.0, "pre5_ret_pct": 0.0}
    base_px = float(closes[start_idx - 1])
    end_px = float(closes[start_idx + length - 1])
    ret_pct = ((end_px / base_px - 1.0) * 100.0) if base_px > 0 else 0.0

    path = [base_px, *[float(x) for x in closes[start_idx : start_idx + length]]]
    peak = path[0] if path and path[0] > 0 else 1.0
    worst_dd = 0.0
    for px in path[1:]:
        if px > peak:
            peak = px
        elif peak > 0:
            dd = (px / peak - 1.0) * 100.0
            if dd < worst_dd:
                worst_dd = dd

    pre5_base_idx = max(0, start_idx - 6)
    pre5_base = float(closes[pre5_base_idx])
    pre5_ret = ((base_px / pre5_base - 1.0) * 100.0) if (start_idx >= 2 and pre5_base > 0) else 0.0

    tag = classify_regime_metrics(ret_pct, worst_dd, pre5_ret)
    return {
        "regime_tag": tag,
        "regime_label": REGIME_META[tag]["label"],
        "ret_pct": round(ret_pct, 2),
        "mdd_pct": round(worst_dd, 2),
        "pre5_ret_pct": round(pre5_ret, 2),
    }


def _probe_minute_bounds(ctx: Any) -> tuple[str, str] | None:
    """探测本地 tdx_5m / tdx_1m 分钟库可用区间（带 300s 内存缓存），确保抽中日期具备分钟线。"""
    if ctx is None or not hasattr(ctx, "parquet_dir") or _pq is None:
        return None
    now = time.time()
    for name in ("tdx_5m", "tdx_1m"):
        with contextlib.suppress(Exception):
            pdir = ctx.parquet_dir(name)
            files = sorted(pdir.glob("*.parquet"))
            if not files:
                continue
            ckey = str(pdir)
            hit = _PARQUET_RANGE_CACHE.get(ckey)
            if hit and (now - hit[0]) < 300.0 and hit[1] == len(files):
                if hit[2] and hit[3]:
                    return hit[2], hit[3]
                continue
            mins: list[str] = []
            maxs: list[str] = []
            probe_files = [pdir / fn for fn in ("000001.SH.parquet", "000001.SZ.parquet", "600519.SH.parquet") if (pdir / fn).is_file()]
            for idx in sorted({0, len(files) // 4, len(files) // 2, (3 * len(files)) // 4, len(files) - 1}):
                if files[idx] not in probe_files:
                    probe_files.append(files[idx])
            for pf in probe_files:
                with contextlib.suppress(Exception):
                    tbl = _pq.read_table(pf, columns=["trade_date"])
                    if tbl.num_rows > 0:
                        d0 = _d8(tbl.column("trade_date")[0].as_py())
                        d1 = _d8(tbl.column("trade_date")[-1].as_py())
                        if d0:
                            mins.append(d0)
                        if d1:
                            maxs.append(d1)
            lo = min(mins) if mins else ""
            hi = max(maxs) if maxs else ""
            _PARQUET_RANGE_CACHE[ckey] = (now, len(files), lo, hi)
            if lo and hi and lo <= hi:
                return lo, hi
    return None


def load_sealed_benchmark_calendar(
    ctx: Any, *, today_d8: str = "", minute_bounds: tuple[str, str] | None | bool = True,
) -> tuple[list[str], list[float], tuple[str, str] | None]:
    """读取本地已收盘封板权威交易日序列与大盘基准收盘价（剔除 >= today_d8 未封板日期）。"""
    cutoff_today = _d8(today_d8) or _STORE.today8()
    by_date: dict[str, float] = {}

    if ctx is not None and hasattr(ctx, "db_read"):
        for bench_code in ("000001.SH", "880008.SH"):
            if by_date:
                break
            with contextlib.suppress(Exception):
                conn = ctx.db_read("track_pool.db")
                try:
                    rows = conn.execute(
                        "SELECT trade_date, close FROM kline WHERE ts_code = ? AND trade_date < ? ORDER BY trade_date ASC",
                        (bench_code, cutoff_today),
                    ).fetchall()
                    for r in rows:
                        d = _d8(r[0])
                        c = _sf(r[1])
                        if d and d < cutoff_today and c is not None and c > 0:
                            by_date[d] = float(c)
                finally:
                    conn.close()

        if not by_date:
            with contextlib.suppress(Exception):
                conn = ctx.db_read("track_pool.db")
                try:
                    rows = conn.execute(
                        "SELECT trade_date, AVG(close) FROM kline WHERE trade_date < ? GROUP BY trade_date ORDER BY trade_date ASC",
                        (cutoff_today,),
                    ).fetchall()
                    for r in rows:
                        d = _d8(r[0])
                        c = _sf(r[1])
                        if d and d < cutoff_today and c is not None and c > 0:
                            by_date[d] = float(c)
                finally:
                    conn.close()

        if not by_date:
            with contextlib.suppress(Exception):
                conn = ctx.db_read("amv_board.db")
                try:
                    rows = conn.execute("SELECT date, total FROM daily_total ORDER BY date ASC").fetchall()
                    for r in rows:
                        d = _d8(r[0])
                        c = _sf(r[1])
                        if d and d < cutoff_today and c is not None and c > 0:
                            by_date[d] = float(c)
                finally:
                    conn.close()

    ordered = sorted(by_date.items(), key=lambda x: x[0])
    dates = [d for d, _ in ordered]
    closes = [c for _, c in ordered]
    m_bounds: tuple[str, str] | None = None
    if minute_bounds is True:
        m_bounds = _probe_minute_bounds(ctx)
    elif isinstance(minute_bounds, tuple) and len(minute_bounds) == 2:
        m_bounds = (_d8(minute_bounds[0]), _d8(minute_bounds[1]))
    return dates, closes, m_bounds


def _collect_recent_runs_per_seat(
    store: Any, seat_ids: list[str], cal_dates: list[str], *, limit_k: int = RECENT_ANTI_REPEAT_K,
) -> list[dict[str, Any]]:
    """收集各参战伙伴最近 K 场历史战役的交易日集合与序号（用于重叠防连抽与最久远降级）。"""
    cal_idx = {d: i for i, d in enumerate(cal_dates)}
    entries: list[dict[str, Any]] = []
    for aid in seat_ids:
        cdoc = (store.load_replay_campaigns(aid).get("campaigns") or {}) if store is not None else {}
        seat_runs: list[tuple[str, str, int, str]] = []
        for uid, rec in cdoc.items():
            if not isinstance(rec, dict):
                continue
            sd = _d8(rec.get("start_date"))
            days = max(2, int(rec.get("campaign_days") or 5))
            ts = str(rec.get("started_at") or rec.get("ended_at") or rec.get("updated_at") or uid)
            if sd:
                seat_runs.append((ts, sd, days, str(uid)))
        seat_runs.sort(key=lambda x: x[0], reverse=True)
        for rank_in_seat, (ts, sd, days, uid) in enumerate(seat_runs[: max(1, limit_k)]):
            if sd in cal_idx:
                i0 = cal_idx[sd]
                dset = set(cal_dates[i0 : i0 + days])
            else:
                dset = {sd}
            entries.append({
                "agent_id": aid, "rank_in_seat": rank_in_seat, "sort_ts": ts,
                "start_date": sd, "campaign_days": days, "dates": dset, "uid": uid,
            })
    return entries


def sample_random_dungeon_window(
    ctx: Any,
    store: Any,
    *,
    seat_ids: list[str],
    campaign_days: int = 5,
    regime_filter: str = "random",
    today_d8: str = "",
    min_warmup_days: int = MIN_WARMUP_TRADING_DAYS,
    minute_bounds: tuple[str, str] | None | bool = True,
    seed: int | None = None,
) -> dict[str, Any]:
    """执行 120 日预热过滤、四桶体制分层与防连抽重叠降级抽样。"""
    L = int(campaign_days or 5)
    if L < 3 or L > 30:
        raise ValueError("随机副本交易日数须在 3 ~ 30 日之间（推荐 3日快闪 / 5日标准 / 10日耐力）")
    r_filter = str(regime_filter or "random").strip().lower()
    if r_filter not in VALID_REGIME_FILTERS:
        raise ValueError(f"不支持的行情体制筛选: {regime_filter!r}")

    dates, closes, m_bounds = load_sealed_benchmark_calendar(ctx, today_d8=today_d8, minute_bounds=minute_bounds)
    if minute_bounds is True and (not m_bounds or not m_bounds[0] or not m_bounds[1]):
        raise ValueError("本地分钟线题库（tdx_5m / tdx_1m）不可用或未能解析有效时间区间，已阻断随机开考以防缺分钟线异常")
    warmup = max(6, int(min_warmup_days))
    if len(dates) < warmup + L:
        raise ValueError(f"本地已封板历史日线不足（需至少 {warmup} 日预热 + {L} 日考期，当前仅 {len(dates)} 日）")

    candidates: list[dict[str, Any]] = []
    for i in range(warmup, len(dates) - L + 1):
        sd = dates[i]
        ed = dates[i + L - 1]
        if m_bounds and m_bounds[0] and m_bounds[1]:
            if sd < m_bounds[0] or ed > m_bounds[1]:
                continue
        reg = compute_window_regime(closes, i, L)
        win_dates = dates[i : i + L]
        candidates.append({
            "start_idx": i,
            "start_date": sd,
            "end_date": ed,
            "campaign_days": L,
            "dates": win_dates,
            "date_set": set(win_dates),
            **reg,
        })

    if not candidates:
        raise ValueError(f"可用分钟线与 {warmup} 日指标预热交集内暂无足够 {L} 日连续交易窗口")

    if r_filter != "random":
        pool_base = [c for c in candidates if c["regime_tag"] == r_filter]
        if not pool_base:
            lbl = REGIME_META.get(r_filter, {}).get("label", r_filter)
            raise ValueError(f"当前已封板题库内暂无符合「{lbl}」条件的 {L} 日窗口，请切换随机盲盒或其他时长")
    else:
        pool_base = candidates

    overlap_lim = int(math.ceil(0.4 * L))
    recent_k10 = _collect_recent_runs_per_seat(store, seat_ids, dates, limit_k=RECENT_ANTI_REPEAT_K)
    recent_k3 = [r for r in recent_k10 if int(r["rank_in_seat"]) < 3]

    def _filter_by_overlap(pool: list[dict[str, Any]], recents: list[dict[str, Any]], *, exact_only: bool = False) -> list[dict[str, Any]]:
        if not recents:
            return pool
        kept: list[dict[str, Any]] = []
        for cand in pool:
            blocked = False
            for r in recents:
                if exact_only:
                    if cand["start_date"] == r["start_date"] and cand["campaign_days"] == r["campaign_days"]:
                        blocked = True
                        break
                else:
                    if len(cand["date_set"] & r["dates"]) >= overlap_lim:
                        blocked = True
                        break
            if not blocked:
                kept.append(cand)
        return kept

    degrade_level = "strict_k10"
    filtered = _filter_by_overlap(pool_base, recent_k10, exact_only=False)
    if not filtered:
        degrade_level = "exact_exclude_k10"
        filtered = _filter_by_overlap(pool_base, recent_k10, exact_only=True)
    if not filtered:
        degrade_level = "strict_k3"
        filtered = _filter_by_overlap(pool_base, recent_k3, exact_only=False)
    if not filtered:
        degrade_level = "exact_exclude_k3"
        filtered = _filter_by_overlap(pool_base, recent_k3, exact_only=True)

    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    if filtered:
        if r_filter == "random":
            buckets: dict[str, list[dict[str, Any]]] = {}
            for c in filtered:
                buckets.setdefault(c["regime_tag"], []).append(c)
            chosen_bucket = rng.choice(sorted(buckets.keys()))
            picked = rng.choice(buckets[chosen_bucket])
        else:
            picked = rng.choice(filtered)
    else:
        degrade_level = "oldest_reuse"

        def _last_used_ts(cand: dict[str, Any]) -> tuple[str, str]:
            hits = [
                str(r["sort_ts"])
                for r in recent_k10
                if len(cand["date_set"] & r["dates"]) > 0
            ]
            return (max(hits) if hits else "", cand["start_date"])

        picked = min(pool_base, key=_last_used_ts)

    out = dict(picked)
    out.pop("date_set", None)
    out["degrade_level"] = degrade_level
    out["warmup_days_before"] = int(picked["start_idx"])
    return out


def random_registry_path(store: Any) -> Path:
    return store.base_dir / "random_dungeons.json"


def load_random_dungeons(store: Any) -> dict[str, Any]:
    doc = _STORE.read_json_safe(random_registry_path(store), None)
    if isinstance(doc, dict) and isinstance(doc.get("dungeons"), dict):
        return doc
    return {"schema_version": 1, "dungeons": {}}


def record_random_dungeon(store: Any, cohort_id: str, record: dict[str, Any]) -> None:
    path = random_registry_path(store)
    with exclusive_lock(path):
        doc = load_random_dungeons(store)
        dungeons = doc.setdefault("dungeons", {})
        dungeons[cohort_id] = record
        if len(dungeons) > 800:
            for k in list(dungeons.keys())[:-800]:
                dungeons.pop(k, None)
        atomic_write_json_file(path, doc, indent=2)


def launch_random_dungeon(
    ctx: Any,
    store: Any,
    params: dict[str, Any],
    *,
    mcp_port: int = 8819,
    today_d8: str = "",
    min_warmup_days: int = MIN_WARMUP_TRADING_DAYS,
    minute_bounds: tuple[str, str] | None | bool = True,
    seed: int | None = None,
) -> dict[str, Any]:
    """一键随机抽签并原子锁定单宠/多宠 cohort_id 开考，盲测期严格隐藏真实日期与行情体制。"""
    lock_file = Path(store.base_dir) / ".random_launch.lock"
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with _LAUNCH_LOCK, exclusive_lock(lock_file):
        return _launch_random_dungeon_locked(
            ctx, store, params, mcp_port=mcp_port, today_d8=today_d8,
            min_warmup_days=min_warmup_days, minute_bounds=minute_bounds, seed=seed,
        )


def _launch_random_dungeon_locked(
    ctx: Any, store: Any, params: dict[str, Any], *, mcp_port: int = 8819,
    today_d8: str = "", min_warmup_days: int = MIN_WARMUP_TRADING_DAYS,
    minute_bounds: tuple[str, str] | None | bool = True, seed: int | None = None,
) -> dict[str, Any]:
    now = time.time()
    for k, (ts0, _) in list(_LAUNCH_IDEMP_CACHE.items()):
        if (now - ts0) > IDEMPOTENCY_TTL_SEC:
            _LAUNCH_IDEMP_CACHE.pop(k, None)

    req_id = str(params.get("client_request_id") or "").strip()[:80]
    if req_id and req_id in _LAUNCH_IDEMP_CACHE:
        cached = dict(_LAUNCH_IDEMP_CACHE[req_id][1])
        cached["deduplicated"] = True
        return cached

    all_seats = store.list_seats()
    if not all_seats:
        raise ValueError("当前尚未招募任何伙伴席位，请先招募席位")

    req_ids = [str(x).strip().lower() for x in (params.get("agent_ids") or []) if str(x).strip()]
    seat_by_id = {str(s["agent_id"]): s for s in all_seats}

    def _busy_active_uid(s: dict[str, Any]) -> str:
        auid = str(s.get("active_replay_uid") or "").strip()
        if not auid:
            return ""
        cdoc = (store.load_replay_campaigns(str(s["agent_id"])).get("campaigns") or {})
        st = str((cdoc.get(auid) or {}).get("status") or "ACTIVE").upper()
        return auid if st == "ACTIVE" else ""

    if req_ids:
        target_seats: list[dict[str, Any]] = []
        for aid in dict.fromkeys(req_ids):
            s = seat_by_id.get(aid)
            if s is None:
                raise KeyError(f"席位不存在: {aid}")
            st_u = str(s.get("status") or "").upper()
            if st_u == "PAUSED":
                raise ValueError(f"伙伴「{s.get('name') or aid}」当前处于休战省流状态，请先恢复参战或取消勾选")
            if st_u == "PENDING_CHECKIN":
                raise ValueError(f"伙伴「{s.get('name') or aid}」尚未完成首次报到，暂不可参战")
            if _busy_active_uid(s):
                raise ValueError(f"伙伴「{s.get('name') or aid}」已有进行中的模拟副本，请先结束归档后再开新局")
            target_seats.append(s)
    else:
        target_seats = [
            s for s in all_seats
            if str(s.get("status") or "").upper() not in ("PAUSED", "PENDING_CHECKIN") and not _busy_active_uid(s)
        ]
    if not target_seats:
        raise ValueError("当前没有空闲在线的可参战伙伴（休战、待报到或已在活跃副本中的伙伴无法重复开考）")

    campaign_days = int(params.get("campaign_days") or 5)
    regime_filter = str(params.get("regime_filter") or "random").strip().lower()
    blind_mode = bool(params.get("blind_mode", True))
    initial_cash = float(params.get("initial_cash") or 500000.0)
    notify_inbox = bool(params.get("notify_inbox", True))
    auto_wake = bool(params.get("auto_wake", True))

    sampled = sample_random_dungeon_window(
        ctx, store,
        seat_ids=[str(s["agent_id"]) for s in target_seats],
        campaign_days=campaign_days,
        regime_filter=regime_filter,
        today_d8=today_d8,
        min_warmup_days=min_warmup_days,
        minute_bounds=minute_bounds,
        seed=seed,
    )

    code4 = uuid.uuid4().hex[:4].upper()
    cohort_prefix = "coh" if len(target_seats) >= 2 else "solo"
    cohort_id = f"{cohort_prefix}_{int(now * 1000)}_{code4.lower()}"
    sealed_preset_id = f"rnd_{code4}"
    public_title = (
        f"神秘随机副本 #{code4}"
        if blind_mode
        else f"随机副本 #{code4}（{_fmt_d8(sampled['start_date'])} · {sampled['regime_label']}）"
    )

    record_random_dungeon(store, cohort_id, {
        "cohort_id": cohort_id, "dungeon_code": code4, "sealed_preset_id": sealed_preset_id,
        "title": public_title, "is_random_dungeon": True, "blind_mode": blind_mode,
        "campaign_days": campaign_days, "initial_cash": initial_cash,
        "start_date": sampled["start_date"], "end_date": sampled["end_date"], "dates": sampled["dates"],
        "regime_filter": regime_filter, "regime_tag": sampled["regime_tag"], "regime_label": sampled["regime_label"],
        "bench_ret_pct": sampled["ret_pct"], "bench_mdd_pct": sampled["mdd_pct"], "pre5_ret_pct": sampled["pre5_ret_pct"],
        "warmup_days_before": sampled["warmup_days_before"], "degrade_level": sampled["degrade_level"],
        "agent_ids": [str(s["agent_id"]) for s in target_seats], "created_at": _STORE.now_str(),
    })

    items: list[dict[str, Any]] = []
    for s in target_seats:
        aid = str(s["agent_id"])
        tk = _SPEC.create_launch_ticket(store, s, {
            "preset_id": sealed_preset_id if blind_mode else "",
            "start_date": "" if blind_mode else sampled["start_date"],
            "sealed_start_date": sampled["start_date"],
            "campaign_days": campaign_days, "initial_cash": initial_cash, "blind_mode": blind_mode,
            "title": public_title, "cohort_id": cohort_id, "dungeon_code": code4, "is_random_dungeon": True,
        })
        prompt = _CAMP.render_campaign_exam_prompt(
            s, preset_id=sealed_preset_id if blind_mode else "", start_date="" if blind_mode else sampled["start_date"],
            campaign_days=campaign_days, initial_cash=initial_cash, blind_mode=blind_mode,
            title=public_title, mcp_port=mcp_port, base_dir=store.base_dir,
        )
        if notify_inbox:
            mode_cn = "盲测保密" if blind_mode else "明牌"
            store.dispatch_campaign_notice(aid, f"随机副本开考：{public_title}（{mode_cn}，{campaign_days}日，共{len(target_seats)}宠）", prompt)
        wake_info = (
            _COMP.enqueue_campaign_wake(store, s, exam_prompt=prompt, title=public_title, blind_mode=blind_mode, campaign_days=campaign_days)
            if auto_wake else {"auto_wake": False, "wake_status": "MANUAL_COPY", "wake_label": "📋 手动复制开考指令", "req_id": ""}
        )
        items.append({
            "agent_id": aid, "name": str(s.get("name") or aid), "status": str(s.get("status") or ""),
            "chibi_skin": str(s.get("chibi_skin") or ""), "theme_color": str(s.get("theme_color") or ""),
            "ticket_id": tk["ticket_id"], "cursor_seq": tk["cursor_seq"],
            "notified_inbox": notify_inbox, "needs_manual_copy": not bool(wake_info.get("auto_wake")),
            "exam_prompt": prompt, **wake_info,
        })

    result: dict[str, Any] = {
        "ok": True, "deduplicated": False, "client_request_id": req_id or None,
        "cohort_id": cohort_id, "dungeon_code": code4, "is_random_dungeon": True,
        "blind_mode": blind_mode, "sealed_until_finish": blind_mode,
        "campaign_days": campaign_days, "title": public_title,
        "start_date": "" if blind_mode else _fmt_d8(sampled["start_date"]),
        "end_date": "" if blind_mode else _fmt_d8(sampled["end_date"]),
        "regime_tag": "sealed" if blind_mode else sampled["regime_tag"],
        "regime_label": "完赛揭晓" if blind_mode else sampled["regime_label"],
        "warmup_days_before": sampled["warmup_days_before"], "degrade_level": sampled["degrade_level"],
        "count": len(items), "auto_woken_count": sum(1 for x in items if x.get("auto_wake")), "items": items,
    }
    if req_id:
        _LAUNCH_IDEMP_CACHE[req_id] = (now, dict(result))
    return result


class RandomDungeonLaunchBody(BaseModel):
    agent_ids: list[str] = Field(default_factory=list)
    campaign_days: int = Field(default=5, ge=3, le=30)
    regime_filter: str = Field(default="random")
    blind_mode: bool = Field(default=True)
    initial_cash: float = Field(default=500000.0, gt=0)
    notify_inbox: bool = Field(default=True)
    auto_wake: bool = Field(default=True)
    client_request_id: str = Field(default="", max_length=80)


def register_random_dungeon_routes(router: APIRouter, ctx: Any, store: Any, *, mcp_port: int = 8819) -> None:
    @router.post("/derby/random_launch")
    def post_random_dungeon_launch(body: RandomDungeonLaunchBody) -> dict[str, Any]:
        try:
            return launch_random_dungeon(ctx, store, body.model_dump(), mcp_port=mcp_port)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
