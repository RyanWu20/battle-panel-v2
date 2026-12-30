# -*- coding: utf-8 -*-
"""fupan_v3/panel_render.py · 作战面板预编译原生 HTML 片段直出引擎（零硬编码颜色 · 0ms 直挂，<=450L）。"""
from __future__ import annotations

import datetime as dt
import html as _h
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .config import _dash, _fmt_num, _fmt_pct, _norm_date8
from .rules import ALERT_TYPE_CN
from .story_audit import STAGE_CN
from .text_clean import _extract_complete_summary, _humanize_cn_text, _split_balanced_clauses

_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_SIGNED_NUM_RE = re.compile(r"(?<![A-Za-z\d.])([+＋]|[-−－–])(\d[\d,]*(?:\.\d+)?(?:\s*(?:%|％|亿份|亿|万|个百分点|点|家))?)")


def _esc(val: Any) -> str:
    return _h.escape(str(val if val is not None else ""), quote=True)


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _scls(v: Optional[float]) -> str:
    return "rvp-flat" if v is None else ("rvp-up" if v > 0 else ("rvp-dn" if v < 0 else "rvp-flat"))


def _inline_md_html(text: str) -> str:
    s = _esc(_humanize_cn_text(str(text or "").strip()))
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s))
    sub = lambda m: f'<span class="{"rvp-up" if m.group(1) in ("+", "＋") else "rvp-dn"}">{m.group(0)}</span>'
    return "".join(p if p.startswith("<") else _SIGNED_NUM_RE.sub(sub, p) for p in re.split(r"(<[^>]+>)", s))


def _prose_to_html(text: str, lead_title: str = "") -> str:
    s = _humanize_cn_text(str(text or "").strip())
    if not s:
        return ""
    blocks: List[str] = []
    for raw_blk in re.split(r"\n\s*\n", s):
        if not (lines := [ln.strip() for ln in raw_blk.splitlines() if ln.strip()]):
            continue
        if all(ln.startswith(("- ", "* ")) for ln in lines):
            blocks.append("<ul>" + "".join(f"<li>{_inline_md_html(ln[2:].strip())}</li>" for ln in lines) + "</ul>")
        elif all(ln.startswith("|") for ln in lines) and len(lines) >= 3:
            th_h = "".join(f"<th>{_inline_md_html(h.strip())}</th>" for h in lines[0].strip("|").split("|"))
            rows_h = "".join("<tr>" + "".join(f"<td>{_inline_md_html(c.strip())}</td>" for c in r.strip("|").split("|")) + "</tr>" for r in lines[2:])
            blocks.append(f'<div class="table-wrapper"><table><thead><tr>{th_h}</tr></thead><tbody>{rows_h}</tbody></table></div>')
        else:
            joined = " ".join(ln.lstrip("> ").strip() for ln in lines)
            sents = _split_balanced_clauses(joined, "。！？")
            if lead_title and not blocks and len(sents) >= 2:
                blocks.append(f'<div class="highlight"><p>💡 <strong>{_esc(lead_title)}</strong>：{_inline_md_html(sents[0])}</p></div>')
                if pts := [p.strip().rstrip("；;") for p in _split_balanced_clauses("".join(sents[1:]), "。！？；") if p.strip()]:
                    blocks.append("<ul>" + "".join(f"<li>{_inline_md_html(pt)}</li>" for pt in pts[:7]) + "</ul>")
            else:
                blocks.append(f"<p>{_inline_md_html(joined)}</p>")
    return "\n".join(blocks)


def _render_masthead(d_dash: str, wd: str, short_title: str, pack: dict) -> str:
    dx, temp_html = pack.get("daxiao_tear") or {}, ""
    t_raw = dx.get("b1_temp") if dx.get("b1_temp") is not None else dx.get("temp")
    z_raw = dx.get("b1_zone") or dx.get("zone") or "估值温度"
    if t_raw is not None:
        tv = float(t_raw)
        band = "cold" if tv < 20 else "cool" if tv < 40 else "mid" if tv < 60 else "warm" if tv < 80 else "hot"
        meta_s = f'<div class="temp-meta">极差 {_esc(dx["spread"])}°</div>' if dx.get("spread") is not None else ""
        temp_html = f'<div class="temp" data-band="{band}"><div class="temp-val">{tv:.1f}<i>°C</i></div><div class="temp-lab">{_esc(z_raw)}</div>{meta_s}</div>'
    b_items = (
        f'<div class="brief-items"><dl class="bi"><dt>数据时点</dt><dd>{_esc(d_dash)} 收盘确定性直编（0ms 预编译直挂）</dd></dl>'
        '<dl class="bi"><dt>口径</dt><dd>主线周期雷达 + 活跃故事三层证伪 + 基准/进攻/防守三路径推演</dd></dl></div>'
    )
    return (
        f'<header class="masthead"><div class="mh-band"><div class="mh-bar">'
        f'<span class="mh-brand">日复盘<i>每日复盘</i></span><span class="mh-date">{_esc(d_dash)} · {_esc(wd)}</span></div>'
        f'<h1 class="mh-title">{_esc(short_title)}</h1><div class="mh-foot">数据日期 {_esc(d_dash)} · {_esc(wd)}</div></div>'
        f'<div class="{"brief" if temp_html else "brief is-solo"}">{temp_html}{b_items}</div></header>'
    )


def _render_hero(ops: dict, judg: Dict[str, str]) -> str:
    q1, q2, q3 = judg.get("Q1") or "", judg.get("Q2") or "", judg.get("Q3") or ""
    one_line = str(ops.get("one_line") or judg.get("ONE_LINE") or _extract_complete_summary(q1, 72)).strip()
    raw_t3 = ops.get("three_things")
    tri = ([str(x).replace("**", "").strip().rstrip("。；;") for x in raw_t3[:3]]
           if (isinstance(raw_t3, list) and len(raw_t3) >= 3 and all(str(x or "").strip() for x in raw_t3[:3]))
           else [_extract_complete_summary(q1, 68), _extract_complete_summary(q2, 68), _extract_complete_summary(q3, 68)])
    tmr = str(ops.get("tomorrow_dir") or _extract_complete_summary(judg.get("TOMORROW") or q3, 86)).replace("**", "").strip()
    lis = "".join(f'<li><span class="rvp-tri-no">{i:02d}</span><span>{_inline_md_html(it)}</span></li>' for i, it in enumerate(tri, 1) if it)
    return (
        f'<div class="rvp-hero" aria-label="核心结论总览"><div class="takeaway"><p>🎯 <strong>一句话</strong>：{_inline_md_html(one_line)}</p></div>'
        f'<div class="rvp-hero-sub"><div class="keycard"><div class="rvp-tri-hd">📌 <strong>今日三件事</strong></div><ul class="rvp-tri-list">{lis}</ul></div>'
        f'<div class="alert"><p>🚨 <strong>次日方向</strong>：{_inline_md_html(tmr)}</p></div></div></div>'
    )


def _render_ext_calendar_strip(pack: dict) -> str:
    chips: List[str] = [
        f'<div class="rvp-ext-cell {"is-high" if ev.get("severity") == "high" else "is-mid"}"><span class="rvp-ext-k">日历流动性</span>'
        f'<strong class="rvp-ext-v">{_esc(ev.get("title") or ev.get("label"))}</strong><span class="rvp-ext-s">{_esc(ev.get("detail") or ev.get("note"))}</span></div>'
        for ev in ((pack.get("calendar_probe") or {}).get("events") or [])[:3]
    ]
    dx = pack.get("daxiao_tear") or {}
    if dx.get("available"):
        t_val = dx.get("b1_temp") if dx.get("b1_temp") is not None else dx.get("temp")
        z_val = dx.get("b1_zone") or dx.get("zone") or "中性"
        hot, cold = dx.get("hot") or dx.get("hottest") or {}, dx.get("cold") or dx.get("coldest") or {}
        is_tear = bool(dx.get("tear_alert") or dx.get("is_extreme_tear"))
        sub = f"{hot.get('name', '—')} {hot.get('temp', '—')}° vs {cold.get('name', '—')} {cold.get('temp', '—')}°（极差 {dx.get('spread')}°）" if dx.get("spread") is not None else z_val
        chips.append(f'<div class="rvp-ext-cell {"is-high" if is_tear else ""}"><span class="rvp-ext-k">宽基估值温差</span>'
                     f'<strong class="rvp-ext-v">{_fmt_num(t_val, 1)}° · {_esc(z_val)}</strong><span class="rvp-ext-s">{_esc(sub)}</span></div>')
    ext = pack.get("ext_env") or {}
    sig_items = ext.get("triggered") or ext.get("significant_items") or []
    if sig_items:
        for it in sig_items[:3]:
            lb = str(it.get("label") or "")
            if it.get("price") is not None:
                lb = f"{lb} {_fmt_num(it.get('price'), 2)}" + (f"（{_fmt_pct(it.get('chg_pct'), 2)}）" if it.get("chg_pct") is not None else "")
            chips.append(f'<div class="rvp-ext-cell is-mid"><span class="rvp-ext-k">外盘 / 资金异动</span><strong class="rvp-ext-v">{_inline_md_html(lb)}</strong><span class="rvp-ext-s">{_esc(it.get("detail") or it.get("reason") or "")}</span></div>')
    else:
        chips.append('<div class="rvp-ext-cell is-muted"><span class="rvp-ext-k">外围与短端资金</span><strong class="rvp-ext-v">隔夜外盘与回购平稳</strong><span class="rvp-ext-s">未触发跨资产异动阈值，盘面由内资存量主导</span></div>')
    return f'<div class="rvp-ext-strip" aria-label="日历流动性与跨资产提示条">{"".join(chips)}</div>'


def _render_kpi_bar(pack: dict) -> str:
    am, ks, pm = pack.get("amv_metrics") or {}, pack.get("kpi_struct") or {}, pack.get("panic_metrics") or {}
    st_v = str(am.get("state") or "—")
    tone = "bull" if st_v == "多" else ("bear" if st_v == "空" else "")
    amv_val = f'{_fmt_num(am.get("amv"), 1)} 亿 <span class="rv-kpi-tag"><span class="{_scls(am.get("pct"))}">{_fmt_pct(am.get("pct"), 2)}</span></span>'
    amv_sub = f'MA10 {_fmt_num(am.get("ma10"), 1)} · 偏离 <span class="{_scls(am.get("ma10_gap_pct"))}">{_fmt_pct(am.get("ma10_gap_pct"), 2)}</span>' if am.get("ma10") is not None else "—"
    st_val = f'<span class="{"rvp-up" if st_v == "多" else ("rvp-dn" if st_v == "空" else "rvp-flat")}">{_esc(st_v)}</span> <span class="rv-kpi-tag">{_esc(am.get("days_label") or "当日")}</span>'
    st_sub = f'多头占比 {ks["breadth_ratio_pct"]:.1f}%' if ks.get("breadth_ratio_pct") is not None else "多头占比 —"
    zt_v, dt_v = ks.get("zt") if ks.get("zt") is not None else "—", ks.get("dt") if ks.get("dt") is not None else "—"
    mood_val = f'<span class="rv-kpi-grp">涨停 <span class="rvp-up">{_esc(zt_v)}</span></span> <span class="rv-kpi-grp"><span class="rv-kpi-tag">· 跌停 <span class="rvp-dn">{_esc(dt_v)}</span></span></span>'
    amt_val = f'{_fmt_num(ks.get("amt_today_yi"), 0)} 亿' + (f' <span class="rv-kpi-tag">{_inline_md_html(ks["amt_diff_pct_str"])}</span>' if ks.get("amt_diff_pct_str") else "")
    amt_sub = f'上涨 {ks.get("up_count") if ks.get("up_count") is not None else "—"} 家 · 中位数 {_inline_md_html(_fmt_pct(ks.get("median_pct"), 2))}'
    cap_val = f'{ks["cap_pct"]:.0f}% <span class="rv-kpi-tag">{_esc(st_v)}态上限</span>' if ks.get("cap_pct") is not None else "—"
    dt_q = pm.get("q_limit_down") if pm.get("q_limit_down") is not None else pm.get("dt_pctile")
    p_sub = (
        f'恐慌 {float(pm["panic"]):.1f}({_esc(pm.get("state") or "中性")}) · 跌停分位 {float(dt_q):.0f}%'
        if (pm.get("panic") is not None and dt_q is not None)
        else (f'恐慌250日分位 {float(dt_q):.0f}%' if dt_q is not None else "情绪分位常规")
    )
    cards = [("AMV 活跃市值", amv_val, amv_sub, ""), ("AMV 结构 · 广度", st_val, st_sub, tone),
             ("涨停 · 情绪标尺", mood_val, p_sub, ""),
             ("两市成交 · 涨跌", amt_val, amt_sub, ""), ("仓位上限 · 纪律", cap_val, "动态风控约束", "")]
    def _kpi_item(k: str, v: str, s: str, t: str) -> str:
        t_attr = f' data-tone="{t}"' if t else ""
        return f'<div class="rv-kpi-item"{t_attr}><div class="rv-kpi-k">{_esc(k)}</div><div class="rv-kpi-v">{v}</div><div class="rv-kpi-s">{s}</div></div>'

    return '<div class="rv-kpi-bar" data-n="5" aria-label="关键数总览">' + "".join(_kpi_item(k, v, s, t) for k, v, s, t in cards) + "</div>"


def _render_funds_and_seesaw(pack: dict, funds_prose: str) -> str:
    fs = pack.get("funds_struct") or {}
    bn, mc = fs.get("broad_net_yi"), fs.get("margin_chg_yi")
    tiers = [("超大单", fs.get("super_yi")), ("大单", fs.get("big_yi")), ("中单", fs.get("mid_yi")), ("小单", fs.get("small_yi"))]
    vmax = max([abs(float(v)) for _, v in tiers if v is not None] + [1.0])
    tiers_html = '<div class="rvp-tiers" aria-label="四档资金净流向">' + "".join(
        f'<div class="rvp-tier-it"><div class="rvp-tier-top"><span>{nm}</span><b class="{_scls(v)}">{_fmt_num(v, 1, True)} 亿</b></div>'
        f'<div class="rvp-tier-tr"><div class="rvp-tier-bar {"p" if (v or 0) >= 0 else "n"}" style="width:{max(4.0, min(49.0, abs(float(v or 0.0)) / vmax * 48.0)):.1f}%"></div></div></div>'
        for nm, v in tiers
    ) + "</div>"
    c1 = (f'<article class="rvp-fund-card t-etf"><div class="rvp-fund-hd"><span class="rvp-fund-no">01</span><b>宽基指数基金</b>'
          f'<span class="rvp-fund-sum">{"净赎回" if (bn is not None and bn < 0) else "净申购"} <b class="{_scls(bn)}">{_fmt_num(bn, 2, True)} 亿份</b></span></div>'
          f'<div class="rvp-fund-rows"><div class="rvp-fund-row"><span class="rvp-fund-lb">概况</span><div class="rvp-fund-v">官方份额净变动 {_inline_md_html(_fmt_num(bn, 2, True))} 亿份 · 分钟共振 <code>{_esc(fs.get("min_grade") or "无")}</code>'
          + (f' <small>{_esc(fs.get("fund_note"))}</small>' if fs.get("fund_note") else "") + "</div></div></div></article>")
    c2 = (f'<article class="rvp-fund-card t-margin"><div class="rvp-fund-hd"><span class="rvp-fund-no">02</span><b>两融杠杆（{_esc(fs.get("margin_date") or "前一交易日")}）</b>'
          f'<span class="rvp-fund-sum">日变 <b class="{_scls(mc)}">{_fmt_num(mc, 2, True)} 亿</b></span></div>'
          f'<div class="rvp-fund-rows"><div class="rvp-fund-row"><span class="rvp-fund-lb">概况</span><div class="rvp-fund-v">融资余额 {_fmt_num(fs.get("margin_bal_yi"), 1)} 亿，日变动 {_inline_md_html(_fmt_num(mc, 2, True))} 亿</div></div></div></article>')
    main_net = (float(fs["super_yi"]) + float(fs["big_yi"])) if (fs.get("super_yi") is not None and fs.get("big_yi") is not None) else None
    c3 = f'<article class="rvp-fund-card t-flow"><div class="rvp-fund-hd"><span class="rvp-fund-no">03</span><b>主力与散户四档</b><span class="rvp-fund-sum">主力 <b class="{_scls(main_net)}">{_fmt_num(main_net, 1, True)} 亿</b></span></div>{tiers_html}</article>'
    fund_html = f'<h3>资金主体三层对照</h3><div class="rvp-fund-wrap">{c1}{c2}{c3}</div>' + (f"\n{_prose_to_html(funds_prose, '资金面核心判断')}" if funds_prose else "")

    raw_idx = list(pack.get("index_rows") or [])
    if not raw_idx and pack.get("section_03_md"):
        t_lines = [ln.strip() for ln in str(pack["section_03_md"]).splitlines() if ln.strip().startswith("|")]
        if len(t_lines) >= 3:
            hdrs = [c.strip() for c in t_lines[0].strip("|").split("|")]
            pf = lambda s: float(m.group(0).replace(",", "")) if (m := re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", str(s).replace("−", "-"))) else None
            ci = lambda kw: next((i for i, h in enumerate(hdrs) if kw in h), -1)
            for rln in t_lines[2:]:
                cs = [c.strip() for c in rln.strip("|").split("|")]
                if len(cs) >= len(hdrs) and cs[0] and (chg_v := pf(cs[ci("涨跌")]) if ci("涨跌") >= 0 else None) is not None:
                    raw_idx.append({
                        "name": cs[0], "prev_c": pf(cs[ci("昨收")]) if ci("昨收") >= 0 else None,
                        "o": pf(cs[ci("开盘")]) if ci("开盘") >= 0 else None, "h": pf(cs[ci("最高")]) if ci("最高") >= 0 else None,
                        "l": pf(cs[ci("最低")]) if ci("最低") >= 0 else None, "c": pf(cs[ci("收盘")]) if ci("收盘") >= 0 else None,
                        "chg": chg_v, "amp": pf(cs[ci("振幅")]) if ci("振幅") >= 0 else None,
                    })
    idx_rows = sorted([r for r in raw_idx if r.get("chg") is not None], key=lambda x: float(x.get("chg") or 0.0))
    if not idx_rows:
        return fund_html
    max_pct, max_amp = max([abs(float(r["chg"])) for r in idx_rows] + [0.5]), max([float(r.get("amp") or 0.0) for r in idx_rows] + [1.0])
    ss_rows = "".join(
        f'<div class="rv-ss-row"><div class="rv-ss-nm"><b>{_esc(r.get("name"))}</b><small>{_fmt_num(r.get("prev_c"), 2)}<i>→</i>{_fmt_num(r.get("c"), 2)}</small></div>'
        f'<div class="rv-ss-track"><div class="rv-ss-bar {"p" if float(r["chg"]) >= 0 else "n"}" style="width:{max(2.0, min(49.0, abs(float(r["chg"])) / max_pct * 48.0)):.1f}%"></div></div>'
        f'<div class="rv-ss-pct {"u" if float(r["chg"]) > 0 else ("d" if float(r["chg"]) < 0 else "z")}">{_fmt_pct(r.get("chg"), 2)}</div>'
        f'<div class="rv-ss-amp"><i style="width:{max(8, int(round(float(r.get("amp") or 0.0) / max_amp * 54)))}px"></i>{_fmt_pct(r.get("amp"), 2, False)}</div></div>'
        for r in idx_rows
    )
    tbl_rows = "".join(
        f'<tr><td>{_esc(r.get("name"))}</td><td>{_fmt_num(r.get("prev_c"), 2)}</td><td>{_fmt_num(r.get("o"), 2)}</td><td>{_fmt_num(r.get("h"), 2)}</td>'
        f'<td>{_fmt_num(r.get("l"), 2)}</td><td>{_fmt_num(r.get("c"), 2)}</td><td><span class="{_scls(r.get("chg"))}">{_fmt_pct(r.get("chg"), 2)}</span></td><td>{_fmt_pct(r.get("amp"), 2, False)}</td></tr>'
        for r in idx_rows
    )
    return f'{fund_html}\n<h3>宽基指数强弱跷跷板</h3><div class="rv-seesaw" aria-label="指数涨跌对比"><div class="rv-ss-hd"><span>指数 · 昨收 → 今收</span><span>全天涨跌（零轴居中）</span><span>涨跌幅</span><span>日内振幅</span></div>{ss_rows}<details class="rv-fold-tbl"><summary>展开原始开 / 高 / 低 / 收点位表（{len(idx_rows)} 指数）</summary><div class="table-wrapper"><table><thead><tr><th>指数</th><th>昨收</th><th>开盘</th><th>最高</th><th>最低</th><th>收盘</th><th>涨跌幅</th><th>振幅</th></tr></thead><tbody>{tbl_rows}</tbody></table></div></details></div>'


def _render_story_radar(story_res: Optional[dict], pack: dict) -> str:
    active = (story_res or {}).get("active") or ((pack.get("story_pack") or {}).get("active_snapshot")) or []
    if not active:
        return ""
    smap = {"MAIN_UP": "is-main-up", "INCUBATE": "is-incubate", "DIVERGE": "is-diverge", "FADE": "is-fade"}
    cards: List[str] = []
    for st in active[:5]:
        stg, lm, strikes, tr = str(st.get("stage") or "INCUBATE"), st.get("last_metrics") or {}, st.get("strikes") or {}, st.get("falsify_triggers") or {}
        mb = f'<div class="rvp-story-bar"><span class="rvp-story-metric">{_esc(lm.get("board") or "")} <b class="{_scls(lm.get("pct"))}">{_fmt_pct(lm.get("pct"), 2)}</b> · d1 {_fmt_num(lm.get("d1"), 3, True)}</span></div>' if lm.get("pct") is not None else ""
        f_rows_list = []
        for sk, lb, tk in (("A", "价格证伪线", "price"), ("B", "资金证伪线", "flow"), ("C", "逻辑证伪线", "thesis")):
            hit = bool((strikes.get(sk) or {}).get("active"))
            rsn = (strikes.get(sk) or {}).get("reason")
            rsn_h = f" <small>（{_esc(rsn)}）</small>" if (hit and rsn) else ""
            hcls = " is-hit" if hit else ""
            f_rows_list.append(f'<div class="rvp-falsify-row{hcls}"><span class="rvp-falsify-k">{lb}</span><span class="rvp-falsify-v">{_esc(tr.get(tk) or "—")}{rsn_h}</span><span class="rvp-falsify-state{hcls}">{"已触发" if hit else "未触发"}</span></div>')
        f_rows = "".join(f_rows_list)
        cards.append(
            f'<article class="rvp-story-card {smap.get(stg, "is-incubate")}"><div class="rvp-story-hd"><b class="rvp-story-nm">{_esc(st.get("name"))}</b>'
            f'<span class="rvp-story-stage">{_esc(STAGE_CN.get(stg, "观察期"))}</span><span class="rvp-story-ttl">考察余 {_esc(st.get("ttl_left"))} 天 · {_safe_int(st.get("strike_count"), 0)}/3 振</span></div>'
            f'{mb}<div class="rvp-story-thesis"><span>冻结逻辑</span><p>{_esc(st.get("core_thesis"))}</p></div>'
            f'<div class="rvp-falsify-list" aria-label="三层证伪标尺">{f_rows}</div>'
            f'<div class="rvp-story-prog"><span>当日进展</span><p>{_inline_md_html(st.get("latest_progress") or "")}</p></div></article>'
        )
    return f'<h3>活跃主线故事与三层证伪雷达（{len(cards)} 条在途）</h3><div class="rvp-story-grid">{"".join(cards)}</div>'


def _render_news_section(pack: dict, news_prose: str) -> str:
    items = pack.get("curated_enriched") or []
    priced, post = [x for x in items if x.get("bucket") != "POSTCLOSE"], [x for x in items if x.get("bucket") == "POSTCLOSE"]
    p_cards = []
    for idx, it in enumerate(priced[:6], 1):
        v = str(it.get("verdict") or it.get("fade_tag") or "")
        bm_txt = str(it.get("board_metrics_text") or it.get("board_metrics_str") or "")
        is_fade = bool(it.get("lihao_fade") or "LIHAO_FADE" in v or "利好兑现" in v)
        is_pos = ("资金认账" in v) or (not is_fade and "+0." in bm_txt and not "虚正" in bm_txt and "+" in bm_txt.split("/")[0])
        pcls = "gold" if (is_fade or "虚正" in v or "虚正" in bm_txt) else ("red" if is_pos else "gray")
        ptxt = "利好兑现 · 未认账" if is_fade else ("下跌换手虚正" if ("虚正" in v or "虚正" in bm_txt) else ("资金认账" if is_pos else "分歧待验"))
        imp_txt = " · ".join(x for x in (str(it.get("impact") or "").strip(), str(it.get("note") or "").strip()) if x)
        tr_imp = f'<div class="rvp-news-tr"><span class="rvp-news-lb">传导链</span><div class="rvp-news-v">{_inline_md_html(imp_txt)}</div></div>' if imp_txt else ""
        tr_bm = f'<div class="rvp-news-tr is-verify"><span class="rvp-news-lb">板块实测</span><div class="rvp-news-v">{_inline_md_html(bm_txt)}</div></div>' if bm_txt else ""
        p_cards.append(f'<article class="rvp-news-card"><div class="rvp-news-top"><span class="rvp-news-no">{idx:02d}</span><div class="rvp-news-title">{_esc(it.get("title"))}</div><span class="rvp-pill rvp-pill-{pcls}">{ptxt}</span></div><div class="rvp-news-tracks">{tr_imp}{tr_bm}</div></article>')
    post_html = ""
    if post:
        pc = "".join(f'<div class="rvp-post-card"><div class="rvp-post-k">盘后未定价 · {_esc(it.get("time") or it.get("hhmm") or "盘后")}</div><div class="rvp-post-v"><strong>{_esc(it.get("title"))}</strong>' + (f" — {_inline_md_html(it.get('note') or it.get('impact'))}" if (it.get("note") or it.get("impact")) else "") + "</div></div>" for it in post[:4])
        post_html = f'<div class="rvp-post-hd">盘后未定价增量（15:00 后发布 · 仅作明日开盘推演）</div><div class="rvp-post-grid">{pc}</div>'
    out = (_prose_to_html(news_prose, "消息定价核心拆解") if news_prose else "") + (f'\n<div class="rvp-news-list">{"".join(p_cards)}</div>' if p_cards else "")
    return (out + "\n" + post_html).strip()


def _render_q3_and_ledger(judg: Dict[str, str], ops: dict, ledger_res: dict, verify_prose: str) -> str:
    q_rows = "".join(f"<tr><td>{i}</td><td><strong>{lb}</strong></td><td>{_inline_md_html(judg.get(qk) or '—')}</td></tr>" for i, (qk, lb) in enumerate((("Q1", "今天是什么日子"), ("Q2", "哪路钱在真干活"), ("Q3", "明天盯什么底线")), 1))
    q_tbl = f'<div class="table-wrapper"><table><thead><tr><th>#</th><th>今日三问</th><th>核心回答</th></tr></thead><tbody>{q_rows}</tbody></table></div>'
    groups, added_ids, raw_adds = [], ledger_res.get("added") or [], ops.get("ledger_add") or []
    if added_ids:
        hangs = "".join(f'<div class="rvp-hang-card"><span class="rvp-hang-id">{_esc(rid)}</span>{_inline_md_html((raw_adds[i] if i < len(raw_adds) else {}).get("claim") or "")}' + (f' <small>（判据：{_inline_md_html((raw_adds[i] if i < len(raw_adds) else {}).get("test") or "")}）</small>' if (raw_adds[i] if i < len(raw_adds) else {}).get("test") else "") + "</div>" for i, rid in enumerate(added_ids))
        groups.append(f'<div class="rvp-lg-group"><div class="rvp-lg-hd">今日新挂假设</div><div class="rvp-hang-grid">{hangs}</div></div>')
    ver_ids, raw_vers = ledger_res.get("verified") or [], ops.get("ledger_verify") or []
    if ver_ids:
        vers = []
        for i, rid in enumerate(ver_ids):
            it = raw_vers[i] if i < len(raw_vers) else {}
            st = str(it.get("status") or it.get("result") or "").lower()
            cls, pcls, ptxt = ("is-hit", "green", "命中") if st == "hit" else (("is-miss", "red", "未命中") if st == "miss" else ("is-void", "gray", "作废"))
            vers.append(f'<div class="rvp-ver-card {cls}"><div class="rvp-ver-top"><span class="rvp-pill rvp-pill-{pcls}">{ptxt}</span><span><strong>{_esc(rid)}</strong></span></div><div class="rvp-ver-body">{_inline_md_html(it.get("actual") or it.get("evidence") or "")}</div></div>')
        groups.append(f'<div class="rvp-lg-group"><div class="rvp-lg-hd">上期到期核销 <small>{len(ver_ids)} 条</small></div><div class="rvp-ver-list">{"".join(vers)}</div></div>')
    if not groups:
        groups.append('<div class="rvp-lg-group"><div class="rvp-lg-hd">假设台账</div><div class="rvp-ver-body">今日无到期核销或新挂假设。</div></div>')
    return f'{q_tbl}\n<div class="rvp-ledger" aria-label="三问假设核销与复盘总结">{"".join(groups)}</div>' + (f"\n{_prose_to_html(verify_prose, '上期复盘反思')}" if verify_prose else "")


def _render_scenario_tree_and_watch(pack: dict, judg: Dict[str, str], ops: dict, alert_drafts: Sequence[dict]) -> str:
    am = pack.get("amv_metrics") or {}
    stree = ops.get("scenario_tree") if isinstance(ops.get("scenario_tree"), dict) else {}
    ma10_s = f"{_fmt_num(am.get('ma10'), 0)} 亿" if am.get("ma10") is not None else "十日均线"
    defs = {
        "base": ("基准路径 · 存量轮动", f"活跃市值仍处 {ma10_s} 下方，成交维持存量区间", "高位拥挤方向分歧消化，低位机构冷门与高景气中军轮动承接", "严控总仓不追日内脉冲，仅在份额连买且回调缩量处做右侧确认"),
        "bull": ("进攻路径 · 放量转强", f"活跃市值放量收窄或站回 {ma10_s}，领涨主线价与 d1 同步双正", "增量资金回流带动情绪越过分歧期，孵化方向晋升主升", "围绕主升与双正确认龙头分批试错，放弃后排纯跟风杂毛"),
        "bear": ("防守路径 · 破位退守", "核心指数或主线中军放量跌破关键防线，跌停家数明显抬头", "高位题材与补涨分支同步补跌，下跌换手虚正陷阱增多", "第一时间收缩风险敞口执行风控纪律，严禁左侧盲目接飞刀"),
    }
    pcards = []
    for key, mcls in (("base", "is-base"), ("bull", "is-bull"), ("bear", "is-bear")):
        dtl, dtr, dev, dac = defs[key]
        nd = stree.get(key) if isinstance(stree.get(key), dict) else {}
        prob = f'<span class="rvp-path-prob">{_esc(nd.get("prob"))}</span>' if nd.get("prob") else ""
        pcards.append(
            f'<article class="rvp-path-card {mcls}"><div class="rvp-path-hd"><b>{_esc(nd.get("label") or nd.get("title") or dtl)}</b>{prob}</div>'
            f'<div class="rvp-path-row"><span>触发标尺</span><p>{_inline_md_html(nd.get("trigger") or dtr)}</p></div>'
            f'<div class="rvp-path-row"><span>盘面演化</span><p>{_inline_md_html(nd.get("evolution") or nd.get("desc") or dev)}</p></div>'
            f'<div class="rvp-path-row is-act"><span>应对纪律</span><p>{_inline_md_html(nd.get("action") or dac)}</p></div></article>'
        )
    tree_html = f'<h3>明日三路径推演树（基准 / 进攻 / 防守）</h3><div class="rvp-path-tree">{"".join(pcards)}</div>'

    w_cards = [
        f'<article class="rvp-watch-card is-star"><div class="rvp-watch-top"><span class="rvp-watch-no">01</span><div class="rvp-watch-title">总仓位与风控执行</div><span class="rvp-pill rvp-pill-red">核心纪律</span></div><div class="rvp-watch-body"><p>{_inline_md_html(ops.get("gate_action") or "按模型仓位上限执行。")}</p></div></article>',
        f'<article class="rvp-watch-card"><div class="rvp-watch-top"><span class="rvp-watch-no">02</span><div class="rvp-watch-title">持仓与观察池处置</div></div><div class="rvp-watch-body"><p>{_inline_md_html(ops.get("holdings_notes") or "耐心等待价量双正共振。")}</p></div></article>',
    ]
    for idx, a in enumerate(alert_drafts, 3):
        val_s = f"{a.get('value')} 点" if str(a["type"]).startswith("INDEX_PRICE") else str(a.get("value"))
        w_cards.append(f'<article class="rvp-watch-card is-star"><div class="rvp-watch-top"><span class="rvp-watch-no">{idx:02d}</span><div class="rvp-watch-title"><p>{_esc(a["name"])}（{_esc(a["code"])}） · {_esc(ALERT_TYPE_CN.get(a["type"], a["type"]))} {_esc(val_s)}</p></div><span class="rvp-pill rvp-pill-gold">有效期 {_esc(a.get("ttl_days"))} 天</span></div><div class="rvp-watch-body"><p>{_inline_md_html(a.get("note") or "")}</p></div></article>')
    watch_html = f'<h3>实战纪律与盯盘预警</h3><div class="rvp-watch-list">{"".join(w_cards)}</div>'

    chk_html = ""
    if risk_items := (pack.get("risk_items") or []):
        cc = "".join(
            f'<article class="rvp-check-card{" is-err" if r.get("risks") else ""}"><div class="rvp-check-hd"><span class="rvp-check-no">{i:02d}</span><span><p>{_esc(r.get("name"))}（{_esc(r.get("code"))}） · {_esc(r.get("verdict"))}</p></span></div>'
            f'<div class="rvp-check-body"><p>主线归属：{_esc(r.get("theme"))}（{_esc(r.get("grade"))}）' + (f" ｜ 风险排查：{_esc(' / '.join(r['risks']))}" if r.get("risks") else " ｜ 未命中高危庄股或派发信号") + "</p></div></article>"
            for i, r in enumerate(risk_items[:6], 1)
        )
        chk_html = f'<h3>持仓与候选联合排雷</h3><div class="rvp-check-list">{cc}</div>'
    return "\n".join(x for x in (tree_html, _prose_to_html(judg.get("TOMORROW") or "", "明日盯盘核心标尺"), watch_html, chk_html) if x)


def compile_panel_sidecar(
    *, d8: str, pack: dict, judg: Dict[str, str], ops: dict, ledger_res: dict, alert_drafts: Sequence[dict],
    story_res: Optional[dict] = None, out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    c8 = _norm_date8(d8)
    d_dash, wd = _dash(c8), _WEEKDAYS[dt.datetime.strptime(c8, "%Y%m%d").weekday()]
    short_title = str(ops.get("short_title") or "盘面复盘").strip()
    guard_html = f'<div class="warning"><p>⚠ <strong>盘面防呆硬约束</strong></p><ul>{"".join(f"<li>{_inline_md_html(g)}</li>" for g in pack["guardrails"])}</ul></div>' if pack.get("guardrails") else ""

    sec = lambda n, t, tone, bd: f'<section class="sec sec--major tone-{tone}"><h2 class="sec-h"><span class="s-num">{n}</span><span class="s-t">{_esc(t)}</span><span class="s-rule"></span></h2>{bd}</section>'
    paper_html = "\n".join([
        _render_hero(ops, judg),
        _render_ext_calendar_strip(pack),
        sec("01", "市场全景 · 资金与宽基", "overview", "\n".join(x for x in (_render_kpi_bar(pack), guard_html, _prose_to_html(judg.get("CORE_CHANGE") or judg.get("MACRO") or "", "今日核心变量"), _prose_to_html(judg.get("DIVERGENCES") or "", "盘面关键背离"), _render_funds_and_seesaw(pack, judg.get("FUNDS") or "")) if x)),
        sec("02", "故事台账 · 主线攻防", "mainline", "\n".join(x for x in (_render_story_radar(story_res, pack), _prose_to_html(pack.get("matrix_md") or ""), _prose_to_html(judg.get("MAINLINE") or "", "主线与攻防判断"), _prose_to_html(judg.get("MISREAD") or "", "常见误读纠偏")) if x)),
        sec("03", "消息定价 · 认账检验", "news", _render_news_section(pack, judg.get("NEWS_PICK") or "")),
        sec("04", "三问核销 · 复盘反思", "verify", _render_q3_and_ledger(judg, ops, ledger_res, judg.get("VERIFY") or "")),
        sec("05", "路径推演 · 明日盯盘", "watch", _render_scenario_tree_and_watch(pack, judg, ops, alert_drafts)),
    ])
    payload: Dict[str, Any] = {
        "schema_version": "3.0",
        "renderer": "fupan_v3.panel_render",
        "generated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "date": d_dash,
        "file": f"日复盘 {d_dash}.md",
        "title": f"日复盘 {d_dash}（{wd} · {short_title}）",
        "masthead": _render_masthead(d_dash, wd, short_title, pack),
        "paper_html": paper_html,
        "footer": '<footer class="colophon">\n  <div class="disc">本报告由复盘引擎从收盘确定性快照直编生成；内容仅用于个人研究与盘面记录，不构成投资建议，据此操作风险自负。</div>\n  <div class="mark">本地离线直读 · 每日复盘预编译版</div>\n</footer>',
        "toc": [
            {"idx": 0, "label": "核心结论"}, {"idx": 1, "num": "01", "label": "01 市场全景"},
            {"idx": 2, "num": "02", "label": "02 故事台账"}, {"idx": 3, "num": "03", "label": "03 消息定价"},
            {"idx": 4, "num": "04", "label": "04 三问核销"}, {"idx": 5, "num": "05", "label": "05 路径推演"},
        ],
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.parent / f".{out_path.name}.tmp.{os.getpid()}"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, out_path)
    return payload
