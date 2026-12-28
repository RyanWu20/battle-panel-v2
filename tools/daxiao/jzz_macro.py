# -*- coding: utf-8 -*-
"""大霄观测 · 宏观经济与跨资产共振构建器（纯 eltdx 7727 市场 38 免凭据直连 + PIT 法定滞后 + 平稳化分位）。"""
from __future__ import annotations

import argparse, bisect, configparser, datetime as dt, math, os, socket, statistics, struct, sys, time, zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

PROJECT = Path(__file__).resolve().parents[2]
for _p in (str(PROJECT), str(Path(__file__).resolve().parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from tools._common import default_ws, fmt_d10, now_str, read_json, resolve_path, safe_float, today_d8, write_json_atomic  # noqa: E402

MACRO_SOURCE = "通达信扩展行情 7727（市场 38 · 免凭据直连）"
DEFAULT_MAC_HOSTS: Tuple[Tuple[str, int], ...] = (("116.205.135.205", 7727), ("121.37.232.167", 7727))
_PUBLIC_0X2454_BODY = bytes.fromhex(
    "e5bb1c2fafe525941f32c6e5d53dfb415b734cc9cdbf0ac92021bfdd1eb06d22d008884c1611cb13"
    "78f6abd824d899d21f32c6e5d53dfb411f32c6e5d53dfb41a9325ac935dc0837335a16e4ce17c1bb"
)
MACRO_CATS: Tuple[Dict[str, str], ...] = (
    {"key": "核心共振", "title": "五大核心共振 · 跨资产定价锚与周期剪刀差", "icon": "✦"},
    {"key": "A股宏观资金", "title": "A股宏观资金 · 宽基份额与杠杆水位（跨周期参考）", "icon": "🏦"},
    {"key": "中国宏观", "title": "中国宏观 · 景气、通胀、货币信用与实体需求", "icon": "🇨🇳"},
    {"key": "美国与全球", "title": "美国与全球 · 联储利率锚、海外通胀与就业周期", "icon": "🌎"},
)
_CAP_NOTE = "仅供跨周期宏观面板参考；日复盘逐只ETF申赎以双交易所官方(§4.3)为准，两融全市场及明细以东财datacenter(§2.2)为准。"
_M1_NOTE = "央行自2025年1月起启用新M1口径（纳入个人活期存款与非银支付备付金）；2025年同比已按央行《金融统计数据报告》注5公布的2024年各月末可比余额对齐计算。"
# 中国人民银行《金融统计数据报告》注5 官方公布的2024年各月末新口径M1可比余额（单位：万亿元，原表亿元÷10000）
_PBOC_M1_2024_COMP_BASE: Dict[str, float] = {
    "2024-01": 112.0120, "2024-02": 109.3158, "2024-03": 111.7433, "2024-04": 107.5084,
    "2024-05": 106.4391, "2024-06": 108.9170, "2024-07": 105.1800, "2024-08": 104.9684,
    "2024-09": 105.5410, "2024-10": 105.4884, "2024-11": 107.6379, "2024-12": 111.3069,
}

# (code, name, cat, freq, tfm, unit, raw_unit, raw_div, thr, lag, sec, inv, desc, impact, note)
RAW_SPECS: Tuple[Tuple[Any, ...], ...] = (
    ("7_BMSETF", "宽基ETF总份额", "A股宏观资金", "DAILY", "LEVEL_P10Y_CHG", "亿份", "亿份", 1.0, None, 1, False, False, "全市场宽基ETF日度份额汇总", "份额逆势扩张常对应长线托底资金吸筹，缩量平走属常规申赎", _CAP_NOTE),
    ("7_AEFS", "主动偏股基金份额", "A股宏观资金", "QUARTERLY", "LEVEL", "亿份", "亿份", 1.0, None, 20, False, False, "主动权益公募基金季末总份额", "反映公募渠道存量筹码水位与基民申赎周期位置", _CAP_NOTE),
    ("7_RZ", "A股融资余额", "A股宏观资金", "DAILY", "LEVEL", "亿元", "亿元", 1.0, None, 1, False, False, "沪深北全市场融资余额日频序列（T+1披露）", "连跌出清后转正回升常对应活跃杠杆资金风险偏好修复", _CAP_NOTE),
    ("7_AMO_CR", "A股成交拥挤度", "A股宏观资金", "DAILY", "AMO_CROWD", "%", "亿元", 1.0, 100.0, 1, False, False, "全A日成交额相对近250交易日均量比值（100%为年均水位）", "低于70%多对应地量冰点区，高于160%提示交易热度过载", _CAP_NOTE),
    ("7_EAMO", "ETF总成交额", "A股宏观资金", "DAILY", "LEVEL", "亿元", "亿元", 1.0, None, 1, False, False, "沪深全市场ETF日成交总额", "关键支撑位放量异动需结合双交易所官方份额甄别托举与压盘", _CAP_NOTE),
    ("3_PMI", "官方制造业PMI", "中国宏观", "MONTHLY", "LEVEL", "", "", 1.0, 50.0, 2, False, False, "国家统计局制造业采购经理指数", "50为荣枯分水岭；低位连续回升越过50利好顺周期盈利修复", "每月最后一日披露当月值"),
    ("3_PMIH", "财新制造业PMI", "中国宏观", "MONTHLY", "LEVEL", "", "", 1.0, 50.0, 2, False, False, "样本偏重沿海与中小民营出口型制造业景气度", "与官方PMI背离时可辅助识别外需与民企微观体感", "每月初披露上月值"),
    ("2_CPI", "CPI居民消费同比", "中国宏观", "MONTHLY", "MINUS100", "%", "指数", 1.0, 0.0, 15, False, False, "居民消费价格同比（7727原值为上年同月=100指数，已换算同比%）", "温和回升利好消费毛利修复，负区间延长压制名义增长预期", "每月9–10日前后公布"),
    ("2_PPI", "PPI工业出厂同比", "中国宏观", "MONTHLY", "MINUS100", "%", "指数", 1.0, 0.0, 15, False, False, "工业生产者出厂价格同比（原值上年同月=100指数，已换算同比%）", "与A股非金融企业盈利周期高度同频，触底回升利好上游资源与中游制造", "每月9–10日前后公布"),
    ("5_M1", "M1狭义货币同比", "中国宏观", "MONTHLY", "YOY", "%", "万亿", 10000.0, 0.0, 15, False, False, "企业与居民活期资金活化增速（按YYYY-MM日历键同比）", "M1增速拐头向上代表实体经营现金流与交易意愿率先回暖", _M1_NOTE),
    ("5_M2", "M2广义货币同比", "中国宏观", "MONTHLY", "YOY", "%", "万亿", 10000.0, 8.0, 15, False, False, "广义货币供应量同比增速（原值单调递增，主展示平稳化同比%）", "反映宏观总量流动性松紧，需结合M1与社融研判资金空转或入实", "每月10–15日公布"),
    ("5_TRY", "社融存量同比", "中国宏观", "MONTHLY", "YOY", "%", "万亿", 10000.0, 8.0, 15, False, False, "社会融资规模存量同比增速（实体经济获得的广义信用总量）", "社融企稳扩张通常领先A股企业盈利底1–2个季度", "每月10–15日公布"),
    ("5_CNTY", "中国10年期国债", "中国宏观", "DAILY", "LEVEL", "%", "%", 1.0, None, 1, False, False, "中国10年期国债到期收益率（无风险利率核心定价锚）", "利率下行抬升红利与成长折现估值，低位拐头回升常伴随复苏交易", "银行间交易日日频更新"),
    ("5_RMBUS", "美元兑人民币中间价", "中国宏观", "DAILY", "LEVEL", "", "", 1.0, 7.0, 1, False, False, "外汇交易中心美元兑人民币汇率中间价", "汇率稳中升值有利于提升人民币核心资产与外资配置吸引力", "交易日9:15公布"),
    ("6_VGDP", "GDP不变价当季同比", "中国宏观", "QUARTERLY", "MINUS100", "%", "指数", 1.0, 5.0, 20, False, False, "国内生产总值当季不变价同比（原值上年同期=100，已换算同比%）", "宏观总量增长底盘，决定全市场中长期ROE中枢", "季后15–18日左右披露"),
    ("6_VAI", "工业增加值当月同比", "中国宏观", "MONTHLY", "LEVEL", "%", "%", 1.0, 5.0, 15, False, False, "规模以上工业增加值当月同比（7727原生即为%，严禁再减100）", "高频刻画工业生产负荷与产能利用率变化", "春节1月合并于1–2月披露"),
    ("1_MSR", "社零消费当月同比", "中国宏观", "MONTHLY", "YOY", "%", "万亿", 10000.0, 4.0, 15, False, False, "社会消费品零售总额当月同比（按YYYY-MM日历键精确配对）", "终端内需消费景气温度计，直接映射可选与必选消费板块基本面", "1月无独立月点"),
    ("4_MEI", "出口当月同比(USD)", "中国宏观", "MONTHLY", "YOY", "%", "亿美元", 1.0, 0.0, 15, False, False, "以美元计价当月出口总额同比增速", "验证外需韧性与出海制造链（家电/机械/电子/汽车）订单景气", "每月上中旬海关总署披露"),
    ("6_UFA", "城镇固投累计同比", "中国宏观", "MONTHLY", "YOY", "%", "万亿", 10000.0, 3.0, 15, True, False, "城镇固定资产投资累计额日历同比", "反映基建、制造业与地产投资合力", "每年2月起披露累计值"),
    ("5_TRL", "人民币贷款余额同比", "中国宏观", "MONTHLY", "YOY", "%", "万亿", 10000.0, 8.0, 15, True, False, "金融机构人民币各项贷款余额同比", "表内信贷投放强度核心验证指标", "每月10–15日公布"),
    ("4_MII", "进口当月同比(USD)", "中国宏观", "MONTHLY", "YOY", "%", "亿美元", 1.0, 0.0, 15, True, False, "以美元计价当月进口总额同比增速", "侧面印证国内制造业备货与大宗内需强弱", "海关总署月度披露"),
    ("3_CCI", "消费者信心指数", "中国宏观", "MONTHLY", "LEVEL", "", "", 1.0, 100.0, 50, True, False, "国家统计局消费者信心指数（100为强弱分界）", "衡量居民就业、收入预期与大额消费倾向", "披露滞后约45–50天"),
    ("6_QYEARN", "规上工业利润同比", "中国宏观", "MONTHLY", "YOY", "%", "亿元", 1.0, 0.0, 15, True, False, "规模以上工业企业利润日历同比", "直接对应工业周期股业绩弹性", "次月27日前后披露"),
    ("6_IEC", "工业用电量同比", "中国宏观", "MONTHLY", "YOY", "%", "亿度", 1.0, 0.0, 15, True, False, "工业用电量当月日历同比（克强指数硬核实物量）", "物理开工率高频验证，不受价格通胀扰动", "月度披露"),
    ("9_R007", "银行间R007回购利率", "中国宏观", "DAILY", "LEVEL", "%", "%", 1.0, 1.8, 1, True, False, "银行间7天质押式回购加权利率", "刻画短端狭义资金面松紧与跨季跨月流动性摩擦", "交易日日频更新"),
    ("8_ATY", "美国10年期国债", "美国与全球", "DAILY", "LEVEL", "%", "%", 1.0, 4.0, 1, False, False, "美国10年期国债收益率（全球风险资产折现分母锚）", "快速上行压制全球高久期成长股估值，高位回落打开新兴市场宽松空间", "美债交易日日频更新"),
    ("8_SOFR", "美国SOFR隔夜利率", "美国与全球", "DAILY", "LEVEL", "%", "%", 1.0, None, 1, False, False, "美国有担保隔夜融资利率（美元货币市场真实资金成本）", "联储降息周期与美元离岸流动性松紧的直接标尺", "美东交易日日频更新"),
    ("8_EFFR", "联邦基金有效利率", "美国与全球", "DAILY", "LEVEL", "%", "%", 1.0, None, 1, False, False, "美联储联邦基金有效政策利率", "确立全球美元利率走廊中枢", "FOMC议息窗口调整"),
    ("8_ACPI", "美国CPI同比", "美国与全球", "MONTHLY", "YOY", "%", "指数", 1.0, 2.0, 15, False, False, "美国城市居民消费价格指数12个月同比（由定基指数换算）", "超预期降温强化降息预期，粘性反弹推升美债利率与美元", "次月中旬美劳工部披露"),
    ("8_APCEX", "美国核心PCE同比", "美国与全球", "MONTHLY", "YOY", "%", "指数", 1.0, 2.0, 15, False, False, "剔除食品能源的美国个人消费支出物价同比（联储2%法定锚）", "美联储货币政策最核心通胀判据", "次月下旬BEA披露"),
    ("8_APMI", "美国ISM制造业PMI", "美国与全球", "MONTHLY", "LEVEL", "", "", 1.0, 50.0, 2, False, False, "美国供应管理协会制造业景气扩散指数", "高于50代表全球外需与补库周期扩张，利好A股外向型制造链", "每月初第一个营业日披露"),
    ("8_NONAG", "美国非农新增就业", "美国与全球", "MONTHLY", "MOM_DIFF", "万人", "万人", 1.0, 0.0, 15, False, False, "美国非农就业总人数单月环比净增（万人）", "就业骤冷触发衰退交易，过热推迟降息，温和降温最利好权益资产", "次月首个周五披露"),
    ("8_AUE", "美国失业率", "美国与全球", "MONTHLY", "LEVEL", "%", "%", 1.0, 4.0, 15, False, True, "美国U3城镇失业率", "连续跳升触发萨姆规则衰退警戒，倒逼联储转向宽松", "环比回落标为就业偏强"),
    ("8_ICSA", "美国初请失业金(4W均)", "美国与全球", "WEEKLY", "ICSA_MA4", "万人", "万人", 10000.0, 22.0, 5, False, True, "美国当周初请失业金人数4周移动平均（原值人→万人降噪）", "美劳动力市场最高频领先风向标，持续突破25万人提示裁员扩散", "每周四披露上周数据"),
    ("8_XAU", "国际现货金价(USD)", "美国与全球", "DAILY", "LEVEL_P10Y_YOY", "$", "$", 1.0, None, 1, False, False, "国际黄金美元现货价格（10Y分位基于250日同比动量平稳计算）", "映射全球实际利率预期、央行购金去美元化与地缘避险需求", "全球交易日日频更新"),
)


def _parse_ver(ver_str: str) -> Tuple[int, int]:
    ps = [int(x) for x in str(ver_str or "0.0").split(".")[:2] if x.isdigit()]
    return (ps[0] if ps else 0, ps[1] if len(ps) > 1 else 0)


def discover_mac_hosts(tdx_home: Optional[str] = None) -> List[Tuple[str, int]]:
    hosts = list(DEFAULT_MAC_HOSTS)
    cfg = Path(tdx_home or os.environ.get("TDX_HOME") or "") / "Connect.cfg"
    if str(cfg) != "Connect.cfg" and cfg.is_file():
        cp = configparser.ConfigParser(strict=False)
        try:
            cp.read(cfg, encoding="gbk")
            if cp.has_section("DSHOST"):
                for idx in range(1, 32):
                    ip, port = (cp["DSHOST"].get(f"IPAddress{idx:02d}") or "").strip(), int(cp["DSHOST"].get(f"Port{idx:02d}") or 0)
                    if ip and port == 7727 and (ip, port) not in hosts:
                        hosts.append((ip, port))
        except Exception:  # noqa: BLE001
            pass
    return hosts


def probe_public_0x2454_ack_hex(host: str, port: int = 7727, timeout: float = 4.0) -> str:
    inner = struct.pack("<H", 0x2454) + _PUBLIC_0X2454_BODY
    pkt = struct.pack("<BIBHH", 0x01, 0, 1, len(inner), len(inner)) + inner
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(pkt)
        hdr = b""
        while len(hdr) < 16:
            if not (chunk := sock.recv(16 - len(hdr))):
                raise RuntimeError("7727 handshake EOF")
            hdr += chunk
        zip_sz, unzip_sz = struct.unpack("<HH", hdr[12:16])
        body = b""
        while len(body) < zip_sz and (chunk := sock.recv(zip_sz - len(body))):
            body += chunk
        if zip_sz != unzip_sz and body:
            try:
                body = zlib.decompress(body)
            except zlib.error:
                pass
        if len(body) < 2:
            raise RuntimeError("7727 handshake empty ACK")
        return body.hex()


def ensure_mac_login_rules_shim(cache_dir: Path, hosts: Optional[Sequence[Tuple[str, int]]] = None, force_probe: bool = False) -> Optional[Path]:
    """前瞻兼容 eltdx >= 3.4：若未设 ELTDX_MAC_EX_LOGIN_RULES，自动采集 0x2454 公开握手回包生成规则 JSON。"""
    if os.environ.get("ELTDX_MAC_EX_LOGIN_RULES") and not force_probe:
        return Path(os.environ["ELTDX_MAC_EX_LOGIN_RULES"])
    try:
        import eltdx  # noqa: PLC0415
        ver = _parse_ver(getattr(eltdx, "__version__", "3.3.2"))
    except Exception:  # noqa: BLE001
        ver = (3, 3)
    if ver < (3, 4) and not force_probe:
        return None
    shim_path = Path(cache_dir) / "mac_ex_login_rules_auto.json"
    if shim_path.is_file() and not force_probe and read_json(shim_path):
        os.environ["ELTDX_MAC_EX_LOGIN_RULES"] = str(shim_path)
        return shim_path
    for h, p in (hosts or discover_mac_hosts()):
        try:
            ack_hex = probe_public_0x2454_ack_hex(h, p, timeout=4.0)
            write_json_atomic(shim_path, {"schema": 1, "msg_id": "0x2454", "request_hex": _PUBLIC_0X2454_BODY.hex(), "ack_hex": ack_hex, "rules": [{"msg_id": 9300, "ack_hex": ack_hex}]}, compact=True)
            os.environ["ELTDX_MAC_EX_LOGIN_RULES"] = str(shim_path)
            return shim_path
        except Exception:  # noqa: BLE001
            continue
    return None


def compute_available_date(report_date: str, lag_days: int) -> str:
    d_iso = fmt_d10(report_date) or str(report_date or "")[:10]
    return (dt.date.fromisoformat(d_iso) + dt.timedelta(days=max(1, int(lag_days)))).isoformat()


def compute_calendar_yoy(
    pairs: Sequence[Tuple[str, float]], freq: str = "MONTHLY", *,
    break_yms: Sequence[str] = (), comparable_base: Optional[Dict[str, float]] = None,
) -> List[Tuple[str, float, float]]:
    clean = sorted([(str(d)[:10], float(v)) for d, v in pairs if d and v is not None and math.isfinite(float(v))], key=lambda x: x[0])
    out: List[Tuple[str, float, float]] = []
    if freq in ("MONTHLY", "QUARTERLY"):
        by_ym = {d[:7]: v for d, v in clean}
        for d, v in clean:
            if len(d) < 7 or not d[:4].isdigit():
                continue
            ym, prev_ym = d[:7], f"{int(d[:4]) - 1:04d}-{d[5:7]}"
            crossed = any(prev_ym < b <= ym for b in break_yms)
            pv = (comparable_base or {}).get(prev_ym) if crossed else by_ym.get(prev_ym)
            if pv is not None and pv > 0:
                out.append((d, (v / pv - 1.0) * 100.0, v))
        return out
    dates = [dt.date.fromisoformat(d) for d, _ in clean]
    for idx, (d_str, v) in enumerate(clean):
        target = dates[idx] - dt.timedelta(days=365)
        pos = bisect.bisect_right(dates, target) - 1
        if pos >= 0 and (target - dates[pos]).days <= 20 and clean[pos][1] > 0:
            out.append((d_str, (v / clean[pos][1] - 1.0) * 100.0, v))
    return out


def compute_mom_diff(pairs: Sequence[Tuple[str, float]], max_gap_days: int = 45) -> List[Tuple[str, float, float]]:
    clean = sorted([(str(d)[:10], float(v)) for d, v in pairs if d and v is not None and math.isfinite(float(v))], key=lambda x: x[0])
    return [(clean[i][0], clean[i][1] - clean[i - 1][1], clean[i][1]) for i in range(1, len(clean))
            if 0 < (dt.date.fromisoformat(clean[i][0]) - dt.date.fromisoformat(clean[i - 1][0])).days <= max_gap_days]


def compute_rolling_ma(pairs: Sequence[Tuple[str, float]], window: int = 4) -> List[Tuple[str, float, float]]:
    clean = sorted([(str(d)[:10], float(v)) for d, v in pairs if d and v is not None and math.isfinite(float(v))], key=lambda x: x[0])
    return [(d, sum(clean[j][1] for j in range(max(0, i - window + 1), i + 1)) / (i - max(0, i - window + 1) + 1), v) for i, (d, v) in enumerate(clean)]


def is_monotonic_series(vals: Sequence[float]) -> bool:
    clean = [float(v) for v in vals if v is not None and math.isfinite(float(v))]
    if len(clean) < 16:
        return False
    diffs = [clean[i] - clean[i - 1] for i in range(1, len(clean))]
    pos_r, neg_r = sum(1 for d in diffs if d >= 0) / len(diffs), sum(1 for d in diffs if d <= 0) / len(diffs)
    abs_steps = sorted(abs(d) for d in diffs if abs(d) > 1e-12)
    return bool(max(pos_r, neg_r) >= 0.84 and abs_steps and abs(clean[-1] - clean[0]) > max(1e-9, abs_steps[len(abs_steps) // 2] * len(clean) * 0.35))


def pct_rank_10y(dates: Sequence[str], vals: Sequence[float]) -> Optional[float]:
    pairs = [(d, float(v)) for d, v in zip(dates, vals) if d and v is not None and math.isfinite(float(v))]
    if len(pairs) < 8:
        return None
    cut = (dt.date.fromisoformat(pairs[-1][0][:10]) - dt.timedelta(days=3652)).isoformat()
    win = [v for d, v in pairs if d[:10] >= cut]
    if len(win) < 6:
        win = [v for _, v in pairs]
    return round(sum(1 for v in win if v <= pairs[-1][1]) / len(win) * 100.0, 1)


def calc_ema(vals: Sequence[Optional[float]], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(vals)
    alpha, prev = 2.0 / (period + 1.0), None
    for i, v in enumerate(vals):
        if v is not None and math.isfinite(float(v)):
            prev = float(v) if prev is None else (float(v) * alpha + prev * (1.0 - alpha))
            out[i] = prev
    return out


def calc_macd(vals: Sequence[Optional[float]], fast: int = 6, slow: int = 12, sig: int = 4) -> Dict[str, List[Optional[float]]]:
    ef, es = calc_ema(vals, fast), calc_ema(vals, slow)
    dif = [(a - b) if (a is not None and b is not None) else None for a, b in zip(ef, es)]
    dea = calc_ema(dif, sig)
    return {"dif": dif, "dea": dea, "hist": [2.0 * (d - e) if (d is not None and e is not None) else None for d, e in zip(dif, dea)]}


def calc_boll(vals: Sequence[Optional[float]], period: int = 20, mult: float = 2.0) -> Dict[str, List[Optional[float]]]:
    n = len(vals)
    mid, up, dn, buf = [None] * n, [None] * n, [None] * n, []
    for i, v in enumerate(vals):
        if v is not None and math.isfinite(float(v)):
            buf.append(float(v))
            if len(buf) >= period:
                win = buf[-period:]
                m = sum(win) / period
                sd = math.sqrt(sum((x - m) ** 2 for x in win) / period)
                mid[i], up[i], dn[i] = m, m + mult * sd, m - mult * sd
    return {"mid": mid, "upper": up, "lower": dn}


def calc_rsi(vals: Sequence[Optional[float]], period: int = 14) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(vals)
    ci = [(i, float(v)) for i, v in enumerate(vals) if v is not None and math.isfinite(float(v))]
    if len(ci) <= period:
        return out
    diffs = [ci[k][1] - ci[k - 1][1] for k in range(1, len(ci))]
    ag, al = sum(max(0.0, d) for d in diffs[:period]) / period, sum(max(0.0, -d) for d in diffs[:period]) / period
    out[ci[period][0]] = 100.0 if al == 0 else (100.0 - 100.0 / (1.0 + ag / al))
    for k in range(period, len(diffs)):
        ag, al = (ag * (period - 1) + max(0.0, diffs[k])) / period, (al * (period - 1) + max(0.0, -diffs[k])) / period
        out[ci[k + 1][0]] = 100.0 if al == 0 else (100.0 - 100.0 / (1.0 + ag / al))
    return out


def _spark_downsample(dates: Sequence[str], vals: Sequence[float], freq: str) -> Dict[str, float]:
    if freq in ("MONTHLY", "QUARTERLY") or len(dates) <= 180:
        return {d[:7] if freq == "MONTHLY" else d[:10]: round(float(v), 4) for d, v in zip(dates, vals)}
    merged = dict({d[:7]: (d[:10], round(float(v), 4)) for d, v in zip(dates[:-90], vals[:-90])}.values())
    for d, v in zip(dates[-90:], vals[-90:]):
        merged[d[:10]] = round(float(v), 4)
    return dict(sorted(merged.items()))


def _fmt_raw_sub(code: str, rv: float, ru: str) -> str:
    if code in ("5_M1", "5_M2", "5_TRY", "5_TRL"):
        return f"{'存量' if code == '5_TRY' else '余额'} {rv:.1f}{ru}"
    if code in ("1_MSR", "6_UFA"):
        return f"{'累计' if code == '6_UFA' else '当月'} {rv:.2f}{ru}"
    if code in ("4_MEI", "4_MII", "6_QYEARN", "6_IEC"):
        return f"当期 {rv:.0f}{ru}"
    if code == "8_NONAG":
        return f"总就业 {rv:.0f}{ru}"
    if code == "8_ICSA":
        return f"当周 {rv:.2f}{ru}"
    return f"定基指数 {rv:.2f}" if code in ("8_ACPI", "8_APCEX") else ""


def _fetch_all_raw_7727(cache_dir: Path) -> Dict[str, List[Tuple[str, float]]]:
    from eltdx.ex.mac_client import MacExClient, Period  # noqa: PLC0415
    hosts = discover_mac_hosts()
    ensure_mac_login_rules_shim(cache_dir, hosts=hosts)
    per_map = {"DAILY": Period.DAILY, "WEEKLY": Period.WEEKLY, "MONTHLY": Period.MONTHLY, "QUARTERLY": Period.QUARTERLY}
    needed: Dict[str, Tuple[Any, int]] = {"7_AMO": (Period.DAILY, 5), "7_BMTETF": (Period.DAILY, 5)}
    for spec in RAW_SPECS:
        needed[spec[0]] = (per_map[spec[3]], 5 if spec[3] in ("DAILY", "WEEKLY") else 1)
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        try:
            with MacExClient(timeout=10.0, hosts=[h for h, _ in hosts]) as client:
                out: Dict[str, List[Tuple[str, float]]] = {}
                for cd, (per, max_pages) in needed.items():
                    by_d, st = {}, 0
                    for _ in range(max_pages):
                        if not (chunk := client.macro_kline(cd, per, start=st, count=800)):
                            break
                        for b in chunk:
                            val, dt_obj = safe_float(getattr(b, "close", None)), getattr(b, "datetime", None)
                            d10 = dt_obj.strftime("%Y-%m-%d") if hasattr(dt_obj, "strftime") else str(dt_obj or "")[:10]
                            if d10 and val is not None and math.isfinite(val):
                                by_d[d10] = float(val)
                        st += len(chunk)
                        if len(chunk) < 700:
                            break
                    if by_d:
                        out[cd] = sorted(by_d.items())
                if len(out) >= 25:
                    return out
                raise RuntimeError(f"7727 返回有效序列不足 ({len(out)})")
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt == 0:
                ensure_mac_login_rules_shim(cache_dir, hosts=hosts, force_probe=True)
                time.sleep(0.3)
    raise RuntimeError(f"7727 宏观采集失败：{last_exc}")


def _load_benchmarks(cache_dir: Path, csi: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Dict[str, Any]], List[Tuple[str, float]]]:
    http_dir = Path(cache_dir) / "http"
    bench_defs = (("000300", "沪深300", "csi_000300_", "sh000300"), ("000922", "中证红利", "csi_000922_", "sh000922"), ("399006", "创业板指", "sz_idx_399006_", "sz399006"))
    benchmarks: Dict[str, Dict[str, Any]] = {}
    hs300_pe = [(fmt_d10(d) or str(d)[:10], float(v)) for d, v in (csi.get("000300", {}).get("pe") or []) if v and float(v) > 0] if csi else []

    def _latest_file(pfx: str) -> Optional[Any]:
        for p in (sorted(http_dir.glob(pfx + "*.json"), key=lambda x: (x.name, x.stat().st_mtime), reverse=True) if http_dir.is_dir() else ()):
            if p.stat().st_size > 10 and (doc := read_json(p)):
                return doc
        return None

    for code, name, pfx, tdx_sym in bench_defs:
        by_d: Dict[str, float] = {}
        if csi and isinstance(csi.get(code), dict):
            by_d = {fmt_d10(d) or str(d)[:10]: round(float(c), 2) for d, c in zip(csi[code].get("dates") or [], csi[code].get("closes") or []) if d and c is not None}
        if not by_d and (doc := _latest_file(pfx)):
            if "data" in doc:
                need_pe = (code == "000300" and not hs300_pe)
                for r in doc.get("data") or []:
                    if d10 := fmt_d10(r.get("tradeDate")):
                        if (cv := safe_float(r.get("close"))) is not None:
                            by_d[d10] = round(cv, 2)
                        if need_pe and (pv := safe_float(r.get("peg"))) is not None and pv > 0:
                            hs300_pe.append((d10, pv))
            elif doc.get("dates") and doc.get("closes"):
                by_d = {fmt_d10(d) or str(d)[:10]: round(float(cv), 2) for d, cv in zip(doc["dates"], doc["closes"]) if d and cv is not None}
        if code == "000300" and not by_d and (hdoc := _latest_file("hs300_eltdx_")):
            by_d = {str(d)[:10]: round(float(cv), 2) for d, cv in zip(hdoc.get("dates") or [], hdoc.get("closes") or []) if d and cv is not None}
        try:
            import eltdx  # noqa: PLC0415
            if not by_d or max(by_d) < fmt_d10(today_d8()):
                with eltdx.Client() as bc:
                    ser = bc.bars.get(tdx_sym, period="day", count=120 if by_d else 800, all_pages=not bool(by_d))
                    for b in (getattr(ser, "bars", None) or getattr(ser, "items", None) or []):
                        bt, bv = getattr(b, "time", None), safe_float(getattr(b, "close", None))
                        d10 = bt.strftime("%Y-%m-%d") if hasattr(bt, "strftime") else str(bt or "")[:10]
                        if d10 and bv is not None and bv > 0:
                            by_d[d10] = round(bv, 2)
        except Exception:  # noqa: BLE001
            pass
        if by_d:
            s_items = sorted(by_d.items())
            m_map = {d[:7]: (d, v) for d, v in s_items}
            benchmarks[code] = {"code": code, "name": name, "dates": [d for d, _ in s_items], "closes": [v for _, v in s_items], "monthly": [[d, v] for d, v in sorted(m_map.values())]}
    if not hs300_pe and (doc300 := _latest_file("csi_000300_")):
        hs300_pe = [(d10, pv) for r in (doc300.get("data") or []) if (d10 := fmt_d10(r.get("tradeDate"))) and (pv := safe_float(r.get("peg"))) is not None and pv > 0]
    hs300_pe.sort(key=lambda x: x[0])
    return benchmarks, hs300_pe


def _causal_align_diff(a_pairs: Sequence[Tuple[str, float]], b_pairs: Sequence[Tuple[str, float]], max_stale_days: int = 12, fn: Optional[Callable[[float, float], float]] = None) -> List[Tuple[str, float, float, float]]:
    if not a_pairs or not b_pairs:
        return []
    a_map, b_map = dict(a_pairs), dict(b_pairs)
    a_ds, b_ds = sorted(a_map), sorted(b_map)
    a_dt, b_dt, op = [dt.date.fromisoformat(d) for d in a_ds], [dt.date.fromisoformat(d) for d in b_ds], (fn or (lambda x, y: x - y))
    out: List[Tuple[str, float, float, float]] = []
    for d in sorted(set(a_ds) | set(b_ds)):
        cur = dt.date.fromisoformat(d)
        ia, ib = bisect.bisect_right(a_dt, cur) - 1, bisect.bisect_right(b_dt, cur) - 1
        if ia >= 0 and ib >= 0 and (cur - a_dt[ia]).days <= max_stale_days and (cur - b_dt[ib]).days <= max_stale_days:
            va, vb = a_map[a_ds[ia]], b_map[b_ds[ib]]
            out.append((d, op(va, vb), va, vb))
    return out


def build_macro_bundle(raw_map: Dict[str, List[Tuple[str, float]]], benchmarks: Dict[str, Dict[str, Any]], hs300_pe: Sequence[Tuple[str, float]], *, stale_cache: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    non_hero_inds: List[Dict[str, Any]] = []
    non_hero_series: Dict[str, Dict[str, Any]] = {}
    hero_inds: List[Dict[str, Any]] = []
    hero_series: Dict[str, Dict[str, Any]] = {}
    yoy_lookup: Dict[str, Dict[str, float]] = {}
    val_lookup: Dict[str, List[Tuple[str, float]]] = {}
    bmt_map, amo_pairs = dict(raw_map.get("7_BMTETF") or []), (raw_map.get("7_AMO") or [])
    amo_map = dict(amo_pairs)

    def _reg(dst_i: List[Dict[str, Any]], dst_s: Dict[str, Dict[str, Any]], key: str, tdx_code: str, name: str, cat: str, freq: str,
             dates: List[str], vals: List[float], raw_vals: Optional[List[float]], unit: str, raw_unit: str, threshold: Optional[float], lag_days: int, **kw: Any) -> None:
        if len(dates) < 2:
            return
        avail_dates = [compute_available_date(d, lag_days) for d in dates]
        p_ds = kw.get("p10y_dates") if kw.get("p10y_dates") is not None else dates
        p_vs = kw.get("p10y_vals") if kw.get("p10y_vals") is not None else vals
        p10y = pct_rank_10y(p_ds, p_vs)
        rnd = 3 if (unit == "%" and key in ("5_CNTY", "8_ATY", "CN_HS300_ERP", "CN_US_10Y", "9_R007")) else 2
        p_tag, lock_osc = kw.get("p10y_tag", "10Y"), bool(kw.get("lock_raw_osc"))
        card = {
            "key": key, "tdx_code": tdx_code, "name": name, "cat": cat, "freq": freq, "is_hero": bool(kw.get("is_hero")),
            "secondary": bool(kw.get("secondary")), "invert_mom": bool(kw.get("invert_mom")), "unit": unit, "raw_unit": raw_unit,
            "threshold": round(threshold, 2) if threshold is not None else None, "lag_days": lag_days, "first": dates[0], "last": dates[-1],
            "available_date": avail_dates[-1], "n": len(vals), "latest": round(vals[-1], rnd), "prev": round(vals[-2], rnd),
            "mom": round(vals[-1] - vals[-2], 3 if abs(vals[-1]) < 10 else 2), "p10y": p10y,
            "p10y_label": f"{p_tag} P{int(round(p10y))}" if p10y is not None else "10Y —", "sub_label": kw.get("sub_label", ""),
            "lock_raw_osc": lock_osc, "desc": kw.get("desc", ""), "impact": kw.get("impact", ""), "note": kw.get("note", ""),
            "series": _spark_downsample(dates, vals, freq), **(kw.get("extra_meta") or {}),
        }
        dst_i.append(card)
        dst_s[key] = {
            "key": key, "tdx_code": tdx_code, "name": name, "cat": cat, "freq": freq, "unit": unit, "raw_unit": raw_unit,
            "threshold": card["threshold"], "lag_days": lag_days, "lock_raw_osc": lock_osc, "invert_mom": bool(kw.get("invert_mom")),
            "dates": dates, "avail_dates": avail_dates, "values": [round(float(x), 4) for x in vals],
            "raw_values": [round(float(x), 4) for x in raw_vals] if raw_vals else None,
        }

    for cd, name, cat, freq, tfm, unit, raw_unit, raw_div, thr, lag, sec, inv, desc, impact, note in RAW_SPECS:
        pairs = raw_map.get(cd) or []
        base_kw = dict(secondary=sec, invert_mom=inv, desc=desc, impact=impact, note=note)
        if cd == "7_AMO_CR" and not pairs and amo_pairs:
            closes = [v for _, v in amo_pairs]
            ma_rows = [(d, v / (sum(w) / len(w)) * 100.0, v) for i, (d, v) in enumerate(amo_pairs) if i >= 59 and sum(w := closes[max(0, i - 249):i + 1]) > 0]
            if ma_rows:
                _reg(non_hero_inds, non_hero_series, cd, "7_AMO_CR/7_AMO", name, cat, freq, [r[0] for r in ma_rows], [r[1] for r in ma_rows], [r[2] for r in ma_rows],
                     unit, raw_unit, thr, lag, **{**base_kw, "sub_label": f"全A成交 {ma_rows[-1][2] / 10000.0:.2f}万亿", "note": f"7727 7_AMO_CR 暂空，由 7_AMO 全A成交额÷250日均量(%)平稳派生；{note}"})
            continue
        if not pairs:
            continue
        sp = [(d, v / raw_div) for d, v in pairs]
        val_lookup[cd] = sp
        if tfm == "MINUS100":
            ds, vs, rvs = [d for d, _ in sp], [v - 100.0 for _, v in sp], [v for _, v in sp]
            yoy_lookup[cd] = {d[:7]: val for d, val in zip(ds, vs)}
            _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, rvs, unit, raw_unit, thr, lag, **base_kw)
        elif tfm == "YOY":
            by_ym = {d[:7]: v for d, v in sp}
            brk_yms, comp_base, note_override = (), None, note
            if cd == "5_M1":
                v24 = next((by_ym[k] for k in ("2024-12", "2024-11", "2024-10") if k in by_ym), None)
                v25 = next((by_ym[k] for k in ("2025-01", "2025-02", "2025-03") if k in by_ym), None)
                if v24 and v25 and v25 / v24 > 1.35:
                    brk_yms, comp_base = ("2025-01",), (_PBOC_M1_2024_COMP_BASE if 50.0 <= v24 <= 88.0 else None)
            elif cd == "6_IEC":
                if by_ym.get("2023-05", 0) > 0 and by_ym.get("2024-04", 0) / by_ym.get("2023-05", 1) > 1.30:
                    brk_yms = ("2024-04", "2026-01") if by_ym.get("2026-03", 9e9) / max(1.0, by_ym.get("2025-11", 1)) < 0.78 else ("2024-04",)
                    note_override = "7727上游2024-04与2026-03存在统计口径跳变，已自动截断跨口径失真同比点"
            if len(yrows := compute_calendar_yoy(sp, freq=freq, break_yms=brk_yms, comparable_base=comp_base)) >= 2:
                ds, vs, rvs = [r[0] for r in yrows], [r[1] for r in yrows], [r[2] for r in yrows]
                yoy_lookup[cd] = {d[:7]: val for d, val in zip(ds, vs)}
                lock_raw = cd in ("5_M1", "5_M2", "5_TRY", "5_TRL", "8_ACPI", "8_APCEX") or is_monotonic_series(rvs)
                _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, rvs, unit, raw_unit, thr, lag,
                     **{**base_kw, "note": note_override}, sub_label=_fmt_raw_sub(cd, rvs[-1], raw_unit), lock_raw_osc=lock_raw)
        elif tfm == "MOM_DIFF":
            if len(mrows := compute_mom_diff(sp, max_gap_days=45)) >= 2:
                ds, vs, rvs = [r[0] for r in mrows], [r[1] for r in mrows], [r[2] for r in mrows]
                _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, rvs, unit, raw_unit, thr, lag,
                     **base_kw, sub_label=_fmt_raw_sub(cd, rvs[-1], raw_unit), lock_raw_osc=True)
        elif tfm == "ICSA_MA4":
            arows = compute_rolling_ma(sp, window=4)
            ds, vs, rvs = [r[0] for r in arows], [r[1] for r in arows], [r[2] for r in arows]
            _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, rvs, unit, raw_unit, thr, lag, **base_kw, sub_label=_fmt_raw_sub(cd, rvs[-1], raw_unit))
        elif tfm in ("LEVEL_P10Y_CHG", "LEVEL_P10Y_YOY"):
            ds, vs = [d for d, _ in sp], [v for _, v in sp]
            if cd == "7_BMSETF":
                c_pairs = [(ds[i], (vs[i] / vs[i - 20] - 1.0) * 100.0) for i in range(20, len(vs)) if vs[i - 20] > 0]
                bmt_v = bmt_map.get(ds[-1])
                sub = f"{f'规模 {bmt_v / 10000.0:.2f}万亿 · ' if bmt_v else ''}20D {(c_pairs[-1][1] if c_pairs else 0.0):+.1f}%"
                _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, vs, unit, raw_unit, thr, lag, **base_kw, sub_label=sub,
                     p10y_dates=[r[0] for r in c_pairs] if len(c_pairs) >= 20 else None, p10y_vals=[r[1] for r in c_pairs] if len(c_pairs) >= 20 else None,
                     p10y_tag="20D增速", lock_raw_osc=is_monotonic_series(vs))
            else:
                yrows = compute_calendar_yoy(sp, freq="DAILY")
                _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, vs, unit, raw_unit, thr, lag, **base_kw,
                     sub_label=f"同比 {yrows[-1][1]:+.1f}%" if yrows else "",
                     p10y_dates=[r[0] for r in yrows] if len(yrows) >= 30 else None, p10y_vals=[r[1] for r in yrows] if len(yrows) >= 30 else None,
                     p10y_tag="同比动量", lock_raw_osc=is_monotonic_series(vs))
        else:
            ds, vs = [d for d, _ in sp], [v for _, v in sp]
            sub = f"占全A成交 {vs[-1] / amo_map[ds[-1]] * 100.0:.1f}%" if (cd == "7_EAMO" and amo_map.get(ds[-1])) else (f"20D {(vs[-1] - vs[-21]):+.0f}亿" if (cd == "7_RZ" and len(vs) > 20 and vs[-21] > 0) else "")
            _reg(non_hero_inds, non_hero_series, cd, cd, name, cat, freq, ds, vs, vs, unit, raw_unit, thr, lag, **base_kw, sub_label=sub)

    cnty_p, aty_p = val_lookup.get("5_CNTY") or [], val_lookup.get("8_ATY") or []
    if hs300_pe and cnty_p and len(erp := _causal_align_diff(hs300_pe, cnty_p, 10, lambda pe, y10: 100.0 / pe - y10)) >= 20:
        ds, vs = [r[0] for r in erp], [r[1] for r in erp]
        cut10 = (dt.date.fromisoformat(ds[-1]) - dt.timedelta(days=3652)).isoformat()
        w10 = [v for d, v in zip(ds, vs) if d >= cut10] or vs
        med10, sd10 = statistics.median(w10), (statistics.pstdev(w10) if len(w10) >= 2 else 0.6)
        _reg(hero_inds, hero_series, "CN_HS300_ERP", "000300_PE+5_CNTY", "沪深300 ERP", "核心共振", "DAILY", ds, vs, None, "%", "%", med10, 1,
             is_hero=True, sub_label=f"PE {erp[-1][2]:.2f}x · 10Y中枢 {med10:.2f}%", desc="股权风险溢价 = 100 / 沪深300 PE_TTM - 中国10Y国债收益率",
             impact="ERP处于+1σ上方代表股债性价比极高（战略底部播种区），跌破-1σ提示权益相对债券偏贵",
             note=f"10Y中位数 {med10:.2f}%，+1σ={(med10 + sd10):.2f}%，-1σ={(med10 - sd10):.2f}%", extra_meta={"band_mid": round(med10, 3), "band_sd": round(sd10, 3)})

    for key, ctag, nm, ka, kb, dsc, imp, nt in (
        ("CN_M1_M2", "5_M1-5_M2", "M1 - M2 资金活化剪刀差", "5_M1", "5_M2", "狭义货币M1同比 - 广义货币M2同比（企业活期资金沉淀/活化指标）", "剪刀差深负收敛拐头向上代表定期存款向经营活期迁移，A股流动性弹性往往同步激活", _M1_NOTE),
        ("CN_TSF_M2", "5_TRY-5_M2", "社融 - M2 信用脉冲剪刀差", "5_TRY", "5_M2", "社融存量同比 - M2同比（实体融资需求相对货币供给的超额扩张度）", "剪刀差走阔代表实体信用扩张快于货币派生，利好顺周期与金融核心资产", "基准0%：正值代表广义信用需求强于存款派生"),
        ("CN_PPI_CPI", "2_PPI-2_CPI", "PPI - CPI 利润传导剪刀差", "2_PPI", "2_CPI", "工业品出厂价格同比 - 居民消费价格同比（上下游利润分配剪刀差）", "负值收敛利好中游制造毛利修复，正值走阔代表上游资源景气占优", "每月9–10日随国家统计局物价数据同步更新"),
    ):
        ma, mb = yoy_lookup.get(ka) or {}, yoy_lookup.get(kb) or {}
        if len(yms := sorted(set(ma) & set(mb))) >= 6:
            sd_map = {d[:7]: d for d in (non_hero_series.get(ka, {}).get("dates") or [])}
            la, lb = {"5_TRY": "社融", "5_M1": "M1", "5_M2": "M2", "2_PPI": "PPI", "2_CPI": "CPI"}.get(ka, ka), {"5_M2": "M2", "2_CPI": "CPI"}.get(kb, kb)
            _reg(hero_inds, hero_series, key, ctag, nm, "核心共振", "MONTHLY", [sd_map.get(ym, f"{ym}-28") for ym in yms], [ma[ym] - mb[ym] for ym in yms], None,
                 "%", "%", 0.0, 15, is_hero=True, sub_label=f"{la} {ma[yms[-1]]:+.1f}% · {lb} {mb[yms[-1]]:+.1f}%", desc=dsc, impact=imp, note=nt)

    if cnty_p and aty_p and len(sp_rows := _causal_align_diff(cnty_p, aty_p, 10, lambda cn, us: cn - us)) >= 20:
        _reg(hero_inds, hero_series, "CN_US_10Y", "5_CNTY-8_ATY", "中美 10Y 国债利差", "核心共振", "DAILY", [r[0] for r in sp_rows], [r[1] for r in sp_rows], None,
             "%", "%", 0.0, 1, is_hero=True, sub_label=f"中债 {sp_rows[-1][2]:.2f}% · 美债 {sp_rows[-1][3]:.2f}%",
             desc="中国10Y国债收益率 - 美国10Y国债收益率（跨国无风险利差与跨境资金定价锚）", impact="倒挂收敛（曲线上行）减轻汇率与外资流出约束，利好A股核心资产与港股流动性修复", note="按中美债市交易日因果前值对齐（零前视）")

    indicators, full_series = hero_inds + non_hero_inds, {**hero_series, **non_hero_series}
    as_of, now_s = max((ind["last"] for ind in indicators), default=None), now_str()
    return (
        {"schema": 2, "as_of": as_of, "updated": now_s, "source": MACRO_SOURCE, "stale_cache": stale_cache, "cats": [dict(c) for c in MACRO_CATS],
         "count": len(indicators), "hero_count": len(hero_inds), "indicators": indicators},
        {"schema": 1, "as_of": as_of, "updated": now_s, "source": MACRO_SOURCE, "stale_cache": stale_cache, "benchmarks": benchmarks, "series": full_series},
    )


def fetch_macro(cache_dir: Path, force: bool = False, max_age_s: float = 6 * 3600, *, csi: Optional[Dict[str, Any]] = None, out_dir: Optional[Path] = None) -> Dict[str, Any]:
    cache_root = Path(cache_dir)
    http_dir, target_out = cache_root / "http", (Path(out_dir) if out_dir is not None else cache_root.parent)
    raw_today, series_out = http_dir / f"tdx_macro7727_{today_d8()}.json", target_out / "macro_series_latest.json"
    raw_map, stale = None, False
    if not force and raw_today.is_file() and (time.time() - raw_today.stat().st_mtime < max_age_s):
        if isinstance(cached := read_json(raw_today), dict) and cached.get("raw") and len(cached["raw"]) >= 25:
            raw_map = {k: [(str(r[0])[:10], float(r[1])) for r in v] for k, v in cached["raw"].items()}
    if raw_map is None:
        try:
            raw_map = _fetch_all_raw_7727(cache_root)
            write_json_atomic(raw_today, {"fetched_at": now_str(), "raw": raw_map}, compact=True)
        except Exception as exc:  # noqa: BLE001
            stale = True
            print(f"[jzz_macro] 7727 直连异常，尝试本地缓存回退：{exc}", file=sys.stderr, flush=True)
            for old in (sorted(http_dir.glob("tdx_macro7727_*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if http_dir.is_dir() else ()):
                if (doc := read_json(old)) and isinstance(doc.get("raw"), dict) and len(doc["raw"]) >= 10:
                    raw_map = {k: [(str(r[0])[:10], float(r[1])) for r in v] for k, v in doc["raw"].items()}
                    break
    if not raw_map:
        old_latest = read_json(target_out / "daxiao_latest.json") or {}
        if isinstance(old_latest.get("macro"), dict) and old_latest["macro"].get("indicators"):
            return {**old_latest["macro"], "stale_cache": True}
        return {"schema": 2, "as_of": None, "updated": now_str(), "source": MACRO_SOURCE, "stale_cache": True, "cats": [dict(c) for c in MACRO_CATS], "count": 0, "hero_count": 0, "indicators": []}
    benchmarks, hs300_pe = _load_benchmarks(cache_root, csi=csi)
    macro_doc, series_doc = build_macro_bundle(raw_map, benchmarks, hs300_pe, stale_cache=stale)
    if target_out.exists() or out_dir is not None:
        write_json_atomic(series_out, series_doc, compact=True)
    return macro_doc


def sync_macro_outputs(out_dir: Optional[Path] = None, *, force: bool = True) -> Tuple[Dict[str, Any], Path, Path]:
    ws = default_ws()
    base_out = Path(out_dir) if out_dir is not None else (resolve_path(os.environ.get("PANEL_V2_OUT_DIR"), ws / "data/panel_v2") / "daxiao")
    (base_out / "cache").mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    macro_doc = fetch_macro(base_out / "cache", force=force, out_dir=base_out)
    latest_path = base_out / "daxiao_latest.json"
    existing = read_json(latest_path)
    if not isinstance(existing, dict) or existing.get("schema") != 1:
        existing = {"schema": 1, "plugin": "daxiao", "generated_at": now_str(), "run_date": today_d8(), "duration_s": round(time.perf_counter() - t0, 2),
                    "sources": {}, "branch1": {"as_of": today_d8(), "factors": [], "series": {"dates": [], "temp": [], "close": []}},
                    "branch2": {"as_of": today_d8(), "rows": []}, "branch3": {"as_of": today_d8(), "count": 0, "rows": []}, "branch4": {"as_of": today_d8(), "count": 0, "rows": []}}
    existing["macro"] = macro_doc
    existing.pop("macro_updated_at", None)
    if isinstance(existing.get("sources"), dict):
        existing["sources"]["macro"] = MACRO_SOURCE
    for p in (latest_path, base_out / "latest.json"):
        write_json_atomic(p, existing, compact=True)
    if (hist_today := base_out / "hist" / f"daxiao_{today_d8()}.json").is_file():
        write_json_atomic(hist_today, existing, compact=True)
    return macro_doc, latest_path, base_out / "macro_series_latest.json"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="大霄宏观 7727 免凭据极速同步器")
    ap.add_argument("--sync", action="store_true", help="独立刷新宏观序列并热更新 daxiao_latest.json + macro_series_latest.json")
    ap.add_argument("--no-cache", action="store_true", help="穿透当日缓存强制重拉 7727")
    ap.add_argument("--out", default="")
    ap.add_argument("--data-dir", default="")
    args = ap.parse_args(argv)
    ws = default_ws()
    out_dir = resolve_path(args.out, (resolve_path(args.data_dir, ws / "data") / "panel_v2/daxiao") if args.data_dir else (resolve_path(os.environ.get("PANEL_V2_OUT_DIR"), ws / "data/panel_v2") / "daxiao"))
    t0 = time.perf_counter()
    macro_doc, latest_p, series_p = sync_macro_outputs(out_dir, force=bool(args.sync or args.no_cache))
    print(f"[jzz_macro] 同步完成：{macro_doc['count']} 项指标（英雄 {macro_doc.get('hero_count', 0)} 项），最新期 {macro_doc.get('as_of')}，耗时 {time.perf_counter() - t0:.2f}s\n  -> {latest_p}\n  -> {series_p}", flush=True)
    return 0 if macro_doc.get("count", 0) > 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
