# -*- coding: utf-8 -*-
"""个股打分引擎路径与 profile 状态中心（production / portable 幂等切换）。"""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import numpy as np
import pandas as pd

TOOLS_DIR = Path(__file__).resolve().parents[2]
ROOT = Path(__file__).resolve().parents[3]
for _p in (str(ROOT), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools._common import default_ws, fmt_d10  # noqa: E402
from tools.fin_assistant import fin_paths  # noqa: E402

VALID_PROFILES = ("production", "portable")
MIN_XS = 30
MIN_BARS = 60
STALE_BARS = 5
KLINE_LOOKBACK_DAYS = 350
MCAP_TIER_SMALL = 0
MCAP_TIER_MID_SMALL = 1
MCAP_TIER_LARGE_CORE = 2
V5_WAVE_LABELS = {0: '未入多头', 1: '第1波·建仓', 2: '第2波·拉升鱼身', 3: '第3波·冲刺鱼尾'}
V6_BRICK_PATTERN_LABELS = {0: '', 1: '砖形N型起跳', 2: '砖形横盘起跳', 3: '砖形波段反包'}
_BALANCED_ZG_PRESET = {'centipede_mode': 'pen_lin', 'dead_fish_mode': 'cap779', 'trap_mode': 's1_5d_649', 'turn_mode': 'ty3_779', 'doubled_60d_mode': 'cap649'}

PROFILE: str = "production"
WS: Path = default_ws()
TOOLS: Path = TOOLS_DIR
DATA_DIR: Path = default_ws() / "data"
PANEL_DIR: Path = DATA_DIR / "panel"
DB_AMV: Path = DATA_DIR / "amv_board.db"
DB_TRACK: Path = DATA_DIR / "track_pool.db"
DB_THS: Path = DATA_DIR / "ths_board.db"
MAINLINE_V3_JSON: Path = PANEL_DIR / "amv_mainline_v3_latest.json"
MAINLINE_JSON: Path = PANEL_DIR / "amv_mainline_latest.json"
STOCK_NAMES_JSON: Path = DATA_DIR / "stock_names.json"
CONFIG_PATH: Path = TOOLS_DIR / "score" / "stock_score_config.json"
DEFAULT_OUT: Path = DATA_DIR / "panel_v2" / "score"
ASOF_OVERRIDE: Optional[str] = None
_YWL_FN = None
DEFAULT_CONFIG: Dict[str, Any] = {}

_STATE_KEYS = (
    "PROFILE", "WS", "TOOLS", "TOOLS_DIR", "ROOT", "DATA_DIR", "PANEL_DIR",
    "DB_AMV", "DB_TRACK", "DB_THS", "MAINLINE_V3_JSON", "MAINLINE_JSON",
    "STOCK_NAMES_JSON", "CONFIG_PATH", "DEFAULT_OUT", "ASOF_OVERRIDE",
    "MIN_XS", "MIN_BARS", "STALE_BARS", "KLINE_LOOKBACK_DAYS",
    "MCAP_TIER_SMALL", "MCAP_TIER_MID_SMALL", "MCAP_TIER_LARGE_CORE",
    "V5_WAVE_LABELS", "V6_BRICK_PATTERN_LABELS", "_BALANCED_ZG_PRESET",
)
_REGISTERED: list = []


def _resolve_profile(profile: Optional[str], data_dir: Optional[Path]) -> str:
    if profile is not None and str(profile).strip():
        p = str(profile).strip().lower()
        if p not in VALID_PROFILES:
            raise ValueError(f"Unsupported profile {profile!r}; expected one of {VALID_PROFILES}")
        return p
    return "portable" if data_dir is not None else "production"


def configure_paths(
    data_dir: Optional[Path] = None,
    panel_dir: Optional[Path] = None,
    asof: Optional[str] = None,
    profile: Optional[str] = None,
    config_path: Optional[Path] = None,
) -> None:
    """幂等设置路径与 profile；无参调用严格回到 production 默认口径。"""
    global PROFILE, WS, TOOLS, DATA_DIR, PANEL_DIR, DB_AMV, DB_TRACK, DB_THS
    global MAINLINE_V3_JSON, MAINLINE_JSON, STOCK_NAMES_JSON, CONFIG_PATH, DEFAULT_OUT, ASOF_OVERRIDE, _YWL_FN
    prof = _resolve_profile(profile, data_dir)
    ws_env = os.environ.get("PANEL_V2_WS") or os.environ.get("DSH_WORKSPACE")
    WS = Path(ws_env).expanduser().resolve() if ws_env else default_ws()
    if data_dir is not None:
        DATA_DIR = Path(data_dir).expanduser().resolve()
    PANEL_DIR = Path(panel_dir).expanduser().resolve() if panel_dir is not None else (DATA_DIR / "panel")
    DB_AMV, DB_TRACK, DB_THS = DATA_DIR / "amv_board.db", DATA_DIR / "track_pool.db", DATA_DIR / "ths_board.db"
    MAINLINE_V3_JSON = PANEL_DIR / "amv_mainline_v3_latest.json"
    MAINLINE_JSON = PANEL_DIR / "amv_mainline_latest.json"
    STOCK_NAMES_JSON = DATA_DIR / "stock_names.json"
    TOOLS = fin_paths.legacy_tools_dir(WS) if prof == "production" else TOOLS_DIR
    PROFILE = prof
    if config_path is not None:
        CONFIG_PATH = Path(config_path).expanduser().resolve()
    elif prof == "production" and (fin_paths.legacy_tools_dir(WS) / "stock_score_config.json").is_file():
        CONFIG_PATH = fin_paths.legacy_tools_dir(WS) / "stock_score_config.json"
    else:
        CONFIG_PATH = TOOLS_DIR / "score" / "stock_score_config.json"
    DEFAULT_OUT = (
        Path(os.environ["PANEL_V2_OUT_DIR"]).expanduser().resolve()
        if os.environ.get("PANEL_V2_OUT_DIR") else (DATA_DIR / "panel_v2")
    ) / "score"
    s = str(asof or "").strip()
    ASOF_OVERRIDE = (fmt_d10(s) or s) if s else None
    _YWL_FN = None
    sync_registered()


def register_module(mod) -> None:
    if mod not in _REGISTERED:
        _REGISTERED.append(mod)
    g = globals()
    for k in _STATE_KEYS:
        setattr(mod, k, g[k])


def sync_registered() -> None:
    g = globals()
    for mod in list(_REGISTERED):
        for k in _STATE_KEYS:
            setattr(mod, k, g[k])


def _load_ywl_fn():
    """按当前 profile 载入黄白线实现（production=engine/common，portable=app/lib）。"""
    global _YWL_FN
    if _YWL_FN is not None:
        return _YWL_FN
    candidates = (
        [WS / "engine" / "common" / "indicators.py", ROOT / "app" / "lib" / "indicators.py"]
        if PROFILE == "production"
        else [ROOT / "app" / "lib" / "indicators.py", WS / "engine" / "common" / "indicators.py"]
    )
    ind_path = next((p for p in candidates if p.is_file()), None)
    if ind_path is None:
        raise ImportError(f"黄白线指标模块不存在: {candidates}")
    spec = importlib.util.spec_from_file_location("_score_v3_indicators", str(ind_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"无法载入 {ind_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _YWL_FN = getattr(mod, "yellow_white_lines")
    return _YWL_FN


def _load_prod_panel(start_ymd: str, end_ymd: str, codes_ts: Sequence[str]) -> pd.DataFrame:
    """production 口径：延迟导入主仓 track_data.get_panel（前复权 + PIT 流通股本）。"""
    legacy_tools = fin_paths.legacy_tools_dir(WS)
    lt = str(legacy_tools)
    if lt not in sys.path:
        sys.path.insert(0, lt)
    os.environ["TRACK_DATA_READONLY"] = "1"
    import track_data  # noqa: PLC0415
    return track_data.get_panel(
        start=start_ymd, end=end_ymd, codes=list(codes_ts),
        with_float_shares=True, verbose=False,
    )


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect("file:%s?mode=ro" % str(path).replace("\\", "/"), uri=True)


def log(msg: str) -> None:
    print("[score] %s" % msg, flush=True)


def ts_code_of(code6: str) -> str:
    c = code6.strip()
    if c.startswith(("60", "68")):
        return c + ".SH"
    if c.startswith(("00", "30")):
        return c + ".SZ"
    return c + ".BJ"


def _deep_merge(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    """递归合并嵌套 dict 配置，防止部分覆写丢失子项默认值。"""
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(path) if path is not None else Path(CONFIG_PATH)
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("version", 1) >= 3:
                if raw.get("profile") == "balanced" and "zg_v4" not in raw:
                    cfg["zg_v4"].update(_BALANCED_ZG_PRESET)
                _deep_merge(cfg, raw)
        except Exception:
            pass
    return cfg


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _price_decimals(ts_code: str) -> int:
    return 3 if str(ts_code or "").split(".")[0].startswith(("5", "15", "16", "18")) else 2


def _load_kline_panel_ro(db_track: Path, start_ymd: str, end_ymd: str, codes_ts: Sequence[str]) -> pd.DataFrame:
    with contextlib.closing(ro(db_track)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        has_factor, params, codes_l = "factor" in tables, [start_ymd, end_ymd], list(codes_ts)
        sql = ("SELECT k.ts_code, k.trade_date, k.open, k.high, k.low, k.close, k.vol, k.amount, f.qfq_scale, f.qfq_offset FROM kline k LEFT JOIN factor f ON k.ts_code=f.ts_code AND k.trade_date=f.trade_date WHERE k.trade_date>=? AND k.trade_date<=?" if has_factor else "SELECT ts_code, trade_date, open, high, low, close, vol, amount FROM kline WHERE trade_date>=? AND trade_date<=?")
        if codes_l:
            col_ref = "k.ts_code" if has_factor else "ts_code"
            sql += f" AND {col_ref} IN ({','.join('?' * len(codes_l))})" if len(codes_l) <= 900 else f" AND {col_ref} IN (SELECT value FROM json_each(?))"
            params.extend(codes_l) if len(codes_l) <= 900 else params.append(json.dumps(codes_l, ensure_ascii=False))
        rows = conn.execute(sql + " ORDER BY 1, 2", params).fetchall()
        _pick = lambda tbl, *cs: next((c for c in cs if c in {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}), "")
        anchor_map, ev_gb = {}, {}
        if "float_anchor" in tables and (cc := _pick("float_anchor", "ts_code", "code")) and _pick("float_anchor", "float_shares"):
            anchor_map = {(cs if "." in cs else ts_code_of(cs)): float(sh) for raw_c, sh in conn.execute(f"SELECT {cc}, float_shares FROM float_anchor WHERE float_shares > 0").fetchall() if (cs := str(raw_c or "").strip())}
        if "float_shares_events" in tables and (ec_col := _pick("float_shares_events", "ts_code", "code")) and (ed_col := _pick("float_shares_events", "eff_date", "ex_date")) and _pick("float_shares_events", "float_shares"):
            tmp_ev: Dict[str, Tuple[List[int], List[float]]] = {}
            for raw_c, raw_d, sh in conn.execute(f"SELECT {ec_col}, {ed_col}, float_shares FROM float_shares_events WHERE float_shares IS NOT NULL AND float_shares > 0 ORDER BY 1, 2").fetchall():
                cs, ds = str(raw_c or "").strip(), str(raw_d or "").replace("-", "").strip()[:8]
                if cs and len(ds) == 8 and ds.isdigit():
                    ks_l, vs_l = tmp_ev.setdefault(cs if "." in cs else ts_code_of(cs), ([], []))
                    ks_l.append(int(ds))
                    vs_l.append(float(sh))
            ev_gb = {ts: (np.asarray(ks_l, dtype=np.int64), np.asarray(vs_l, dtype=np.float64)) for ts, (ks_l, vs_l) in tmp_ev.items()}
    if not rows:
        return pd.DataFrame(columns=["ts_code", "trade_date", "open", "high", "low", "close", "close_raw", "vol", "amount", "float_shares"])
    cols_df = ["ts_code", "trade_date", "open", "high", "low", "close_raw", "vol", "amount"] + (["sc", "of"] if has_factor else [])
    df = pd.DataFrame(rows, columns=cols_df)
    for c_num in cols_df[2:]:
        df[c_num] = pd.to_numeric(df[c_num], errors="coerce").astype("float64")
    if has_factor:
        df = df[~(df["sc"].isna() | df["of"].isna())].copy()
        p10, sc, of = np.power(10.0, np.fromiter((_price_decimals(c) for c in df["ts_code"]), dtype="float64", count=len(df))), df.pop("sc").to_numpy(), df.pop("of").to_numpy()
        df["close"] = np.round((df["close_raw"].to_numpy() * sc + of) * p10) / p10
        for col in ("open", "high", "low"):
            df[col] = np.round((df[col].to_numpy() * sc + of) * p10) / p10
    else:
        df["close"] = df["close_raw"].copy()
    if not ev_gb:
        df["float_shares"] = df["ts_code"].map(anchor_map).astype("float64")
    else:
        fsh, d_int = np.full(len(df), np.nan, dtype="float64"), pd.to_numeric(df["trade_date"].astype(str).str.replace("-", "", regex=False).str.slice(0, 8), errors="coerce").fillna(0).to_numpy(dtype=np.int64)
        for ts, idx in df.groupby("ts_code", sort=False).indices.items():
            if ts in ev_gb:
                ks, vs = ev_gb[ts]
                if np.any(ok := (pos := np.searchsorted(ks, d_int[idx], side="right") - 1) >= 0):
                    fsh[idx[ok]] = vs[pos[ok]]
            elif ts in anchor_map:
                fsh[idx] = anchor_map[ts]
        df["float_shares"] = fsh
    return df.reset_index(drop=True)

DATA_DIR = (
    Path(os.environ["PANEL_V2_DATA_DIR"]).expanduser().resolve()
    if os.environ.get("PANEL_V2_DATA_DIR") else (WS / "data")
)
configure_paths(profile="production")
DEFAULT_CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.is_file() else {}
