# -*- coding: utf-8 -*-
"""tools/concept/concept_config.py · 概念追踪外置配置与枚举契约唯一加载器。

设计目标：
1. 将原散落在 md_parse.py / backend.py / concept_health.py / concept_to_custom.py 的硬编码映射
   统一收口至用户数据区 JSON（默认 `<WorkspaceDir>/夏天-activity/概念追踪/_data/concept_config.json`，
   可选覆盖 `<DataDir>/panel_v2/concept/concept_config.json`），升级 BattlePanel.exe 绝不覆盖用户新增映射。
2. 修复历史串码冲突：`光通信CPO -> 886033.TI`（共封装光学(CPO)），`薄膜铌酸锂TFLN -> 886084.TI`（光纤概念）。
3. 统一生命周期状态机枚举、核心标的角色/含金量枚举、催化信源级别与预测核销枚举。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Mapping

CONFIG_FILENAME = "concept_config.json"

STAGE_ENUMS: tuple[str, ...] = ("发酵", "主升", "分歧", "退潮", "二波", "归档")
STAGE_HEAT_MAP: dict[str, str] = {
    "主升": "hot",
    "二波": "hot",
    "发酵": "warm",
    "分歧": "warm",
    "退潮": "cool",
    "归档": "cool",
}
STOCK_ROLE_ENUMS: tuple[str, ...] = ("容量中军", "情绪先锋", "连板高标", "产业链配套")
STOCK_PURITY_ENUMS: tuple[str, ...] = ("主业核心", "参股", "蹭概念", "公告证伪")
PROVENANCE_TIER_ENUMS: tuple[str, ...] = ("一手公告", "官方文件", "二手转述")
PREDICTION_VERDICT_ENUMS: tuple[str, ...] = ("兑现", "证伪", "延期")

DEFAULT_SLUG_SECTOR_MAP: dict[str, str] = {
    "物理AI": "999001.TI",
    "AI应用数据要素": "999002.TI",
    "极端天气厄尔尼诺链": "999018.TI",
    "兵装重组": "886101.TI",
    "AI短剧出版传媒": "886060.TI",
    "房地产现房销售": "881153.TI",
    "汽车华为智行链": "885834.TI",
    "稀土永磁": "885343.TI",
    "磷化铟InP": "881129.TI",
    "PCB覆铜板": "884092.TI",
    "MLCC": "886112.TI",
    "薄膜铌酸锂TFLN": "886084.TI",
    "光通信CPO": "886033.TI",
    "玻璃基板": "886111.TI",
    "CRO创新药": "885927.TI",
    "风电海上风电": "881280.TI",
    "光伏反内卷": "881279.TI",
    "数字货币稳定币": "885866.TI",
    "中药": "881141.TI",
    "铜工业金属": "884054.TI",
    "量子安全": "885730.TI",
    "大消费扩内需": "881160.TI",
    "国产DUV光刻机量产": "886054.TI",
    "电子特气": "881172.TI",
    "光刻胶": "885864.TI",
    "先进存储DRAM": "886042.TI",
    "固态电池": "886032.TI",
    "商业航天": "886078.TI",
}

DEFAULT_NAME_CODE_ALIASES: dict[str, str] = {
    "宇树科技": "688836.SH",
    "新能源车": "399417.SZ",
    "创业板指": "399006.SZ",
    "创业板": "395004.SZ",
    "数据要素": "399418.SZ",
    "中银证券": "601696.SH",
}

DEFAULT_CUSTOM_ALLOW_NAMES: tuple[str, ...] = (
    "物理AI",
    "AI应用数据要素",
    "极端天气厄尔尼诺链",
)

DEFAULT_WATCH_SLUG_ALIASES: dict[str, str] = {
    "半导体设备材料": "semi_equip_mat",
    "避险迁移簇": "defensive_cluster",
    "猪周期": "hog_cycle",
    "氟化工制冷剂": "fluorochem",
    "军工军贸": "military_trade",
    "AI硬件算力": "ai_hardware",
    "国产算力": "domestic_compute",
}

_PAREN_TAIL_RE = re.compile(r"[（(].*$")
_NON_SLUG_CHARS_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")


def default_config_payload() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "note": "概念追踪用户数据区外置配置（BattlePanel 升级不覆盖本文件；新增概念或别名请在此维护）",
        "slug_sector_map": dict(DEFAULT_SLUG_SECTOR_MAP),
        "name_code_aliases": dict(DEFAULT_NAME_CODE_ALIASES),
        "custom_sector_allow_names": list(DEFAULT_CUSTOM_ALLOW_NAMES),
        "watch_slug_aliases": dict(DEFAULT_WATCH_SLUG_ALIASES),
    }


def resolve_default_workspace() -> Path:
    if raw := os.environ.get("PANEL_V2_WS"):
        return Path(raw).expanduser().resolve()
    here = Path(__file__).resolve()
    panel_dir = here.parents[2]
    return panel_dir.parents[1] if len(panel_dir.parents) >= 2 else panel_dir.parent


def resolve_config_candidates(
    concept_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> list[Path]:
    ws = resolve_default_workspace()
    cdir = Path(concept_dir).expanduser().resolve() if concept_dir else (ws / "夏天-activity" / "概念追踪")
    ddir = (
        Path(data_dir).expanduser().resolve()
        if data_dir
        else (Path(os.environ["PANEL_V2_DATA_DIR"]).expanduser().resolve() if os.environ.get("PANEL_V2_DATA_DIR") else (ws / "data"))
    )
    out = [cdir / "_data" / CONFIG_FILENAME]
    alt = ddir / "panel_v2" / "concept" / CONFIG_FILENAME
    if alt not in out:
        out.append(alt)
    return out


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def load_concept_config(
    concept_dir: Path | str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    """合并内置默认配置与外部用户 JSON（用户配置优先级更高）。"""
    slug_sector_map = dict(DEFAULT_SLUG_SECTOR_MAP)
    name_code_aliases = dict(DEFAULT_NAME_CODE_ALIASES)
    custom_allow: list[str] = list(DEFAULT_CUSTOM_ALLOW_NAMES)
    watch_aliases = dict(DEFAULT_WATCH_SLUG_ALIASES)
    loaded_from: list[str] = []

    # 先读 concept_dir/_data/concept_config.json，再读 data_dir/panel_v2/concept/concept_config.json
    for cand in resolve_config_candidates(concept_dir=concept_dir, data_dir=data_dir):
        doc = _read_json_dict(cand)
        if not doc:
            continue
        loaded_from.append(cand.as_posix())
        if isinstance(ssm := doc.get("slug_sector_map"), Mapping):
            for k, v in ssm.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs:
                    slug_sector_map[ks] = vs
        if isinstance(nca := doc.get("name_code_aliases"), Mapping):
            for k, v in nca.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs:
                    name_code_aliases[ks] = vs
        if isinstance(can := doc.get("custom_sector_allow_names"), list):
            cleaned = [str(x).strip() for x in can if str(x or "").strip()]
            if cleaned:
                custom_allow = list(dict.fromkeys(cleaned))
        if isinstance(wsa := doc.get("watch_slug_aliases"), Mapping):
            for k, v in wsa.items():
                ks, vs = str(k or "").strip(), str(v or "").strip()
                if ks and vs:
                    watch_aliases[ks] = vs

    return {
        "schema_version": 1,
        "loaded_from": loaded_from,
        "slug_sector_map": slug_sector_map,
        "name_code_aliases": name_code_aliases,
        "custom_sector_allow_names": custom_allow,
        "watch_slug_aliases": watch_aliases,
    }


def watch_base_title(raw_title: str) -> str:
    """剥离观察池『方向』列括号内的历史演变记录，保留稳定主标题。"""
    cleaned = re.sub(r"\*\*", "", str(raw_title or "")).strip()
    base = _PAREN_TAIL_RE.sub("", cleaned).strip()
    return base or cleaned


def watch_slug_of(raw_title: str, watch_slug_aliases: Mapping[str, str] | None = None) -> str:
    """从观察池行标题推导稳定 slug（不受括号演变史修改影响）。"""
    base = watch_base_title(raw_title)
    norm_cn = _NON_SLUG_CHARS_RE.sub("", base)
    aliases = DEFAULT_WATCH_SLUG_ALIASES if watch_slug_aliases is None else watch_slug_aliases
    if norm_cn in aliases:
        return str(aliases[norm_cn])
    return norm_cn or "watch_unknown"
