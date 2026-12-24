"""HTML to readable text, title and links, one bad link at a time."""

from urllib.parse import urljoin, urlsplit

import lxml.html
from lxml import etree

from app.web.domains import valid_url

_SKIP = {"script", "style", "noscript", "template", "svg", "head", "iframe", "object"}
_INLINE = {"a", "abbr", "b", "bdi", "cite", "code", "em", "font", "i", "mark", "q", "s", "small", "span", "strong", "sub", "sup", "time", "u"}


def tidy_url(url: str) -> str:
    """Drop the default port, so links read https://example.com/ and not https://example.com:443/."""
    parts = urlsplit(url)
    default = {"http": ":80", "https": ":443"}.get(parts.scheme, "")
    return parts._replace(netloc=parts.netloc.removesuffix(default)).geturl() if default else url


def _text(root) -> str:
    parts: list[str] = []
    # Walked with a stack, so very deep pages cannot exhaust recursion.
    stack: list[tuple[str, object]] = [("open", root)]
    while stack:
        step, node = stack.pop()
        if step == "text":
            parts.append(" ".join(str(node).split()) and f" {' '.join(str(node).split())} ")
            continue
        if step == "break":
            parts.append("\n")
            continue
        tag = node.tag if isinstance(node.tag, str) else None
        if tag is None or tag in _SKIP:
            continue
        block = tag not in _INLINE
        if block:
            parts.append("\n")
            stack.append(("break", None))
        for child in reversed(node):
            if child.tail:
                stack.append(("text", child.tail))
            stack.append(("open", child))
        if node.text:
            stack.append(("text", node.text))
    lines = (" ".join(line.split()) for line in "".join(p for p in parts if p).split("\n"))
    return "\n".join(line for line in lines if line)


def parse(html: str, url: str) -> tuple[str | None, str, list[tuple[str, str]]]:
    """(title, text, [(absolute link, its text)])."""
    if not html.strip():
        return None, "", []
    try:
        root = lxml.html.document_fromstring(html.encode("utf-8", "replace"), parser=lxml.html.HTMLParser(encoding="utf-8", huge_tree=False))
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return None, "", []
    title = root.findtext(".//title")
    links: dict[str, str] = {}
    for element in root.iter("a"):
        href = (element.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        try:
            absolute = tidy_url(urljoin(url, href))
        except ValueError:  # one malformed link must not cost the whole page
            continue
        if valid_url(absolute) and absolute not in links:
            links[absolute] = " ".join(element.text_content().split())[:120]
    return " ".join(title.split()) if title else None, _text(root), list(links.items())
