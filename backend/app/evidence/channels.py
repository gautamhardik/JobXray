"""Recruiter emails and links, compared with the company's official domain.

Plain string checks, no model. A personal webmail address or a form or link
shortener holds back a Proceed. An address that imitates the official site is an
identity contradiction, which the rules treat as a Stop.
"""

import re
import unicodedata

from pydantic import BaseModel

from app.evidence.lookalike import compare
from app.text import clean
from app.web.domains import ATS_HOSTS, CHAT_HOSTS, HOSTING_PLATFORMS, JOB_PLATFORMS, host_of, is_public_name, on_domain, registrable

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@((?:[\w-]{1,63}\.){1,6}[a-z]{2,24})\b", re.I)
# "rahul [at] gmail [dot] com"
_HIDDEN_AT = re.compile(r"\s{0,2}[\[({]\s{0,2}(?:at|@)\s{0,2}[\])}]\s{0,2}|\s{1,2}at\s{1,2}(?=(?:gmail|yahoo|outlook|hotmail)\b)", re.I)
_HIDDEN_DOT = re.compile(r"\s{0,2}[\[({]\s{0,2}(?:dot|\.)\s{0,2}[\])}]\s{0,2}|(?<=\w)\s{1,2}dot\s{1,2}(?=(?:com|in|org|net|co)\b)", re.I)
URL = re.compile(r"\b(?:https?://|www\.)[^\s<>\"')\]]+", re.I)
# Letters of any alphabet: "nеxora.example" with a Cyrillic е is a host too, and the comparison must see it as written.
BARE_HOST = re.compile(r"(?<![\w@./-])((?:[^\W_][\w-]{0,62}\.){1,6}[^\W\d_][\w-]{1,23})(?![\w@-])(/[^\s<>\"')\]]*)?", re.I)
# "offer.zip", "node.js" and "b.com" are not websites.
_NOT_A_HOST = re.compile(r"\.(?:zip|doc|docx|pdf|md|py|js|ts|sc|ed|ba|mov)$|^(?:asp\.net|[bm]\.\w{2,4}|dot\.net|vb\.net|ado\.net)$")
WEBMAIL = (
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "ymail.com", "outlook.com", "outlook.in", "hotmail.com",
    "live.com", "rediffmail.com", "proton.me", "protonmail.com", "icloud.com", "aol.com", "zoho.com", "zohomail.com", "zohomail.in",
    "gmx.com", "mail.com", "yandex.com", "tutanota.com",
)
FORMS_AND_SHORTENERS = (
    "forms.gle", "docs.google.com", "bit.ly", "tinyurl.com", "cutt.ly", "rb.gy", "shorturl.at",
    "t.ly", "is.gd", "rebrand.ly", "jotform.com", "typeform.com", "forms.office.com", "tally.so", *HOSTING_PLATFORMS,
)


class ChannelFinding(BaseModel):
    kind: str  # "impersonation" or "caution"
    claim: str
    observation: str
    excerpt: str


def _plain(text: str, as_written: bool = False) -> str:
    """The text with hidden addresses written out: "hr [at] gmail [dot] com", "nexora-careers[.]com".
    as_written keeps look-alike letters of other alphabets as they are, so an imitation is not tidied into the real name."""
    if as_written:
        text = "".join(ch for ch in unicodedata.normalize("NFKC", text) if unicodedata.category(ch) != "Cf").casefold()
    else:
        text = clean(text)
    return _HIDDEN_DOT.sub(".", _HIDDEN_AT.sub("@", text))


def _readings(text: str) -> list[str]:
    written = _plain(text, as_written=True)
    return [written] if written.isascii() else [written, _plain(text)]


def emails_in(text: str) -> list[tuple[str, str]]:
    """[(address, domain)]"""
    return list(dict.fromkeys((m.group(0), m.group(1).lower()) for reading in _readings(text) for m in EMAIL.finditer(reading)))


def links_in(text: str) -> list[str]:
    """Every web address, with or without http://, on any real ending."""
    found = [m.group(0).rstrip(".,;:!?*_") for m in URL.finditer(text)]
    for plain in _readings(text):
        found += [m.group(0).rstrip(".,;:!?*_") for m in URL.finditer(plain)]
        for match in BARE_HOST.finditer(plain):
            if is_public_name(match.group(1)) and not _NOT_A_HOST.search(match.group(1)):
                found.append(match.group(0).rstrip(".,;:!?*_"))
    return list(dict.fromkeys(found))


def _tenant(link: str) -> str:
    """Whose page this is on a hiring platform: "nexora" in jobs.lever.co/nexora/123 or nexora.myworkdayjobs.com."""
    host, path = host_of(link) or "", re.sub(r"^[a-z]+://[^/]+", "", link if "://" in link else f"x://{link}")
    under = host.removesuffix("." + registrable(host)) if host != registrable(host) else ""
    first = next((part for part in path.split("/") if part and part not in ("j", "jobs", "o", "careers", "en", "en-us")), "")
    return re.sub(r"[^a-z0-9]", "", (first if under in ("", "jobs", "apply", "boards", "job-boards", "careers", "www") else under).lower())


def domains_in(text: str) -> set[str]:
    """Every registrable domain the message mentions. None of them may vouch for itself."""
    hosts = [host_of(link) for link in links_in(text)] + [domain for _, domain in emails_in(text)]
    return {registrable(h) for h in hosts if h}


def check_channels(
    text: str, company: str | None, official: str | None, application_links: list[str], sisters: frozenset[str] = frozenset()
) -> list[ChannelFinding]:
    from app.investigation.plan import _company_tokens

    findings: list[ChannelFinding] = []
    name = company or "the company"
    tokens = _company_tokens(company) if company else []

    def add(kind: str, claim: str, observation: str, excerpt: str) -> None:
        findings.append(ChannelFinding(kind=kind, claim=claim, observation=observation, excerpt=excerpt))

    for address, domain in emails_in(text):
        claim = f"Recruiter contact: {address}"
        if on_domain(domain, WEBMAIL):
            add("caution", claim, f"The recruiter writes from a personal email address, not {'a ' + company if company else 'a'} company address.", address)
            continue
        if not official:
            continue
        match = compare(domain, tokens, official, sisters)
        if match == "impersonation":
            add("impersonation", claim, f"{domain} imitates {name}'s official domain ({official}) but is not part of it.", address)
        elif match != "same":
            add("caution", claim, f"The recruiter's email domain ({domain}) is not {name}'s official domain ({official}).", address)

    # One entry per host. A link the model called an application link stays one, wherever else it appears.
    hosts: dict[str, tuple[str, bool]] = {}
    for link, is_application in [(link, True) for link in application_links] + [(link, False) for link in links_in(text)]:
        host = host_of(link)
        if host and "." in host and host not in hosts:
            hosts[host] = (link, is_application)
    email_domains = {domain for _, domain in emails_in(text)}
    for host, (link, is_application) in hosts.items():
        if on_domain(host, ATS_HOSTS):
            # Anyone can open an account on a hiring platform. The page counts as the company's only if it carries its name.
            tenant = _tenant(link)
            names = {"".join(tokens), *tokens, re.sub(r"[^a-z0-9]", "", (official or "").split(".")[0])} - {""}
            if tenant not in names:
                add("caution", f"Application link: {host}", f"The link goes to a page on {registrable(host)}, a hiring platform anyone can use. Check that {name}'s own careers page links to it.", link)
            continue
        if on_domain(host, CHAT_HOSTS) or on_domain(host, JOB_PLATFORMS) or (host in email_domains and not is_application):
            continue
        match = compare(host, tokens, official, sisters) if official else "unrelated"
        if match == "same":
            continue
        if match == "impersonation":
            add("impersonation", f"Link in the message: {host}", f"{host} imitates {name}'s official domain ({official}) but is not part of it.", link)
        elif on_domain(host, FORMS_AND_SHORTENERS):
            add("caution", f"Application link: {host}", f"The link goes to {host}, a form or link service anyone can use, not {name}'s own site.", link)
        elif match == "suspicious":
            add("caution", f"Link in the message: {host}", f"{host} uses {name}'s name but is not the official site ({official}).", link)
        elif official:
            what = "The application link" if is_application else "A link in the message"
            add("caution", f"{'Application link' if is_application else 'Link in the message'}: {host}", f"{what} is not on {name}'s official site ({official}).", link)
    return findings
