# -*- coding: utf-8 -*-
"""fupan_v3/config.py · 中立路径配置、动态 monkeypatch 桥接、时区与通用基础函数（经 fin_paths 单一收口）。"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_PANEL_V2_ROOT = Path(__file__).resolve().parents[2]
if str(_PANEL_V2_ROOT) not in sys.path:
    sys.path.insert(0, str(_PANEL_V2_ROOT))

from tools.fin_assistant import fin_paths  # noqa: E402

DEFAULT_ROOT = fin_paths.DEFAULT_WS_DIR
TOOLS_DIR = fin_paths.legacy_tools_dir(DEFAULT_ROOT)
SH_TZ = dt.timezone(dt.timedelta(hours=8))

BRIEF_MAX_BYTES = 16384
CANDIDATES_MAX_BYTES = 6144

# 严禁消费冻结于 2026-12-04 的 twin_mae；5m 暗中派发已于 2026-12-19 退役
FORBIDDEN_RISK_KEYS = ("mae5_p50", "mae5_p80", "mae_tier", "twin_asof", "twin_mae")
# 严禁读取断更于 2026-11-06 的本地日线源充当 T 日跨资产或逆回购行情
BANNED_STALE_KLINE_SOURCES = ("vipdoc", "track_pool.db::kline")

_V3_STATE_CN: Dict[str, str] = {
    "NON_MAINLINE": "非主线",
    "ACCELERATING": "加速主升",
    "MAIN_UP": "主升期",
    "ESTABLISHED": "趋势确立",
    "BENIGN_PULLBACK": "良性分歧",
    "EMERGING": "右侧萌芽",
    "CROWDED_WARN": "高位拥挤预警",
    "BROKEN_EXIT": "破位走坏",
    "TRUE_BROKEN": "破位走坏",
    "BROKEN": "破位走坏",
    "PASSIVE_FADED_D": "缩量退潮",
    "WATCH": "观察",
    "WEAK": "弱势",
    "INCUBATE": "观察孵化",
    "DIVERGE": "高位分歧",
    "FADE": "退潮观察",
    "ARCHIVED": "已证伪归档",
    "TIER1_UP_LEADER": "领涨先锋",
    "TIER2_WEIGHT_LEADER": "容量中军",
    "TIER3_FOLLOWER_ACTIVE": "活跃跟风",
    "TIER3_WEAK_LAGGARD": "后排掉队",
}
_V3_STATE_RE = re.compile(
    r"\b(" + "|".join(sorted(_V3_STATE_CN.keys(), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def ensure_legacy_tools_syspath(tools_dir: Optional[Path] = None) -> None:
    target = Path(tools_dir) if tools_dir is not None else TOOLS_DIR
    if target.is_dir() and str(target) not in sys.path:
        sys.path.insert(0, str(target))


def _v3_cn(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return "观察"
    up = s.upper()
    if up in _V3_STATE_CN:
        return _V3_STATE_CN[up]
    return _V3_STATE_RE.sub(lambda m: _V3_STATE_CN.get(m.group(1).upper(), m.group(1)), s)


def _norm_date8(raw: str) -> str:
    s = str(raw or "").strip().replace("-", "").replace("/", "")
    if len(s) != 8 or not s.isdigit():
        raise ValueError(f"非法日期：{raw!r}（需要 YYYYMMDD 或 YYYY-MM-DD）")
    dt.datetime.strptime(s, "%Y%m%d")
    return s


def _dash(d8: str) -> str:
    c = _norm_date8(d8)
    return f"{c[:4]}-{c[4:6]}-{c[6:8]}"


def _read_json(path: Path) -> Tuple[Optional[Any], Optional[str]]:
    if not path or not Path(path).is_file():
        return None, "missing"
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig")), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


def _ro_connect(path: Path) -> Optional[sqlite3.Connection]:
    if not path or not Path(path).is_file():
        return None
    p = Path(path)
    uri = f"file:{p.as_posix()}?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=10)
        con.execute("SELECT 1")
        return con
    except sqlite3.Error:
        try:
            return sqlite3.connect(str(p), timeout=10)
        except sqlite3.Error:
            return None


def _fmt_num(v: Any, nd: int = 2, signed: bool = False) -> str:
    if v is None or v == "":
        return "—"
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(x) < 0.5 * (10 ** (-nd)):
        x = 0.0
    return f"{x:+,.{nd}f}" if signed else f"{x:,.{nd}f}"


def _fmt_pct(v: Any, nd: int = 2, signed: bool = True) -> str:
    s = _fmt_num(v, nd=nd, signed=signed)
    return "—" if s == "—" else f"{s}%"


def _trim_utf8(text: str, max_bytes: int, suffix: str = "\n（已按预算裁剪）\n") -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    budget = max(64, max_bytes - len(suffix.encode("utf-8")))
    out: List[str] = []
    used = 0
    for ln in text.splitlines(keepends=True):
        b = len(ln.encode("utf-8"))
        if used + b > budget:
            break
        out.append(ln)
        used += b
    return "".join(out).rstrip() + suffix


def _code6(raw: Any) -> str:
    s = str(raw or "").strip()
    m = re.search(r"(\d{6})", s)
    return m.group(1) if m else s


def shanghai_epoch(d8: str, hh: int, mm: int, ss: int = 0) -> int:
    d = dt.datetime.strptime(_norm_date8(d8), "%Y%m%d").date()
    return int(dt.datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=SH_TZ).timestamp())


def _pick_path(mod: Any, attr: str, default_under_default_root: Path, fallback_under_root: Path) -> Path:
    val = getattr(mod, attr, None) if mod is not None else None
    if val is None:
        return fallback_under_root
    p = Path(val)
    mod_root = Path(getattr(mod, "ROOT", DEFAULT_ROOT)) if mod is not None else DEFAULT_ROOT
    if mod_root != DEFAULT_ROOT and p == default_under_default_root:
        return fallback_under_root
    return p


@dataclass
class FupanConfig:
    tools_dir: Path = TOOLS_DIR
    root: Path = DEFAULT_ROOT
    panel_dir: Path = DEFAULT_ROOT / "data" / "panel"
    panel_v2_dir: Path = DEFAULT_ROOT / "data" / "panel_v2"
    tmp_dir: Path = DEFAULT_ROOT / "OH-Works" / "临时文件"
    review_dir: Path = fin_paths.legacy_daily_review_dir(DEFAULT_ROOT)
    news_db: Path = DEFAULT_ROOT / "data" / "news" / "news.db"
    amv_db: Path = DEFAULT_ROOT / "data" / "amv_board.db"
    ths_db: Path = DEFAULT_ROOT / "data" / "ths_board.db"
    index_db: Path = DEFAULT_ROOT / "data" / "ths_index.db"
    track_db: Path = DEFAULT_ROOT / "data" / "track_pool.db"
    hcl_path: Path = DEFAULT_ROOT / "data" / "hcl_latest.json"
    event_ledger_dir: Path = fin_paths.legacy_event_ledger_dir(DEFAULT_ROOT)
    story_ledger_path: Path = DEFAULT_ROOT / "data" / "panel" / "story_ledger.json"
    brief_max_bytes: int = BRIEF_MAX_BYTES
    candidates_max_bytes: int = CANDIDATES_MAX_BYTES

    @classmethod
    def from_module(cls, mod: Any = None) -> "FupanConfig":
        root = Path(getattr(mod, "ROOT", DEFAULT_ROOT)) if mod is not None else DEFAULT_ROOT
        panel = _pick_path(mod, "PANEL_DIR", DEFAULT_ROOT / "data" / "panel", root / "data" / "panel")
        panel_v2 = _pick_path(mod, "PANEL_V2_DIR", DEFAULT_ROOT / "data" / "panel_v2", root / "data" / "panel_v2")
        return cls(
            tools_dir=Path(getattr(mod, "TOOLS_DIR", TOOLS_DIR)) if mod is not None else TOOLS_DIR,
            root=root,
            panel_dir=panel,
            panel_v2_dir=panel_v2,
            tmp_dir=_pick_path(mod, "TMP_DIR", DEFAULT_ROOT / "OH-Works" / "临时文件", root / "OH-Works" / "临时文件"),
            review_dir=_pick_path(mod, "REVIEW_DIR", fin_paths.legacy_daily_review_dir(DEFAULT_ROOT), fin_paths.legacy_daily_review_dir(root)),
            news_db=_pick_path(mod, "NEWS_DB", DEFAULT_ROOT / "data" / "news" / "news.db", root / "data" / "news" / "news.db"),
            amv_db=_pick_path(mod, "AMV_DB", DEFAULT_ROOT / "data" / "amv_board.db", root / "data" / "amv_board.db"),
            ths_db=_pick_path(mod, "THS_DB", DEFAULT_ROOT / "data" / "ths_board.db", root / "data" / "ths_board.db"),
            index_db=_pick_path(mod, "INDEX_DB", DEFAULT_ROOT / "data" / "ths_index.db", root / "data" / "ths_index.db"),
            track_db=_pick_path(mod, "TRACK_DB", DEFAULT_ROOT / "data" / "track_pool.db", root / "data" / "track_pool.db"),
            hcl_path=_pick_path(mod, "HCL_PATH", DEFAULT_ROOT / "data" / "hcl_latest.json", root / "data" / "hcl_latest.json"),
            event_ledger_dir=_pick_path(mod, "EVENT_LEDGER_DIR", fin_paths.legacy_event_ledger_dir(DEFAULT_ROOT), fin_paths.legacy_event_ledger_dir(root)),
            story_ledger_path=_pick_path(mod, "STORY_LEDGER_PATH", DEFAULT_ROOT / "data" / "panel" / "story_ledger.json", panel / "story_ledger.json"),
            brief_max_bytes=int(getattr(mod, "BRIEF_MAX_BYTES", BRIEF_MAX_BYTES)) if mod is not None else BRIEF_MAX_BYTES,
            candidates_max_bytes=int(getattr(mod, "CANDIDATES_MAX_BYTES", CANDIDATES_MAX_BYTES)) if mod is not None else CANDIDATES_MAX_BYTES,
        )


@dataclass
class PostcloseConfig:
    tools_dir: Path = TOOLS_DIR
    root: Path = DEFAULT_ROOT
    tmp_dir: Path = DEFAULT_ROOT / "OH-Works" / "临时文件"
    review_dir: Path = fin_paths.legacy_daily_review_dir(DEFAULT_ROOT)
    mp_dir: Path = fin_paths.legacy_wechat_dir(DEFAULT_ROOT)
    mp_drafts: Path = fin_paths.legacy_wechat_dir(DEFAULT_ROOT) / "drafts"
    ledger_path: Path = DEFAULT_ROOT / "data" / "panel" / "hyp_ledger.json"
    story_ledger_path: Path = DEFAULT_ROOT / "data" / "panel" / "story_ledger.json"
    event_ledger_dir: Path = fin_paths.legacy_event_ledger_dir(DEFAULT_ROOT)
    rendered_dir: Path = DEFAULT_ROOT / "data" / "panel_v2" / "review" / "rendered"
    alert_drafts_path: Path = DEFAULT_ROOT / "data" / "panel_v2" / "review" / "alert_drafts_latest.json"
    six_build_script: Path = DEFAULT_ROOT / "projects" / "panel-v2" / "tools" / "review" / "review_six_build.py"
    changelog_dir: Path = DEFAULT_ROOT / "OH-Works" / "文件修改日志"
    max_alert_drafts: int = 3

    @classmethod
    def from_module(cls, mod: Any = None) -> "PostcloseConfig":
        root = Path(getattr(mod, "ROOT", DEFAULT_ROOT)) if mod is not None else DEFAULT_ROOT
        def_mp = fin_paths.legacy_wechat_dir(DEFAULT_ROOT)
        mp = _pick_path(mod, "MP_DIR", def_mp, fin_paths.legacy_wechat_dir(root))
        return cls(
            tools_dir=Path(getattr(mod, "TOOLS_DIR", TOOLS_DIR)) if mod is not None else TOOLS_DIR,
            root=root,
            tmp_dir=_pick_path(mod, "TMP_DIR", DEFAULT_ROOT / "OH-Works" / "临时文件", root / "OH-Works" / "临时文件"),
            review_dir=_pick_path(mod, "REVIEW_DIR", fin_paths.legacy_daily_review_dir(DEFAULT_ROOT), fin_paths.legacy_daily_review_dir(root)),
            mp_dir=mp,
            mp_drafts=_pick_path(mod, "MP_DRAFTS", def_mp / "drafts", mp / "drafts"),
            ledger_path=_pick_path(mod, "LEDGER_PATH", DEFAULT_ROOT / "data" / "panel" / "hyp_ledger.json", root / "data" / "panel" / "hyp_ledger.json"),
            story_ledger_path=_pick_path(mod, "STORY_LEDGER_PATH", DEFAULT_ROOT / "data" / "panel" / "story_ledger.json", root / "data" / "panel" / "story_ledger.json"),
            event_ledger_dir=_pick_path(mod, "EVENT_LEDGER_DIR", fin_paths.legacy_event_ledger_dir(DEFAULT_ROOT), fin_paths.legacy_event_ledger_dir(root)),
            rendered_dir=_pick_path(mod, "RENDERED_DIR", DEFAULT_ROOT / "data" / "panel_v2" / "review" / "rendered", root / "data" / "panel_v2" / "review" / "rendered"),
            alert_drafts_path=_pick_path(mod, "ALERT_DRAFTS_PATH", DEFAULT_ROOT / "data" / "panel_v2" / "review" / "alert_drafts_latest.json", root / "data" / "panel_v2" / "review" / "alert_drafts_latest.json"),
            six_build_script=_pick_path(mod, "SIX_BUILD_SCRIPT", DEFAULT_ROOT / "projects" / "panel-v2" / "tools" / "review" / "review_six_build.py", root / "projects" / "panel-v2" / "tools" / "review" / "review_six_build.py"),
            changelog_dir=_pick_path(mod, "CHANGELOG_DIR", DEFAULT_ROOT / "OH-Works" / "文件修改日志", root / "OH-Works" / "文件修改日志"),
            max_alert_drafts=int(getattr(mod, "MAX_ALERT_DRAFTS", 3)) if mod is not None else 3,
        )
