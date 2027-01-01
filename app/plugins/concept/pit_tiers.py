# -*- coding: utf-8 -*-
"""concept 插件 v3.0 · 三层 PIT 产业链成分归类与等权收益对账引擎（纯只读，经 ctx.db_read 访问）。

分层契约（严格遵守 asof / SimReplay 时间纱与单条最高分部规则，严禁多行求和）：
  - UNLISTED：asof < first_trade_date（剔除未上市股票，零招股书历史期前视）
  - CORE（主营核心）：最新生效期（eff_trade_date <= asof，IFRS-15 简表自动回退最近细粒度期）非地区单条直接分部 >= 20%
  - CLUE（链位线索）：direct_max_pct < 20%，命中链位词典/核心L3或上下游线索分部；direct=0 且 clue=0 时加注 sub_tag="参股映射"
  - PERIPHERAL（外围概念）：仅在静态概念名单内，既无 >=20% 直接分部亦未命中链位线索
"""
from __future__ import annotations

import contextlib
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from app.core.contract import get_sim_context, is_replay
from app.shared import arena_qfq
from app.shared.codes import suffix_of
from app.shared.plugin_kit import load_sibling_module

_source = load_sibling_module(__file__, __package__ or "", "concept", "source")

TIER_CORE, TIER_CLUE, TIER_PERIPHERAL, TIER_UNLISTED = "CORE", "CLUE", "PERIPHERAL", "UNLISTED"
TIER_CN = {TIER_CORE: "主营核心", TIER_CLUE: "链位线索", TIER_PERIPHERAL: "外围概念", TIER_UNLISTED: "未上市"}
_CODE6_RE = re.compile(r"\b([036]\d{5}|68\d{4}|[489]\d{5})\b")

CHAIN_PROFILES: Dict[str, Dict[str, Any]] = {
    "光通信CPO": {
        "aliases": ("光通信CPO", "光模块", "光通信/硅光/CPO", "共封装光学(CPO)"),
        "concepts": ("886033.TI",), "boards": (), "customs": (),
        "md_main": ("光通信CPO/概况.md",), "md_up": ("薄膜铌酸锂TFLN/概况.md", "磷化铟InP/概况.md"),
        "direct_re": re.compile(r"(光模块|光通信模块|光通信收发模块|光收发模块|高速光模块|点对点光模块|光互联产品|有源光缆|\bAOC\b)", re.I),
        "neg_re": re.compile(r"(背光|光伏|阳光|发光二极管|LED|激光加工|汽车线束|芯片基座|外壳|管壳)"),
        "clue_re": re.compile(r"(无源光器件|有源光器件|光无源器件|光有源器件|光器件|光组件|光模块芯片基座|光通信元器件|光互连元器件|光电子器件|光通讯器件|光芯片|光引擎|高速光连接|光耦合)"),
        "carrier_re": re.compile(r"(数据与接入|传输|通信设备制造|光电器件系列|数据中心类产品|电信市场类产品|光通信)"),
    },
    "PCB覆铜板": {
        "aliases": ("PCB覆铜板", "PCB", "PCB/覆铜板", "印制电路板"),
        "concepts": ("885959.TI",), "boards": ("884092.TI",), "customs": ("999006",),
        "md_main": ("PCB覆铜板/概况.md",), "md_up": (),
        "direct_re": re.compile(r"(印制电路板|印刷电路板|印制线路板|印刷线路板|\bPCB\b|线路板|电路板|柔性板|\bFPC\b|电子电路|覆铜板|粘结片|封装基板|IC载板|通讯用板|消费电子及计算机用板|服务器用板)", re.I),
        "neg_re": re.compile(r"(集成电路|显示面板|太阳能电池板|光伏)"),
        "clue_re": re.compile(r"(电子级玻璃纤维|电子布|玻纤布|电解铜箔|铜箔|电子铜箔|高频高速树脂|环氧树脂|电子装联|PCB专用设备|数控钻铣|微钻)"),
        "carrier_re": re.compile(r"(电子材料|绝缘材料|复合材料|玻璃纤维及制品|专用设备)"),
    },
    "光纤光缆": {
        "aliases": ("光纤光缆", "光纤", "光纤概念", "通信线缆及配套"),
        "concepts": ("886084.TI",), "boards": ("884263.TI",), "customs": (),
        "md_main": ("光纤光缆/概况.md",), "md_up": (),
        "direct_re": re.compile(r"(光纤|光缆|光棒|预制棒|光传输产品)"),
        "neg_re": re.compile(r"(碳纤维|玻璃纤维|化学纤维|光纤激光器|激光加工)"),
        "clue_re": re.compile(r"(光通信及网络|光通信网络|光互联组件|海洋通信|海洋能源与通信|海底光缆|光配线|特种线缆|通信线缆)"),
        "carrier_re": re.compile(r"(光通信|通信线缆|海洋系列|通信网络)"),
    },
    "国产DUV光刻机量产": {
        "aliases": ("国产DUV光刻机量产", "半导体设备", "半导体设备/材料", "semi_equip_mat", "光刻机"),
        "concepts": ("886054.TI",), "boards": ("884229.TI",), "customs": (),
        "md_main": ("国产DUV光刻机量产/概况.md",), "md_up": (),
        "direct_re": re.compile(r"(半导体设备|半导体器件专用设备|半导体专用设备|半导体装备|电子工艺装备|集成电路设备|晶圆制造设备|刻蚀设备|薄膜沉积|半导体清洗|清洗设备|湿法设备|测试设备|测试机|测试系统|分选机|探针台|CMP设备|化学机械抛光|涂胶显影|光刻设备|光刻机|离子注入|量检测设备|量测设备|检测设备|半导体量测|热处理设备)"),
        "neg_re": re.compile(r"(光伏电池片设备|锂电设备|纺织设备)"),
        "clue_re": re.compile(r"(泛半导体设备|真空设备|精密光学器件|光学系统|洁净室|高纯工艺系统|半导体零部件|精密零部件|光刻机零部件|温控设备)"),
        "carrier_re": re.compile(r"(专用设备|光学器件|压缩机|产业空间载体|电子测量仪器)"),
    },
}


def to_ts_code(c6: str) -> str:
    s = str(c6 or "").split(".")[0].strip().zfill(6)
    return f"{s}.{suffix_of(s) or ('SH' if s[:2] in ('60', '68') else ('BJ' if s[:2] in ('43', '83', '87', '92') else 'SZ'))}"

def _fmt_iso(d8: str) -> str: return f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}" if len(d8) == 8 else d8
def _rep_short(rep8: Optional[str]) -> str: return "" if not rep8 or len(rep8) < 8 else f"{rep8[2:4]}{'H1' if rep8[4:8] == '0630' else ('A' if rep8[4:8] == '1231' else rep8[4:8])}"
def _short_seg(seg: str) -> str: return str(seg or "").split(":")[-1].strip()


def _resolve_pit_asof(ctx: Any, asof: Optional[str]) -> Tuple[Optional[str], Optional[str], bool]:
    """严格解析并截断 asof（SimReplay 水位缺失或非法时 fail-closed 返回 (None, err, True)）。"""
    sim_obj = getattr(ctx, "sim", None)
    in_rep = bool(sim_obj.is_replay()) if (sim_obj is not None and callable(getattr(sim_obj, "is_replay", None))) else bool(is_replay())
    wm8 = ""
    if in_rep:
        raw_wm = (sim_obj.daily_watermark() if (sim_obj is not None and callable(getattr(sim_obj, "daily_watermark", None))) else None) or getattr(get_sim_context(), "daily_watermark", "")
        wm8 = arena_qfq.norm_d8(raw_wm)
        if not wm8:
            return None, "SimReplay 回放水位未就绪（fail-closed）", True
    req8 = arena_qfq.norm_d8(asof) if asof else ""
    if asof and not req8:
        return None, "非法 asof 日期格式", True
    cap8 = min(req8, wm8) if (req8 and wm8) else (req8 or wm8)
    with contextlib.suppress(Exception):
        con_amv = ctx.db_read("amv_board.db")
        try:
            q = ("SELECT MAX(date) FROM daily_total WHERE date <= ?", (_fmt_iso(cap8),)) if cap8 else ("SELECT MAX(date) FROM daily_total", ())
            row = con_amv.execute(*q).fetchone()
            if row and row[0]:
                return str(row[0]), None, False
            if cap8:
                return _fmt_iso(cap8), None, False
        finally:
            con_amv.close()
    if cap8:
        return _fmt_iso(cap8), None, False
    with contextlib.suppress(Exception):
        con_tk = ctx.db_read("track_pool.db")
        try:
            row = con_tk.execute("SELECT MAX(trade_date) FROM kline WHERE ts_code IN ('000001.SZ','600519.SH') AND trade_date >= '20200101' AND trade_date <= '20991231'").fetchone()
            if row and row[0]:
                return _fmt_iso(str(row[0])), None, False
        finally:
            con_tk.close()
    return None, "无法读取交易日历基准日（fail-closed）", True


def _extract_md_codes(concept_root: Optional[Path], rel_paths: Sequence[str], name_to_c6: Dict[str, str], exclude_downstream: bool = True) -> Dict[str, str]:
    if not concept_root or not concept_root.is_dir():
        return {}
    found: Dict[str, str] = {}
    for rp in rel_paths:
        fp = concept_root / rp
        if not fp.is_file():
            continue
        in_chain, in_pool = False, False
        for line in (_source._read(fp) or "").splitlines():
            s = line.strip()
            if s.startswith("## "):
                in_chain, in_pool = ("产业链链位" in s), ("核心标的池" in s)
                continue
            if not s.startswith("|"):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if in_chain and len(cells) >= 3 and cells[0] not in ("链位", "---", "------") and not cells[0].startswith("-"):
                role = cells[0].replace("*", "")
                if not (exclude_downstream and "下游" in role):
                    for nm, c6 in name_to_c6.items():
                        if len(nm) >= 2 and nm in cells[2]:
                            eq = ":参股" if re.search(rf"{re.escape(nm)}[（(][^）)]*(参股|持股|股权|间接)", cells[2]) else ""
                            found[c6] = f"{rp}:链位[{role}]{eq}" if eq else found.get(c6, f"{rp}:链位[{role}]")
            elif in_pool and len(cells) >= 3 and not cells[0].startswith("-"):
                if m := _CODE6_RE.search(cells[1]):
                    c6_p = m.group(1).zfill(6)
                    found[c6_p] = f"{rp}:核心池[{cells[2] or '核心'}]"
    return found


def _resolve_chain_spec(ctx: Any, chain_key: str, name_to_c6: Dict[str, str]) -> Optional[Dict[str, Any]]:
    key = str(chain_key or "").strip()
    if not key:
        return None
    concept_root = None
    with contextlib.suppress(Exception):
        concept_root = ctx.text_dir("concept_tracking")
    ext_cfg = _source.load_external_config(concept_root)
    prof_slug, prof = next(((k, v) for k, v in CHAIN_PROFILES.items() if key == k or key in v["aliases"]), (None, None))
    con_ths = ctx.db_read("ths_board.db")
    try:
        def _mem(tbl: str, col: str, codes: Iterable[str]) -> Set[str]:
            cs = [c for c in codes if c]
            if not cs:
                return set()
            with contextlib.suppress(Exception):
                return {str(r[0]).split(".")[0].zfill(6) for r in con_ths.execute(f"SELECT stock FROM {tbl} WHERE {col} IN ({','.join('?' * len(cs))})", cs)}
            return set()

        if prof is not None:
            c_set, b_set, u_set = _mem("concept_member", "concept_code", prof["concepts"]), _mem("board_member", "board_code", prof["boards"]), _mem("custom_sector_member", "sector_code", prof["customs"])
            c_dict = _extract_md_codes(concept_root, prof["md_main"], name_to_c6, exclude_downstream=True)
            for c6, src in _extract_md_codes(concept_root, prof["md_up"], name_to_c6, exclude_downstream=False).items():
                c_dict.setdefault(c6, src)
            if prof_slug == "国产DUV光刻机量产":
                for c6, src in _extract_md_codes(concept_root, ("先进存储DRAM/概况.md",), name_to_c6, exclude_downstream=True).items():
                    if "设备" in src:
                        c_dict.setdefault(c6, src)
            for c6 in b_set:
                c_dict.setdefault(c6, f"THS_L3:{','.join(prof['boards'])}")
            for c6 in u_set:
                c_dict.setdefault(c6, f"custom:{','.join(prof['customs'])}")
            return {"slug": prof_slug, "candidates": sorted(c_set | b_set | u_set | set(c_dict)), "chain_dict": c_dict, **{k: prof[k] for k in ("direct_re", "neg_re", "clue_re", "carrier_re")}}

        sec_codes: List[str] = []
        if sc := (ext_cfg.get("slug_sector_map") or {}).get(key):
            sec_codes.append(sc)
        for ec in (ext_cfg.get("slug_extra_sectors") or {}).get(key) or ():
            if ec not in sec_codes:
                sec_codes.append(ec)
        c_set, b_set = _mem("concept_member", "concept_code", sec_codes), _mem("board_member", "board_code", sec_codes)
        u_set = _mem("custom_sector_member", "sector_code", [s.split(".")[0] for s in sec_codes])
        c_dict = _extract_md_codes(concept_root, (f"{key}/概况.md",), name_to_c6, exclude_downstream=True)
        for c6 in (b_set | u_set):
            c_dict.setdefault(c6, f"THS:{','.join(sec_codes)}")
        cands = sorted(c_set | b_set | u_set | set(c_dict))
        if not cands:
            return None
        toks = [t for t in re.split(r"[/、·\s（）()]+", key) if len(t) >= 2]
        pat = "|".join(re.escape(t) for t in (toks or [key]))
        return {"slug": key, "candidates": cands, "chain_dict": c_dict, "direct_re": re.compile(f"({pat})", re.I), "neg_re": re.compile(r"^$"), "clue_re": re.compile(f"({pat})", re.I), "carrier_re": re.compile(r"(电子|通信|材料|设备|医药|软件|制造)")}
    finally:
        con_ths.close()


def classify_single_stock(c6: str, asof_iso: str, spec: Dict[str, Any], seg_by_rep: Dict[str, List[Tuple[str, str, float, str, str, int]]], first_td_d8: Optional[str], core_thr: float = 20.0) -> Dict[str, Any]:
    """严格 PIT 单股三层归类（含上市首日锁与中报 IFRS-15 笼统词条自动回退继承年报细粒度分部）。"""
    if first_td_d8 and arena_qfq.norm_d8(asof_iso) < first_td_d8:
        return {"code6": c6, "code": to_ts_code(c6), "tier": TIER_UNLISTED, "tier_cn": TIER_CN[TIER_UNLISTED], "sub_tag": "", "pit_badge": "未上市", "rep": None, "ann_date": None, "eff_trade_date": None, "direct_max_pct": 0.0, "direct_seg": "", "clue_max_pct": 0.0, "clue_seg": "", "reason": "截至该日尚未上市"}
    chosen_rep, chosen_rows, boiler_fb = None, None, None
    for rep in sorted(seg_by_rep.keys(), reverse=True):
        rows = seg_by_rep[rep]
        if rows and rows[0][4] <= asof_iso:
            if rows[0][5] == 1:
                boiler_fb = boiler_fb or (rep, rows)
                continue
            chosen_rep, chosen_rows = rep, rows
            break
    if chosen_rep is None and boiler_fb is not None:
        chosen_rep, chosen_rows = boiler_fb

    in_dict = spec["chain_dict"].get(c6)
    direct_max, direct_seg, clue_max, clue_seg = 0.0, "", 0.0, ""
    non_geo: List[Tuple[str, str, float]] = []
    ann_iso, eff_iso = (chosen_rows[0][3], chosen_rows[0][4]) if chosen_rows else (None, None)
    for dim, item_nm, pct, _, _, _ in (chosen_rows or ()):
        if dim == "地区" or pct <= 0.0 or not item_nm:
            continue
        non_geo.append((dim, item_nm, pct))
        neg = bool(spec["neg_re"].search(item_nm))
        if not neg and spec["direct_re"].search(item_nm) and pct > direct_max:
            direct_max, direct_seg = pct, f"{dim}:{item_nm}"
        elif not neg and (spec["clue_re"].search(item_nm) or (in_dict and spec["carrier_re"].search(item_nm))) and pct > clue_max:
            clue_max, clue_seg = pct, f"{dim}:{item_nm}"

    rep_s, sub_tag = _rep_short(chosen_rep), ""
    if direct_max >= core_thr:
        tier, badge, reason = TIER_CORE, f"{rep_s} {_short_seg(direct_seg)} {direct_max:.1f}%".strip(), f"直接主营 {direct_seg}={direct_max:.2f}% (生效 {eff_iso})"
    elif direct_max > 0.0:
        tier, sub_tag, badge, reason = TIER_CLUE, "主营未满20%", f"{rep_s} {_short_seg(direct_seg)} {direct_max:.1f}%".strip(), f"直接分部未满20%：{direct_seg}={direct_max:.2f}%"
    elif in_dict is not None:
        tier = TIER_CLUE
        if clue_max > 0.0:
            sub_tag, badge, reason = "链位合并", f"链位·{_short_seg(clue_seg)} {clue_max:.0f}%", f"命中链位词典 + 合并分部 {clue_seg}={clue_max:.2f}%"
        elif re.search(r"(参股|持股|股权|创投)", str(in_dict)):
            sub_tag, badge, reason = "参股映射", "参股映射", f"命中链位词典（{in_dict}，股权参股映射）"
        else:
            top_s = max(non_geo, key=lambda x: x[2]) if non_geo else ("", "", 0.0)
            sub_tag, badge, reason = "链位未单拆", (f"链位·{_short_seg(top_s[1])} {top_s[2]:.0f}%" if top_s[1] else "链位未单拆"), f"命中链位词典（{in_dict}，主营分部未单拆）"
    elif clue_max >= 20.0:
        tier, sub_tag, badge, reason = TIER_CLUE, "上下游配套", f"配套·{_short_seg(clue_seg)} {clue_max:.0f}%", f"上下游相关分部 {clue_seg}={clue_max:.2f}%"
    else:
        tier, top_s = TIER_PERIPHERAL, (max(non_geo, key=lambda x: x[2]) if non_geo else ("", "", 0.0))
        badge, reason = (f"外围·{_short_seg(top_s[1])}" if top_s[1] else "外围概念"), f"仅概念标签（主营：{top_s[1] or '无细项'} {top_s[2]:.1f}%）"
    return {
        "code6": c6, "code": to_ts_code(c6), "tier": tier, "tier_cn": TIER_CN[tier], "sub_tag": sub_tag,
        "pit_badge": badge, "rep": chosen_rep, "rep_short": rep_s, "ann_date": ann_iso, "eff_trade_date": eff_iso,
        "direct_max_pct": round(direct_max, 2), "direct_seg": direct_seg, "clue_max_pct": round(clue_max, 2),
        "clue_seg": clue_seg, "in_chain_dict": in_dict, "reason": reason,
    }


def _compute_tier_returns(ctx: Any, items: Sequence[Dict[str, Any]], asof_iso: str) -> Dict[str, Dict[str, Optional[float]]]:
    ts_codes = [it["code"] for it in items if it["tier"] in (TIER_CORE, TIER_CLUE, TIER_PERIPHERAL)]
    if not ts_codes:
        return {}
    asof_d8 = arena_qfq.norm_d8(asof_iso)
    y, m = int(asof_d8[:4]), int(asof_d8[4:6])
    pm, py = (12, y - 1) if m == 1 else (m - 1, y)
    bars_map: Dict[str, Any] = {}
    for i in range(0, len(ts_codes), 500):
        bars_map.update(arena_qfq.load_qfq_bars_from_track_pool(ctx, ts_codes[i : i + 500], min_date=f"{py:04d}{pm:02d}01", max_date=asof_d8, anchor_date=asof_d8))
    r1_map, r5_map = {}, {}
    for it in items:
        bars = [b for b in (bars_map.get(it["code"]) or ()) if b.get("trade_date") <= asof_d8 and b.get("close")]
        it["ret_1d"] = r1_map[it["code"]] = round((bars[-1]["close"] / bars[-2]["close"] - 1.0) * 100.0, 2) if len(bars) >= 2 and bars[-2]["close"] > 0 else None
        it["ret_5d"] = r5_map[it["code"]] = round((bars[-1]["close"] / bars[-6]["close"] - 1.0) * 100.0, 2) if len(bars) >= 6 and bars[-6]["close"] > 0 else None
    summary: Dict[str, Dict[str, Optional[float]]] = {}
    for tk in (TIER_CORE, TIER_CLUE, TIER_PERIPHERAL):
        v1 = [r1_map[it["code"]] for it in items if it["tier"] == tk and r1_map.get(it["code"]) is not None]
        v5 = [r5_map[it["code"]] for it in items if it["tier"] == tk and r5_map.get(it["code"]) is not None]
        summary[tk] = {"n_1d": len(v1), "ret_1d": round(sum(v1) / len(v1), 2) if v1 else None, "n_5d": len(v5), "ret_5d": round(sum(v5) / len(v5), 2) if v5 else None}
    return summary


def build_chain_pit_tiers(ctx: Any, chain_key: str, asof: Optional[str] = None, with_returns: bool = True) -> Dict[str, Any]:
    """构建指定产业链截至 asof 的三层 PIT 成分池与当日/5日等权涨跌幅对账。"""
    asof_iso, err, fail_closed = _resolve_pit_asof(ctx, asof)
    if not asof_iso:
        return {"available": False, "fail_closed": fail_closed, "reason": err or "无法确定基准日"}
    try:
        con_tk = ctx.db_read("track_pool.db")
    except Exception:  # noqa: BLE001
        return {"available": False, "reason": "track_pool.db 未挂载"}
    try:
        tbls = {str(r[0]) for r in con_tk.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "fina_mainbz_pit" not in tbls:
            return {"available": False, "reason": "fina_mainbz_pit 尚未建表"}
        c6_to_name, name_to_c6 = {}, {}
        with contextlib.suppress(Exception):
            doc = ctx.json_read("stock_names")
            for k, v in ((doc.get("names") if isinstance(doc, dict) else doc) or {}).items():
                c6, nm = str(k).split(".")[0].zfill(6), str(v or "").strip()
                if len(c6) == 6 and c6.isdigit() and nm:
                    c6_to_name[c6] = nm
                    name_to_c6.setdefault(nm, c6)
        spec = _resolve_chain_spec(ctx, chain_key, name_to_c6)
        if not spec:
            return {"available": False, "reason": f"未匹配到产业链配置：{chain_key}"}
        cands, ts_cands, asof_d8 = spec["candidates"], [to_ts_code(c) for c in spec["candidates"]], arena_qfq.norm_d8(asof_iso)
        first_td: Dict[str, str] = {}
        if "kline" in tbls:
            for i in range(0, len(ts_cands), 500):
                ch = ts_cands[i : i + 500]
                for tc, min_d in con_tk.execute(f"SELECT ts_code, MIN(trade_date) FROM kline WHERE ts_code IN ({','.join('?' * len(ch))}) AND trade_date >= '19900101' AND trade_date <= ? GROUP BY ts_code", (*ch, asof_d8)):
                    if min_d:
                        first_td[str(tc).split(".")[0].zfill(6)] = str(min_d)
        kline_active = bool(first_td) and asof_d8 >= "20210802"
        segs_map: Dict[str, Dict[str, List[Tuple[str, str, float, str, str, int]]]] = {}
        for i in range(0, len(cands), 500):
            ch = cands[i : i + 500]
            for c6, rep, ann_d, eff_d, dim, nm, rat, is_gen in con_tk.execute(f"SELECT code6, report_date, ann_date, eff_trade_date, dim_type, item_name, rev_ratio_pct, is_generic_ifrs15 FROM fina_mainbz_pit WHERE code6 IN ({','.join('?' * len(ch))}) AND eff_trade_date <= ?", (*ch, asof_iso)):
                segs_map.setdefault(str(c6).zfill(6), {}).setdefault(str(rep), []).append((str(dim), str(nm or ""), float(rat or 0.0), str(ann_d or ""), str(eff_d or ""), int(is_gen or 0)))
    finally:
        con_tk.close()

    classified: List[Dict[str, Any]] = []
    for c6 in cands:
        ftd = first_td.get(c6) if not kline_active else (first_td.get(c6) or "99999999")
        item = classify_single_stock(c6, asof_iso, spec, segs_map.get(c6) or {}, ftd)
        item["name"] = c6_to_name.get(c6) or f"标的{item['code']}"
        classified.append(item)
    tier_order = {TIER_CORE: 0, TIER_CLUE: 1, TIER_PERIPHERAL: 2, TIER_UNLISTED: 3}
    classified.sort(key=lambda x: (tier_order.get(x["tier"], 9), -x["direct_max_pct"], -x["clue_max_pct"], x["code"]))
    listed = [x for x in classified if x["tier"] != TIER_UNLISTED]
    ret_cmp = _compute_tier_returns(ctx, listed, asof_iso) if with_returns else {}
    counts = {tk: sum(1 for x in classified if x["tier"] == tk) for tk in (TIER_CORE, TIER_CLUE, TIER_PERIPHERAL, TIER_UNLISTED)}
    return {"available": True, "slug": spec["slug"], "asof": asof_iso, "counts": counts, "return_compare": ret_cmp, "stocks": listed, "by_code": {x["code"]: x for x in classified}, "by_code6": {x["code6"]: x for x in classified}}
