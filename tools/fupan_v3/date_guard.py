# -*- coding: utf-8 -*-
"""fupan_v3/date_guard.py · 历史回放防未来函数守卫 + 大霄宽基估值温度撕裂提取器。"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .config import _dash, _fmt_num, _norm_date8, _read_json

_DATE_PREFIX_RE = re.compile(r"^(\d{4})-?(\d{2})-?(\d{2})")
_DEFAULT_DATE_KEYS: Tuple[str, ...] = (
    "date",
    "trade_date",
    "tradeDate",
    "target_date",
    "as_of",
    "asof",
    "asOf",
    "updateDate",
    "run_date",
    "meta.asof",
    "meta.as_of",
    "meta.asOf",
    "meta.date",
    "meta.trade_date",
    "meta.tradeDate",
    "meta.target_date",
    "branch2.as_of",
    "branch1.as_of",
)


class LookaheadError(RuntimeError):
    """快照日期晚于目标复盘日（未来函数污染）。"""


def norm_iso_date(val: Any) -> Optional[str]:
    if val is None or val == "":
        return None
    m = _DATE_PREFIX_RE.match(str(val).strip())
    if not m:
        return None
    iso = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    try:
        dt.date.fromisoformat(iso)
        return iso
    except ValueError:
        return None


def _dig(doc: Any, dotted: str) -> Any:
    cur = doc
    for part in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def extract_doc_date(doc: Any, keys: Iterable[str] = _DEFAULT_DATE_KEYS) -> Optional[str]:
    if not isinstance(doc, dict):
        return None
    for k in keys:
        iso = norm_iso_date(_dig(doc, k))
        if iso:
            return iso
    return None


def load_json_pit(
    target_d8: str,
    latest_path: Path,
    *,
    dated_paths: Iterable[Path] = (),
    date_keys: Iterable[str] = _DEFAULT_DATE_KEYS,
    on_future: str = "reject",
) -> Tuple[Optional[Any], Dict[str, Any]]:
    """防前视安全加载 JSON：
    1) 优先尝试按日归档文件（dated_paths），校验内部日期 <= target_dash；
    2) 回退读取 latest_path，若 doc_date > target_dash：
       - on_future == 'raise' -> 抛 LookaheadError
       - on_future == 'reject' -> 拒绝返回未来数据（返回 None），登记 pit_blocked
    """
    d8 = _norm_date8(target_d8)
    target_dash = _dash(d8)

    for dp in dated_paths:
        if dp and Path(dp).is_file():
            doc, err = _read_json(Path(dp))
            if doc is None:
                continue
            dd = extract_doc_date(doc, date_keys)
            if dd and dd > target_dash:
                if on_future == "raise":
                    raise LookaheadError(f"归档快照越界：{Path(dp).name}({dd} > {target_dash})")
                continue
            return doc, {"status": "dated_archive", "path": str(dp), "doc_date": dd, "future_blocked": False}

    doc, err = _read_json(latest_path)
    if doc is None:
        return None, {"status": err or "missing", "path": str(latest_path), "doc_date": None, "future_blocked": False}

    dd = extract_doc_date(doc, date_keys)
    today_dash = dt.date.today().strftime("%Y-%m-%d")
    if dd is None and target_dash < today_dash:
        if on_future == "raise":
            raise LookaheadError(f"无日期字段快照禁止用于历史回放：{latest_path.name}(target={target_dash})")
        return None, {
            "status": "pit_undated_blocked",
            "path": str(latest_path),
            "doc_date": "undated",
            "target_date": target_dash,
            "future_blocked": True,
        }
    if dd and dd > target_dash:
        if on_future == "raise":
            raise LookaheadError(f"未来快照越界：{latest_path.name}({dd} > {target_dash})")
        return None, {
            "status": "pit_future_blocked",
            "path": str(latest_path),
            "doc_date": dd,
            "target_date": target_dash,
            "future_blocked": True,
        }

    st = "unverified_today" if dd is None else ("ok" if dd == target_dash else f"stale:{dd}")
    return doc, {"status": st, "path": str(latest_path), "doc_date": dd, "future_blocked": False}


def extract_daxiao_tear(dx_doc: Optional[dict], target_dash: str) -> Dict[str, Any]:
    """每日提取大霄宽基估值温度与冰火撕裂度（修复旧版读不存在的 summary/label 且锁死周五的缺陷）。"""
    empty = {
        "available": False,
        "as_of": None,
        "b1_temp": None,
        "b1_zone": None,
        "hot": None,
        "cold": None,
        "spread": None,
        "tear_alert": False,
        "line": "",
    }
    if not isinstance(dx_doc, dict):
        return empty

    b1 = dx_doc.get("branch1") if isinstance(dx_doc.get("branch1"), dict) else {}
    b2 = dx_doc.get("branch2") if isinstance(dx_doc.get("branch2"), dict) else {}
    as_of = (
        norm_iso_date(b2.get("as_of"))
        or norm_iso_date(b1.get("as_of"))
        or norm_iso_date(dx_doc.get("run_date"))
    )
    if as_of and as_of > target_dash:
        return {**empty, "blocked_future": as_of}

    b1_temp = b1.get("temp")
    b1_zone = str(b1.get("zone") or "").strip()
    b1_temp_f = float(b1_temp) if b1_temp is not None else None

    valid_rows: List[Dict[str, Any]] = []
    for r in (b2.get("rows") or []):
        if not isinstance(r, dict) or r.get("temp") is None:
            continue
        r_asof = norm_iso_date(r.get("pe_as_of"))
        if r_asof and r_asof > target_dash:
            continue
        try:
            tf = float(r["temp"])
        except (TypeError, ValueError):
            continue
        valid_rows.append({
            "code": str(r.get("code") or ""),
            "name": str(r.get("name") or "—"),
            "temp": round(tf, 1),
            "zone": str(r.get("zone") or "").strip(),
            "pe": r.get("pe"),
            "pe_pct": round(float(r["pe_pct"]), 1) if r.get("pe_pct") is not None else None,
        })

    if b1_temp_f is None and not valid_rows:
        return empty

    valid_rows.sort(key=lambda x: x["temp"], reverse=True)
    hot = valid_rows[0] if valid_rows else None
    cold = valid_rows[-1] if len(valid_rows) >= 2 else None
    spread = round(hot["temp"] - cold["temp"], 1) if (hot and cold) else None
    tear_alert = bool(spread is not None and spread >= 55.0)

    parts: List[str] = []
    if b1_temp_f is not None:
        z_txt = f"·{b1_zone}" if b1_zone else ""
        parts.append(f"沪深300总温 {_fmt_num(b1_temp_f, 1)}°{z_txt}")
    if hot and cold and spread is not None:
        h_pe = f"·PE分位{_fmt_num(hot['pe_pct'], 1)}%" if hot.get("pe_pct") is not None else ""
        c_pe = f"·PE分位{_fmt_num(cold['pe_pct'], 1)}%" if cold.get("pe_pct") is not None else ""
        h_z = f"({hot['zone']}{h_pe})" if (hot["zone"] or h_pe) else ""
        c_z = f"({cold['zone']}{c_pe})" if (cold["zone"] or c_pe) else ""
        tear_prefix = f"[⚡宽基估值极端撕裂 {spread:.1f}°] " if tear_alert else ""
        parts.append(
            f"{tear_prefix}最热 {hot['name']} {hot['temp']:.1f}°{h_z} vs 最冷 {cold['name']} {cold['temp']:.1f}°{c_z}（温差 {spread:.1f}°）"
        )

    stale_note = f"〔估值基准:{as_of}〕" if (as_of and as_of != target_dash) else ""
    line = f"大霄宽基温度{stale_note}：" + " ｜ ".join(parts) if parts else ""
    return {
        "available": bool(line),
        "as_of": as_of,
        "b1_temp": round(b1_temp_f, 1) if b1_temp_f is not None else None,
        "b1_zone": b1_zone,
        "hot": hot,
        "cold": cold,
        "spread": spread,
        "tear_alert": tear_alert,
        "line": line,
    }
