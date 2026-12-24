# -*- coding: utf-8 -*-
"""便携快讯采集器：联网抓取全部失败时不得写占位条目、不得谎报成功。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.data_sources import build_news  # noqa: E402


def _boom(*_a, **_k):
    raise OSError("源站不可达")


def test_online_fetch_failure_writes_nothing_and_reports_failure(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(build_news, "_fetch_cls_telegraph", _boom)
    monkeypatch.setattr(build_news, "_fetch_em_kuaixun", _boom)
    ws, data = tmp_path / "ws", tmp_path / "data"
    ws.mkdir()
    res = build_news.build_news_db(ws, data, log=lambda *_: None)
    assert res["ok"] is False and "源站不可达" in res["error"]
    assert not (data / "news" / "news.db").exists()
    assert build_news.main(["--ws", str(ws), "--data-dir", str(data)]) == 2


def test_online_partial_success_still_writes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(build_news, "_fetch_cls_telegraph", _boom)
    monkeypatch.setattr(build_news, "_fetch_em_kuaixun", lambda *_a, **_k: [
        {"source": "em", "source_id": "1", "source_ts": 1797944400, "title": "测试快讯", "content": "正文", "url": "", "source_level": "B", "stocks_list": []}])
    ws, data = tmp_path / "ws", tmp_path / "data"
    ws.mkdir()
    res = build_news.build_news_db(ws, data, log=lambda *_: None)
    assert res["ok"] is True and res["inserted"] == 1
    con = sqlite3.connect(data / "news" / "news.db")
    assert con.execute("select count(*) from news_raw where title like '%本地快讯初始化%'").fetchone()[0] == 0
    con.close()
