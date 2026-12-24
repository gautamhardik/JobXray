"""The only place that opens a connection to a web page.

Safety, in order: the address must be http(s) on port 80 or 443; the host is
looked up once and every answer must be a public address; the connection is then
made to that exact address, so the name cannot be pointed somewhere else between
the check and the request. The body is read in pieces and cut off at a size limit
counted after decompression.
"""

import ipaddress
import re
import socket
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import idna

from app.web.domains import valid_url

TIMEOUT_SECONDS = 10.0
MAX_PAGE_BYTES = 3_000_000
MAX_JSON_BYTES = 6_000_000
ALLOWED_PORTS = (80, 443)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # an IPv4 address written as IPv6; judged by the address inside
_NOT_PUBLIC = [ipaddress.ip_network(n) for n in ("64:ff9b:1::/48", "2002::/16", "2001::/32", "::/96", "::ffff:0:0:0/96", "fec0::/10", "5f00::/16")]
PRIVATE = "That address points to a private or internal network, so JobXray will not fetch it."


class Refused(Exception):
    """The address may not be fetched. The message is safe to show."""


class TooLarge(Exception):
    """The body went over the size limit."""


@dataclass
class RawResponse:
    url: str
    status: int
    headers: dict[str, str] = field(default_factory=dict)  # lower-case names
    body: bytes = b""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.version == 6 and ip in _NAT64:
        ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    if ip.version == 6 and any(ip in n for n in _NOT_PUBLIC):
        return False
    return ip.is_global and not ip.is_multicast


def plain_url(url: str) -> str:
    """The address with its host in the one plain form that the lookup, the pin and curl all use.
    Otherwise curl tidies the name itself ("ｐin.test" becomes "pin.test"), misses the pin, and looks it up again."""
    if not valid_url(url):
        raise Refused("Only valid http and https links can be checked.")
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" not in host:
        try:
            host = host if host.isascii() else idna.encode(host, uts46=True).decode()
        except (idna.IDNAError, UnicodeError):
            raise Refused("Only valid http and https links can be checked.") from None
        host = host.lower().rstrip(".")
        if not re.fullmatch(r"[a-z0-9_](?:[a-z0-9_.-]*[a-z0-9])?", host):
            raise Refused("Only valid http and https links can be checked.")
    netloc = (f"[{host}]" if ":" in host else host) + (f":{parts.port}" if parts.port else "")
    return parts._replace(netloc=netloc).geturl()


def resolve_public(url: str, ports: Iterable[int] = ALLOWED_PORTS) -> tuple[str, int, str]:
    """(host, port, address to connect to), or Refused."""
    parts = urlsplit(plain_url(url))
    host, port = parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
    try:
        found = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise Refused("The site's address could not be found.") from None
    if not found or not all(_is_public(a) for a in found):
        raise Refused(PRIVATE)
    if port not in ports:
        raise Refused("That link uses an unusual port, so JobXray will not fetch it.")
    return host, port, next((a for a in found if ":" not in a), found[0])


def is_public_url(url: str) -> tuple[bool, str]:
    try:
        resolve_public(url)
    except Refused as refused:
        return False, str(refused)
    return True, ""


def request(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    max_bytes: int = MAX_PAGE_BYTES,
    timeout: float = TIMEOUT_SECONDS,
) -> RawResponse:
    """One request, no redirects followed. Raises Refused, TooLarge, or a curl_cffi error."""
    from curl_cffi import CurlOpt, requests

    url = plain_url(url)
    host, port, address = resolve_public(url)
    pinned = f"[{address}]" if ":" in address else address
    end = time.monotonic() + timeout
    # A browser-compatible handshake, because many company sites refuse anything else. No made-up referrer.
    pin = {CurlOpt.RESOLVE: [f"{host}:{port}:{pinned}"]}
    with requests.Session(impersonate="chrome", trust_env=False, curl_options=pin) as session:
        with session.stream(
            method, url, headers=headers, data=data, timeout=timeout, allow_redirects=False
        ) as response:
            if response.primary_ip and ipaddress.ip_address(response.primary_ip) != ipaddress.ip_address(address):
                raise Refused(PRIVATE)  # second lock: the connection went somewhere that was not checked
            body = bytearray()
            for chunk in response.iter_content():
                body += chunk
                if len(body) > max_bytes:
                    raise TooLarge(url)
                if time.monotonic() > end:
                    raise TimeoutError(url)
            return RawResponse(url, response.status_code, {k.lower(): v for k, v in response.headers.items() if v is not None}, bytes(body))


def decode(response: RawResponse) -> str:
    named = re.search(r"charset=[\"']?([\w-]+)", response.headers.get("content-type", ""), re.I) or re.search(
        rb"<meta[^>]+charset=[\"']?([\w-]+)", response.body[:4096], re.I
    )
    encoding = named.group(1) if named else "utf-8"
    try:
        return response.body.decode(encoding.decode() if isinstance(encoding, bytes) else encoding, errors="replace")
    except (LookupError, UnicodeError, ValueError):  # "charset=idna" and other names that are not text encodings
        return response.body.decode("utf-8", errors="replace")


# robots.txt: honoured for every page JobXray finds by itself. A link the person pastes is their own request.
_robots: dict[str, tuple[float, RobotFileParser | None]] = {}
_robots_lock = threading.Lock()


def robots_allow(url: str) -> bool:
    parts = urlsplit(url)
    site = f"{parts.scheme}://{parts.netloc}"
    with _robots_lock:
        saved = _robots.get(site)
    if saved is None or time.monotonic() - saved[0] > 3600:
        rules: RobotFileParser | None = None
        try:
            response = request(f"{site}/robots.txt", max_bytes=500_000, timeout=6)
            if response.status == 200 and b"<html" not in response.body[:500].lower():
                rules = RobotFileParser()
                rules.parse(decode(response).splitlines())
        except Exception:  # no readable robots.txt means no rules
            rules = None
        saved = (time.monotonic(), rules)
        with _robots_lock:
            if len(_robots) > 500:
                _robots.clear()
            _robots[site] = saved
    return saved[1] is None or saved[1].can_fetch("JobXray", url)
