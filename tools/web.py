"""Web search and page reading without logins or API keys."""
from __future__ import annotations

import re
import urllib.parse
from html.parser import HTMLParser

import requests

import config
from tools.registry import ToolResult, tool


class _ResultsParser(HTMLParser):
    """Pulls (title, url, snippet) out of DuckDuckGo's HTML results page."""

    def __init__(self):
        super().__init__()
        self.results: list[dict] = []
        self._field = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "a" and "result__a" in cls:
            self.results.append({"title": "", "url": _real_url(a.get("href", "")), "snippet": ""})
            self._field = "title"
        elif "result__snippet" in cls and self.results:
            self._field = "snippet"

    def handle_endtag(self, tag):
        if tag in ("a", "td", "div"):
            self._field = None

    def handle_data(self, data):
        if self._field and self.results:
            self.results[-1][self._field] += data


def _real_url(href: str) -> str:
    """DuckDuckGo wraps links as //duckduckgo.com/l/?uddg=<real url>."""
    if "uddg=" in href:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        return q.get("uddg", [href])[0]
    return "https:" + href if href.startswith("//") else href


def parse_results(html: str) -> list[dict]:
    p = _ResultsParser()
    p.feed(html)
    out = []
    for r in p.results:
        url = r["url"]
        if not url.startswith("http") or "duckduckgo.com/y.js" in url:  # ads
            continue
        out.append({"title": " ".join(r["title"].split()), "url": url, "snippet": " ".join(r["snippet"].split())})
    return out


def _domain(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.removeprefix("www.")


@tool(info=True)
def web_search(query: str) -> ToolResult:
    """Search the web and get the top results (titles, short snippets, links)."""
    q = str(query).strip()
    if not q:
        return ToolResult(False, "nothing to search for")
    r = requests.post(config.WEB_SEARCH_URL, data={"q": q}, timeout=config.WEB_TIMEOUT,
                      headers={"User-Agent": config.USER_AGENT})
    r.raise_for_status()
    results = parse_results(r.text)[: config.WEB_RESULTS]
    if not results:
        return ToolResult(True, f"no results for '{q}'", [])
    lines = [f"{i}. {x['title']} ({_domain(x['url'])}): {x['snippet']} [{x['url']}]" for i, x in enumerate(results, 1)]
    return ToolResult(True, "results:\n" + "\n".join(lines), results)


class _TextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button"}
    BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "tr", "br", "div", "section", "article", "td"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def page_text(html: str) -> tuple[str, str]:
    p = _TextParser()
    p.feed(html)
    text = "".join(p.parts)
    lines = [" ".join(l.split()) for l in text.splitlines()]
    text = "\n".join(l for l in lines if len(l) > 1)
    return " ".join(p.title.split()), re.sub(r"\n{2,}", "\n", text)


def _fetch(url: str) -> requests.Response:
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise ValueError("only http(s) pages can be read")
    r = requests.get(url, timeout=config.WEB_TIMEOUT, headers={"User-Agent": config.USER_AGENT})
    r.raise_for_status()
    return r


@tool(info=True)
def read_webpage(url: str) -> ToolResult:
    """Read the main text of a web page so you can summarise it."""
    url = str(url).strip()
    if not urllib.parse.urlparse(url).scheme:
        url = "https://" + url
    r = _fetch(url)
    if "html" not in r.headers.get("Content-Type", "html"):
        return ToolResult(False, f"that page is not a web page ({r.headers.get('Content-Type')})")
    title, text = page_text(r.text)
    cut = text[: config.READ_MAX_CHARS]
    return ToolResult(True, f"page '{title}' ({_domain(url)}):\n{cut}", {"title": title, "url": url})


@tool
def open_website(site: str) -> ToolResult:
    """Open a website in the browser ("youtube.com", "https://..."; a plain name opens the top search result)."""
    s = str(site).strip()
    if not s:
        return ToolResult(False, "no website given")
    if "." in s and " " not in s:
        url = s if urllib.parse.urlparse(s).scheme in ("http", "https") else "https://" + s
    else:
        found = web_search(s)
        if not found.ok or not found.data:
            return ToolResult(False, f"couldn't find a website for '{s}'")
        url = found.data[0]["url"]
    import tools.apps
    tools.apps.launcher(url)
    return ToolResult(True, f"opened {_domain(url)}", url)
