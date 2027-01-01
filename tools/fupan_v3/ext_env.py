# -*- coding: utf-8 -*-
"""fupan_v3/ext_env.py · 零凭据四通道跨资产/流动性探针 + 显著性静音门控。

严格遵守：
- 零个人凭据，总超时 <= 3.0s，任一外源超时静默降级绝不阻塞复盘；
- 严禁读取停留在 2026-11-06 的 vipdoc 与 track_pool.db::kline；
- 历史日期回放（d8 < today8）禁拉实时快照充当历史，仅读 PIT 历史序列（<= target_dash）；
- 静音门控：未越过显著阈值且无节前流动性异常时 muted=True，仅输出 1 行背景确认，禁报全球行情菜名。
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import urllib.request
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import BANNED_STALE_KLINE_SOURCES, FupanConfig, _dash, _fmt_num, _fmt_pct, _norm_date8, _read_json

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def _http_get(url: str, *, headers: Optional[Dict[str, str]] = None, encoding: str = "utf-8", timeout: float = 1.6) -> str:
    hdrs = {"User-Agent": _UA, **(headers or {})}
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw.decode(encoding, errors="replace")


def _pit_macro_local(cfg: FupanConfig, target_dash: str) -> Dict[str, Dict[str, Any]]:
    """0ms 直读本地 data/panel_v2/daxiao/macro_series_latest.json（截取 date <= target_dash）。"""
    path = cfg.panel_v2_dir / "daxiao" / "macro_series_latest.json"
    doc, _ = _read_json(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("series"), dict):
        return {}
    series_map = doc["series"]
    wanted = {
        "US10Y": ("8_ATY", "10Y美债", "%"),
        "CN10Y": ("5_CNTY", "10Y中债", "%"),
        "RMB_MID": ("5_RMBUS", "人民币中间价", ""),
        "XAU_MACRO": ("8_XAU", "现货金(日度)", "$"),
        "R007": ("9_R007", "银行间R007", "%"),
    }
    out: Dict[str, Dict[str, Any]] = {}
    for alias, (skey, label, unit) in wanted.items():
        node = series_map.get(skey)
        if not isinstance(node, dict):
            continue
        dates = node.get("dates") or []
        vals = node.get("raw_values") or node.get("values") or []
        n = min(len(dates), len(vals))
        idx = -1
        for i in range(n - 1, -1, -1):
            if str(dates[i]) <= target_dash and vals[i] is not None:
                idx = i
                break
        if idx < 0:
            continue
        cur_v = float(vals[idx])
        prev_v = None
        for j in range(idx - 1, -1, -1):
            if vals[j] is not None:
                prev_v = float(vals[j])
                break
        chg = (cur_v - prev_v) if prev_v is not None else None
        pct = ((cur_v / prev_v - 1.0) * 100.0) if (prev_v and abs(prev_v) > 1e-9) else None
        out[alias] = {
            "name": label,
            "date": str(dates[idx]),
            "value": round(cur_v, 4),
            "prev": round(prev_v, 4) if prev_v is not None else None,
            "delta": round(chg, 4) if chg is not None else None,
            "pct": round(pct, 2) if pct is not None else None,
            "unit": unit,
            "source": "macro_series",
        }
    return out


def _fetch_sina_live() -> Dict[str, Dict[str, Any]]:
    """新浪 hq.sinajs.cn 实时主力：hf_CHA50CFD, fx_susdcnh(全小写), gb_sox, gb_nvda, hf_GC, hf_CL, hf_CAD。"""
    syms = "hf_CHA50CFD,fx_susdcnh,gb_sox,gb_nvda,hf_GC,hf_CL,hf_CAD"
    txt = _http_get(
        f"https://hq.sinajs.cn/list={syms}",
        headers={"Referer": "https://finance.sina.com.cn/"},
        encoding="gbk",
        timeout=1.6,
    )
    out: Dict[str, Dict[str, Any]] = {}
    hf_map = {
        "hf_CHA50CFD": ("A50", "富时A50期货"),
        "hf_GC": ("GOLD", "COMEX黄金"),
        "hf_CL": ("OIL", "WTI原油"),
        "hf_CAD": ("COPPER", "LME伦铜"),
    }
    for ln in txt.splitlines():
        if '="' not in ln:
            continue
        lhs, rhs = ln.split('="', 1)
        code = lhs.split("hq_str_")[-1].strip()
        body = rhs.rsplit('"', 1)[0].strip()
        if not body:
            continue
        parts = body.split(",")
        try:
            if code in hf_map and len(parts) >= 8:
                alias, nm = hf_map[code]
                price = float(parts[0])
                prev = float(parts[7]) if parts[7] else 0.0
                pct = ((price / prev - 1.0) * 100.0) if prev > 0 else float(parts[1] or 0.0)
                out[alias] = {"name": nm, "value": round(price, 2), "pct": round(pct, 2), "source": "sina"}
            elif code == "fx_susdcnh" and len(parts) >= 9:
                price = float(parts[1] or parts[2])
                prev = float(parts[3]) if parts[3] and float(parts[3]) > 4.0 else price
                pips = round((price - prev) * 10000.0, 0)
                pct = ((price / prev - 1.0) * 100.0) if prev > 0 else 0.0
                out["USDCNH"] = {
                    "name": "离岸人民币USDCNH",
                    "value": round(price, 4),
                    "delta_pips": int(pips),
                    "pct": round(pct, 2),
                    "source": "sina",
                }
            elif code in ("gb_sox", "gb_nvda") and len(parts) >= 4:
                alias, nm = ("SOX", "费城半导体") if code == "gb_sox" else ("NVDA", "英伟达")
                price = float(parts[1])
                pct = float(parts[2])
                out[alias] = {"name": nm, "value": round(price, 2), "pct": round(pct, 2), "source": "sina"}
        except (TypeError, ValueError):
            continue
    return out


def _fetch_tencent_live() -> Dict[str, Dict[str, Any]]:
    """腾讯 qt.gtimg.cn (GC001/R-001/HSTECH) + hkHSTECH 分时跳水探测。"""
    out: Dict[str, Dict[str, Any]] = {}
    snap = _http_get("https://qt.gtimg.cn/q=sh204001,sz131810,hkHSTECH", encoding="gbk", timeout=1.5)
    for ln in snap.splitlines():
        if '="' not in ln:
            continue
        lhs, rhs = ln.split('="', 1)
        code = lhs.split("v_")[-1].strip()
        vals = rhs.rsplit('"', 1)[0].split("~")
        if len(vals) < 35:
            continue
        try:
            price = float(vals[3])
            pct = float(vals[32]) if vals[32] else 0.0
            high = float(vals[33]) if vals[33] else price
            if code == "sh204001" and price > 0:
                out["GC001"] = {"name": "GC001沪一天回购", "value": round(price, 3), "high": round(high, 3), "unit": "%", "source": "tencent"}
            elif code == "sz131810" and price > 0:
                out["R001"] = {"name": "R-001深一天回购", "value": round(price, 3), "high": round(high, 3), "unit": "%", "source": "tencent"}
            elif code == "hkHSTECH" and price > 0:
                out["HSTECH"] = {"name": "恒生科技", "value": round(price, 2), "pct": round(pct, 2), "source": "tencent"}
        except (TypeError, ValueError):
            continue

    if "HSTECH" in out:
        try:
            m_txt = _http_get("https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=hkHSTECH", timeout=1.3)
            mdoc = json.loads(m_txt)
            pts = ((((mdoc.get("data") or {}).get("hkHSTECH") or {}).get("data") or {}).get("data")) or []
            p1300 = p1500 = None
            for row in pts:
                sp = str(row).split()
                if len(sp) >= 2:
                    hhmm, px = sp[0], float(sp[1])
                    if hhmm >= "1300" and p1300 is None:
                        p1300 = px
                    if hhmm <= "1500":
                        p1500 = px
            if p1300 and p1500 and p1300 > 0:
                pm_chg = round((p1500 / p1300 - 1.0) * 100.0, 2)
                out["HSTECH"]["pm_13_15_pct"] = pm_chg
        except Exception:  # noqa: BLE001
            pass
    return out


def _fetch_one_em_kline(alias: str, secid: str, nm: str, target_d8: str) -> Dict[str, Dict[str, Any]]:
    try:
        url = (
            "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            f"?secid={secid}&fields1=f1,f2,f3&fields2=f51,f52,f53&klt=101&fqt=0&end={target_d8}&lmt=3"
        )
        doc = json.loads(_http_get(url, timeout=1.3))
        klines = ((doc.get("data") or {}).get("klines")) or []
        if not klines:
            return {}
        last_p = str(klines[-1]).split(",")
        dt_s, close_v = last_p[0], float(last_p[2])
        prev_v = float(str(klines[-2]).split(",")[2]) if len(klines) >= 2 else float(last_p[1])
        pct = ((close_v / prev_v - 1.0) * 100.0) if prev_v > 0 else 0.0
        rec: Dict[str, Any] = {"name": nm, "date": dt_s, "value": round(close_v, 4), "pct": round(pct, 2), "source": "em_push2his"}
        if alias == "USDCNH":
            rec["delta_pips"] = int(round((close_v - prev_v) * 10000.0, 0))
        elif alias == "US10Y_LIVE":
            rec["delta_bp"] = round((close_v - prev_v) * 100.0, 1)
        return {alias: rec}
    except Exception:  # noqa: BLE001
        return {}


def _fetch_em_push2his(target_d8: str) -> Dict[str, Dict[str, Any]]:
    """东财 push2his K 线稳定补充（3 标的独立并发，防串行超时累加）。"""
    specs = (("SOX", "251.SOX", "费城半导体"), ("USDCNH", "133.USDCNH", "离岸人民币USDCNH"), ("US10Y_LIVE", "171.US10Y", "10Y美债实时"))
    out: Dict[str, Dict[str, Any]] = {}
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=3)
    try:
        futs = [pool.submit(_fetch_one_em_kline, a, s, n, target_d8) for a, s, n in specs]
        done, _ = concurrent.futures.wait(futs, timeout=1.6)
        for f in done:
            try:
                out.update(f.result())
            except Exception:  # noqa: BLE001
                pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return out


def probe_external_env(
    d8: str,
    cfg: FupanConfig,
    *,
    no_autofetch: bool = False,
    calendar_events: Sequence[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    """聚合零凭据外围与短端资金快照（墙钟硬超时 <=2.5s），并执行显著性静音门控。"""
    c8 = _norm_date8(d8)
    target_dash = _dash(c8)
    today8 = dt.date.today().strftime("%Y%m%d")
    is_live_day = c8 >= today8

    items: Dict[str, Dict[str, Any]] = _pit_macro_local(cfg, target_dash)

    if not no_autofetch:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=3)
        try:
            futs: List[Tuple[str, concurrent.futures.Future]] = []
            if is_live_day:
                futs.append(("sina", pool.submit(_fetch_sina_live)))
                futs.append(("tencent", pool.submit(_fetch_tencent_live)))
            futs.append(("em_his", pool.submit(_fetch_em_push2his, c8)))
            done, _ = concurrent.futures.wait([f for _, f in futs], timeout=2.4)
            res_by_src: Dict[str, Dict[str, Dict[str, Any]]] = {}
            for src_name, fut in futs:
                if fut in done:
                    try:
                        res_by_src[src_name] = fut.result()
                    except Exception:  # noqa: BLE001
                        res_by_src[src_name] = {}
            for k, v in (res_by_src.get("em_his") or {}).items():
                if k == "US10Y_LIVE":
                    items["US10Y"] = {**items.get("US10Y", {}), **v, "name": "10Y美债", "unit": "%"}
                else:
                    items.setdefault(k, v)
            for src_name in ("sina", "tencent"):
                for k, v in (res_by_src.get(src_name) or {}).items():
                    items[k] = v
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    triggered: List[Dict[str, Any]] = []
    has_hol_liq = any(e.get("code") in ("HOLIDAY_T1_CASH_OUT", "HOLIDAY_T2_CARRY", "YEAR_END_NAV", "QUARTER_END_NAV") for e in calendar_events)

    def _chk_pct(key: str, thr: float, tag: str) -> None:
        it = items.get(key)
        if it and it.get("pct") is not None and abs(float(it["pct"])) >= thr:
            triggered.append({"key": key, "label": f"{tag} {_fmt_pct(it['pct'], 2)}", "detail": f"最新 {it['value']}"})

    _chk_pct("SOX", 1.5, "费半SOX")
    _chk_pct("NVDA", 2.5, "英伟达")
    _chk_pct("A50", 0.8, "富时A50")
    _chk_pct("GOLD", 2.0, "COMEX黄金")
    _chk_pct("OIL", 2.2, "WTI原油")
    _chk_pct("COPPER", 1.8, "LME伦铜")

    hs = items.get("HSTECH")
    if hs:
        hp = float(hs.get("pct") or 0.0)
        pm = hs.get("pm_13_15_pct")
        if abs(hp) >= 1.5 or (pm is not None and float(pm) <= -1.0):
            pm_txt = f"（午后13-15时 {float(pm):+.2f}%）" if pm is not None else ""
            triggered.append({"key": "HSTECH", "label": f"恒生科技 {_fmt_pct(hp, 2)}{pm_txt}", "detail": f"最新 {hs['value']}"})

    cnh = items.get("USDCNH")
    if cnh:
        pips = int(cnh.get("delta_pips") or 0)
        if abs(pips) >= 150 or abs(float(cnh.get("pct") or 0.0)) >= 0.25:
            triggered.append({"key": "USDCNH", "label": f"离岸人民币 {cnh['value']:.4f}({pips:+d}pips)", "detail": "汇率波动越界"})

    gc = items.get("GC001")
    gc_thr = 2.0 if has_hol_liq else 3.0
    if gc:
        gv = float(gc.get("value") or 0.0)
        gh = float(gc.get("high") or gv)
        if gv >= gc_thr or gh >= 3.2:
            triggered.append({"key": "GC001", "label": f"GC001 {gv:.2f}%（日高 {gh:.2f}%）", "detail": "交易所短端资金收紧"})

    us10 = items.get("US10Y")
    if us10:
        bp = us10.get("delta_bp")
        if bp is None and us10.get("delta") is not None:
            bp = round(float(us10["delta"]) * 100.0, 1)
        if bp is not None and abs(float(bp)) >= 8.0:
            triggered.append({"key": "US10Y", "label": f"10Y美债 {_fmt_num(us10['value'], 2)}%({float(bp):+.1f}bp)", "detail": "长端无风险利率异动"})

    muted = len(triggered) == 0
    bg_bits: List[str] = []
    for k, fmt_fn in (
        ("A50", lambda x: f"A50 {_fmt_pct(x.get('pct'), 2)}"),
        ("HSTECH", lambda x: f"恒科 {_fmt_pct(x.get('pct'), 2)}"),
        ("SOX", lambda x: f"费半 {_fmt_pct(x.get('pct'), 2)}"),
        ("USDCNH", lambda x: f"离岸汇率 {x.get('value'):.4f}"),
        ("GC001", lambda x: f"GC001 {x.get('value'):.2f}%"),
        ("US10Y", lambda x: f"10Y美债 {_fmt_num(x.get('value'), 2)}%"),
        ("CN10Y", lambda x: f"10Y中债 {_fmt_num(x.get('value'), 2)}%"),
    ):
        if k in items and items[k].get("value") is not None:
            try:
                bg_bits.append(fmt_fn(items[k]))
            except Exception:  # noqa: BLE001
                continue

    if not items:
        summary_line = "外围与短端资金：离线回放/无可用外围快照（已禁读断更 vipdoc/track_pool 日线）"
    elif muted:
        summary_line = f"外围跨资产【静音确认·无显著外部冲击】（{' / '.join(bg_bits[:5])}）—— 正文禁凑字数报全球行情菜名"
    else:
        trig_s = "；".join(t["label"] for t in triggered)
        summary_line = f"外围跨资产【显著异动触发】：{trig_s}（其余背景：{' / '.join(bg_bits[:5])}）"

    return {
        "date": c8,
        "muted": muted,
        "triggered": triggered,
        "items": items,
        "banned_sources": list(BANNED_STALE_KLINE_SOURCES),
        "summary_line": summary_line,
    }
