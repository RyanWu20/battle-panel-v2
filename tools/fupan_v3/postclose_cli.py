#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fupan_v3/postclose_cli.py · 阶段 C 单次原子收尾编排（故事台账 + 预编译面板包 + 公众号推送，<=450L）。"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, List, Optional, Sequence

if __package__ in (None, ""):
    _TOOLS_PARENT = Path(__file__).resolve().parents[1]
    if str(_TOOLS_PARENT) not in sys.path:
        sys.path.insert(0, str(_TOOLS_PARENT))
    from fupan_v3.config import FupanConfig, PostcloseConfig, _dash, _norm_date8  # type: ignore[no-redef]
    from fupan_v3.md_render import (  # type: ignore[no-redef]
        parse_judgment_sections,
        render_internal_review,
        render_wechat_draft,
        validate_alert_drafts,
    )
    from fupan_v3.panel_render import compile_panel_sidecar  # type: ignore[no-redef]
    from fupan_v3.story_ledger import apply_story_ops  # type: ignore[no-redef]
else:
    from .config import FupanConfig, PostcloseConfig, _dash, _norm_date8
    from .md_render import (
        parse_judgment_sections,
        render_internal_review,
        render_wechat_draft,
        validate_alert_drafts,
    )
    from .panel_render import compile_panel_sidecar
    from .story_ledger import apply_story_ops


def _append_changelog(changelog_dir: Path, d8: str, created_files: List[str]) -> None:
    today_iso = dt.date.today().strftime("%Y-%m-%d")
    log_path = changelog_dir / f"{today_iso}.md"
    changelog_dir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%H:%M")
    entry = f"\n- [{ts}] 日复盘 v3 原子收尾（{d8}）：" + "、".join(created_files) + "\n"
    if not log_path.exists():
        log_path.write_text(f"# 文件修改日志 {today_iso}\n" + entry, encoding="utf-8", newline="\n")
    else:
        with open(log_path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(entry)


def run_postclose(
    *,
    date_raw: str,
    judgment_path: Path,
    ops_path: Path,
    pack_path: Optional[Path] = None,
    skip_publish: bool = False,
    skip_six: bool = False,
    dry_run_dir: Optional[Path] = None,
    log_changes: bool = False,
    cfg: Optional[PostcloseConfig] = None,
) -> dict:
    t0 = time.time()
    c = cfg or PostcloseConfig.from_module(sys.modules.get("fupan_postclose"))
    d8 = _norm_date8(date_raw)
    d_dash = _dash(d8)

    j_path, o_path = Path(judgment_path), Path(ops_path)
    if not j_path.is_file():
        raise FileNotFoundError(f"缺少 judgment 文件：{j_path}")
    if not o_path.is_file():
        raise FileNotFoundError(f"缺少 ops 文件：{o_path}")

    judg = parse_judgment_sections(j_path.read_text(encoding="utf-8-sig"))
    ops = json.loads(o_path.read_text(encoding="utf-8-sig"))
    p_path = Path(pack_path) if pack_path else (c.tmp_dir / f"{d8}_fupan_pack.json")
    pack = json.loads(p_path.read_text(encoding="utf-8-sig")) if p_path.is_file() else {}

    if dry_run_dir:
        dry_root = Path(dry_run_dir)
        dry_root.mkdir(parents=True, exist_ok=True)
        ledger_out = dry_root / "hyp_ledger.json"
        if c.ledger_path.is_file() and not ledger_out.exists():
            shutil.copyfile(c.ledger_path, ledger_out)
        story_ledger_out = dry_root / "story_ledger.json"
        if c.story_ledger_path.is_file() and not story_ledger_out.exists():
            shutil.copyfile(c.story_ledger_path, story_ledger_out)
        review_out = dry_root / f"日复盘 {d_dash}.md"
        rendered_out = dry_root / "rendered" / f"{d_dash}.json"
        drafts_dir = dry_root / "drafts"
        alert_out = dry_root / "alert_drafts_latest.json"
    else:
        ledger_out = c.ledger_path
        story_ledger_out = c.story_ledger_path
        review_out = c.review_dir / f"日复盘 {d_dash}.md"
        rendered_out = c.rendered_dir / f"{d_dash}.json"
        drafts_dir = c.mp_drafts
        alert_out = c.alert_drafts_path
    drafts_dir.mkdir(parents=True, exist_ok=True)

    # Step 1: 先生成并硬校验公众号草稿（lint.py 不通过立即阻断，绝不污染台账与正式产物）
    slug_src = re.sub(r"^(?:\d{1,2}-\d{1,2}\s*)?复盘[：:\s]*", "", str(ops.get("wechat_title") or ops.get("short_title") or "日复盘")).strip()
    short_slug = re.sub(r'[\\/:*?"<>|\s，。；：！？、]+', "", slug_src)[:22] or "日复盘"
    draft_out = drafts_dir / f"{d_dash}_{short_slug}.md"
    draft_md = render_wechat_draft(d8, pack, judg, ops)
    draft_out.write_text(draft_md, encoding="utf-8", newline="\n")

    utf8_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    lint_script = c.mp_dir / "lint.py"
    lint_rc = 0
    if lint_script.is_file():
        r = subprocess.run(
            [sys.executable, "-X", "utf8", str(lint_script), str(draft_out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=utf8_env,
        )
        lint_rc = r.returncode
        if lint_rc != 0:
            raise RuntimeError(f"公众号 lint.py 硬守门未通过（已阻断发布与台账落盘）：\n{(r.stdout or '') + (r.stderr or '')}")

    # Step 2: 原子更新假设台账 hyp_ledger（严格双维防呆 + 同日幂等）
    engine_tools = c.root / "engine" / "tools"
    if str(engine_tools) not in sys.path:
        sys.path.insert(0, str(engine_tools))
    import hyp_ledger  # noqa: PLC0415
    ledger_res = hyp_ledger.apply_batch(
        path=str(ledger_out),
        date=d8,
        verifies=ops.get("ledger_verify") or [],
        adds=ops.get("ledger_add") or [],
        strict_dual=True,
        idempotent_same_day=True,
    )

    # Step 3: 原子更新活跃故事台账 story_ledger（快照同日幂等回放 + 防挪球门 + TTL 衰减归档）
    f_cfg = FupanConfig(root=c.root, panel_dir=story_ledger_out.parent, story_ledger_path=story_ledger_out, event_ledger_dir=c.event_ledger_dir)
    story_res = apply_story_ops(
        d8=d8,
        ledger_path=story_ledger_out,
        story_ops=ops.get("story_ops") or [],
        pack=pack,
        cfg=f_cfg,
        idempotent_same_day=True,
    )

    # Step 4: 先在内存中完成内部复盘 MD 与面板 HTML 片段包的完整编译校验，再按『先 MD 后 sidecar』原子替换落盘
    alert_drafts, alert_warns = validate_alert_drafts(ops.get("alert_drafts") or [], d_dash)
    review_md = render_internal_review(d8, pack, judg, ops, ledger_res, alert_drafts, story_res=story_res)
    sidecar_payload = compile_panel_sidecar(
        d8=d8,
        pack=pack,
        judg=judg,
        ops=ops,
        ledger_res=ledger_res,
        alert_drafts=alert_drafts,
        story_res=story_res,
        out_path=None,
    )
    review_out.parent.mkdir(parents=True, exist_ok=True)
    rev_tmp = review_out.parent / f".{review_out.name}.tmp.{os.getpid()}"
    rev_tmp.write_text(review_md, encoding="utf-8", newline="\n")
    os.replace(rev_tmp, review_out)

    rendered_out.parent.mkdir(parents=True, exist_ok=True)
    ren_tmp = rendered_out.parent / f".{rendered_out.name}.tmp.{os.getpid()}"
    ren_tmp.write_text(json.dumps(sidecar_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(ren_tmp, rendered_out)

    # Step 5: 一键推送微信公众号草稿箱（仅发草稿箱，绝不群发）
    published = False
    if not skip_publish and not dry_run_dir:
        pub_script = c.mp_dir / "publish.py"
        if pub_script.is_file():
            r = subprocess.run(
                [sys.executable, "-X", "utf8", str(pub_script), str(draft_out)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, env=utf8_env,
            )
            if r.returncode != 0:
                raise RuntimeError(f"publish.py 推草稿箱失败（exit={r.returncode}）：{r.stdout}\n{r.stderr}")
            published = True

    # Step 6: 静默兼容刷新 review_six_cells + 落盘 alert_drafts_latest.json + 修改日志
    six_ok = False
    if not skip_six and not dry_run_dir and c.six_build_script.is_file():
        try:
            r = subprocess.run(
                [sys.executable, "-X", "utf8", str(c.six_build_script), "--date", d_dash],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=utf8_env,
            )
            six_ok = r.returncode == 0
        except Exception:  # noqa: BLE001
            six_ok = False

    alert_payload = {
        "schema_version": "1.0.0",
        "asof": d_dash,
        "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "drafts": alert_drafts,
        "warnings": alert_warns,
    }
    alert_out.parent.mkdir(parents=True, exist_ok=True)
    alert_out.write_text(json.dumps(alert_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    if log_changes and not dry_run_dir:
        _append_changelog(c.changelog_dir, d8, [review_out.name, rendered_out.name, draft_out.name, "story_ledger.json", "alert_drafts_latest.json"])

    rep = {
        "date": d8,
        "elapsed_s": round(time.time() - t0, 2),
        "ledger": ledger_res,
        "story_ledger": {k: story_res[k] for k in ("ok", "idempotent_replayed", "active_count", "spawned", "archived", "warnings")},
        "review_path": str(review_out),
        "review_bytes": len(review_md.encode("utf-8")),
        "rendered_path": str(rendered_out),
        "draft_path": str(draft_out),
        "lint_ok": lint_rc == 0,
        "published": published,
        "six_refreshed": six_ok,
        "alert_drafts_path": str(alert_out),
        "alert_drafts_count": len(alert_drafts),
        "alert_warnings": alert_warns,
    }
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return rep


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="fupan_postclose", description="日复盘 v3 单次原子收尾（故事台账 + 面板预编译包 + 公众号草稿箱）")
    ap.add_argument("--date", required=True, help="复盘日期 YYYYMMDD 或 YYYY-MM-DD")
    ap.add_argument("--judgment", required=True, help="阶段 B 判断稿 MD 路径")
    ap.add_argument("--ops", required=True, help="阶段 B 结构化 ops.json 路径")
    ap.add_argument("--pack", default=None, help="阶段 A pack.json 路径（默认临时区）")
    ap.add_argument("--skip-publish", action="store_true", help="跳过 publish.py 推送公众号草稿箱")
    ap.add_argument("--skip-six", action="store_true", help="跳过 review_six_build 兼容刷新")
    ap.add_argument("--dry-run-dir", default=None, help="将全部产物重定向到此临时目录，零写生产")
    ap.add_argument("--log-changes", action="store_true", help="追加记录到当日文件修改日志")
    return ap


def main(argv: Optional[Sequence[str]] = None, *, shim_module: Any = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    a = build_parser().parse_args(argv)
    cfg = PostcloseConfig.from_module(shim_module or sys.modules.get("fupan_postclose"))
    try:
        run_postclose(
            date_raw=a.date,
            judgment_path=Path(a.judgment),
            ops_path=Path(a.ops),
            pack_path=Path(a.pack) if a.pack else None,
            skip_publish=a.skip_publish,
            skip_six=a.skip_six,
            dry_run_dir=Path(a.dry_run_dir) if a.dry_run_dir else None,
            log_changes=a.log_changes,
            cfg=cfg,
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
