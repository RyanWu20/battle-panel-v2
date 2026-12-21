# -*- coding: utf-8 -*-
"""dashboard 全局股票/ETF/板块搜索构建器。"""
from __future__ import annotations

import contextlib
import heapq
import re
import threading
import unicodedata
from typing import Any, Dict, List, Tuple

from app.core.contract import is_replay as _core_is_replay
from app.shared.codes import suffix_of as _suffix_of
from app.shared.panel_io import name_index as _name_index
from app.shared.plugin_kit import load_sibling_module

_PY_FALLBACK = load_sibling_module(__file__, __package__ or "", "dashboard", "pinyin_fallback")
SEARCH_LIMIT_DEFAULT, SEARCH_LIMIT_MAX = 20, 50


def _is_sim_replay(ctx: Any) -> bool:
    if callable(fn := getattr(getattr(ctx, "sim", None), "is_replay", None) if ctx is not None else None):
        with contextlib.suppress(Exception):
            return bool(fn())
    return bool(_core_is_replay())


def _search_global(ctx: Any, keyword: str, limit: int) -> List[Dict[str, Any]]:
    if _is_sim_replay(ctx) or not callable(fn := getattr(getattr(ctx, "quotes", None), "search_global_symbols", None)):
        return []
    try:
        rows = fn(keyword, limit=limit)
    except TypeError:
        try:
            rows = fn(keyword)
        except Exception:  # noqa: BLE001
            return []
    except Exception:  # noqa: BLE001
        return []
    return list(rows) if isinstance(rows, (list, tuple)) else []


def _base_code_low(code: str) -> str:
    low = code.lower()
    return low.rsplit(".", 1)[0] if low.endswith((".sh", ".sz", ".bj", ".us", ".hk")) else low


def _json_subdict(ctx: Any, doc_name: str, key: str) -> Dict[str, Any]:
    if not callable(reader := getattr(ctx, "json_read", None)):
        return {}
    try:
        data = reader(doc_name)
    except Exception:  # noqa: BLE001
        return {}
    return sub if isinstance(data, dict) and isinstance(sub := data.get(key), dict) else {}


def _code_hit(token: str, code6: str, full: str) -> bool:
    """数字：代码前缀命中，≥3 位再放开为包含（兼容尾号检索）；含字母（600519.sh 等）：在完整代码里包含。"""
    if not token:
        return False
    return (code6.startswith(token) or (len(token) >= 3 and token in code6)) if token.isdigit() else (token in full)


def _text_hit(token: str, low: str, pf: str, pi: str) -> bool:
    """名称 / 全拼 / 首字母：≥2 位任意包含；单个汉字按名称包含；单个字母只按首字母前缀。"""
    if not token or token.isdigit():
        return False
    if len(token) == 1:
        return (token in low) if not token.isascii() else pi.startswith(token)
    return token in low or token in pf or token in pi


_MKT_PREFIX_RE = re.compile(r"^(?:sh|sz|bj)(\d{6})$")
_MKT_SUFFIX_RE = re.compile(r"^(\d{6})\.(?:sh|sz|bj)$")


def _norm_token(token: str) -> str:
    """sh600519 / 600519.sh → 600519（常见平台的代码输入写法）。"""
    return m.group(1) if (m := _MKT_PREFIX_RE.match(token) or _MKT_SUFFIX_RE.match(token)) else token


def _norm_text(s: Any) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s or ""))).lower()


def _search_sectors(ctx: Any, keyword: str, keyword_lower: str, limit: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        conn = ctx.db_read("amv_board.db")
    except Exception:  # noqa: BLE001
        return out
    py, kw_norm = _json_subdict(ctx, "pinyin_index", "items"), _norm_token(_norm_text(keyword))
    try:
        for level, code, name in conn.execute("SELECT level, code, name FROM sector_meta"):
            if not name:
                continue
            p = py.get(str(name)) or _PY_FALLBACK.pinyin_of(str(name))
            if _code_hit(kw_norm, str(code), str(code).lower()) or _text_hit(kw_norm, _norm_text(name), str(p.get("f") or ""), str(p.get("i") or "")):
                out.append({"code": code, "name": name, "level": level, "kind": "板块"})
    except Exception:  # noqa: BLE001
        out = []
    finally:
        with contextlib.suppress(Exception):
            conn.close()
    out.sort(key=lambda x: (0 if (str(x["name"]).lower().startswith(keyword_lower) or str(x["code"]).lower().startswith(keyword_lower)) else 1, len(str(x["name"]))))
    return out[:limit]


_IDX_LOCK = threading.Lock()
_IDX: Dict[str, Any] = {"names": None, "etfs": None, "py": None, "rows": ()}


def _kind_of(c6: str, suffix: str) -> str:
    return ("板块" if (suffix == "SH" and c6[:3] in ("880", "881", "884", "885")) else
            "ETF" if ((suffix == "SH" and c6[:1] == "5") or (suffix == "SZ" and c6[:1] == "1")) else "股票")


def _index_rows(ctx: Any) -> Tuple[Any, ...]:
    """预计算检索行（名称归一化 + 拼音），名表 / 拼音表文件不变时整个进程只建一次。

    json_read 每次返回浅拷贝，内层 names / etfs / items 对象在文件未变时恒为同一个，
    用 `is` 比对即可判定缓存有效；文件更新后下一次搜索自动重建。
    """
    names_raw, etfs_raw, py = _json_subdict(ctx, "stock_names", "names"), _json_subdict(ctx, "stock_names", "etfs"), _json_subdict(ctx, "pinyin_index", "items")
    cur = _IDX
    same = lambda a, b: a is b or (not a and not b)  # noqa: E731 - 缺段时 _json_subdict 每次给新的空 dict
    if same(cur["names"], names_raw) and same(cur["etfs"], etfs_raw) and same(cur["py"], py) and cur["rows"]:
        return cur["rows"]
    merged: Dict[str, str] = {}
    for src in (etfs_raw, names_raw):  # 个股覆盖 ETF 段同码
        for key, val in src.items():
            nm = val.get("name") if isinstance(val, dict) else val
            if nm and (c6 := str(key).split(".", 1)[0]):
                merged[c6] = str(nm)
    rows: List[Tuple[Any, ...]] = []
    for c6, label in merged.items():
        if (suffix := _suffix_of(c6)) is None:
            continue
        p = py.get(label) or _PY_FALLBACK.pinyin_of(label)
        rows.append((c6, f"{c6}.{suffix}", label, f"{c6}.{suffix}".lower(), _norm_text(label), str(p.get("f") or ""), str(p.get("i") or ""), _kind_of(c6, suffix)))
    out = tuple(rows)
    with _IDX_LOCK:
        cur.update(names=names_raw, etfs=etfs_raw, py=py, rows=out)
    return out


def build_search(ctx: Any, q: Any = "", limit: Any = None) -> Dict[str, Any]:
    keyword = str(q or "").strip().replace("　", " ")
    if not keyword:
        return {"q": "", "stocks": [], "sectors": []}
    keyword_lower = keyword.lower()
    tokens = [_norm_token(_norm_text(t)) for t in keyword.split() if t.strip()]
    kw_norm = _norm_token(_norm_text(keyword))
    try:
        limit_n = max(1, min(int(limit or SEARCH_LIMIT_DEFAULT), SEARCH_LIMIT_MAX))
    except (TypeError, ValueError):
        limit_n = SEARCH_LIMIT_DEFAULT
    head, seen_codes = (tokens[0] if tokens else kw_norm), set()
    head_digit = head.isdigit()

    def _local_rank(row: Tuple[Any, ...]):
        c6, full_code, label, full_low, low, pf, pi, kind = row
        is_exact = c6 == kw_norm or full_low == kw_norm or low == kw_norm
        cp = (0 if c6.startswith(head) else (1 if c6.endswith(head) else 2)) if head_digit else 1
        is_pref = (head_digit and cp <= 1) or c6.startswith(head) or low.startswith(head)
        is_py = pi.startswith(head) or pf.startswith(head)
        return (0 if is_exact else (1 if is_pref else (2 if is_py else 3)), 0 if kind == "股票" else (1 if kind == "ETF" else 2), cp, 0 if (kind == "ETF" or head_digit) else len(label), c6)  # 数字检索同档内按代码升序

    hits: List[Tuple[Any, ...]] = []
    for row in _index_rows(ctx):
        c6, full_low, low, pf, pi = row[0], row[3], row[4], row[5], row[6]
        for t in tokens:
            if not (_code_hit(t, c6, full_low) or _text_hit(t, low, pf, pi)):
                break
        else:
            hits.append((_local_rank(row), row))
    stocks: List[Dict[str, Any]] = []
    local_rank: Dict[str, Tuple[Any, ...]] = {}
    for rk, row in heapq.nsmallest(limit_n, hits, key=lambda x: x[0]):
        seen_codes.add(row[1].upper())
        local_rank[row[1]] = rk
        stocks.append({"code": row[1], "name": row[2], "kind": row[7]})

    global_meta: Dict[str, Tuple[int, bool, str]] = {}
    for g_idx, raw in enumerate(_search_global(ctx, keyword, limit_n)):
        if isinstance(raw, dict) and (g_code := str(raw.get("code") or "").strip()) and g_code.upper() not in seen_codes:
            seen_codes.add(g_code.upper())
            global_meta[g_code] = (g_idx, bool(raw.get("exact")), _norm_text(raw.get("ex_code") or ""))
            stocks.append({"code": g_code, "name": str(raw.get("name") or g_code).strip(), "kind": str(raw.get("kind") or "外盘").strip() or "外盘"})

    def _rank(x: Dict[str, Any]):
        code, nm2, kind_val = x["code"], x["name"], x.get("kind") or ""
        if (lr := local_rank.get(code)) is not None:
            return lr
        code_low, base_low, nm2_low = code.lower(), _base_code_low(code), _norm_text(nm2)
        if (g_info := global_meta.get(code)) is not None:
            g_idx, g_exact, g_ex = g_info
            if kind_val == "美股":  # 美股一律垫底：本地 A 股 / ETF / 港股命中全部排在它前面（无其它命中时仍照常展示）
                return (4, 3, 0, g_idx, code)
            hk_exact = kind_val == "港股" and kw_norm.isdigit() and 4 <= len(kw_norm) <= 5 and base_low.isdigit() and base_low.lstrip("0") == kw_norm.lstrip("0")
            is_exact = g_exact or base_low == kw_norm or code_low == kw_norm or (bool(g_ex) and g_ex == kw_norm) or nm2_low == kw_norm or hk_exact
            hk_pref = kind_val == "港股" and head.isdigit() and len(head) >= 3 and (base_low.startswith(head) or base_low.endswith(head))
            is_pref = base_low.startswith(head) or code_low.startswith(head) or (bool(g_ex) and g_ex.startswith(head)) or nm2_low.startswith(head) or hk_pref
            return (0 if is_exact else (1 if is_pref else 3), 3, 0, g_idx, code)
        return (3, 3, 0, len(nm2), code)  # 非本地非全球元数据的兜底（不会出现）

    stocks.sort(key=_rank)
    return {"q": keyword, "stocks": stocks[:limit_n], "sectors": _search_sectors(ctx, keyword, keyword_lower, limit_n)}
