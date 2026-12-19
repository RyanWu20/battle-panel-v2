# -*- coding: utf-8 -*-
"""对照 onechartlab one-amv 导出 ↔ 本地 amv_board.db。

One-AMV 契约（实测）：`amv_contract = "own AMV change, not index contribution"`，
导出主字段是日涨跌 `amv_pct`，不是绝对活跃市值。

用法：
  python tools/amv/compare_one_amv.py --export panel_data/_logs/one_amv_20261211_sample.json \\
      --data-dir $PANEL_V2_DATA_DIR
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
WS = Path(os.environ.get("PANEL_V2_WS") or ROOT.parent.parent)
DATA_DIR_DEFAULT = Path(os.environ.get("PANEL_V2_DATA_DIR") or (WS / "data"))

CODE_KEYS = ("code", "ts_code", "stock", "代码", "symbol")
DATE_KEYS = ("date", "trade_date", "日期")
PCT_KEYS = ("amv_pct", "active_pct", "pct", "活跃占比", "AMV涨跌")
AMV_KEYS = ("active_mv", "amv", "活跃市值")


def _norm_code(raw: Any) -> str:
    s = str(raw).strip()
    if "." in s:
        s = s.split(".", 1)[0]
    digits = "".join(ch for ch in s if ch.isdigit())
    return digits.zfill(6)[-6:]


def _norm_date(raw: Any) -> str:
    s = str(raw).strip().replace("/", "-")
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s.split(" ", 1)[0]


def _pick(row: Dict[str, Any], keys: Sequence[str]) -> Any:
    lower = {str(k).lower(): v for k, v in row.items()}
    for k in keys:
        if k.lower() in lower and lower[k.lower()] not in (None, ""):
            return lower[k.lower()]
    return None


def _load_export(path: Path) -> List[Dict[str, Any]]:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            for key in ("rows", "data", "items", "records"):
                if isinstance(data.get(key), list):
                    return [dict(x) for x in data[key]]
            raise SystemExit("JSON 需为数组，或含 rows/data/items")
        return [dict(x) for x in data]
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    return [dict(r) for r in csv.DictReader(text.splitlines(), dialect=dialect)]


def compare_pct(export_path: Path, data_dir: Path, top: int = 20) -> int:
    """按日 DoD amv_pct 对照。"""
    amv_db = data_dir / "amv_board.db"
    raw = _load_export(export_path)
    parsed: List[Tuple[str, str, float]] = []
    for row in raw:
        code = _pick(row, CODE_KEYS)
        date = _pick(row, DATE_KEYS)
        pct = _pick(row, PCT_KEYS)
        if code is None or date is None or pct is None:
            continue
        try:
            parsed.append((_norm_code(code), _norm_date(date), float(pct)))
        except (TypeError, ValueError):
            continue
    if not parsed:
        print("未解析到 amv_pct 行；若只有绝对 amv，请改用绝对市值导出", file=sys.stderr)
        return 2

    conn = sqlite3.connect(f"file:{amv_db}?mode=ro", uri=True)
    abs_errs: List[float] = []
    pairs: List[Tuple[float, float]] = []
    diffs: List[Tuple[float, str, str, float, float]] = []
    missing = 0
    try:
        for code, date, exp_pct in parsed:
            # 取当日与前一交易日
            rows = conn.execute(
                "SELECT date, amv FROM stock_amv WHERE stock=? AND date<=? ORDER BY date DESC LIMIT 2",
                (code, date),
            ).fetchall()
            if len(rows) < 2 or rows[0][0] != date or not rows[0][1] or not rows[1][1]:
                missing += 1
                continue
            local_pct = (float(rows[0][1]) / float(rows[1][1]) - 1.0) * 100.0
            err = local_pct - exp_pct
            abs_errs.append(abs(err))
            pairs.append((exp_pct, local_pct))
            diffs.append((abs(err), code, date, exp_pct, local_pct))
    finally:
        conn.close()

    if not abs_errs:
        print("无共同样本", file=sys.stderr)
        return 1
    mae = sum(abs_errs) / len(abs_errs)
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    corr = num / den if den else float("nan")
    print(
        f"[compare-pct] matched={len(abs_errs)} missing={missing} "
        f"MAE={mae:.3f}pp corr={corr:.4f}"
    )
    diffs.sort(reverse=True)
    print(f"[compare-pct] top{top} |err| outliers:")
    for err, code, date, exp_pct, loc in diffs[:top]:
        print(f"  {code} {date}  one={exp_pct:+.2f}%  local={loc:+.2f}%  err={loc-exp_pct:+.2f}pp")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="one-amv 导出 ↔ 本地 amv_board 对照")
    ap.add_argument("--export", default=None)
    ap.add_argument("--data-dir", default=str(DATA_DIR_DEFAULT))
    ap.add_argument("--top", type=int, default=20)
    args = ap.parse_args(argv)
    if not args.export:
        print(
            "未提供 --export。登录 https://amv.onechartlab.com/ 后用 rank-insights 的 amv_pct 导出 JSON/CSV。\\n"
            "示例：python tools/amv/compare_one_amv.py --export one_amv.json --data-dir $PANEL_V2_DATA_DIR"
        )
        return 0
    return compare_pct(Path(args.export), Path(args.data_dir), top=args.top)


if __name__ == "__main__":
    raise SystemExit(main())
