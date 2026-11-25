"""Web reading tools: fetch a page as clean text, read the page open in the browser, open tabs."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import webbrowser
from html import unescape
from urllib.parse import quote_plus, urljoin, urlsplit

import httpx

from . import ToolContext, ToolError, tool

MAX_BYTES = 3 * 1024 * 1024
MAX_TEXT = 15_000
MAX_TABS = 6
MAX_REDIRECTS = 8
TIMEOUT = 15.0
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


# ------------------------------------------------------------------ pure helpers
def validate_url(url: str) -> str:
    """Return a cleaned http(s) URL or raise ToolError('invalid_url')."""
    url = (url or "").strip()
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ToolError("invalid_url", "Only normal web addresses (http or https) are supported.",
                        "Give a full link starting with https://")
    return url


def ip_is_blocked(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return (addr.is_loopback or addr.is_private or addr.is_link_local or addr.is_reserved
            or addr.is_multicast or addr.is_unspecified)


def check_url_syntax(url: str) -> str:
    """Validate scheme and reject literal local hosts without DNS. Returns the URL."""
    url = validate_url(url)
    host = urlsplit(url).hostname or ""
    if host.lower() == "localhost" or host.lower().endswith(".localhost"):
        raise ToolError("blocked_url", "I won't open local or private network addresses.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return url
    if ip_is_blocked(host):
        raise ToolError("blocked_url", "I won't open local or private network addresses.")
    return url


async def check_url(url: str) -> str:
    """Full check including DNS resolution of the host."""
    url = check_url_syntax(url)
    host = urlsplit(url).hostname or ""
    try:
        ipaddress.ip_address(host)
        return url
    except ValueError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except OSError:
        raise ToolError("unreachable", f"I couldn't find the site {host}.",
                        "Check the address for typos.") from None
    for info in infos:
        if ip_is_blocked(info[4][0]):
            raise ToolError("blocked_url", "I won't open local or private network addresses.")
    return url


def normalize_address(value: str) -> str:
    """Browser address-bar text -> absolute URL."""
    value = (value or "").strip()
    if not value:
        return ""
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", value):
        value = "https://" + value
    return value


def _strip_tags(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|head)\b.*?</\1>", " ", html)
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    html = re.sub(r"(?i)</(p|div|h[1-6]|li|tr)\s*>|<br\s*/?>", "\n", html)
    text = unescape(re.sub(r"<[^>]+>", " ", html))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _html_title(html: str) -> str:
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
    return re.sub(r"\s+", " ", unescape(m.group(1))).strip() if m else ""


def extract_article(html: str) -> tuple[str, str]:
    """(title, text) from HTML. Trafilatura first, crude tag-strip fallback."""
    import trafilatura

    text = None
    title = ""
    try:
        text = trafilatura.extract(html, include_comments=False, include_tables=True,
                                   favor_recall=True)
        meta = trafilatura.extract_metadata(html)
        title = (getattr(meta, "title", "") or "") if meta else ""
    except Exception:  # noqa: BLE001 - extraction must never kill the tool
        text = None
    if not text:
        text = _strip_tags(html)
    return (title or _html_title(html)).strip(), text.strip()


def _decode(body: bytes, content_type: str) -> str:
    m = re.search(r"charset=([\w-]+)", content_type, re.I)
    for enc in ([m.group(1)] if m else []) + ["utf-8", "latin-1"]:
        try:
            return body.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ fetch layer (patchable)
def _http_error(status: int) -> ToolError:
    msgs = {
        404: "That page doesn't exist.",
        410: "That page is gone.",
        401: "That page needs a login.",
        403: "The site blocked me.",
        429: "The site says I'm asking too often.",
    }
    msg = msgs.get(status) or (f"The site had a problem (error {status})." if status >= 500
                               else f"The site refused the request (error {status}).")
    return ToolError("http_error", msg)


async def _fetch(url: str) -> tuple[str, str, bytes]:
    """GET with manual redirects (each hop is SSRF-checked). -> (final_url, content_type, body)."""
    headers = {"User-Agent": USER_AGENT,
               "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
               "Accept-Language": "en-US,en;q=0.8"}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, headers=headers) as client:
            for _ in range(MAX_REDIRECTS + 1):
                await check_url(url)
                async with client.stream("GET", url) as resp:
                    if resp.is_redirect and resp.headers.get("location"):
                        url = urljoin(str(resp.url), resp.headers["location"])
                        continue
                    if resp.status_code >= 400:
                        raise _http_error(resp.status_code)
                    chunks, size = [], 0
                    async for chunk in resp.aiter_bytes():
                        chunks.append(chunk)
                        size += len(chunk)
                        if size > MAX_BYTES:
                            break
                    body = b"".join(chunks)[:MAX_BYTES]
                    return str(resp.url), resp.headers.get("content-type", ""), body
            raise ToolError("too_many_redirects", "That link redirects too many times.")
    except httpx.TimeoutException:
        raise ToolError("timeout", "The site took too long to answer.", "Try again later.") from None
    except httpx.HTTPError as e:
        raise ToolError("unreachable", f"I couldn't reach that site ({type(e).__name__}).") from None


async def _read_url(url: str) -> dict:
    url = check_url_syntax(url)
    final_url, ctype, body = await _fetch(url)
    domain = urlsplit(final_url).hostname or ""
    ct = ctype.split(";")[0].strip().lower()
    if ct == "application/pdf" or final_url.lower().split("?")[0].endswith(".pdf"):
        raise ToolError("unsupported_type", "That link is a PDF, and I can't read PDFs from the web yet.",
                        "Download it first, then read it as a document.")
    if ct and not (ct.startswith("text/") or "html" in ct or "xml" in ct or "json" in ct):
        raise ToolError("unsupported_type", f"That link is not a readable page ({ct}).")
    raw = _decode(body, ctype)
    if ct in ("text/plain", "application/json"):
        title, text = "", raw.strip()
    else:
        title, text = await asyncio.to_thread(extract_article, raw)
    if not text:
        raise ToolError("empty_page", "I couldn't find any readable text on that page.",
                        "It may need JavaScript or a login.")
    truncated = len(text) > MAX_TEXT
    return {"ok": True, "url": final_url, "title": title or domain, "site": domain,
            "text": text[:MAX_TEXT], "truncated": truncated}


def _domain_of(url: str) -> str:
    return urlsplit(url or "").hostname or "web page"


# ------------------------------------------------------------------ read_web_page
@tool("read_web_page",
      "Fetch a public web page by URL and return its main article text (title, site, text). "
      "Use to read, summarise or answer questions about a page. Cannot read PDFs, login-only or local pages.",
      {"url": {"type": "string", "description": "Full http(s) URL"}}, ["url"],
      title=lambda a: f"Reading {_domain_of(str(a.get('url', '')))}")
async def read_web_page(ctx: ToolContext, url: str) -> dict:
    return await _read_url(url)


# ------------------------------------------------------------------ read_browser_page
_BROWSER_CLASS = "Chrome_WidgetWin_1"


def _active_tab_url() -> str:
    """Blocking: find a Chromium browser window and read its address bar."""
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        root = auto.GetRootControl()
        try:
            fg = auto.GetForegroundControl()
            fg_top = fg.GetTopLevelControl() if fg else None
        except Exception:  # noqa: BLE001
            fg_top = None
        wins = [w for w in root.GetChildren()
                if w.ClassName == _BROWSER_CLASS and w.Name and re.search(r"Edge|Chrome|Brave", w.Name)]
        if fg_top is not None:  # foreground browser first
            wins.sort(key=lambda w: 0 if w.NativeWindowHandle == fg_top.NativeWindowHandle else 1)
        for w in wins:
            for kwargs in ({"Name": "Address and search bar"}, {"SubName": "Address"}, {}):
                edit = auto.EditControl(searchFromControl=w, searchDepth=12, **kwargs)
                if not edit.Exists(0.5, 0.1):
                    continue
                try:
                    value = edit.GetValuePattern().Value
                except Exception:  # noqa: BLE001
                    continue
                if value:
                    return value
    return ""


@tool("read_browser_page",
      "Read the web page currently open in the user's browser (Edge, Chrome or Brave): finds the active "
      "tab's address and returns its text like read_web_page. Use for 'read this page' / 'summarise this tab'.",
      title="Reading the open browser page")
async def read_browser_page(ctx: ToolContext) -> dict:
    try:
        value = await asyncio.to_thread(_active_tab_url)
    except Exception:  # noqa: BLE001
        value = ""
    if not value:
        raise ToolError("no_browser", "I couldn't find an open browser page.",
                        "Open the page in Edge or Chrome first.")
    return await _read_url(normalize_address(value))


# ------------------------------------------------------------------ open_tabs
@tool("open_tabs",
      f"Open several tabs at once in the default browser: direct URLs and/or web searches (max {MAX_TABS} total).",
      {"urls": {"type": "array", "items": {"type": "string"}, "description": "http(s) URLs"},
       "queries": {"type": "array", "items": {"type": "string"}, "description": "Google search queries"}},
      title=lambda a: f"Opening {len(a.get('urls') or []) + len(a.get('queries') or [])} tabs")
async def open_tabs(ctx: ToolContext, urls: list[str] | None = None,
                    queries: list[str] | None = None) -> dict:
    targets = [validate_url(u) for u in (urls or [])]
    targets += ["https://www.google.com/search?q=" + quote_plus(q.strip())
                for q in (queries or []) if q and q.strip()]
    if not targets:
        raise ToolError("nothing_to_open", "No links or searches were given.")
    if len(targets) > MAX_TABS:
        raise ToolError("too_many_tabs", f"I can open at most {MAX_TABS} tabs at once.",
                        f"Pick the {MAX_TABS} most useful ones.")
    opened = []
    for t in targets:
        if webbrowser.open_new_tab(t):
            opened.append(t)
        await ctx.pace()
    if not opened:
        raise ToolError("open_failed", "The browser didn't open.")
    return {"ok": True, "opened": opened, "count": len(opened)}
