# -*- coding: utf-8 -*-
"""tools/agent_bridge/concept_validate.py · 概念追踪四表与概况卡全链路契约校验闸门。

硬约束校验清单：
1. 顶部 `最后更新：YYYY-MM-DD` 必填且格式合法。
2. 四大分区（活跃概念、观察池、产业链链位映射、已归档）必须全部存在且均含合法 Markdown 表格。
3. 四张表必填表头关键字强校验（观察池第三列必须含『多空』，严防简写为『AMV』导致列错位）。
4. 活跃表逐行字段边界：
   - `当前阶段`（去 `**` 后）长度 `<= 14`，且必须命中显式生命周期枚举 `STAGE_ENUMS`（发酵/主升/分歧/退潮/二波/归档）；
   - `下一个验证节点`（去 `**` 后）长度 `<= 60`；
   - `[概念名](./概念名/概况.md)` 链接语法与跨文件目录存在性校验；
   - 活跃与已归档概念 slug 不得重复并存。
5. 单概念 `概况.md` 核心章节与新增催化溯源（日期 + 信源）校验 + 行数暴跌熔断。
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any, Sequence

from app.plugins.concept import md_parse as _mp
from tools.agent_bridge._common import AgentBridgeError
from tools.concept.concept_config import STAGE_ENUMS

STAGE_MAX_LEN = 14
NEXT_NODE_MAX_LEN = 60

_SECTION_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("活跃概念", ("活跃概念",)),
    ("观察池", ("观察池",)),
    ("产业链链位映射", ("产业链链位映射", "链位映射")),
    ("已归档", ("已归档",)),
)

# 每张表必填列组：(展示标签, 任一命中子串元组)
_ACTIVE_REQUIRED_COLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("概念", ("概念",)),
    ("当前阶段", ("当前阶段",)),
    ("逻辑", ("逻辑",)),
    ("持续性", ("持续性",)),
    ("最近更新", ("最近更新", "更新")),
    ("下一个验证节点", ("验证节点", "下一个验证")),
    ("核心标的", ("核心标的", "标的")),
)
_WATCH_REQUIRED_COLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("方向", ("方向", "概念")),
    ("参照板块", ("参照板块", "板块")),
    ("多空", ("多空",)),  # 强校验：绝不允许仅写 AMV 而漏掉『多空』二字
    ("待验证", ("待验证", "问题")),
)
_CHAIN_REQUIRED_COLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("概念", ("概念",)),
    ("上游", ("上游",)),
    ("本环节", ("本环节", "中游")),
    ("下游", ("下游",)),
)
_ARCHIVED_REQUIRED_COLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("概念", ("概念", "名称")),
    ("说明", ("说明", "备注")),
)

_CARD_LINK_RE = re.compile(r"^\[([^\]]+)\]\(\./([^/\\:*?\"<>|]+)/概况\.md\)$")
_ANY_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_UPDATED_DATE_RE = re.compile(r"最后更新[：:]\s*(\d{4}-\d{2}-\d{2})\b")


def _effective_line_count(text: str) -> int:
    return sum(1 for ln in str(text or "").splitlines() if ln.strip())


def _check_headers(table_label: str, headers: Sequence[str], req_specs: Sequence[tuple[str, tuple[str, ...]]]) -> dict[str, int]:
    col_map: dict[str, int] = {}
    missing: list[str] = []
    for col_label, keys in req_specs:
        hit_idx = next((i for i, h in enumerate(headers) if any(k in h for k in keys)), None)
        if hit_idx is None:
            missing.append(col_label)
        else:
            col_map[col_label] = hit_idx
    if missing:
        hint = "（注意：观察池第三列必须显式包含『多空』二字，不能简写为『AMV』）" if "多空" in missing else ""
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            f"概念总表「{table_label}」缺少必填表头列: {'、'.join(missing)}{hint}",
            details={"table": table_label, "missing_columns": missing, "actual_headers": list(headers)},
        )
    return col_map


def _validate_card_link(
    raw_cell: str,
    *,
    table_label: str,
    require_link: bool,
    concept_dir: Path | None,
    check_fs: bool,
) -> tuple[str, str | None]:
    cell = str(raw_cell or "").strip()
    if m_strict := _CARD_LINK_RE.match(cell):
        name = _mp._clean(m_strict.group(1))
        slug = m_strict.group(2).strip()
        if slug in (".", ".."):
            raise AgentBridgeError("CONTRACT_VIOLATION", f"「{table_label}」概念链接目录名非法: {cell}")
        if check_fs and concept_dir is not None and not (concept_dir / slug / "概况.md").is_file():
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"跨文件一致性校验失败：「{table_label}」引用的 `./{slug}/概况.md` 在磁盘上不存在",
                details={"table": table_label, "slug": slug, "expected_card": (concept_dir / slug / "概况.md").as_posix()},
            )
        return name, slug

    if _ANY_MD_LINK_RE.search(cell):
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            f"「{table_label}」概念链接格式非法（必须严格写成 `[概念名](./目录名/概况.md)`）: {cell}",
            details={"table": table_label, "cell": cell},
        )
    if require_link:
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            f"「{table_label}」概念列必须携带概况卡相对链接 `[概念名](./目录名/概况.md)`: {cell}",
            details={"table": table_label, "cell": cell},
        )
    return _mp._clean(cell), None


def validate_concept_master_markdown(
    content: str,
    *,
    baseline_text: str = "",
    force_overwrite: bool = False,
    concept_dir: Path | None = None,
) -> dict[str, Any]:
    txt = str(content or "").strip()
    if not txt:
        raise AgentBridgeError("OUTPUT_EMPTY", "概念总表输出为空，已拒绝落盘")

    # 1. 顶部 `最后更新：YYYY-MM-DD` 校验
    head_slice = "\n".join(txt.splitlines()[:15])
    m_upd = _UPDATED_DATE_RE.search(head_slice)
    if not m_upd:
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            "概念追踪总表顶部缺少合法的 `最后更新：YYYY-MM-DD` 声明",
        )
    try:
        dt.datetime.strptime(m_upd.group(1), "%Y-%m-%d")
    except ValueError as exc:
        raise AgentBridgeError("CONTRACT_VIOLATION", f"顶部最后更新日期非法: {m_upd.group(1)}") from exc

    # 2. 四分区存在性校验
    secs = _mp._sections(txt)
    sec_by_label: dict[str, dict[str, Any]] = {}
    missing_secs: list[str] = []
    for label, keys in _SECTION_SPECS:
        hit = _mp._pick_section(secs, *keys)
        if hit is None:
            missing_secs.append(label)
        else:
            sec_by_label[label] = hit
    if missing_secs:
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            f"概念追踪总表缺少必要分区标题: {'、'.join(missing_secs)}",
            details={"missing_sections": missing_secs},
        )

    # 判断是否启用强制链接与跨文件检查（当原底稿含 ./xxx/概况.md 或本地概念目录已有子卡片目录时开启）
    existing_card_dirs = (
        [p.parent.name for p in concept_dir.glob("*/概况.md") if not p.parent.name.startswith("_")]
        if (concept_dir is not None and concept_dir.is_dir())
        else []
    )
    baseline_has_links = bool(re.search(r"\]\(\./[^)]+/概况\.md\)", baseline_text or ""))
    require_active_links = baseline_has_links or bool(existing_card_dirs)
    check_fs = bool(existing_card_dirs)

    # 3. 四张表结构与表头强校验
    tables_parsed: dict[str, tuple[list[str], list[list[str]], dict[str, int]]] = {}
    for label, req_cols in (
        ("活跃概念", _ACTIVE_REQUIRED_COLS),
        ("观察池", _WATCH_REQUIRED_COLS),
        ("产业链链位映射", _CHAIN_REQUIRED_COLS),
        ("已归档", _ARCHIVED_REQUIRED_COLS),
    ):
        hdr, rows = _mp._table(sec_by_label[label]["lines"])
        if not hdr or not rows:
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念追踪总表「{label}」分区缺少有效数据表格（至少需表头 + 1 行数据）",
                details={"table": label},
            )
        cmap = _check_headers(label, hdr, req_cols)
        tables_parsed[label] = (hdr, rows, cmap)

    # 4. 活跃概念逐行校验（状态机、阶段<=14、下一验证节点<=60、链接与跨文件存在性）
    _, act_rows, act_map = tables_parsed["活跃概念"]
    active_slugs: set[str] = set()
    for idx, row in enumerate(act_rows, start=1):
        get_c = lambda k: (row[act_map[k]] if act_map[k] < len(row) else "").strip()
        cname, slug = _validate_card_link(
            get_c("概念"),
            table_label="活跃概念",
            require_link=require_active_links,
            concept_dir=concept_dir,
            check_fs=check_fs,
        )
        if not cname:
            raise AgentBridgeError("CONTRACT_VIOLATION", f"活跃概念第 {idx} 行概念名为空")
        if slug:
            if slug in active_slugs:
                raise AgentBridgeError("CONTRACT_VIOLATION", f"活跃概念存在重复目录标识: {slug}")
            active_slugs.add(slug)

        stage_clean = _mp._clean(get_c("当前阶段"))
        if not stage_clean:
            raise AgentBridgeError("CONTRACT_VIOLATION", f"活跃概念「{cname}」的当前阶段为空")
        if len(stage_clean) > STAGE_MAX_LEN:
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"活跃概念「{cname}」当前阶段超出 {STAGE_MAX_LEN} 字上限（当前 {len(stage_clean)} 字）: {stage_clean}",
                details={"concept": cname, "stage": stage_clean, "length": len(stage_clean), "max": STAGE_MAX_LEN},
            )
        stage_enum, _, _, _ = _mp.parse_stage_state(stage_clean)
        if stage_enum not in STAGE_ENUMS:
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"活跃概念「{cname}」当前阶段未采用显式状态机前缀（须以 {'/'.join(STAGE_ENUMS)} 开头）: {stage_clean}",
                details={"concept": cname, "stage": stage_clean, "allowed_enums": list(STAGE_ENUMS)},
            )

        node_clean = _mp._clean(get_c("下一个验证节点"))
        if len(node_clean) > NEXT_NODE_MAX_LEN:
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"活跃概念「{cname}」下一验证节点超出 {NEXT_NODE_MAX_LEN} 字上限（当前 {len(node_clean)} 字）: {node_clean}",
                details={"concept": cname, "next_node": node_clean, "length": len(node_clean), "max": NEXT_NODE_MAX_LEN},
            )

    # 5. 已归档表链接与活跃/归档互斥校验
    _, arc_rows, arc_map = tables_parsed["已归档"]
    archived_slugs: set[str] = set()
    for idx, row in enumerate(arc_rows, start=1):
        raw_arc_c = (row[arc_map["概念"]] if arc_map["概念"] < len(row) else "").strip()
        aname, aslug = _validate_card_link(
            raw_arc_c,
            table_label="已归档",
            require_link=False,
            concept_dir=concept_dir,
            check_fs=check_fs,
        )
        if not aname:
            raise AgentBridgeError("CONTRACT_VIOLATION", f"已归档表第 {idx} 行概念名为空")
        if aslug:
            if aslug in active_slugs:
                raise AgentBridgeError(
                    "CONTRACT_VIOLATION",
                    f"跨分区状态冲突：概念 `{aslug}` 同时出现在「活跃概念」与「已归档」两张表中",
                    details={"conflict_slug": aslug},
                )
            archived_slugs.add(aslug)

    # 6. 行数暴跌熔断保护（CONTENT_SHRINK_GUARD）
    orig_lines = _effective_line_count(baseline_text)
    new_lines = _effective_line_count(txt)
    if orig_lines >= 20 and not force_overwrite:
        drop_ratio = (orig_lines - new_lines) / float(orig_lines)
        if drop_ratio > 0.40:
            raise AgentBridgeError(
                "CONTENT_SHRINK_GUARD",
                f"概念总表有效行数从 {orig_lines} 行暴跌至 {new_lines} 行（下降 {drop_ratio * 100:.1f}% > 40%），已触发熔断保护",
                details={
                    "orig_lines": orig_lines,
                    "new_lines": new_lines,
                    "drop_ratio": round(drop_ratio, 4),
                },
            )

    return {
        "ok": True,
        "updated": m_upd.group(1),
        "orig_lines": orig_lines,
        "new_lines": new_lines,
        "active_count": len(act_rows),
        "watch_count": len(tables_parsed["观察池"][1]),
        "chain_count": len(tables_parsed["产业链链位映射"][1]),
        "archived_count": len(arc_rows),
    }


def validate_concept_card_markdown(
    content: str,
    *,
    target_id: str = "",
    baseline_text: str = "",
    force_overwrite: bool = False,
) -> dict[str, Any]:
    txt = str(content or "").strip()
    if not txt:
        raise AgentBridgeError("OUTPUT_EMPTY", "概念概况卡输出为空，已拒绝落盘")

    if not re.search(r"^#\s+\S+", txt, flags=re.M):
        raise AgentBridgeError("CONTRACT_VIOLATION", f"概念概况卡 `{target_id}` 缺少一级标题 `# 概念名`")

    headings = [m.group(1).strip() for m in re.finditer(r"^#{2,3}\s+(.+)$", txt, flags=re.M)]
    required_card_groups = (
        ("概念定位", ("定位", "一句话", "催化信号")),
        ("产业链链位", ("产业链", "链位")),
        ("当前阶段", ("阶段",)),
        ("时间线", ("时间线",)),
        ("核心标的池", ("核心标的池", "标的池")),
    )
    missing = [
        lbl for lbl, kws in required_card_groups
        if not any(any(k in h for k in kws) for h in headings)
    ]
    if missing:
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            f"概念概况卡 `{target_id}` 缺少必要章节: {'、'.join(missing)}",
            details={"target_id": target_id, "missing_sections": missing},
        )

    # 强制时间线/催化信源溯源检查：时间线必须含标准日期，且每一条新增（或新建卡全部）带日期催化条目均须标注信源
    secs = _mp._sections(txt)
    tl_sec = _mp._pick_section(secs, "时间线")
    tl_lines = [ln.strip() for ln in (tl_sec["lines"] if tl_sec else []) if ln.strip()]
    tl_body = "\n".join(tl_lines)
    if not re.search(r"\d{4}-\d{2}-\d{2}", tl_body):
        raise AgentBridgeError("CONTRACT_VIOLATION", f"概念概况卡 `{target_id}` 的时间线缺少标准 `YYYY-MM-DD` 催化日期")
    prov_tokens = ("来源", "信源", "公告", "http://", "https://", "编号")
    if not any(tok in tl_body for tok in prov_tokens):
        raise AgentBridgeError(
            "CONTRACT_VIOLATION",
            f"概念概况卡 `{target_id}` 的时间线缺少信源溯源标注（须标明信源名称、公告编号或原始 URL）",
        )
    base_lines_set = {ln.strip() for ln in str(baseline_text or "").splitlines() if ln.strip()}
    is_bullet = lambda s: s.startswith(("-", "*", "•")) or bool(re.match(r"^\d+[.)、]\s*", s))
    added_tl = [ln for ln in tl_lines if is_bullet(ln) and (not base_lines_set or ln not in base_lines_set)]
    existing_dated = [ln for ln in tl_lines if re.search(r"\d{4}-\d{2}-\d{2}", ln) and ln in base_lines_set]
    for dln in added_tl:
        if not any(tok in dln for tok in prov_tokens):
            raise AgentBridgeError(
                "CONTRACT_VIOLATION",
                f"概念概况卡 `{target_id}` 新增时间线催化条目缺少信源溯源标注（须标明信源名称、公告编号或原始 URL）: {dln[:80]}",
            )
    if added_tl:
        from tools.concept.event_gate import validate_card_timeline_additions  # noqa: PLC0415
        validate_card_timeline_additions(added_tl, existing_dated, target_id=target_id)

    orig_lines = _effective_line_count(baseline_text)
    new_lines = _effective_line_count(txt)
    if orig_lines >= 25 and not force_overwrite:
        drop_ratio = (orig_lines - new_lines) / float(orig_lines)
        if drop_ratio > 0.45:
            raise AgentBridgeError(
                "CONTENT_SHRINK_GUARD",
                f"概念概况卡 `{target_id}` 有效行数从 {orig_lines} 行暴跌至 {new_lines} 行（下降 {drop_ratio * 100:.1f}% > 45%），已触发熔断保护",
                details={"orig_lines": orig_lines, "new_lines": new_lines, "drop_ratio": round(drop_ratio, 4)},
            )
    return {"ok": True, "orig_lines": orig_lines, "new_lines": new_lines}
