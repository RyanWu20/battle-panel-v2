#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""tools/concept/concept_cli.py · 盘中口头「关注/新建概念追踪」原子立项与更新 CLI。

职责：inspect 只读预检；add-active 双达标新建/激活活跃概念；add-watch 入观察池；update-card 增量改卡；rollback 回滚快照。
设计初心：复用统一概念写锁（concept_process_lock 互斥 commit/prep）与 concept_validate 闸门；锁内先预检再快照再写盘，
写后任一步骤（含面板在线 GET 失败/超时）异常自动回滚快照、清理新建空目录并删除失败快照目录。默认 rollback 只回滚
CLI 自身成功快照，拒碰 lifecycle/watchlist 等 prep 状态文件，回滚前校验写入后 SHA 防覆盖第三方并发修改。
数据源与口径：只读 `<DataDir>/ths_board.db`（concept/board）与 `stock_names.json`；仅写概念追踪目录及 `concept_config.json`。
上下游：上游为 HANA 薄门牌与 references/concept-tracker.md、concept-sop.md；下游为 concept_* 与 agent_bridge 既有模块。
"""
from __future__ import annotations

import os
os.environ["TRACK_DATA_READONLY"] = "1"
import argparse, datetime as dt, json, re, shutil, sys, urllib.error, urllib.request  # noqa: E402
from contextlib import suppress  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Callable, Sequence  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)) if str(ROOT) not in sys.path else None
from app.plugins.concept import md_parse as _mp  # noqa: E402
from tools.agent_bridge._common import AgentBridgeError, resolve_data_dir, resolve_workspace_dir  # noqa: E402
from tools.agent_bridge.concept_validate import NEXT_NODE_MAX_LEN, STAGE_MAX_LEN, validate_concept_card_markdown, validate_concept_master_markdown  # noqa: E402
from tools.agent_bridge.policies import sanitize_concept_name  # noqa: E402
from tools.concept.concept_config import CONFIG_FILENAME, STAGE_ENUMS, default_config_payload, load_concept_config, watch_base_title, watch_slug_of  # noqa: E402
from tools.concept.concept_io import atomic_write_json_safe, atomic_write_text_safe, concept_process_lock, create_concept_snapshot, list_concept_snapshots, rollback_concept_snapshot, sha256_file  # noqa: E402
from tools.concept.concept_metrics import connect_sqlite_ro  # noqa: E402
from tools.concept.concept_prep import _load_stock_name_resolver  # noqa: E402

DEFAULT_PANEL_URL = "http://127.0.0.1:8810"
MASTER_FILENAME = "概念与催化总表.md"
_CST = dt.timezone(dt.timedelta(hours=8))
_NORM_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")
_SECTOR_CODE_RE = re.compile(r"^\d{6}\.TI$")
_SEP_LINE_RE = re.compile(r":?-{2,}:?")
CLI_REASON_PREFIXES = ("add-active:", "add-watch:", "update-card:")

def _norm_key(s: Any) -> str: return _NORM_RE.sub("", str(s or ""))
def _norm_date(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or "").strip())
    if not digits:
        return dt.datetime.now(_CST).date().isoformat()
    try:
        return dt.datetime.strptime(digits[:8] if len(digits) == 8 else digits, "%Y%m%d").date().isoformat()
    except ValueError as exc:
        raise AgentBridgeError("INVALID_DATE", f"日期格式非法（需 YYYY-MM-DD）: {raw!r}") from exc

def _norm_sector_code(raw: str) -> str:
    s = str(raw or "").strip().upper()
    if re.fullmatch(r"\d{6}", s):
        return f"{s}.TI"
    if _SECTOR_CODE_RE.fullmatch(s):
        return s
    raise AgentBridgeError("INVALID_SECTOR_CODE", f"板块码须为 6 位数字或 .TI 码（拒非 .TI 后缀）: {raw!r}")

def _code_sub(m: re.Match[str]) -> str:
    if (m.group(2) or "TI").upper() != "TI":
        raise AgentBridgeError("INVALID_SECTOR_CODE", f"非 .TI 后缀板块码非法: {m.group(0)}")
    return f"{m.group(1)}.TI"
def _norm_sectors_cell(raw: str) -> str:
    """add-watch 参照板块规范化：每项须含 6 位代码，.ti 归一为 .TI，拒非 .TI 后缀与双后缀。"""
    segs = [s.strip() for s in str(raw or "").split("/") if s.strip()]
    if not segs:
        raise AgentBridgeError("INVALID_SECTOR_CODE", "参照板块不能为空")
    out: list[str] = []
    for seg in segs:
        if re.search(r"\d{6}\.[A-Za-z]{2}\.", seg, re.I) or not re.search(r"\d{6}", seg):
            raise AgentBridgeError("INVALID_SECTOR_CODE", f"板块项非法或缺 6 位代码: {seg}")
        out.append(_clean_cell(re.sub(r"(?<![\d.])(\d{6})(?:\.([A-Za-z]{2}))?", _code_sub, seg, flags=re.I)))
    return " / ".join(out)
def _norm_slug(raw_slug: str, name: str = "") -> str:
    s = sanitize_concept_name(str(raw_slug or "").strip() or re.sub(r'[\\/:*?"<>|\s]+', "", str(name or "")))
    if s.startswith("_") or s.startswith("."): raise AgentBridgeError("INVALID_CONCEPT_NAME", f"概念目录名禁下划线或点开头: {s}")
    return s
def _resolve_dirs(ws, data_dir, concept_dir) -> tuple[Path, Path, Path]:
    w = resolve_workspace_dir(ws)
    return w, resolve_data_dir(data_dir, workspace_dir=w), (Path(concept_dir).expanduser().resolve() if concept_dir else (w / "夏天-activity" / "概念追踪"))

def _read_raw_config(cfg_path: Path) -> dict[str, Any]:
    if not cfg_path.is_file():
        return default_config_payload()
    try:
        doc = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise AgentBridgeError("CONFIG_CORRUPT", f"concept_config.json 不是合法 JSON: {cfg_path}") from exc
    if not isinstance(doc, dict):
        raise AgentBridgeError("CONFIG_CORRUPT", f"concept_config.json 顶层必须为对象: {cfg_path}")
    return doc

def _clean_cell(val: Any) -> str: return re.sub(r"\s+", " ", str(val or "").replace("|", "／")).strip()
def _col_idx(headers: Sequence[str], *keys: str, default: int = -1) -> int: return next((i for i, h in enumerate(headers) if any(k in h for k in keys)), default)

def _set_cols(row: Sequence[Any], vals: dict[int, Any], width: int) -> list[str]:
    out = [_clean_cell(x) for x in list(row)[:width]] + [""] * max(0, width - len(row))
    for k, v in vals.items():
        if 0 <= k < width:
            out[k] = _clean_cell(v)
    return out

def _rewrite_section_table(md: str, sec_key: str, fn: Callable[[list[str], list[list[str]]], list[list[str]]]) -> str:
    """仅替换指定二级/三级分区内第一张 Markdown 表的数据行，保留表头、分隔行与分区外正文。"""
    lines, head_re = md.splitlines(), re.compile(r"^#{2,3}\s+(.*)$")
    start = next((i for i, ln in enumerate(lines) if (m := head_re.match(ln)) and sec_key in m.group(1)), -1)
    if start < 0:
        raise AgentBridgeError("CONTRACT_VIOLATION", f"概念总表缺少分区标题: {sec_key}")
    end = next((i for i in range(start + 1, len(lines)) if head_re.match(lines[i])), len(lines))
    is_tbl = lambda ln: ln.strip().startswith("|") and ln.strip().endswith("|")
    t_first = next((i for i in range(start + 1, end) if is_tbl(lines[i])), -1)
    if t_first < 0:
        raise AgentBridgeError("CONTRACT_VIOLATION", f"分区「{sec_key}」缺少 Markdown 表格")
    t_last = t_first
    while t_last + 1 < end and is_tbl(lines[t_last + 1]): t_last += 1
    raw = [[c.strip() for c in lines[i].strip().strip("|").split("|")] for i in range(t_first, t_last + 1)]
    hdr, body = raw[0], [r for r in raw[1:] if not all(_SEP_LINE_RE.fullmatch(c or "-") for c in r)]
    sep_ok = t_first + 1 <= t_last and all(_SEP_LINE_RE.fullmatch(c or "-") for c in raw[1])
    sep_line = lines[t_first + 1] if sep_ok else ("| " + " | ".join("---" for _ in hdr) + " |")
    rows_out = ["| " + " | ".join(_set_cols(r, {}, len(hdr))) + " |" for r in fn(hdr, body)]
    return "\n".join(lines[:t_first] + [lines[t_first], sep_line] + rows_out + lines[t_last + 1:])

def _touch_updated(md: str, date_str: str) -> str:
    new_md, n = re.subn(r"最后更新[：:]\s*\d{4}-\d{2}-\d{2}", f"最后更新：{date_str}", md, count=1)
    if n == 0:
        raise AgentBridgeError("CONTRACT_VIOLATION", "概念总表缺少合法的 `最后更新：YYYY-MM-DD` 声明")
    return new_md

def _is_cli_managed(path: Path, cdir: Path) -> bool:
    p = path.resolve()
    if p in (cdir / MASTER_FILENAME, cdir / "_data" / CONFIG_FILENAME):
        return True
    return p.name == "概况.md" and p.parent.parent == cdir and not p.parent.name.startswith("_")
def _apply_rollback(cdir: Path, snap_dir: Path, *, check_sha: bool = False, force: bool = False, delete_after: bool = False) -> dict[str, Any]:
    """回滚快照并清理新建空目录；手动回滚校验文件白名单与 post_sha256 防覆盖第三方改动。"""
    snap_dir = Path(snap_dir).resolve()
    doc = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    sid, entries = str(doc.get("snapshot_id") or snap_dir.name), doc.get("entries") or []
    for ent in entries:
        orig = Path(str(ent["orig_path"]))
        if not _is_cli_managed(orig, cdir):
            raise AgentBridgeError("SNAPSHOT_SCOPE_FORBIDDEN", f"快照 {sid} 含非 CLI 管理文件（禁碰 lifecycle/watchlist），拒绝回滚: {orig.as_posix()}")
        if check_sha and not force and ent.get("post_sha256") and sha256_file(orig) != ent["post_sha256"]:
            raise AgentBridgeError("SNAPSHOT_CONFLICT", f"文件自快照写入后已被第三方修改，拒绝静默覆盖回滚（--force 可强制）: {orig.as_posix()}")
    res = rollback_concept_snapshot(cdir / "_data" / "snapshots", snapshot_id=sid)
    removed_dirs: list[str] = []
    for raw_file in res.get("removed_new") or []:
        p = Path(raw_file).parent
        if p != cdir and cdir in p.parents:
            with suppress(OSError):
                if p.is_dir() and not any(p.iterdir()):
                    p.rmdir(); removed_dirs.append(p.as_posix())
    if delete_after: shutil.rmtree(snap_dir, ignore_errors=True)
    return {**res, "snapshot_id": sid, "removed_dirs": removed_dirs}

def _record_post_sha(snap_dir: Path) -> None:
    mf = Path(snap_dir) / "manifest.json"
    doc = json.loads(mf.read_text(encoding="utf-8-sig"))
    for ent in doc.get("entries") or []: ent["post_sha256"] = sha256_file(Path(ent["orig_path"]))
    atomic_write_json_safe(mf, doc)

def _parse_sector_db(dd: Path, sector_code: str) -> tuple[bool, str]:
    con = connect_sqlite_ro(dd / "ths_board.db")
    if con is None:
        return False, ""
    try:
        for tbl in ("concept", "board"):
            try:
                if row := con.execute(f"SELECT code, name FROM {tbl} WHERE code=? LIMIT 1", (sector_code,)).fetchone():
                    return True, str(row[1] or "").strip()
            except Exception:  # noqa: BLE001
                continue
        return False, ""
    finally:
        con.close()

def _check_panel_online(panel_url: str, slug: str, timeout_s: float) -> dict[str, Any]:
    """面板在线时只读 GET 校验 ok / sector_unresolved==[] / slug 已进入 active；拒连视为离线显式跳过。"""
    if not panel_url:
        return {"checked": False, "reason": "disabled"}
    url = panel_url.rstrip("/") + "/api/concept.json"
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            status, body = int(getattr(resp, "status", 200) or 200), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise AgentBridgeError("PANEL_VERIFY_FAILED", f"面板在线校验返回 HTTP {exc.code}: {url}") from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (ConnectionRefusedError, ConnectionResetError)) or "refused" in str(reason).lower():
            return {"checked": False, "reason": f"offline: {reason}"}
        raise AgentBridgeError("PANEL_VERIFY_FAILED", f"面板在线校验连接/超时异常，触发回滚: {reason}") from exc
    except TimeoutError as exc:
        raise AgentBridgeError("PANEL_VERIFY_FAILED", f"面板在线校验超时，触发回滚: {url}") from exc
    try:
        doc = json.loads(body)
    except ValueError as exc:
        raise AgentBridgeError("PANEL_VERIFY_FAILED", "面板在线返回非 JSON，触发回滚") from exc
    slugs = [str(a.get("slug") or "") for a in (doc.get("active") or []) if isinstance(a, dict)] if isinstance(doc, dict) else []
    unresolved = doc.get("sector_unresolved") if isinstance(doc, dict) else None
    if status != 200 or not isinstance(doc, dict) or doc.get("ok") is not True or unresolved != [] or slug not in slugs:
        raise AgentBridgeError("PANEL_VERIFY_FAILED", f"面板校验未通过（sector_unresolved={unresolved}, slug={slug} 在活跃={slug in slugs}），触发回滚")
    return {"checked": True, "ok": True, "sector_unresolved": unresolved, "active_count": len(slugs)}

def _active_items(md: str) -> list[tuple[str, str]]:
    sec = _mp._pick_section(_mp._sections(md), "活跃概念")
    return [_mp._name_slug(r[0] if r else "") for r in (_mp._table(sec["lines"])[1] if sec else [])]

def run_inspect(*, name: str, sector: str = "", stocks: str = "", ws=None, data_dir=None, concept_dir=None, date: str = "") -> dict[str, Any]:
    """盘中只读预检：纯读总表、配置、ths_board.db 与 stock_names.json，零锁文件与零状态写入。"""
    _, dd, cdir = _resolve_dirs(ws, data_dir, concept_dir)
    master_path = cdir / MASTER_FILENAME
    if not master_path.is_file():
        raise AgentBridgeError("MASTER_NOT_FOUND", f"概念总表不存在: {master_path.as_posix()}")
    state_paths = [cdir / "_data" / n for n in ("lifecycle_state.json", "watchlist_state.json")]
    h_before = {p.name: sha256_file(p) for p in state_paths}
    md = master_path.read_text(encoding="utf-8-sig")
    secs, cfg = _mp._sections(md), load_concept_config(concept_dir=cdir, data_dir=dd)
    _rows = lambda key: (_mp._table(s["lines"])[1] if (s := _mp._pick_section(secs, key)) else [])
    actives = [{"name": nm, "slug": s or ""} for nm, s in _active_items(md)]
    watches = [str(r[0] or "") for r in _rows("观察池") if r]
    archived = [{"name": nm, "slug": s or ""} for r in _rows("已归档") for nm, s in [_mp._name_slug(r[0] if r else "")]]
    q_clean, q_wbase, q_slug = _mp._clean(name), watch_base_title(name), _norm_slug("", name)
    active_hits = [a for a in actives if a["name"] == q_clean or (q_slug and a["slug"] == q_slug)]
    watch_hits = [w for w in watches if _norm_key(watch_base_title(w)) == _norm_key(q_wbase) or _mp._clean(w) == q_clean]
    archived_hits = [a for a in archived if a["name"] == q_clean or (q_slug and a["slug"] == q_slug)]
    sector_info: dict[str, Any] = {"input": sector or "", "exists": None}
    if sector:
        scode = _norm_sector_code(sector)
        exists, sname = _parse_sector_db(dd, scode)
        sector_info = {"input": sector, "code": scode, "exists": exists, "name": sname, "shared_with_slugs": [k for k, v in cfg["slug_sector_map"].items() if str(v).upper() == scode]}
    stock_list: list[dict[str, Any]] = []
    if stocks:
        n2c = _load_stock_name_resolver(dd, cfg["name_code_aliases"])
        for tok in (t.strip() for t in re.split(r"[,，、/]+", stocks) if t.strip()):
            ts_code = n2c.get(re.sub(r"\s+", "", tok), "")
            stock_list.append({"input": tok, "ts_code": ts_code, "resolved": bool(ts_code)})
    return {"ok": True, "dry_run": True, "date": _norm_date(date), "name": name, "in_active": bool(active_hits), "in_watch": bool(watch_hits),
            "in_archived": bool(archived_hits), "active_matches": active_hits, "watch_matches": watch_hits, "archived_matches": archived_hits,
            "sector": sector_info, "stocks": stock_list, "unresolved_stocks": [s["input"] for s in stock_list if not s["resolved"]],
            "state_files_unchanged": h_before == {p.name: sha256_file(p) for p in state_paths}}

def _build_active_master(old_master: str, *, name: str, slug: str, stage: str, logic: str, duration: str, next_node: str, targets: str, date_str: str, chain_up: str | None, chain_mid: str | None, chain_down: str | None) -> str:
    link_cell = f"[{_clean_cell(name).replace('[', '').replace(']', '')}](./{slug}/概况.md)"
    def upd_active(hdr: list[str], rows: list[list[str]]) -> list[list[str]]:
        ci_name, ci_stale = _col_idx(hdr, "概念"), _col_idx(hdr, "陈旧", "停牌")
        vals = {ci_name: link_cell, _col_idx(hdr, "当前阶段"): f"**{stage.strip().strip('*')}**", _col_idx(hdr, "逻辑"): logic,
                _col_idx(hdr, "持续性"): duration, _col_idx(hdr, "最近更新", "更新"): date_str,
                _col_idx(hdr, "验证节点", "下一个验证"): next_node, _col_idx(hdr, "核心标的", "标的"): targets, ci_stale: "0"}
        same = lambda r: ((ns := _mp._name_slug(r[ci_name] if ci_name < len(r) else ""))[1] == slug) or (_mp._clean(ns[0]) == _mp._clean(name))
        def _u(r: list[str]) -> list[str]:
            v = dict(vals)
            if ci_stale >= 0 and _clean_cell(r[ci_stale] if ci_stale < len(r) else ""):
                v.pop(ci_stale, None)  # 已有活跃行保留原 stale 读数
            return _set_cols(r, v, len(hdr))
        return [_u(r) if same(r) else r for r in rows] + ([] if any(same(r) for r in rows) else [_set_cols([], vals, len(hdr))])
    out = _rewrite_section_table(old_master, "活跃概念", upd_active)
    w_norm = _norm_key(watch_base_title(name))
    out = _rewrite_section_table(out, "观察池", lambda hdr, rows: [
        r for r in rows if _norm_key(watch_base_title(r[(_col_idx(hdr, "方向", "概念", default=0))] if _col_idx(hdr, "方向", "概念", default=0) < len(r) else "")) != w_norm
    ])
    arc_same = lambda r, ci: ((ns := _mp._name_slug(r[ci] if ci < len(r) else ""))[1] and ns[1] == slug) or (ns[0] and _mp._clean(ns[0]) == _mp._clean(name))
    out = _rewrite_section_table(out, "已归档", lambda hdr, rows: [r for r in rows if not arc_same(r, _col_idx(hdr, "概念", "名称", default=0))])
    if any(x is not None and str(x).strip() for x in (chain_up, chain_mid, chain_down)):
        def upd_chain(hdr: list[str], rows: list[list[str]]) -> list[list[str]]:
            ci_c = _col_idx(hdr, "概念", default=0)
            given = {_col_idx(hdr, "上游"): chain_up, _col_idx(hdr, "本环节", "中游"): chain_mid, _col_idx(hdr, "下游"): chain_down}
            upd_vals = {k: v for k, v in given.items() if v is not None and str(v).strip() != ""}
            new_row = {ci_c: name, **{k: (v if v is not None and str(v).strip() else "—") for k, v in given.items()}}
            n_keys = {k for k in (_norm_key(slug), _norm_key(_mp._clean(name)), _norm_key(watch_base_title(name))) if k}
            def is_same(r: list[str]) -> bool:
                cell = r[ci_c] if ci_c < len(r) else ""
                _, s = _mp._name_slug(cell)
                rk = _norm_key(_mp._clean(cell))
                return (bool(s) and s == slug) or (not s and bool(rk) and rk in n_keys)
            found = any(is_same(r) for r in rows)
            return [_set_cols(r, upd_vals, len(hdr)) if is_same(r) else r for r in rows] + ([] if found else [_set_cols([], new_row, len(hdr))])
        out = _rewrite_section_table(out, "产业链链位映射", upd_chain)
    return _touch_updated(out, date_str)

def run_add_active(*, name: str, slug: str = "", sector: str, stage: str, logic: str, duration: str, next_node: str, targets: str, card_file: str | Path,
                   chain_up: str | None = None, chain_mid: str | None = None, chain_down: str | None = None, date: str = "", allow_shared_sector: bool = False,
                   aliases: Sequence[str] = (), panel_url: str = DEFAULT_PANEL_URL, panel_timeout_s: float = 8.0, ws=None, data_dir=None, concept_dir=None) -> dict[str, Any]:
    display_name = str(name or "").strip()
    if not display_name:
        raise AgentBridgeError("INVALID_CONCEPT_NAME", "展示名 --name 不能为空")
    s_slug, sector_code, stage_clean = _norm_slug(slug, display_name), _norm_sector_code(sector), _mp._clean(stage)
    if _mp.parse_stage_state(stage_clean)[0] not in STAGE_ENUMS or len(stage_clean) > STAGE_MAX_LEN:
        raise AgentBridgeError("CONTRACT_VIOLATION", f"当前阶段非法（须以 {STAGE_ENUMS} 开头且 <= {STAGE_MAX_LEN} 字）: {stage_clean}")
    if len(_mp._clean(next_node)) > NEXT_NODE_MAX_LEN:
        raise AgentBridgeError("CONTRACT_VIOLATION", f"下一个验证节点超过 {NEXT_NODE_MAX_LEN} 字上限")
    date_str, card_src = _norm_date(date), Path(card_file).expanduser().resolve()
    if not card_src.is_file(): raise AgentBridgeError("INPUT_NOT_FOUND", f"概况卡草稿不存在: {card_src.as_posix()}")
    card_text, pairs = card_src.read_text(encoding="utf-8-sig"), [str(x).split("=", 1) for x in aliases]
    if any(len(p) != 2 or not p[0].strip() or not p[1].strip() for p in pairs):
        raise AgentBridgeError("INVALID_ALIAS", f"别名参数须为 简称=代码 格式: {aliases}")
    alias_map = {p[0].strip(): p[1].strip() for p in pairs}
    _, dd, cdir = _resolve_dirs(ws, data_dir, concept_dir)
    snap_root = cdir / "_data" / "snapshots"
    cfg_path, master_path, card_path = cdir / "_data" / CONFIG_FILENAME, cdir / MASTER_FILENAME, cdir / s_slug / "概况.md"
    with concept_process_lock(cdir / "_data", timeout_s=15.0):
        # ① 锁内、快照前预检（撞码/88xxxx 库内存在性/概况卡溯源），失败零快照零落盘
        cfg = load_concept_config(concept_dir=cdir, data_dir=dd)
        conflicts = [k for k, v in cfg["slug_sector_map"].items() if str(v).upper() == sector_code and k != s_slug]
        if conflicts and not allow_shared_sector:
            raise AgentBridgeError("CONTRACT_VIOLATION", f"板块码 {sector_code} 已被概念 {conflicts} 占用（共享须 --allow-shared-sector）")
        if sector_code.startswith("88") and not _parse_sector_db(dd, sector_code)[0]:
            raise AgentBridgeError("SECTOR_NOT_FOUND", f"88xxxx 板块码 {sector_code} 在 ths_board.db 中不存在，拒绝立项")
        old_master = master_path.read_text(encoding="utf-8-sig")
        validate_concept_card_markdown(card_text, target_id=s_slug, baseline_text=card_path.read_text(encoding="utf-8-sig") if card_path.is_file() else "")
        snap = create_concept_snapshot([cfg_path, card_path, master_path], snap_root, reason=f"add-active:{s_slug}", base_root=cdir)  # ② 快照
        snap_id, snap_dir = str(snap["snapshot_id"]), Path(snap["snapshot_dir"])
        try:
            raw_cfg = _read_raw_config(cfg_path)
            raw_cfg.setdefault("slug_sector_map", {})[s_slug] = sector_code
            if alias_map: raw_cfg.setdefault("name_code_aliases", {}).update(alias_map)
            atomic_write_json_safe(cfg_path, raw_cfg)
            atomic_write_text_safe(card_path, card_text)
            new_master = _build_active_master(old_master, name=display_name, slug=s_slug, stage=stage_clean, logic=logic,
                                              duration=duration, next_node=next_node, targets=targets, date_str=date_str,
                                              chain_up=chain_up, chain_mid=chain_mid, chain_down=chain_down)
            validate_concept_master_markdown(new_master, baseline_text=old_master, concept_dir=cdir)
            atomic_write_text_safe(master_path, new_master)
            _record_post_sha(snap_dir)
            panel_res = _check_panel_online(panel_url, s_slug, panel_timeout_s)
        except Exception:  # noqa: BLE001
            _apply_rollback(cdir, snap_dir, check_sha=False, force=True, delete_after=True)
            raise
    return {"ok": True, "action": "add-active", "name": display_name, "slug": s_slug, "sector": sector_code, "date": date_str, "snapshot_id": snap_id, "card_path": card_path.as_posix(), "panel_check": panel_res}

def run_add_watch(*, name: str, sectors: str, amv: str, question: str, watch_slug: str = "", date: str = "", ws=None, data_dir=None, concept_dir=None) -> dict[str, Any]:
    display_name = str(name or "").strip()
    if not display_name: raise AgentBridgeError("INVALID_INPUT", "add-watch 的 --name 不能为空")
    date_str, sectors_clean, wslug = _norm_date(date), _norm_sectors_cell(sectors), str(watch_slug or "").strip()
    _, dd, cdir = _resolve_dirs(ws, data_dir, concept_dir)
    cfg_path, master_path = cdir / "_data" / CONFIG_FILENAME, cdir / MASTER_FILENAME
    with concept_process_lock(cdir / "_data", timeout_s=15.0):
        old_master = master_path.read_text(encoding="utf-8-sig")
        act_pairs = _active_items(old_master)
        act_slugs = {s for _, s in act_pairs if s}
        act_norms = {_norm_key(x) for nm, _ in act_pairs for x in (_mp._clean(nm), watch_base_title(nm))}
        t_norms = {_norm_key(_mp._clean(display_name)), _norm_key(watch_base_title(display_name))} - {""}
        if (t_norms & act_norms) or (wslug and wslug in act_slugs):
            raise AgentBridgeError("WATCH_OVERLAP_ACTIVE", f"方向「{display_name}」已存在于活跃概念，拒绝重复加入观察池")
        eff_slug = wslug or watch_slug_of(display_name, load_concept_config(concept_dir=cdir, data_dir=dd)["watch_slug_aliases"])
        targets: list[Path] = ([cfg_path] if wslug else []) + [master_path]
        if wslug:
            raw_cfg = _read_raw_config(cfg_path)
            raw_cfg["watch_slug_aliases"] = {**(raw_cfg.get("watch_slug_aliases") or {}), _norm_key(watch_base_title(display_name)): wslug}
        def upd_watch(hdr: list[str], rows: list[list[str]]) -> list[list[str]]:
            ci_dir = _col_idx(hdr, "方向", "概念", default=0)
            vals = {ci_dir: display_name, _col_idx(hdr, "参照板块", "板块", default=1): sectors_clean, _col_idx(hdr, "多空", default=2): amv, _col_idx(hdr, "待验证", "问题", default=3): question}
            same = lambda r: _norm_key(watch_base_title(r[ci_dir] if ci_dir < len(r) else "")) == _norm_key(watch_base_title(display_name))
            return [_set_cols(r, vals, len(hdr)) if same(r) else r for r in rows] + ([] if any(same(r) for r in rows) else [_set_cols([], vals, len(hdr))])
        new_master = _touch_updated(_rewrite_section_table(old_master, "观察池", upd_watch), date_str)
        validate_concept_master_markdown(new_master, baseline_text=old_master, concept_dir=cdir)
        snap = create_concept_snapshot(targets, cdir / "_data" / "snapshots", reason=f"add-watch:{display_name}", base_root=cdir)
        snap_id, snap_dir = str(snap["snapshot_id"]), Path(snap["snapshot_dir"])
        try:
            if wslug: atomic_write_json_safe(cfg_path, raw_cfg)
            atomic_write_text_safe(master_path, new_master)
            _record_post_sha(snap_dir)
        except Exception:  # noqa: BLE001
            _apply_rollback(cdir, snap_dir, check_sha=False, force=True, delete_after=True)
            raise
    return {"ok": True, "action": "add-watch", "name": display_name, "watch_slug": eff_slug, "sectors": sectors_clean, "date": date_str, "snapshot_id": snap_id}

def run_update_card(*, card_file: str | Path, slug: str = "", name: str = "", date: str = "", ws=None, data_dir=None, concept_dir=None) -> dict[str, Any]:
    s_slug, card_src = _norm_slug(slug, name), Path(card_file).expanduser().resolve()
    if not card_src.is_file():
        raise AgentBridgeError("INPUT_NOT_FOUND", f"概况卡草稿不存在: {card_src.as_posix()}")
    draft_text = card_src.read_text(encoding="utf-8-sig")
    cdir = _resolve_dirs(ws, data_dir, concept_dir)[2]
    card_path = cdir / s_slug / "概况.md"
    with concept_process_lock(cdir / "_data", timeout_s=15.0):
        if not card_path.is_file():
            raise AgentBridgeError("CARD_NOT_FOUND", f"待更新的已有概况卡不存在: {card_path.as_posix()}")
        validate_concept_card_markdown(draft_text, target_id=s_slug, baseline_text=card_path.read_text(encoding="utf-8-sig"))
        snap = create_concept_snapshot([card_path], cdir / "_data" / "snapshots", reason=f"update-card:{s_slug}", base_root=cdir)
        snap_id, snap_dir = str(snap["snapshot_id"]), Path(snap["snapshot_dir"])
        try:
            atomic_write_text_safe(card_path, draft_text)
            _record_post_sha(snap_dir)
        except Exception:  # noqa: BLE001
            _apply_rollback(cdir, snap_dir, check_sha=False, force=True, delete_after=True)
            raise
    return {"ok": True, "action": "update-card", "slug": s_slug, "date": _norm_date(date), "snapshot_id": snap_id, "card_path": card_path.as_posix()}

def run_rollback(*, snapshot_id: str = "", force: bool = False, ws=None, data_dir=None, concept_dir=None) -> dict[str, Any]:
    _, _, cdir = _resolve_dirs(ws, data_dir, concept_dir)
    with concept_process_lock(cdir / "_data", timeout_s=15.0):
        snaps = list_concept_snapshots(cdir / "_data" / "snapshots")
        match = (lambda s: s["snapshot_id"] == snapshot_id.strip()) if snapshot_id.strip() else (lambda s: str(s["reason"]).startswith(CLI_REASON_PREFIXES))
        chosen = next((s for s in snaps if match(s)), None)
        if chosen is None:
            raise AgentBridgeError("SNAPSHOT_NOT_FOUND" if snapshot_id.strip() else "NO_CLI_SNAPSHOT", f"快照不存在: {snapshot_id}" if snapshot_id.strip() else "未找到可回滚的 concept_cli 写前快照（不触碰 prep/commit 快照）")
        res = _apply_rollback(cdir, Path(chosen["snapshot_dir"]), check_sha=True, force=force, delete_after=False)
    return {"ok": True, "action": "rollback", "reason": chosen.get("reason") or "", **res}

def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="概念追踪盘中原子立项与口头更新 CLI（concept_cli.py）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    specs = [
        ("inspect", [("--name", {"required": True}), ("--sector", {"default": ""}), ("--stocks", {"default": ""})]),
        ("add-active", [*[(f"--{k}", {"required": True}) for k in ("name", "sector", "stage", "logic", "duration", "next-node", "targets", "card-file")],
                        *[(f"--{k}", {"default": "" if k == "slug" else None}) for k in ("slug", "chain-up", "chain-mid", "chain-down")],
                        ("--allow-shared-sector", {"action": "store_true"}), ("--alias", {"action": "append", "default": []}),
                        ("--panel-url", {"default": DEFAULT_PANEL_URL}), ("--panel-timeout", {"type": float, "default": 8.0})]),
        ("add-watch", [("--name", {"required": True}), ("--sectors", {"required": True}), ("--amv", {"required": True}), ("--question", {"required": True}), ("--watch-slug", {"default": ""})]),
        ("update-card", [("--slug", {"default": ""}), ("--name", {"default": ""}), ("--card-file", {"required": True})]),
        ("rollback", [("--snapshot-id", {"default": ""}), ("--force", {"action": "store_true"})]),
    ]
    for cmd, opts in specs:
        p = sub.add_parser(cmd)
        for flag, kw in opts:
            p.add_argument(flag, **kw)
        for flag in ("--ws", "--data-dir", "--concept-dir", "--date"):
            p.add_argument(flag, default="")
    return ap

def main(argv: Sequence[str] | None = None) -> int:
    with suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    a = _build_parser().parse_args(list(argv) if argv is not None else None)
    c = {"ws": a.ws or None, "data_dir": a.data_dir or None, "concept_dir": a.concept_dir or None}
    try:
        if a.cmd == "inspect":
            out = run_inspect(name=a.name, sector=a.sector, stocks=a.stocks, date=a.date, **c)
        elif a.cmd == "add-active":
            out = run_add_active(name=a.name, slug=a.slug, sector=a.sector, stage=a.stage, logic=a.logic, duration=a.duration, next_node=a.next_node,
                                 targets=a.targets, card_file=a.card_file, chain_up=a.chain_up, chain_mid=a.chain_mid, chain_down=a.chain_down,
                                 allow_shared_sector=a.allow_shared_sector, aliases=a.alias, panel_url=a.panel_url, panel_timeout_s=a.panel_timeout, date=a.date, **c)
        elif a.cmd == "add-watch":
            out = run_add_watch(name=a.name, sectors=a.sectors, amv=a.amv, question=a.question, watch_slug=a.watch_slug, date=a.date, **c)
        elif a.cmd == "update-card":
            if not (a.slug or a.name):
                raise AgentBridgeError("INVALID_CONCEPT_NAME", "update-card 至少需提供 --slug 或 --name")
            out = run_update_card(card_file=a.card_file, slug=a.slug, name=a.name, date=a.date, **c)
        else:
            out = run_rollback(snapshot_id=a.snapshot_id, force=a.force, **c)
    except AgentBridgeError as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False))
        return 2
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error_code": "IO_OR_VALUE_ERROR", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
