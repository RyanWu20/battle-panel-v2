# -*- coding: utf-8 -*-
"""零外部依赖的内置汉字拼音表（覆盖 U+4E00..U+9FA5 全量 20,902 字，供全局搜索离线兜底）。"""
from __future__ import annotations

import unicodedata
import zlib
from pathlib import Path
from typing import Dict, List, Optional

_CJK_START = 0x4E00
_CJK_END = 0x9FA5
_SYLLABLES = ('yi', 'ding', 'kao', 'qi', 'shang', 'xia', 'han', 'wan', 'zhang', 'san', 'ji', 'bu', 'yu', 'mian', 'gai', 'chou', 'zhuan', 'qie', 'pi', 'shi', 'qiu', 'bing', 'ye', 'cong', 'dong', 'si', 'cheng', 'diu', 'liang', 'you', 'yan', 'sang', 'gun', 'jiu', 'ge', 'ya', 'qiang', 'zhong', 'jie', 'feng', 'guan', 'chuan', 'chan', 'lin', 'zhuo', 'zhu', 'ba', 'dan', 'wei', 'jing', 'li', 'ju', 'pie', 'fu', 'nai', 'wu', 'tuo', 'me', 'zhi', 'zha', 'hu', 'fa', 'le', 'yin', 'ping', 'pang', 'qiao', 'guai', 'mie', 'xi', 'xiang', 'shu', 'dou', 'nang', 'jia', 'mao', 'mai', 'luan', 'zi', 'ru', 'xue', 'sha', 'na', 'gan', 'suo', 'cui', 'zhe', 'qian', 'gui', 'jue', 'ma', 'zheng', 'er', 'chu', 'kui', 'yun', 'sui', 'gen', 'xie', 'tou', 'wang', 'kang', 'da', 'jiao', 'hai', 'heng', 'mu', 'ting', 'qin', 'bo', 'lian', 'duo', 'ren', 'shen', 'ze', 'jin', 'pu', 'reng', 'fo', 'lun', 'cang', 'zai', 'ta', 'xian', 'hong', 'tong', 'dai', 'ling', 'chao', 'chang', 'sa', 'men', 'fan', 'yang', 'wo', 'jian', 'yao', 'fen', 'di', 'fang', 'pei', 'diao', 'dun', 'xin', 'ai', 'xiu', 'tang', 'huo', 'hui', 'che', 'xun', 'nu', 'gu', 'ni', 'ban', 'xu', 'zhou', 'qu', 'ci', 'beng', 'ga', 'dian', 'bi', 'zhao', 'zuo', 'ti', 'zhan', 'he', 'she', 'gou', 'ning', 'yong', 'wa', 'ka', 'bao', 'lao', 'bai', 'ming', 'hen', 'quan', 'tiao', 'xing', 'kan', 'lai', 'chi', 'kua', 'guang', 'mi', 'an', 'lu', 'mou', 'cha', 'gong', 'cun', 'lv', 'zhen', 'ce', 'kuai', 'chai', 'nong', 'hou', 'jiong', 'tui', 'nan', 'xiao', 'bian', 'cu', 'e', 'ku', 'jun', 'zu', 'hun', 'su', 'lia', 'pai', 'biao', 'fei', 'bei', 'zong', 'tian', 'dao', 'tan', 'chui', 'peng', 'kong', 'juan', 'luo', 'song', 'leng', 'ben', 'cai', 'zhai', 'qing', 'ying', 'ruan', 'chun', 'ruo', 'pian', 'sheng', 'huang', 'duan', 'ou', 'za', 'lou', 'sou', 'yuan', 'rong', 'jiang', 'bang', 'hao', 'shan', 'bin', 'nuo', 'can', 'lei', 'zao', 'ao', 'chuang', 'piao', 'man', 'zun', 'liao', 'tie', 'seng', 'min', 'sai', 'dang', 'xuan', 'tai', 'lan', 'meng', 'qiong', 'lie', 'kuang', 'zan', 'chen', 'teng', 'long', 'rang', 'xiong', 'chong', 'dui', 'ke', 'tu', '', 'nei', 'liu', 'shou', 'ran', 'gang', 'gua', 'kou', 'pan', 'qia', 'mei', 'zhun', 'cou', 'du', 'kai', 'deng', 'wen', 'hua', 'yue', 'bie', 'pao', 'geng', 'shua', 'cuo', 'la', 'pou', 'tuan', 'mo', 'keng', 'shao', 'gao', 'lang', 'weng', 'tao', 'nao', 'zang', 'suan', 'nian', 'shuai', 'ang', 'que', 'zui', 'rou', 'shuang', 'die', 'rui', 'po', 'mang', 'tun', 'fou', 'shun', 'guo', 'pen', 'ne', 'm', 'huai', 'pin', 'ha', 'yo', 'o', 'shuo', 'huan', 'nou', 'ken', 'a', 'chuai', 'pa', 'se', 'nie', 'wai', 'miao', 'n', 'cao', 'de', 'hei', 'ceng', 'hm', 'ca', 'chuo', 'zen', 'lo', 'nin', 'kun', 'qun', 'ri', 'lve', 'zhui', 'hang', 'sao', 'zeng', 'zhuang', 'en', 'zou', 'nv', 'nuan', 'niu', 'rao', 'niang', 'niao', 'nen', 'sun', 'kuan', 'cen', 'cuan', 'shui', 'kuo', 'te', 're', 'zei', 'den', 'zhua', 'shuan', 'zhuai', 'rua', 'zuan', 'shai', 'sen', 'run', 'chua', 'nve', 'gei', 'neng', 'fiao', 'ei', 'miu', 'eng', 'nun')
_ZLIB_PATH = Path(__file__).with_name("pinyin_fallback.zlib")
_TABLE: Optional[bytes] = None
_MEMO: Dict[str, Dict[str, str]] = {}
# 逐字查表读不出多音字的词境读音（首字母检索最常踩：银行=yh、长江=cj、重庆=cq、厦门=xm）；只收 A 股名称里高频出现的词
# 单字：A 股名称里「长」几乎都读 chang（长江/长川/步长/波长…），仅「成长/增长/生长」类读 zhang；「都」读 du（成都/首都）
_ZHANG_AFTER = frozenset("成增生滋助")
_PHRASE_PINYIN = {
    "银行": "yin hang", "行业": "hang ye", "重庆": "chong qing", "重药": "chong yao", "厦门": "xia men", "厦钨": "xia wu",
    "大参林": "da shen lin", "西藏": "xi zang", "藏格": "zang ge", "蚌埠": "beng bu", "朝阳": "chao yang",
    "招行": "zhao hang", "工行": "gong hang", "农行": "nong hang", "中行": "zhong hang", "建行": "jian hang", "交行": "jiao hang",
}


def _ensure_table() -> bytes:
    global _TABLE
    if _TABLE is None:
        _TABLE = zlib.decompress(_ZLIB_PATH.read_bytes())
    return _TABLE


def pinyin_of(name: str) -> Dict[str, str]:
    key = str(name or "")
    if (hit := _MEMO.get(key)) is not None:
        return hit
    tbl = _ensure_table()
    full: List[str] = []
    ini: List[str] = []
    chars: List[str] = []  # 与 full / ini 逐项对齐，供词境读音覆盖
    for ch in unicodedata.normalize("NFKC", key):
        if ch.isspace():
            continue
        if ch.isascii():
            low = ch.lower()
            full.append(low)
            ini.append(low)
            chars.append(ch)
        elif _CJK_START <= (cp := ord(ch)) <= _CJK_END:
            off = (cp - _CJK_START) * 2
            idx = tbl[off] | (tbl[off + 1] << 8)
            if idx < len(_SYLLABLES) and (syl := _SYLLABLES[idx]):
                full.append(syl)
                ini.append(syl[0])
                chars.append(ch)
    text = "".join(chars)
    for k, ch in enumerate(chars):
        if ch == "长":
            syl = "zhang" if (k and chars[k - 1] in _ZHANG_AFTER) else "chang"
        elif ch == "都":
            syl = "du"
        else:
            continue
        full[k], ini[k] = syl, syl[0]
    for phrase, reading in _PHRASE_PINYIN.items():
        if (at := text.find(phrase)) < 0:
            continue
        for k, syl in enumerate(reading.split()):
            full[at + k], ini[at + k] = syl, syl[0]
    res = {"f": "".join(full), "i": "".join(ini)}
    if len(_MEMO) < 16384:
        _MEMO[key] = res
    return res
