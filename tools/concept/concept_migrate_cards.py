# -*- coding: utf-8 -*-
"""tools/concept/concept_migrate_cards.py · 单概念概况卡 §3 冷热分离归档与 watchlist_state slug 迁移。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.plugins.concept import md_parse as _mp
from tools.concept.concept_config import load_concept_config, watch_slug_of
from tools.concept.concept_io import atomic_write_json_safe, atomic_write_text_safe
from tools.concept.concept_metrics import norm_date8, read_json_ro

_CARD_STAGE_H2_RE = re.compile(r"^##\s*(?:3\.\s*)?(?:当前)?阶段(?:判断)?\s*$", re.M)
_CARD_ENTRY_START_RE = re.compile(
    r"^(?:>\s*📅\s*\*\*[^*]+\*\*|\*\*[^*\n]{2,30}\*\*（\d{4}-\d{2}-\d{2}|###\s+今日盘面（\d{2}-\d{2})"
)


def count_tokens_est(text: str) -> int:
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = max(0, len(text) - cjk)
    return int(round(cjk * 0.65 + other * 0.28))


def normalize_watch_sectors_cell(raw_sectors: str) -> str:
    return re.sub(r"\b(88\d{4}|999\d{3})\b(?!\.)", r"\1.TI", str(raw_sectors or ""))


def _clean_card_timeline_quirks(text: str) -> str:
    secs = _mp._sections(text)
    tl_sec = _mp._pick_section(secs, "时间线")
    if tl_sec and any(re.match(r"^\|\s*[-:]+\s*\|", ln.strip()) for ln in tl_sec["lines"]):
        return text
    fixed: list[str] = []
    in_timeline = False
    for ln in text.splitlines():
        if re.match(r"^##\s*(?:\d+\.\s*)?时间线", ln):
            in_timeline = True
            fixed.append(ln)
            continue
        if in_timeline and ln.startswith("## "):
            in_timeline = False
        if in_timeline and ln.strip().startswith("|") and ln.strip().endswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|") if c.strip()]
            if len(cells) >= 2 and re.match(r"^\d{4}-\d{2}-\d{2}$", cells[0]):
                tag = f"（{cells[2]}，信源：concept_prep 历史记录）" if len(cells) >= 3 else "（信源：concept_prep 历史记录）"
                fixed.append(f"- **{cells[0]}**：{cells[1]}{tag}")
                continue
        fixed.append(ln)
    return "\n".join(fixed)


def migrate_concept_cards(concept_dir: Path, *, keep_recent: int = 2, dry_run: bool = False) -> dict[str, Any]:
    """将各概念概况.md 的 §3 旧期阶段判断无损下沉至 `_archive/cards/{slug}_history.md`。"""
    cards_arch_dir = concept_dir / "_archive" / "cards"
    if not dry_run:
        cards_arch_dir.mkdir(parents=True, exist_ok=True)

    before_lines, after_lines = 0, 0
    before_tokens, after_tokens = 0, 0
    migrated_cards = 0

    for card_path in sorted(concept_dir.glob("*/概况.md")):
        slug = card_path.parent.name
        if slug.startswith("_"):
            continue
        orig = card_path.read_text(encoding="utf-8-sig")
        before_lines += len(orig.splitlines())
        before_tokens += count_tokens_est(orig)

        cleaned = _clean_card_timeline_quirks(orig)
        m_sec = _CARD_STAGE_H2_RE.search(cleaned)
        if not m_sec:
            after_lines += len(cleaned.splitlines())
            after_tokens += count_tokens_est(cleaned)
            if cleaned != orig and not dry_run:
                atomic_write_text_safe(card_path, cleaned)
            continue

        head_part = cleaned[: m_sec.end()]
        rest = cleaned[m_sec.end():]
        m_next_h2 = re.search(r"\n##\s+", rest)
        sec_body = rest[: m_next_h2.start()] if m_next_h2 else rest
        tail_part = rest[m_next_h2.start():] if m_next_h2 else ""

        sec_lines = sec_body.splitlines()
        preamble: list[str] = []
        entries: list[list[str]] = []
        cur_entry: list[str] | None = None
        for ln in sec_lines:
            if "早期阶段判断" in ln and "_archive/cards/" in ln:
                continue
            if _CARD_ENTRY_START_RE.match(ln.strip()):
                if cur_entry is not None:
                    entries.append(cur_entry)
                cur_entry = [ln]
            else:
                if cur_entry is None:
                    preamble.append(ln)
                else:
                    cur_entry.append(ln)
        if cur_entry is not None:
            entries.append(cur_entry)

        if len(entries) > keep_recent:
            kept = entries[:keep_recent]
            older = entries[keep_recent:]
            older_text = "\n\n".join("\n".join(e).strip() for e in older if "\n".join(e).strip())
            arch_file = cards_arch_dir / f"{slug}_history.md"
            if older_text and not dry_run:
                existing_arch = arch_file.read_text(encoding="utf-8-sig") if arch_file.is_file() else ""
                if older_text[:80] not in existing_arch:
                    merged_arch = (
                        (existing_arch.rstrip() + "\n\n---\n\n" + older_text + "\n")
                        if existing_arch.strip()
                        else f"# {slug} · 历史阶段判断无损归档\n\n{older_text}\n"
                    )
                    atomic_write_text_safe(arch_file, merged_arch)
            kept_body = "\n\n".join(
                [p for p in ["\n".join(preamble).strip(), *["\n".join(e).strip() for e in kept]] if p]
            )
            pointer = f"\n\n> 🗂 早期阶段判断（历史归档）已无损下沉至 `../_archive/cards/{slug}_history.md`。"
            new_card = f"{head_part}\n\n{kept_body}{pointer}\n{tail_part.lstrip(chr(10))}"
            new_card = new_card.rstrip() + "\n"
            migrated_cards += 1
        else:
            new_card = cleaned.rstrip() + "\n"

        if new_card != orig and not dry_run:
            atomic_write_text_safe(card_path, new_card)
        after_lines += len(new_card.splitlines())
        after_tokens += count_tokens_est(new_card)

    return {
        "cards_migrated": migrated_cards,
        "cards_lines_before": before_lines,
        "cards_lines_after": after_lines,
        "cards_tokens_before": before_tokens,
        "cards_tokens_after": after_tokens,
    }


def migrate_watchlist_state(concept_dir: Path, data_dir: Path | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    wl_path = concept_dir / "_data" / "watchlist_state.json"
    prev = read_json_ro(wl_path) or {}
    prev_items = prev.get("items") if isinstance(prev.get("items"), dict) else {}
    cfg = load_concept_config(concept_dir=concept_dir, data_dir=data_dir)
    aliases = cfg["watch_slug_aliases"]

    master_md = (concept_dir / "概念与催化总表.md").read_text(encoding="utf-8-sig")
    secs = _mp._sections(master_md)
    watch_sec = _mp._pick_section(secs, "观察池")
    master_watch: list[dict[str, Any]] = []
    for d in (_mp._table_dicts(watch_sec["lines"]) if watch_sec else []):
        nm = _mp._clean(_mp._field(d, "方向", "概念"))
        sectors = normalize_watch_sectors_cell(_mp._clean(_mp._field(d, "参照板块", "板块")))
        codes = _mp._THS_CODE_RE.findall(sectors)
        if nm and codes:
            master_watch.append({"name": nm, "codes": codes})

    asof = norm_date8(prev.get("updated_asof")) or "20261225"
    new_items: dict[str, dict[str, Any]] = {}
    purged_zombies: list[str] = []

    for old_k, rec in prev_items.items():
        if not isinstance(rec, dict) or not (rec.get("codes") or []):
            purged_zombies.append(str(old_k))
            continue
        slug = watch_slug_of(str(rec.get("name") or old_k), aliases)
        new_items[slug] = {**rec, "slug": slug}

    for mw in master_watch:
        slug = watch_slug_of(mw["name"], aliases)
        if slug not in new_items:
            new_items[slug] = {
                "slug": slug,
                "name": mw["name"],
                "codes": mw["codes"],
                "states": ["空" for _ in mw["codes"]],
                "weight_deltas": [None for _ in mw["codes"]],
                "all_bear": False,
                "consec_bear": 0,
                "last_date": asof,
            }

    new_doc = {
        "schema_version": 2,
        "updated_asof": asof,
        "sector_temp_date": prev.get("sector_temp_date") or f"{asof[:4]}-{asof[4:6]}-{asof[6:8]}",
        "items": new_items,
    }
    if not dry_run:
        atomic_write_json_safe(wl_path, new_doc)
    return {
        "watchlist_before_count": len(prev_items),
        "watchlist_after_count": len(new_items),
        "purged_zombies": purged_zombies,
    }
