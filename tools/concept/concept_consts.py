# -*- coding: utf-8 -*-
"""tools/concept/concept_consts.py · 概念追踪与事件时间轴唯一纯常量与枚举契约源（零 IO / 零外部依赖）。"""
from __future__ import annotations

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

# 事件轴硬准入门槛唯一枚举契约
EVENT_NODE_TYPES: tuple[str, ...] = ("政策", "产业", "公司", "盘面")
EVENT_IMPACT_DOMAINS: tuple[str, ...] = ("供需", "政策", "定价", "阶段状态")
EVENT_HARD_LEVELS: tuple[str, ...] = ("S", "A")
EVENT_FOLD_LEVELS: tuple[str, ...] = ("B",)
EVENT_HARD_SOURCE_TIERS: tuple[str, ...] = ("一手公告", "官方文件")
EVENT_SELF_CITATION_TOKENS: tuple[str, ...] = (
    "概况.md", "概念与催化总表", "concept_health", "concept_prep",
    "每日复盘", "日复盘", "见本卡", "见上期总表",
    "事件台账", "lifecycle_state", "watchlist_state", "prediction_ledger", "concept_weekly",
)

# 默认内置兜底映射（优先由外部 _data/concept_config.json 覆盖；已修复 TFLN->886084.TI 与 CPO->886033.TI）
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
    "光纤光缆": "886084.TI",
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
