from __future__ import annotations

import asyncio
import webbrowser

import pytest

from jorvis.errors import ToolError
from jorvis.paths import PathGuard
from jorvis.tools import ToolContext
from jorvis.tools import web


async def _noop(_msg: str) -> None:
    return None


@pytest.fixture
def ctx(tmp_path) -> ToolContext:
    return ToolContext(task_id="t", guard=PathGuard({"work": tmp_path}), confirm=None, progress=_noop)


ARTICLE = """<html><head><title>Rocket Basics - Space Blog</title></head><body>
<nav><ul><li>HomeMenuItem</li><li>AboutMenuItem</li><li>LoginMenuItem</li></ul></nav>
<article><h1>Rocket Basics</h1>
<p>Rockets work by expelling mass in one direction, which pushes the vehicle the other way. This is Newton's third law in action and it holds in vacuum.</p>
<p>Multi-stage rockets drop empty tanks along the way. Shedding that dead weight means the remaining stages accelerate much more efficiently toward orbit.</p>
<p>Engineers pick propellants by balancing specific impulse, density, cost and handling difficulty for each mission profile they plan.</p>
</article><footer>FooterCopyrightNoise 2026 all rights reserved</footer></body></html>"""


@pytest.mark.parametrize("url", ["http://127.0.0.1", "http://localhost", "http://10.0.0.5",
                                 "http://192.168.1.1", "http://[::1]", "file:///c:/x", "ftp://x",
                                 "http://169.254.1.1", "http://[::ffff:127.0.0.1]/", ""])
def test_blocked(url):
    with pytest.raises(ToolError) as e:
        web.check_url_syntax(url)
    assert e.value.code in ("blocked_url", "invalid_url")


def test_allowed():
    assert web.check_url_syntax("https://example.com") == "https://example.com"


async def test_dns_private_blocked(monkeypatch):
    async def fake(host, port, **kw):
        return [(2, 1, 6, "", ("10.1.2.3", 0))]

    loop = asyncio.get_running_loop()
    monkeypatch.setattr(loop, "getaddrinfo", fake)
    with pytest.raises(ToolError) as e:
        await web.check_url("https://sneaky.example.org")
    assert e.value.code == "blocked_url"


async def test_extraction_with_fake_fetch(ctx, monkeypatch):
    async def fake(url):
        return "https://blog.test/rockets", "text/html; charset=utf-8", ARTICLE.encode()

    monkeypatch.setattr(web, "_fetch", fake)
    r = await web.read_web_page(ctx, url="https://blog.test/rockets")
    assert r["ok"] and r["site"] == "blog.test" and not r["truncated"]
    assert "Newton" in r["text"] and "Multi-stage" in r["text"]
    assert "FooterCopyrightNoise" not in r["text"] and "LoginMenuItem" not in r["text"]
    assert "Rocket Basics" in r["title"]


async def test_truncation_and_plain_text(ctx, monkeypatch):
    async def fake(url):
        return url, "text/plain", ("word " * 10000).encode()

    monkeypatch.setattr(web, "_fetch", fake)
    r = await web.read_web_page(ctx, url="https://x.test/a.txt")
    assert r["truncated"] and len(r["text"]) == web.MAX_TEXT


async def test_pdf_unsupported(ctx, monkeypatch):
    async def fake(url):
        return url, "application/pdf", b"%PDF"

    monkeypatch.setattr(web, "_fetch", fake)
    with pytest.raises(ToolError) as e:
        await web.read_web_page(ctx, url="https://x.test/a")
    assert e.value.code == "unsupported_type"


def test_http_error_words():
    assert "doesn't exist" in web._http_error(404).message
    assert "blocked" in web._http_error(403).message


def test_fallback_strip():
    _t, text = web.extract_article("<html><title>T</title><body><div>hi <b>there</b></div></body></html>")
    assert "hi there" in text.replace("\n", " ")


def test_normalize_address():
    assert web.normalize_address("example.com/a") == "https://example.com/a"
    assert web.normalize_address(" http://a.b ") == "http://a.b"
    assert web.normalize_address("") == ""


async def test_open_tabs(ctx, monkeypatch):
    calls = []
    monkeypatch.setattr(webbrowser, "open_new_tab", lambda u: calls.append(u) or True)
    r = await web.open_tabs(ctx, urls=["https://a.com"], queries=["best pizza"])
    assert calls == ["https://a.com", "https://www.google.com/search?q=best+pizza"]
    assert r["count"] == 2
    with pytest.raises(ToolError):
        await web.open_tabs(ctx, urls=["file:///c:/x"])
    with pytest.raises(ToolError):
        await web.open_tabs(ctx, queries=[f"q{i}" for i in range(7)])
    with pytest.raises(ToolError):
        await web.open_tabs(ctx)


def test_registered():
    from jorvis.tools import REGISTRY

    assert {"read_web_page", "read_browser_page", "open_tabs"} <= set(REGISTRY)


async def test_real_network(ctx):
    try:
        r = await web.read_web_page(ctx, url="https://example.com")
    except ToolError as e:
        if e.code in ("unreachable", "timeout"):
            pytest.skip("no network")
        raise
    assert "Example" in r["title"]
