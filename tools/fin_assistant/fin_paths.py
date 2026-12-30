# -*- coding: utf-8 -*-
"""金融助手中立路径与现役旧目录单一注册表（SSOT）。

所有新建模块与技能一律通过本文件解析路径，禁止在业务模块新增旧目录硬编码；
二期搬离旧目录时仅需调整 `legacy_activity_dir()` 一处即可平滑切换。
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
def legacy_activity_dir() -> Path:
    return _env_path("FIN_LEGACY_ACTIVITY_DIR", ws_dir() / "夏天-activity")


def legacy_daily_review_dir() -> Path:
    return legacy_activity_dir() / "每日复盘"


def legacy_concept_dir() -> Path:
    return legacy_activity_dir() / "概念追踪"


def legacy_wechat_dir() -> Path:
    return legacy_activity_dir() / "公众号"


def legacy_tools_dir() -> Path:
    return legacy_activity_dir() / "工具"


def legacy_cards_dir() -> Path:
    return legacy_activity_dir() / "参考卡片"


def legacy_scripts_map() -> dict[str, Path]:
    t_dir = legacy_tools_dir()
    return {
        "wechat_publish": legacy_wechat_dir() / "publish.py",
        "fupan_postclose": t_dir / "fupan_postclose.py",
        "fupan_prep": t_dir / "fupan_prep.py",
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
        "alma_fin_cli_py": to_posix(alma_fin_cli_py()),
        "fin_bot_bind_py": to_posix(fin_bot_bind_py()),
        "fin_skill_ssot_dir": to_posix(fin_skill_ssot_dir()),
        "real_ledger_ssot_path": to_posix(real_ledger_ssot_path()),
        "real_account_mirror_path": to_posix(real_account_mirror_path()),
        "arena_registry_path": to_posix(arena_registry_path()),
        "legacy_activity_dir": to_posix(legacy_activity_dir()),
        "legacy_daily_review_dir": to_posix(legacy_daily_review_dir()),
        "legacy_concept_dir": to_posix(legacy_concept_dir()),
        "legacy_scripts": {k: to_posix(v) for k, v in legacy_scripts_map().items()},
    }
