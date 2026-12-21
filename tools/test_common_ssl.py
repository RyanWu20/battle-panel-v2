# -*- coding: utf-8 -*-
"""tools/_common.ssl_context：默认校验证书，仅 PANEL_V2_INSECURE_TLS=1 时关闭；抓取脚本不得再自建不校验上下文。"""
from __future__ import annotations

import ssl
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._common import ssl_context  # noqa: E402


def test_ssl_context_verifies_by_default(monkeypatch):
    monkeypatch.delenv("PANEL_V2_INSECURE_TLS", raising=False)
    ctx = ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True


def test_ssl_context_env_switch_disables_verify(monkeypatch):
    monkeypatch.setenv("PANEL_V2_INSECURE_TLS", "1")
    ctx = ssl_context()
    assert ctx.verify_mode == ssl.CERT_NONE and ctx.check_hostname is False


def test_fetch_scripts_no_longer_build_unverified_context():
    for rel in ("tools/daxiao/jzz_macro.py", "tools/daxiao/jzz_build.py", "tools/data_sources/build_news.py", "tools/dragon_penetration_build.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "_create_unverified_context" not in text and "CERT_NONE" not in text, rel
        assert "ssl_context" in text, rel
