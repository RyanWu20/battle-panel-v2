# -*- coding: utf-8 -*-
"""tools/concept/concept_report.py · 概念追踪紧凑 <=15KB Markdown 简报渲染器。"""
from __future__ import annotations

import re
from typing import Any, Mapping

COMPACT_MD_MAX_BYTES = 15000


def fmt_pct(v: float | None, nd: int = 2) -> str:
    return "—" if v is None else f"{v * 100:+.{nd}f}%"


def render_prep_markdown(report: Mapping[str, Any], *, max_bytes: int = COMPACT_MD_MAX_BYTES) -> str:
    """渲染紧凑高信噪比 Markdown 简报包（严格 <=15KB，供多宿主 Agent 低 Token 消费）。"""
    bm = report["benchmark_880008"]
    ov = report["overlap_matrix"]
    lines = [
        f"# 概念追踪确定性预处理简报 · {report['effective_trade_date']}",
        "",
        f"- 请求日：`{report['requested_date']}` ｜ 有效交易日：`{report['effective_trade_date']}`（{'交易日正常推进' if report['is_trading_day'] else '非交易日回落·状态计数幂等锁止'}）",
        f"- 跨源校验：`{'PASS' if report['asof_check']['ok'] else 'WARN(允许偏离)'}` {('· ' + '；'.join(report['asof_check']['warnings'])) if report['asof_check']['warnings'] else ''}".rstrip(),
        f"- 880008 价格基准（禁用 zc_pct）：收盘 `{bm.get('close') or '—'}` ｜ 当日 `{fmt_pct(bm.get('ret_1d'))}` ｜ 近5日 `{fmt_pct(bm.get('ret_5d'))}` ｜ 近20日 `{fmt_pct(bm.get('ret_20d'))}` ｜ 全A成交 `{round(float(bm.get('full_a_amount') or 0) / 1e8, 0):.0f}亿`",
        f"- 活跃池去重总览：原始席位 `{ov['raw_stock_slots']}` → 唯一标的 `{ov['unique_stock_count']}`（重叠 `{ov['duplicate_slots']}` 席，成交膨胀系数 `{ov['inflation_ratio']:.2f}x`；去重成交 `{ov['dedup_amount_yi']:.1f}亿`，去重破线 `{ov['dedup_broken_count']}/{ov['dedup_valid_count']}`，陈旧/停牌 `{ov['dedup_stale_count']}` 只）",
        "",
        "## 1. 活跃概念主表（含拥挤度 / 涨跌炸板梯队 / 扣β超额 / MDD / 陈旧停牌汇总）",
        "| 概念 | 状态机 | 参照板块(状态/拥挤分位) | 池占全A% | 涨/跌/炸(高标) | 近5日 | 扣β超额5d | 前高回撤/MDD | 破线/有效 | 陈旧/停牌 |",
        "|---|---|---|---:|---|---:|---:|---|---:|---:|",
    ]
    for c in report["active_metrics"]:
        st_lbl = f"{c['stage_enum']}({c['days_in_stage']}d)" if c.get("stage_enum") and c.get("days_in_stage") else (c.get("stage_enum") or c.get("stage_raw") or "—")
        pctl = f"{c['board_share_pctl_250d']:.0f}%" if c.get("board_share_pctl_250d") is not None else "—"
        sec_s = f"{c['sector_name'] or c['sector_code'] or '—'}({c['sector_state'] or '—'}/{pctl})"
        sh_s = f"{c['pool_turnover_share_pct']:.2f}%" if c.get("pool_turnover_share_pct") is not None else "—"
        lad_s = f"{c['zt_count']}/{c['dt_count']}/{c['zb_count']}" + (f"({c['max_ladder']}板)" if c["max_ladder"] else "")
        dd_s = f"{fmt_pct(c.get('dd_from_high_60d'), 1)}/{fmt_pct(c.get('mdd_60d'), 1)}"
        lines.append(
            f"| {c['name']} | {st_lbl} | {sec_s} | {sh_s} | {lad_s} | {fmt_pct(c.get('avg_ret_5d'))} | "
            f"{fmt_pct(c.get('excess_5d_beta'))} | {dd_s} | {c['broken_count']}/{c['valid_count']} | {c['stale_count']} |"
        )

    if report["archived_metrics"]:
        lines += [
            "",
            "## 2. 已归档概念独立复检（复活门禁：≥2只站上60线 + 硬催化）",
            "| 概念 | 站上60线/有效 | 陈旧/停牌 | 近5日 | 扣β超额5d | 参照板块状态 | 门禁提示 |",
            "|---|---:|---:|---:|---:|---|---|",
        ]
        for c in report["archived_metrics"]:
            above = max(0, int(c["valid_count"]) - int(c["broken_count"]))
            gate = "位置达标·待硬催化" if above >= 2 else "维持归档"
            lines.append(
                f"| {c['name']} | {above}/{c['valid_count']} | {c['stale_count']} | {fmt_pct(c.get('avg_ret_5d'))} | "
                f"{fmt_pct(c.get('excess_5d_beta'))} | {c['sector_name']}({c['sector_state'] or '—'}) | {gate} |"
            )

    if ov["multi_concept_stocks"] or ov["concept_overlap_pairs"]:
        lines += ["", "## 3. 活跃池『一票多概念』重叠去重矩阵"]
        if ov["multi_concept_stocks"]:
            top_ms = "；".join(f"{x['name']}({'/'.join(x['concepts'])})" for x in ov["multi_concept_stocks"][:10])
            lines.append(f"- 跨概念核心票 Top：{top_ms}")
        if ov["concept_overlap_pairs"]:
            top_pr = "；".join(
                f"{p['concept_a']}∩{p['concept_b']}={p['shared_count']}只(重叠率{p['overlap_ratio']*100:.0f}%)"
                for p in ov["concept_overlap_pairs"][:8]
            )
            lines.append(f"- 高重叠概念对：{top_pr}")

    if report["watchlist_rows"]:
        lines += [
            "",
            "## 4. 观察池连续空头追踪（稳定 slug 建键 · 零空码僵尸项）",
            "| slug | 方向 | 参照板块 | 状态 | 连续空头期数 |",
            "|---|---|---|---|---:|",
        ]
        for w in report["watchlist_rows"]:
            base_nm = re.sub(r"[（(].*$", "", w["name"]).strip() or w["name"]
            lines.append(f"| {w['slug']} | {base_nm} | {'/'.join(w['codes'])} | {'/'.join(w['states'])} | {w['consec_bear']} |")

    dg_lines: list[str] = []
    etf_lines: list[str] = []
    for c in report["active_metrics"]:
        if c["dragon_hits"]:
            s = "、".join(f"{d['name']}(净{d['net_yi']:+.2f}亿/机构{d['org_net_yi']:+.2f}亿)" for d in c["dragon_hits"][:2])
            dg_lines.append(f"{c['slug']}: {s}")
        if c["etf_hits"]:
            e = c["etf_hits"][0]
            if e.get("amount_yi") or e.get("pct") is not None:
                etf_lines.append(f"{c['slug']}→{e['name']}({e['code6']}, {e.get('amount_yi', 0):.1f}亿)")
    if dg_lines or etf_lines:
        lines += ["", "## 5. 龙虎榜 / 机构 / ETF 份额关联摘要"]
        if dg_lines:
            lines.append("- 龙虎榜与机构净买：" + "；".join(dg_lines[:8]))
        if etf_lines:
            lines.append("- 关联行业主题 ETF：" + "；".join(etf_lines[:8]))

    pred = report.get("prediction_summary") or {}
    roll = pred.get("rolling") or {}
    if roll.get("total"):
        wr = f"{roll['win_rate']*100:.1f}%" if roll.get("win_rate") is not None else "—"
        lines += [
            "",
            "## 6. 上周预测与验证节点核销台账摘要",
            f"- 滚动核销（近 {pred.get('window_periods', 0)} 期）：兑现 `{roll['hit']}` / 证伪 `{roll['miss']}` / 延期 `{roll['defer']}` ｜ 滚动胜率 `{wr}`",
        ]

    raw_md = "\n".join(lines).strip() + "\n"
    if len(raw_md.encode("utf-8")) <= max_bytes:
        return raw_md
    budget = max(512, max_bytes - 96)
    cut = raw_md.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    if (nl := cut.rfind("\n")) > len(cut) // 2:
        cut = cut[:nl]
    return cut.rstrip() + "\n\n> （简报已按 15KB Token 预算上限自动裁剪）\n"
