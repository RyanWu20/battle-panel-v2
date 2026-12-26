# -*- coding: utf-8 -*-
"""tools/concept/concept_io.py · 概念追踪进程文件锁、原子写、自动快照回滚与预测核销台账。"""
from __future__ import annotations

from contextlib import contextmanager
import datetime as dt
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from app.core._file_io import FileLockTimeout, exclusive_lock
from tools.concept.concept_config import PREDICTION_VERDICT_ENUMS

CST = dt.timezone(dt.timedelta(hours=8))


def now_cst_iso() -> str:
    return dt.datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")


def now_cst_tag() -> str:
    return dt.datetime.now(CST).strftime("%Y%m%d_%H%M%S_%f")


@contextmanager
def concept_process_lock(target_or_dir: Path, name: str = "concept_write", timeout_s: float = 10.0) -> Iterator[None]:
    """跨进程排他文件锁（委托 app.core._file_io.exclusive_lock）。

    统一锚定 `<概念目录>/_data/.concept_write.anchor.lock`：concept_cli / concept_commit / concept_prep /
    concept_migrate 共用同一把概念写锁，避免各按 name 分锁导致互斥失效。`name` 参数仅作兼容保留、不再分锁文件。
    归一规则：传 `_data` 目录用其本身；传概念根目录用其下 `_data`；传具体文件用其父目录下 `_data`（若父即 `_data` 则用其父）。
    """
    base = Path(target_or_dir).expanduser().resolve()
    if base.name == "_data":
        lock_dir = base
    elif base.is_file() or base.suffix.lower() in (".json", ".md", ".lock", ".anchor"):
        lock_dir = base.parent if base.parent.name == "_data" else (base.parent / "_data")
    else:
        lock_dir = base / "_data"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_anchor = lock_dir / ".concept_write.anchor"
    with exclusive_lock(lock_anchor, timeout_s=timeout_s):
        yield


def atomic_write_text_safe(path: Path, content: str) -> None:
    """UTF-8 无 BOM 临时文件 + fsync + os.replace 原子写。"""
    dst = Path(path).expanduser().resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.{os.getpid()}.{int(time.time() * 1000)}.tmp")
    data = (str(content or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") + "\n").encode("utf-8")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def atomic_write_json_safe(path: Path, payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    atomic_write_text_safe(path, text)


def sha256_file(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def create_concept_snapshot(
    files: Sequence[Path],
    snapshot_root: Path,
    *,
    reason: str = "pre_write",
    base_root: Path | None = None,
    keep_max: int = 30,
) -> dict[str, Any]:
    """写前自动快照：保存将要变更文件的原件与 manifest.json，支持一键原子回滚。"""
    sroot = Path(snapshot_root).expanduser().resolve()
    sroot.mkdir(parents=True, exist_ok=True)
    snap_id = f"snap_{now_cst_tag()}"
    snap_dir = sroot / snap_id
    files_dir = snap_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    broot = Path(base_root).expanduser().resolve() if base_root else None

    entries: list[dict[str, Any]] = []
    for idx, raw_p in enumerate(files):
        p = Path(raw_p).expanduser().resolve()
        existed = p.is_file()
        rel_key = f"{idx:03d}_{p.name}"
        if broot and (broot == p or broot in p.parents):
            rel_posix = p.relative_to(broot).as_posix()
            rel_key = f"{idx:03d}__{rel_posix.replace('/', '__')}"
        backup_rel = f"files/{rel_key}"
        sha = ""
        if existed:
            dst = snap_dir / backup_rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            sha = sha256_file(p)
        entries.append({
            "orig_path": p.as_posix(),
            "existed": existed,
            "sha256": sha,
            "backup_rel": backup_rel if existed else "",
        })

    manifest = {
        "snapshot_id": snap_id,
        "created_at": now_cst_iso(),
        "reason": reason,
        "entries": entries,
    }
    atomic_write_json_safe(snap_dir / "manifest.json", manifest)

    # 仅修剪超出 keep_max 的最旧自动运行态快照（绝不碰用户原始历史归档）
    snaps = sorted(
        [d for d in sroot.iterdir() if d.is_dir() and d.name.startswith("snap_") and (d / "manifest.json").is_file()],
        key=lambda d: d.name,
    )
    if keep_max > 0 and len(snaps) > keep_max:
        for old_d in snaps[: len(snaps) - keep_max]:
            shutil.rmtree(old_d, ignore_errors=True)
    return {"snapshot_id": snap_id, "snapshot_dir": snap_dir.as_posix(), "count": len(entries)}


def list_concept_snapshots(snapshot_root: Path) -> list[dict[str, Any]]:
    sroot = Path(snapshot_root).expanduser().resolve()
    if not sroot.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for d in sorted(sroot.iterdir(), key=lambda p: p.name, reverse=True):
        mf = d / "manifest.json"
        if not (d.is_dir() and mf.is_file()):
            continue
        try:
            doc = json.loads(mf.read_text(encoding="utf-8-sig"))
            if isinstance(doc, dict):
                out.append({
                    "snapshot_id": doc.get("snapshot_id") or d.name,
                    "created_at": doc.get("created_at") or "",
                    "reason": doc.get("reason") or "",
                    "count": len(doc.get("entries") or []),
                    "snapshot_dir": d.as_posix(),
                })
        except (OSError, ValueError):
            continue
    return out


def rollback_concept_snapshot(snapshot_root: Path, snapshot_id: str | None = None) -> dict[str, Any]:
    """一键回滚至指定快照（缺省回滚至最新一次写前快照），全程 .tmp + os.replace 原子恢复。"""
    sroot = Path(snapshot_root).expanduser().resolve()
    snaps = list_concept_snapshots(sroot)
    if not snaps:
        raise FileNotFoundError(f"未找到可用快照：{sroot.as_posix()}")
    chosen = next((s for s in snaps if s["snapshot_id"] == snapshot_id), None) if snapshot_id else snaps[0]
    if chosen is None:
        raise FileNotFoundError(f"指定快照不存在：{snapshot_id}")

    snap_dir = Path(chosen["snapshot_dir"])
    manifest = json.loads((snap_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    restored: list[str] = []
    removed_new: list[str] = []
    for ent in manifest.get("entries") or []:
        orig = Path(str(ent["orig_path"]))
        if ent.get("existed"):
            src = snap_dir / str(ent["backup_rel"])
            if not src.is_file():
                raise FileNotFoundError(f"快照备份文件缺失：{src.as_posix()}")
            orig.parent.mkdir(parents=True, exist_ok=True)
            tmp = orig.with_name(f".{orig.name}.rb.{os.getpid()}.tmp")
            shutil.copy2(src, tmp)
            os.replace(tmp, orig)
            restored.append(orig.as_posix())
        elif orig.is_file():
            orig.unlink()
            removed_new.append(orig.as_posix())
    return {
        "ok": True,
        "snapshot_id": chosen["snapshot_id"],
        "restored": restored,
        "removed_new": removed_new,
    }


def load_prediction_ledger(ledger_path: Path) -> dict[str, Any]:
    if ledger_path.is_file():
        try:
            doc = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
            if isinstance(doc, dict) and isinstance(doc.get("records"), list):
                return doc
        except (OSError, ValueError):
            pass
    return {"schema_version": 1, "updated_at": "", "records": [], "summary": {}}


def summarize_prediction_ledger(records: Sequence[Mapping[str, Any]], window: int = 12) -> dict[str, Any]:
    """统计核销结果与滚动胜率：胜率 = 兑现 / (兑现 + 证伪)，延期单列不掺水。"""
    valid = [dict(r) for r in records if isinstance(r, Mapping) and str(r.get("verdict") or "") in PREDICTION_VERDICT_ENUMS]
    periods = sorted({str(r.get("verify_date") or "") for r in valid if r.get("verify_date")})
    recent_periods = set(periods[-max(1, window):]) if periods else set()
    recent = [r for r in valid if not recent_periods or str(r.get("verify_date") or "") in recent_periods]

    def _agg(arr: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        hit = sum(1 for r in arr if r.get("verdict") == "兑现")
        miss = sum(1 for r in arr if r.get("verdict") == "证伪")
        defer = sum(1 for r in arr if r.get("verdict") == "延期")
        closed = hit + miss
        win_rate = round(hit / closed, 4) if closed > 0 else None
        return {"hit": hit, "miss": miss, "defer": defer, "closed": closed, "total": len(arr), "win_rate": win_rate}

    return {"all_time": _agg(valid), "rolling": _agg(recent), "window_periods": len(recent_periods)}


def upsert_prediction_records(
    ledger_path: Path,
    new_records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    doc = load_prediction_ledger(ledger_path)
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for r in doc.get("records") or []:
        if isinstance(r, dict):
            k = (str(r.get("verify_date") or ""), str(r.get("concept") or ""))
            by_key[k] = r
    for nr in new_records:
        verdict = str(nr.get("verdict") or "").strip()
        if verdict not in PREDICTION_VERDICT_ENUMS:
            raise ValueError(f"非法预测核销结论 {verdict!r}（仅允许 {PREDICTION_VERDICT_ENUMS}）")
        rec = {
            "predict_date": str(nr.get("predict_date") or "").strip(),
            "verify_date": str(nr.get("verify_date") or "").strip(),
            "concept": str(nr.get("concept") or "").strip(),
            "predicted_node": str(nr.get("predicted_node") or "").strip(),
            "verdict": verdict,
            "evidence": str(nr.get("evidence") or "").strip(),
        }
        if not rec["verify_date"] or not rec["concept"]:
            raise ValueError("预测核销记录缺少 verify_date 或 concept")
        by_key[(rec["verify_date"], rec["concept"])] = rec

    merged = sorted(by_key.values(), key=lambda x: (x["verify_date"], x["concept"]))
    summary = summarize_prediction_ledger(merged)
    out = {"schema_version": 1, "updated_at": now_cst_iso(), "summary": summary, "records": merged}
    atomic_write_json_safe(ledger_path, out)
    return out


__all__ = [
    "FileLockTimeout",
    "atomic_write_json_safe",
    "atomic_write_text_safe",
    "concept_process_lock",
    "create_concept_snapshot",
    "list_concept_snapshots",
    "load_prediction_ledger",
    "now_cst_iso",
    "rollback_concept_snapshot",
    "sha256_file",
    "summarize_prediction_ledger",
    "upsert_prediction_records",
]
