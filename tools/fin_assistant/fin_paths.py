# -*- coding: utf-8 -*-
"""金融助手中立路径与现役旧目录单一注册表（SSOT）。

所有新建模块与技能一律通过本文件解析路径，禁止在业务模块新增旧目录硬编码；
搬离旧目录时仅需调整 `legacy_activity_dir()` 一处即可平滑切换。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

FIN_ASSISTANT_DIR: Path = Path(__file__).resolve().parent
TOOLS_DIR: Path = FIN_ASSISTANT_DIR.parent
PANEL_V2_DIR: Path = TOOLS_DIR.parent
DEFAULT_WS_DIR: Path = PANEL_V2_DIR.parents[1]

# 历史固定看盘房线程兜底集合（运行态同时合并 registry.json 全量绑定看盘房线程）
PINNED_ARENA_WATCHROOM_THREADS: frozenset[str] = frozenset({"my7lft272aa85ocwpyu"})


def _env_path(key: str, default: Path) -> Path:
    val = os.environ.get(key, "").strip()
    return Path(val).expanduser().resolve() if val else default.resolve()


def panel_v2_dir() -> Path:
    return PANEL_V2_DIR.resolve()


def ws_dir() -> Path:
    return _env_path("PANEL_V2_WS", DEFAULT_WS_DIR)


def data_dir() -> Path:
    return _env_path("PANEL_V2_DATA_DIR", ws_dir() / "data")


def out_dir() -> Path:
    return _env_path("PANEL_V2_OUT_DIR", data_dir() / "panel_v2")


def qmt312_python() -> Path:
    cand = ws_dir() / "envs" / "qmt312" / "Scripts" / "python.exe"
    return cand if cand.is_file() else Path(sys.executable).resolve()


def report_builder_dir() -> Path:
    return PANEL_V2_DIR / "tools" / "report_builder"


def md2html_py() -> Path:
    return report_builder_dir() / "md2html.py"


def report_css() -> Path:
    return report_builder_dir() / "report.css"


def fupan_v3_dir() -> Path:
    return PANEL_V2_DIR / "tools" / "fupan_v3"


def fupan_prep_cli_py() -> Path:
    return fupan_v3_dir() / "prep_cli.py"


def fupan_postclose_cli_py() -> Path:
    return fupan_v3_dir() / "postclose_cli.py"


def fupan_rules_cli_py() -> Path:
    return fupan_v3_dir() / "rules.py"


def concept_cli_py() -> Path:
    return PANEL_V2_DIR / "tools" / "concept" / "concept_cli.py"


def review_six_build_py() -> Path:
    return PANEL_V2_DIR / "tools" / "review" / "review_six_build.py"


def alma_fin_cli_py() -> Path:
    return FIN_ASSISTANT_DIR / "alma_fin_cli.py"


def fin_bot_bind_py() -> Path:
    return FIN_ASSISTANT_DIR / "fin_bot_bind.py"


def fin_skill_ssot_dir() -> Path:
    return PANEL_V2_DIR / "examples" / "agent_skills" / "fin-assistant"


def fin_skill_md() -> Path:
    return fin_skill_ssot_dir() / "SKILL.md"


def battle_panel_skill_dir() -> Path:
    return PANEL_V2_DIR / "examples" / "agent_skills" / "battle-panel"


def real_ledger_ssot_path() -> Path:
    return out_dir() / "real_ledger" / "ledger.json"


def real_account_mirror_path() -> Path:
    return data_dir() / "panel" / "real_account.json"


def real_account_backup_path() -> Path:
    return data_dir() / "panel" / "real_account.json.bak"


def watchlist_path() -> Path:
    return data_dir() / "panel" / "watchlist.json"


def story_ledger_path() -> Path:
    return data_dir() / "panel" / "story_ledger.json"


def hyp_ledger_path() -> Path:
    return data_dir() / "panel" / "hyp_ledger.json"


def mainline_v3_latest_path() -> Path:
    return data_dir() / "panel" / "amv_mainline_v3_latest.json"


def score_latest_path() -> Path:
    return out_dir() / "score" / "latest.json"


def daxiao_latest_path() -> Path:
    return out_dir() / "daxiao" / "daxiao_latest.json"


def review_rendered_dir() -> Path:
    return out_dir() / "review" / "rendered"


def review_alert_drafts_path() -> Path:
    return out_dir() / "review" / "alert_drafts_latest.json"


def news_db_path() -> Path:
    return data_dir() / "news" / "news.db"


def track_pool_db_path() -> Path:
    return data_dir() / "track_pool.db"


def ths_index_db_path() -> Path:
    return data_dir() / "ths_index.db"


def ths_board_db_path() -> Path:
    return data_dir() / "ths_board.db"


def amv_board_db_path() -> Path:
    return data_dir() / "amv_board.db"


def stock_names_path() -> Path:
    return data_dir() / "stock_names.json"


def l2_mf_cache_dir() -> Path:
    return _env_path("OH_L2_MF_CACHE_DIR", data_dir() / "cache" / "l2_mf_cache")


def arena_registry_path() -> Path:
    return out_dir() / "agent_arena" / "registry.json"


def alma_config_dir() -> Path:
    return _env_path("ALMA_CONFIG_DIR", Path.home() / ".config" / "alma")


def alma_bots_dir() -> Path:
    return alma_config_dir() / "bots"


def alma_global_skills_dir() -> Path:
    return alma_config_dir() / "skills"


def agents_global_skills_dir() -> Path:
    return _env_path("AGENTS_GLOBAL_SKILLS_DIR", Path.home() / ".agents" / "skills")


def alma_api_base() -> str:
    return (os.environ.get("ALMA_API_BASE") or "http://127.0.0.1:23001").strip().rstrip("/")


def panel_api_base() -> str:
    return (os.environ.get("PANEL_V2_BASE_URL") or "http://127.0.0.1:8810").strip().rstrip("/")


# ---------------- 旧目录现役资产唯一收口区（Phase 2 迁移仅改此处） ----------------
def legacy_activity_dir(ws: Path | None = None) -> Path:
    if ws is not None:
        return Path(ws) / "knowledge"
    return _env_path("FIN_LEGACY_ACTIVITY_DIR", _env_path("PANEL_V2_KNOWLEDGE_DIR", ws_dir() / "knowledge"))


def legacy_daily_review_dir(ws: Path | None = None) -> Path:
    return legacy_activity_dir(ws) / "每日复盘"


def legacy_concept_dir(ws: Path | None = None) -> Path:
    return legacy_activity_dir(ws) / "概念追踪"


def legacy_event_ledger_dir(ws: Path | None = None) -> Path:
    return legacy_activity_dir(ws) / "事件台账"


def legacy_wechat_dir(ws: Path | None = None) -> Path:
    return legacy_activity_dir(ws) / "公众号"


def legacy_tools_dir(ws: Path | None = None) -> Path:
    return legacy_activity_dir(ws) / "工具"


def xiaoshi_cache_dir(ws: Path | None = None) -> Path:
    return data_dir() / "cache"


def mainline_data_dir(ws: Path | None = None) -> Path:
    return legacy_tools_dir(ws) / "mainline_data"


def l2_master_csv_path(ws: Path | None = None) -> Path:
    return legacy_tools_dir(ws) / "l2_data" / "l2_master.csv"


def peg_output_dir(ws: Path | None = None) -> Path:
    return data_dir() / "peg" / "output"


def legacy_cards_dir(ws: Path | None = None) -> Path:
    return legacy_activity_dir(ws) / "参考卡片"


def neutral_scripts_map() -> dict[str, Path]:
    return {
        "alma_fin_cli": alma_fin_cli_py(),
        "fin_bot_bind": fin_bot_bind_py(),
        "md2html": md2html_py(),
        "concept_cli": concept_cli_py(),
        "fupan_prep": fupan_prep_cli_py(),
        "fupan_postclose": fupan_postclose_cli_py(),
        "fupan_rules": fupan_rules_cli_py(),
        "review_six_build": review_six_build_py(),
    }


def legacy_scripts_map() -> dict[str, Path]:
    t_dir = legacy_tools_dir()
    return {
        "wechat_publish": legacy_wechat_dir() / "publish.py",
        "wechat_lint": legacy_wechat_dir() / "lint.py",
        "fupan_postclose": t_dir / "fupan_postclose.py",
        "fupan_prep": t_dir / "fupan_prep.py",
        "fupan_rules": t_dir / "fupan_rules.py",
        "stock_analysis": t_dir / "stock_analysis.py",
        "position_cap_amv": t_dir / "position_cap_amv.py",
        "amv_breadth": t_dir / "amv_breadth.py",
        "data_source_card": legacy_cards_dir() / "金融数据获取.md",
    }


def to_posix(path: Path) -> str:
    return path.as_posix()


def snapshot_dict() -> dict[str, Any]:
    return {
        "ws_dir": to_posix(ws_dir()),
        "panel_v2_dir": to_posix(panel_v2_dir()),
        "data_dir": to_posix(data_dir()),
        "out_dir": to_posix(out_dir()),
        "qmt312_python": to_posix(qmt312_python()),
        "report_builder_dir": to_posix(report_builder_dir()),
        "md2html_py": to_posix(md2html_py()),
        "report_css": to_posix(report_css()),
        "fupan_v3_dir": to_posix(fupan_v3_dir()),
        "concept_cli_py": to_posix(concept_cli_py()),
        "alma_fin_cli_py": to_posix(alma_fin_cli_py()),
        "fin_bot_bind_py": to_posix(fin_bot_bind_py()),
        "fin_skill_ssot_dir": to_posix(fin_skill_ssot_dir()),
        "real_ledger_ssot_path": to_posix(real_ledger_ssot_path()),
        "real_account_mirror_path": to_posix(real_account_mirror_path()),
        "watchlist_path": to_posix(watchlist_path()),
        "story_ledger_path": to_posix(story_ledger_path()),
        "hyp_ledger_path": to_posix(hyp_ledger_path()),
        "news_db_path": to_posix(news_db_path()),
        "score_latest_path": to_posix(score_latest_path()),
        "review_rendered_dir": to_posix(review_rendered_dir()),
        "arena_registry_path": to_posix(arena_registry_path()),
        "neutral_scripts": {k: to_posix(v) for k, v in neutral_scripts_map().items()},
        "legacy_activity_dir": to_posix(legacy_activity_dir()),
        "legacy_daily_review_dir": to_posix(legacy_daily_review_dir()),
        "legacy_concept_dir": to_posix(legacy_concept_dir()),
        "legacy_event_ledger_dir": to_posix(legacy_event_ledger_dir()),
        "legacy_scripts": {k: to_posix(v) for k, v in legacy_scripts_map().items()},
    }
