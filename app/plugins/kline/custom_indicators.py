# -*- coding: utf-8 -*-
"""kline 插件自定义声明式指标插槽管理（安全 JSON，零任意代码执行，升级安全持久化）。"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from app.shared.values import now_str as _now

IND_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_FILE_BYTES = 32 * 1024
MAX_PARAMS = 8
MAX_OUTPUTS = 6
MAX_EXPR_LEN = 1024
CONFIG_NAME = "custom_indicators_config"
VALID_PANES = frozenset(("main", "sub"))
VALID_SCALES = frozenset(("price", "separate", "fixed"))
VALID_OUT_TYPES = frozenset(("line", "hist"))
COLOR_TOKENS = frozenset((
    "accent", "up", "down", "warn", "muted", "fg",
    "ma5", "ma10", "ma20", "ma60", "boll",
    "cyan", "purple", "signalMain", "mfOrange", "dim",
))
BANNED_FUTURE_FUNCS = frozenset(("ZIG", "PEAK", "TROUGH", "BACKSET", "REFX", "XMA", "FFT"))
_FUNC_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_NEG_REF_RE = re.compile(r"\bREF\s*\([^,]+,\s*-\s*\d", re.IGNORECASE)
_RAW_COLOR_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(", re.IGNORECASE)
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,23}$")
_CODE_EXEC_RE = re.compile(r"\b(?:eval|Function|import|require|fetch|XMLHttpRequest|window|document|globalThis)\b")

EXAMPLE_SPEC: Dict[str, Any] = {
    "id": "bias_ma20",
    "name": "BIAS20 乖离率",
    "schema_version": 1,
    "pane": "sub",
    "scale": {"mode": "separate"},
    "params": {"n": 20},
    "outputs": [
        {
            "key": "bias",
            "label": "乖离%",
            "expr": "(C - MA(C, n)) / MA(C, n) * 100",
            "type": "hist",
            "colorToken": "accent",
        },
        {
            "key": "bias_ma",
            "label": "均线",
            "expr": "MA((C - MA(C, n)) / MA(C, n) * 100, 5)",
            "type": "line",
            "colorToken": "warn",
        },
    ],
}


def _indicators_dir(ctx: Any) -> Optional[Path]:
    ddir = getattr(ctx, "data_dir", None)
    return Path(ddir) / "indicators" if ddir is not None else None


def _read_config(ctx: Any) -> Dict[str, Any]:
    try:
        doc = rd("kline", CONFIG_NAME, default=None) if callable(rd := getattr(ctx, "output_read", None)) else None
    except Exception:  # noqa: BLE001
        doc = None
    if not isinstance(doc, dict):
        return {"items": [], "hidden_ids": []}
    return {
        "items": [dict(x) for x in (doc.get("items") if isinstance(doc.get("items"), list) else ()) if isinstance(x, dict) and x.get("id")],
        "hidden_ids": [str(x) for x in (doc.get("hidden_ids") if isinstance(doc.get("hidden_ids"), list) else ()) if isinstance(x, str) and x],
    }


def _write_config(ctx: Any, cfg: Dict[str, Any]) -> None:
    if not callable(wr := getattr(ctx, "output_write", None)):
        raise HTTPException(status_code=503, detail="插件输出写通道未就绪（ctx.output_write）")
    wr(CONFIG_NAME, cfg)


def _check_expr_safety(expr: str) -> Optional[str]:
    if not isinstance(expr, str) or not expr.strip():
        return "表达式不能为空"
    if len(expr) > MAX_EXPR_LEN:
        return f"表达式过长（上限 {MAX_EXPR_LEN} 字符）"
    if "?v=" in expr:
        return "表达式禁止包含 ?v= 版本参数"
    if _RAW_COLOR_RE.search(expr):
        return "表达式禁止包含裸色值（#hex / rgb() / hsl()）"
    if _CODE_EXEC_RE.search(expr):
        return "表达式禁止包含脚本执行或 DOM/网络关键字"
    for m in _FUNC_CALL_RE.finditer(expr):
        fn = m.group(1).upper()
        if fn in BANNED_FUTURE_FUNCS:
            return f"禁止使用未来/重绘函数：{fn}"
    if _NEG_REF_RE.search(expr):
        return "REF(x, n) 禁止负数回看偏移（未来函数）"
    return None


def _scan_raw_forbidden(obj: Any) -> Optional[str]:
    if isinstance(obj, str):
        if "?v=" in obj:
            return "指标 JSON 禁止包含 ?v= 字符串"
        if _RAW_COLOR_RE.search(obj):
            return f"指标 JSON 禁止包含裸色值：{obj[:32]}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if err := _scan_raw_forbidden(k):
                return err
            if err := _scan_raw_forbidden(v):
                return err
    elif isinstance(obj, list):
        for it in obj:
            if err := _scan_raw_forbidden(it):
                return err
    return None


def validate_spec(raw: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(raw, dict):
        return None, "指标定义必须是 JSON 对象"
    raw_text = json.dumps(raw, ensure_ascii=False)
    if len(raw_text.encode("utf-8")) > MAX_FILE_BYTES:
        return None, f"指标 JSON 超过上限（{MAX_FILE_BYTES // 1024} KB）"
    if err := _scan_raw_forbidden(raw):
        return None, err

    ind_id = str(raw.get("id") or "").strip()
    if not IND_ID_RE.fullmatch(ind_id):
        return None, "id 须为 1~32 位小写字母/数字/下划线/短横线，且以字母或数字开头"
    sv = raw.get("schema_version")
    if isinstance(sv, bool) or sv != 1:
        return None, "schema_version 必须为整数 1"
    name = str(raw.get("name") or ind_id).strip()[:40]
    if not name:
        name = ind_id
    pane = str(raw.get("pane") or "").strip().lower()
    if pane not in VALID_PANES:
        return None, "pane 必须为 'main' 或 'sub'"

    scale_raw = raw.get("scale")
    default_mode = "price" if pane == "main" else "separate"
    if scale_raw is None:
        scale: Dict[str, Any] = {"mode": default_mode}
    elif isinstance(scale_raw, dict):
        mode = str(scale_raw.get("mode") or default_mode).strip().lower()
        if mode not in VALID_SCALES:
            return None, "scale.mode 必须为 'price'、'separate' 或 'fixed'"
        scale = {"mode": mode}
        if mode == "fixed":
            lo, hi = scale_raw.get("min"), scale_raw.get("max")
            if lo is not None:
                if isinstance(lo, bool) or not isinstance(lo, (int, float)) or not math.isfinite(lo):
                    return None, "scale.min 必须是有限数值"
                scale["min"] = float(lo)
            if hi is not None:
                if isinstance(hi, bool) or not isinstance(hi, (int, float)) or not math.isfinite(hi):
                    return None, "scale.max 必须是有限数值"
                scale["max"] = float(hi)
            if "min" in scale and "max" in scale and scale["min"] >= scale["max"]:
                return None, "scale.min 必须小于 scale.max"
    else:
        return None, "scale 必须为对象或省略"

    params_raw = raw.get("params")
    params: Dict[str, float] = {}
    if params_raw is not None:
        if not isinstance(params_raw, dict):
            return None, "params 必须为数值字典"
        if len(params_raw) > MAX_PARAMS:
            return None, f"params 数量超过上限（最多 {MAX_PARAMS} 个）"
        for pk, pv in params_raw.items():
            pks = str(pk or "").strip()
            if not _KEY_RE.fullmatch(pks):
                return None, f"非法参数名：{pks!r}"
            if isinstance(pv, bool) or not isinstance(pv, (int, float)) or not math.isfinite(pv):
                return None, f"参数 {pks} 必须是有限数值"
            params[pks] = float(pv)

    outputs_raw = raw.get("outputs")
    if not isinstance(outputs_raw, list) or not (1 <= len(outputs_raw) <= MAX_OUTPUTS):
        return None, f"outputs 必须为 1~{MAX_OUTPUTS} 项数组"
    outputs: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    for idx, item in enumerate(outputs_raw):
        if not isinstance(item, dict):
            return None, f"outputs[{idx}] 必须为对象"
        okey = str(item.get("key") or "").strip()
        if not _KEY_RE.fullmatch(okey) or okey in seen_keys:
            return None, f"outputs[{idx}].key 非法或重复：{okey!r}"
        seen_keys.add(okey)
        olabel = str(item.get("label") or okey).strip()[:24]
        otype = str(item.get("type") or "line").strip().lower()
        if otype not in VALID_OUT_TYPES:
            return None, f"outputs[{idx}].type 必须为 'line' 或 'hist'"
        ctok = str(item.get("colorToken") or "accent").strip()
        if ctok not in COLOR_TOKENS:
            return None, f"outputs[{idx}].colorToken 不在语义色白名单内：{ctok!r}"
        expr = str(item.get("expr") or "").strip()
        if err := _check_expr_safety(expr):
            return None, f"outputs[{idx}].expr {err}"
        outputs.append({
            "key": okey,
            "label": olabel,
            "expr": expr,
            "type": otype,
            "colorToken": ctok,
        })

    spec: Dict[str, Any] = {
        "id": ind_id,
        "name": name,
        "schema_version": 1,
        "pane": pane,
        "scale": scale,
        "params": params,
        "outputs": outputs,
    }
    if isinstance(raw.get("desc"), str) and raw.get("desc").strip():
        spec["desc"] = raw["desc"].strip()[:160]
    return spec, None


def _read_indicator_file(ctx: Any, ind_id: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    idir = _indicators_dir(ctx)
    if idir is None or not IND_ID_RE.fullmatch(ind_id):
        return None, "指标目录或 ID 不可用"
    try:
        base = idir.resolve()
        fpath = (base / f"{ind_id}.json").resolve()
        fpath.relative_to(base)
        if not fpath.is_file():
            return None, "指标文件不存在"
        raw_bytes = fpath.read_bytes()
        if len(raw_bytes) > MAX_FILE_BYTES:
            return None, f"指标文件超过上限（{MAX_FILE_BYTES // 1024} KB）"
        raw_obj = json.loads(raw_bytes.decode("utf-8"))
        spec, err = validate_spec(raw_obj)
        if err:
            return None, err
        return spec, None
    except Exception as exc:  # noqa: BLE001
        return None, f"解析失败：{exc}"


def list_custom_indicators(ctx: Any) -> Dict[str, Any]:
    cfg = _read_config(ctx)
    hidden = set(cfg.get("hidden_ids") or ())
    meta_by_id = {str(x["id"]): x for x in (cfg.get("items") or []) if x.get("id")}
    idir = _indicators_dir(ctx)
    items: List[Dict[str, Any]] = []
    seen: set[str] = set()

    candidate_ids: List[str] = []
    for mid in meta_by_id:
        if mid not in hidden and mid not in seen:
            seen.add(mid)
            candidate_ids.append(mid)
    if idir is not None and idir.is_dir():
        try:
            for p in sorted(idir.glob("*.json"), key=lambda x: x.name):
                sid = p.stem.strip().lower()
                if IND_ID_RE.fullmatch(sid) and sid not in hidden and sid not in seen:
                    seen.add(sid)
                    candidate_ids.append(sid)
        except OSError:
            pass

    for sid in candidate_ids:
        meta = meta_by_id.get(sid) or {}
        spec, err = _read_indicator_file(ctx, sid)
        if spec is not None:
            items.append({
                "id": sid,
                "name": spec["name"],
                "status": "ok",
                "error": "",
                "updated_at": str(meta.get("updated_at") or ""),
                "spec": spec,
            })
        else:
            items.append({
                "id": sid,
                "name": str(meta.get("name") or sid),
                "status": "error",
                "error": err or "未知错误",
                "updated_at": str(meta.get("updated_at") or ""),
                "spec": None,
            })

    return {
        "ok": True,
        "items": items,
        "config": {
            "hidden_ids": sorted(hidden),
            "count": len(items),
            "example": EXAMPLE_SPEC,
        },
    }


def save_custom_indicator(ctx: Any, raw: Any) -> Dict[str, Any]:
    spec, err = validate_spec(raw)
    if err or spec is None:
        raise HTTPException(status_code=400, detail=err or "指标定义校验失败")
    if not callable(writer := getattr(ctx, "data_write_text", None)):
        raise HTTPException(status_code=503, detail="插件文件写通道未就绪（ctx.data_write_text）")
    sid = spec["id"]
    writer(f"indicators/{sid}.json", json.dumps(spec, ensure_ascii=False, indent=2))
    cfg = _read_config(ctx)
    rec = {"id": sid, "name": spec["name"], "updated_at": _now()}
    cfg["items"] = [x for x in (cfg.get("items") or []) if str(x.get("id") or "") != sid] + [rec]
    cfg["hidden_ids"] = [x for x in (cfg.get("hidden_ids") or []) if x != sid]
    _write_config(ctx, cfg)
    res = list_custom_indicators(ctx)
    return {
        "ok": True,
        "item": next((x for x in res["items"] if x["id"] == sid), {"id": sid, "name": spec["name"], "status": "ok", "error": "", "spec": spec}),
        "items": res["items"],
        "config": res["config"],
    }


def delete_custom_indicator(ctx: Any, ind_id: str) -> Dict[str, Any]:
    sid = str(ind_id or "").strip().lower()
    if not IND_ID_RE.fullmatch(sid):
        raise HTTPException(status_code=400, detail=f"非法指标 ID：{sid!r}")
    cfg = _read_config(ctx)
    idir = _indicators_dir(ctx)
    before = len(cfg.get("items") or [])
    cfg["items"] = [x for x in (cfg.get("items") or []) if str(x.get("id") or "") != sid]
    has_disk = bool(idir is not None and (idir / f"{sid}.json").is_file())
    hidden = list(cfg.get("hidden_ids") or [])
    if has_disk and sid not in hidden:
        hidden.append(sid)
    cfg["hidden_ids"] = hidden
    if len(cfg["items"]) == before and not has_disk:
        raise HTTPException(status_code=404, detail=f"未找到自定义指标：{sid}")
    _write_config(ctx, cfg)
    res = list_custom_indicators(ctx)
    return {"ok": True, "deleted": sid, "items": res["items"], "config": res["config"]}
