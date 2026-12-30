#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fin_bot_bind.py — 按连接关系将金融助手专属挂载给指定 Alma 专家 Bot，并锁定看盘房 skillIds=[]。

架构硬红线：
  1. 严禁写入全局 `~/.agents/skills` 或 `~/.config/alma/skills`，严禁挂载给默认管家 `@alma`；
  2. 仅写入目标专家 Bot 私有目录 `~/.config/alma/bots/<bot_id>/skills/fin-assistant/` 并在其 `SOUL.md`
     幂等维护受控区块（保持跨会话记忆 `MEMORY.md` / `memory/*.md` 100% 互通）；
  3. 自动发现并锁定该 Bot 绑定的 Agent Arena 看盘房线程 `skillIds: []`（防历史盲测自动挂技能透题）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
_PANEL_V2_ROOT = _THIS_DIR.parents[1]
if str(_PANEL_V2_ROOT) not in sys.path:
    sys.path.insert(0, str(_PANEL_V2_ROOT))

from tools.fin_assistant import fin_paths  # noqa: E402

BIND_START_MARKER = "<!-- FIN-ASSISTANT-BIND:START -->"
BIND_END_MARKER = "<!-- FIN-ASSISTANT-BIND:END -->"
THIN_SKILL_MARKER = "fin-assistant-bot-exclusive-locator"


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                pass


def _atomic_write_utf8(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            try:
                os.remove(tmp_name)
            except OSError:
                pass
        raise


def _alma_http(method: str, route: str, body: dict[str, Any] | None = None, *, base_url: str = "", timeout: float = 8.0) -> Any:
    api_base = (base_url or fin_paths.alma_api_base()).rstrip("/")
    url = f"{api_base}{route}"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw) if raw.strip() else None


def resolve_bot_profile(bot_query: str, *, base_url: str = "") -> dict[str, Any]:
    q = (bot_query or "").strip()
    if not q:
        raise ValueError("必须指定 --bot <slug_or_id>")
    if q.lower() in ("alma", "@alma"):
        raise PermissionError("禁止将金融专家技能挂载给总管家 @alma（保持管家纯净）")
    q_clean = q.lstrip("@")
    listing = _alma_http("GET", "/api/bots?all=1", base_url=base_url)
    bots = listing.get("bots") if isinstance(listing, dict) and isinstance(listing.get("bots"), list) else []
    hit = next(
        (
            b for b in bots if isinstance(b, dict)
            and q_clean.lower() in {str(b.get("slug") or "").lower(), str(b.get("id") or "").lower(), str(b.get("name") or "").lower()}
        ),
        None,
    )
    if hit is None:
        raise LookupError(f"未在 Alma 名册中找到专家 Bot: {bot_query}")
    if bool(hit.get("isDefault")) or str(hit.get("id") or "").lower() == "alma":
        raise PermissionError(f"目标 Bot {hit.get('slug')} 是默认总管家，严禁挂载垂直金融技能")
    slug = str(hit.get("slug") or hit.get("id"))
    detail = _alma_http("GET", f"/api/bots/{urllib.parse.quote(slug)}", base_url=base_url)
    return detail if isinstance(detail, dict) else hit


def discover_bot_watchroom_threads(bot_id: str, bot_slug: str, extra_threads: list[str] | None = None) -> list[str]:
    found: list[str] = []
    for t in (extra_threads or ()):
        if ts := str(t or "").strip():
            if ts not in found:
                found.append(ts)
    if bot_slug.lower() == "summer" or bot_id == "bot_8300acc8f9":
        for pinned in sorted(fin_paths.PINNED_ARENA_WATCHROOM_THREADS):
            if pinned not in found:
                found.append(pinned)
    reg_path = fin_paths.arena_registry_path()
    if reg_path.is_file():
        try:
            reg = json.loads(reg_path.read_text(encoding="utf-8-sig"))
            agents = reg.get("agents") if isinstance(reg, dict) else {}
            if isinstance(agents, dict):
                for seat in agents.values():
                    if not isinstance(seat, dict):
                        continue
                    wc = seat.get("wake_contract") if isinstance(seat.get("wake_contract"), dict) else {}
                    bs = seat.get("bound_session") if isinstance(seat.get("bound_session"), dict) else {}
                    match_bot = (
                        str(wc.get("bot_id") or "") == bot_id
                        or str(wc.get("bot_slug") or "").lower() == bot_slug.lower()
                        or str(bs.get("agent_id") or "").lower() == bot_slug.lower()
                    )
                    if match_bot:
                        for sub in (wc, bs):
                            sid = str(sub.get("session_id") or "").strip()
                            if sid and sid not in found:
                                found.append(sid)
        except Exception:  # noqa: BLE001
            pass
    return found


def _build_bot_thin_skill_md(ssot_md_posix: str, cli_posix: str, py_posix: str, bot_slug: str) -> str:
    return "\n".join([
        "---",
        "name: fin-assistant",
        f"description: @{bot_slug} 专属金融助手路由门牌（个股/持仓八维排雷、大盘气象、快讯穿透、概念追踪、日复盘证伪台账、实盘 SSOT 与双仓隔离）。",
        "---",
        "",
        f"<!-- {THIN_SKILL_MARKER} -->",
        f"# @{bot_slug} 专属金融助手薄门牌（Phase 2）",
        "",
        f"1. 唯一权威正本：`{ssot_md_posix}`（零全局污染，仅挂载于本 Bot 私有目录）。",
        f"2. 统一薄入口 CLI：`\"{py_posix}\" \"{cli_posix}\" <stock-diag | portfolio-diag | market-pulse | news | concept | review-brief | ledger | watchlist | arena-peek | paths>`。",
        "3. 读写铁律：日常默认只读，仅在主人明确给出交割单或建仓/平仓口述时调用写子命令；未查到的数据诚实标缺失。",
        "4. 看盘房专属线程已物理门禁（Exit 2）并锁定 `skillIds: []`。",
    ]) + "\n"


def _build_soul_bind_section(watchroom_threads: list[str]) -> str:
    ssot_md = fin_paths.to_posix(fin_paths.fin_skill_md())
    cli_py = fin_paths.to_posix(fin_paths.alma_fin_cli_py())
    py_exe = fin_paths.to_posix(fin_paths.qmt312_python())
    rb_py = fin_paths.to_posix(fin_paths.md2html_py())
    wr_str = "、".join(f"`{t}`" for t in watchroom_threads) if watchroom_threads else "`my7lft272aa85ocwpyu`"
    return "\n".join([
        BIND_START_MARKER,
        "## 专职金融助手专属挂载与双仓隔离契约（同灵魂记忆互通 · Phase 2）",
        "",
        f"- **专属薄技能正本与统一 CLI**：日常金融会话（非看盘房）按需直读 `{ssot_md}`，统一经 `\"{py_exe}\" \"{cli_py}\"` 秒调（只读诊断：`stock-diag` / `portfolio-diag` / `market-pulse` / `news` / `concept` / `review-brief` / `ledger status` / `watchlist list` / `arena-peek` / `paths`）；排版渲染走中立正本 `{rb_py}`，日复盘 `fupan_v3` 与现役脚本路径统一由 `fin_paths.py` 收口。未查到的数据诚实标注缺失，严禁静默脑补。",
        "- **只读默认与受控写纪律**：日常默认只读，仅在主人明确给出交割单或建仓/平仓口述时调用写子命令（`ledger import` / `ledger delete` / `watchlist add`）。",
        "- **双仓严格隔离（绝不混账、不切跨会话记忆）**：",
        "  1. **主人的实盘仓 (`real`)**：日常会话通过 `alma_fin_cli.py ledger status` / `portfolio-diag` 查看（底层唯一写入 SSOT 自动原子派生兼容镜像；缺失或结构损坏显式报 `MISSING`/`CORRUPT`，严禁静默当空仓），仅凭主人口述或交割单经 `ledger import/delete` 受控更新。",
        "  2. **我的竞技场训练仓 (`arena_sim`)**：我在 `:8819` 掌管的模拟训练席位账本（`xiatian`）；日常会话查看我的训练战绩仅调只读 `alma_fin_cli.py arena-peek --agent xiatian`，严禁与主人的实盘仓 `real` 混算或互相校验。",
        "- **历史盲测防串味前缀**：凡涉及历史回放、双盲道场或战役闯关的复盘、经验总结与记忆落盘，一律强制冠以 **`【历史闯关训练】`** 前缀，严禁把历史盲测切片当作当日实盘事实。",
        f"- **看盘房专属线程禁令**：看盘房线程（{wr_str}）已锁定 `skillIds: []` 防自动挂技能透题，并受 `$ALMA_THREAD_ID` CLI 门禁（Exit 2）拦截；看盘房内严禁调用 `alma_fin_cli.py`，亦严禁用 `Read`/Shell 直接读取任何实盘账本文件或本地复盘目录。",
        BIND_END_MARKER,
    ])


def upsert_soul_section(soul_text: str, section_block: str) -> str:
    txt = soul_text.replace("\r\n", "\n")
    if BIND_START_MARKER in txt and BIND_END_MARKER in txt:
        s_idx = txt.index(BIND_START_MARKER)
        e_idx = txt.index(BIND_END_MARKER) + len(BIND_END_MARKER)
        updated = txt[:s_idx].rstrip() + "\n\n" + section_block.strip() + "\n" + txt[e_idx:].lstrip("\n")
        return updated.rstrip() + "\n"
    return txt.rstrip() + "\n\n" + section_block.strip() + "\n"


def remove_soul_section(soul_text: str) -> str:
    txt = soul_text.replace("\r\n", "\n")
    if BIND_START_MARKER in txt and BIND_END_MARKER in txt:
        s_idx = txt.index(BIND_START_MARKER)
        e_idx = txt.index(BIND_END_MARKER) + len(BIND_END_MARKER)
        return (txt[:s_idx].rstrip() + "\n" + txt[e_idx:].lstrip("\n")).rstrip() + "\n"
    return txt


def lock_watchroom_threads(thread_ids: list[str], *, base_url: str = "", dm_thread_id: str = "") -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for tid in thread_ids:
        if dm_thread_id and tid == dm_thread_id:
            raise ValueError(f"拒绝锁定 Bot 主私聊 dmThreadId={dm_thread_id} 为看盘房")
        _alma_http("PUT", f"/api/threads/{urllib.parse.quote(tid)}", {"skillIds": [], "skipUpdatedAt": True}, base_url=base_url)
        verified = _alma_http("GET", f"/api/threads/{urllib.parse.quote(tid)}", base_url=base_url)
        skill_ids = verified.get("skillIds") if isinstance(verified, dict) else None
        if skill_ids != []:
            raise RuntimeError(f"看盘房线程 {tid} skillIds 锁定校验失败: 实际值={skill_ids!r}")
        results.append({"thread_id": tid, "title": verified.get("title") if isinstance(verified, dict) else "", "skillIds": skill_ids, "locked": True})
    return results


def assert_zero_global_pollution() -> dict[str, Any]:
    global_alma_skill = fin_paths.alma_global_skills_dir() / "fin-assistant"
    global_agents_skill = fin_paths.agents_global_skills_dir() / "fin-assistant"
    alma_root_soul = fin_paths.alma_config_dir() / "SOUL.md"
    butler_polluted = False
    if alma_root_soul.is_file():
        butler_txt = alma_root_soul.read_text(encoding="utf-8", errors="replace")
        butler_polluted = BIND_START_MARKER in butler_txt or "fin-assistant" in butler_txt
    if global_alma_skill.exists() or global_agents_skill.exists() or butler_polluted:
        raise RuntimeError(
            f"检测到全局/管家污染: alma_skills={global_alma_skill.exists()}, "
            f"agents_skills={global_agents_skill.exists()}, butler_soul={butler_polluted}"
        )
    return {
        "alma_global_skills_clean": not global_alma_skill.exists(),
        "agents_global_skills_clean": not global_agents_skill.exists(),
        "butler_alma_soul_clean": not butler_polluted,
    }


def bind_financial_bot(bot_query: str, *, extra_watchrooms: list[str] | None = None, base_url: str = "", verify_only: bool = False, unbind: bool = False) -> dict[str, Any]:
    clean_check = assert_zero_global_pollution()
    bot = resolve_bot_profile(bot_query, base_url=base_url)
    bot_id = str(bot["id"])
    bot_slug = str(bot.get("slug") or bot_id)
    dm_tid = str(bot.get("dmThreadId") or "")
    soul_path = Path(str(bot["soulPath"])).expanduser().resolve()
    bots_root = fin_paths.alma_bots_dir().resolve()
    if bots_root not in soul_path.parents:
        raise PermissionError(f"安全拦截：目标 soulPath ({soul_path}) 不在专属 bots 目录 ({bots_root}) 下")
    if not fin_paths.fin_skill_md().is_file():
        raise FileNotFoundError(f"薄技能正本缺失: {fin_paths.fin_skill_md()}")

    bot_dir = soul_path.parent
    bot_skill_dir = bot_dir / "skills" / "fin-assistant"
    watchrooms = discover_bot_watchroom_threads(bot_id, bot_slug, extra_watchrooms)

    if verify_only:
        soul_now = soul_path.read_text(encoding="utf-8") if soul_path.is_file() else ""
        wr_states = []
        for tid in watchrooms:
            td = _alma_http("GET", f"/api/threads/{urllib.parse.quote(tid)}", base_url=base_url)
            sids = td.get("skillIds") if isinstance(td, dict) else None
            wr_states.append({"thread_id": tid, "skillIds": sids, "locked": sids == []})
        mounted = (bot_skill_dir / "SKILL.md").is_file()
        soul_sec = soul_now.split(BIND_START_MARKER, 1)[1] if BIND_START_MARKER in soul_now else ""
        s_bound = bool(soul_sec and BIND_END_MARKER in soul_sec and "【历史闯关训练】" in soul_sec and "日常默认只读" in soul_sec and "ledger.json" not in soul_sec)
        wr_ok = bool(wr_states) and all(x["locked"] for x in wr_states)
        all_ok = bool(mounted and s_bound and wr_ok and all(bool(v) for v in clean_check.values()))
        return {
            "ok": all_ok, "mode": "verify", "bot_id": bot_id, "bot_slug": bot_slug,
            "bot_skill_mounted": mounted, "soul_bound": s_bound, "watchrooms_all_locked": wr_ok,
            "watchrooms": wr_states, "zero_pollution": clean_check,
        }

    if unbind:
        for fn in ("SKILL.md", "locator.json", "binding.json"):
            fp = bot_skill_dir / fn
            if fp.is_file():
                fp.unlink()
        if bot_skill_dir.is_dir() and not any(bot_skill_dir.iterdir()):
            bot_skill_dir.rmdir()
        if soul_path.is_file():
            cleaned_soul = remove_soul_section(soul_path.read_text(encoding="utf-8"))
            _atomic_write_utf8(soul_path, cleaned_soul)
        return {"ok": True, "mode": "unbind", "bot_id": bot_id, "bot_slug": bot_slug}

    ssot_md_posix = fin_paths.to_posix(fin_paths.fin_skill_md())
    cli_posix = fin_paths.to_posix(fin_paths.alma_fin_cli_py())
    py_posix = fin_paths.to_posix(fin_paths.qmt312_python())

    _atomic_write_utf8(bot_skill_dir / "SKILL.md", _build_bot_thin_skill_md(ssot_md_posix, cli_posix, py_posix, bot_slug))
    _atomic_write_utf8(
        bot_skill_dir / "locator.json",
        json.dumps({"skill_ssot": ssot_md_posix, "cli_entry": cli_posix, "bot_id": bot_id, "bot_slug": bot_slug}, ensure_ascii=False, indent=2),
    )
    locked_threads = lock_watchroom_threads(watchrooms, base_url=base_url, dm_thread_id=dm_tid)

    orig_soul = soul_path.read_text(encoding="utf-8") if soul_path.is_file() else str(bot.get("soul") or f"# {bot.get('name') or bot_slug}\n")
    new_soul = upsert_soul_section(orig_soul, _build_soul_bind_section(watchrooms))
    _atomic_write_utf8(soul_path, new_soul)

    live_bot = _alma_http("GET", f"/api/bots/{urllib.parse.quote(bot_slug)}", base_url=base_url)
    if isinstance(live_bot, dict) and str(live_bot.get("soul") or "").replace("\r\n", "\n").rstrip() != new_soul.rstrip():
        try:
            _alma_http("PUT", f"/api/bots/{urllib.parse.quote(bot_id)}", {"soul": new_soul}, base_url=base_url)
        except Exception:  # noqa: BLE001
            pass

    binding_doc = {
        "schema_version": "2.0.0",
        "bound_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "bot_id": bot_id,
        "bot_slug": bot_slug,
        "dm_thread_id": dm_tid,
        "bot_skill_dir": fin_paths.to_posix(bot_skill_dir),
        "ssot_skill_md": ssot_md_posix,
        "cli_entry": cli_posix,
        "watchrooms_locked": locked_threads,
    }
    _atomic_write_utf8(bot_skill_dir / "binding.json", json.dumps(binding_doc, ensure_ascii=False, indent=2))
    final_clean = assert_zero_global_pollution()
    return {**binding_doc, "ok": True, "mode": "bind", "soul_path": fin_paths.to_posix(soul_path), "zero_pollution": final_clean}


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    p = argparse.ArgumentParser(prog="fin_bot_bind.py", description="Alma 专职金融专家 Bot 专属挂载与看盘房 skillIds=[] 锁定工具")
    p.add_argument("--bot", required=True, help="目标专家 Bot slug 或 ID（如 summer / bot_8300acc8f9；严禁 alma）")
    p.add_argument("--watchroom-thread", action="append", default=[], help="附加锁定的看盘房线程 ID（默认自动从 registry.json 发现）")
    p.add_argument("--alma-url", default="", help="Alma API 地址（默认 http://127.0.0.1:23001）")
    p.add_argument("--verify-only", action="store_true", help="仅做只读挂载状态与零污染校验")
    p.add_argument("--unbind", action="store_true", help="卸载目标 Bot 的专属金融挂载")
    args = p.parse_args(argv)
    try:
        res = bind_financial_bot(
            args.bot,
            extra_watchrooms=args.watchroom_thread,
            base_url=args.alma_url,
            verify_only=args.verify_only,
            unbind=args.unbind,
        )
        sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
        return 0 if res.get("ok") else 1
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(json.dumps({"ok": False, "error": type(exc).__name__, "detail": str(exc)}, ensure_ascii=False, indent=2) + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
