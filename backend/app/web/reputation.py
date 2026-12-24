"""Evidence about a company's website that the site's owner does not control.

A scammer can build a site with the right name, an About page and a careers page.
They cannot easily make Wikidata name it as the company's official website, or
make a new domain old. Both services are free and need no key. Only the company
name and the domain are sent.
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
from pydantic import BaseModel

from app.config import INDEPENDENT_CHECKS
from app.store import store
from app.web.domains import KNOWN_COMPANIES, SISTER_DOMAINS, host_of, registrable

HEADERS = {"User-Agent": "JobXray/1.0 (job offer checker)"}
WIKIDATA = "https://www.wikidata.org/w/api.php"
RDAP = "https://rdap.org/domain/"
KEEP_SECONDS = 7 * 86400
_LEGAL = re.compile(r"\b(?:pvt|private|ltd|limited|inc|incorporated|llc|llp|plc|corp|corporation|gmbh|co|hr|team|careers?|recruitment|recruiting|talent acquisition|hiring|department|staffing|india|global|international|worldwide)\b\.?", re.I)


class Vouch(BaseModel):
    """What outside sources say about a domain."""

    independent: bool = False  # an outside source names this domain as the company's
    source: str | None = None
    age_days: int | None = None
    suggestion: str | None = None  # the website an outside source gives instead

    def trusted(self, in_message: bool) -> bool:
        """Good enough to support a PROCEED."""
        if self.independent:
            return self.age_days is None or self.age_days >= 180
        return not in_message and self.age_days is not None and self.age_days >= 730


def core_name(company: str) -> str:
    return " ".join(_LEGAL.sub(" ", re.sub(r"[^\w\s&.-]", " ", company)).split()) or company


def _wikidata(http: httpx.Client, company: str) -> list[dict]:
    """[{name, site}] for the first few entries with that name."""
    for attempt in range(3):  # the search is often busy for a moment
        found = http.get(WIKIDATA, params={"action": "wbsearchentities", "search": core_name(company), "language": "en", "format": "json", "limit": 5}).json()
        if "search" in found:
            break
        time.sleep(0.7 * (attempt + 1))

    def site(entry: dict) -> dict | None:
        claims = http.get(WIKIDATA, params={"action": "wbgetclaims", "entity": entry["id"], "property": "P856", "format": "json"}).json()
        values = [c["mainsnak"].get("datavalue", {}).get("value") for c in claims.get("claims", {}).get("P856", []) if c.get("rank") != "deprecated"]
        names = [entry.get("label", ""), (entry.get("match") or {}).get("text", "")]
        return {"names": names, "sites": [registrable(host_of(v)) for v in values if v]} if any(values) else None

    with ThreadPoolExecutor(5) as pool:
        return [s for s in pool.map(site, found["search"]) if s]


def _age_days(http: httpx.Client, domain: str) -> int | None:
    response = http.get(f"{RDAP}{domain}", follow_redirects=True)
    if response.status_code != 200:
        return None
    for event in response.json().get("events", []):
        if event.get("eventAction") == "registration":
            registered = datetime.fromisoformat(event["eventDate"].replace("Z", "+00:00"))
            registered = registered if registered.tzinfo else registered.replace(tzinfo=timezone.utc)
            return max(0, (datetime.now(timezone.utc) - registered).days)
    return None


def _saved(kind: str, key: str, work):
    """A saved answer, or a new one. A lookup that fails is "no information", and is not saved."""
    saved = store.recall(kind, key)
    if saved is not None:
        return saved["value"]
    try:
        value = work()
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return None
    store.remember(kind, key, {"value": value}, KEEP_SECONDS)
    return value


def domain_age(domain: str) -> int | None:
    if not INDEPENDENT_CHECKS:
        return None
    base = registrable(domain)
    with httpx.Client(timeout=8, headers=HEADERS) as http:
        return _saved("age", base, lambda: _age_days(http, base))


def look_up(company: str, domain: str | None) -> Vouch:
    base = registrable(domain) if domain else None
    known = KNOWN_COMPANIES.get(core_name(company).casefold())
    if known:
        same = base is not None and (base == known or base in SISTER_DOMAINS.get(known, ()))
        return Vouch(independent=same, source="JobXray's checked list of large employers" if same else None, suggestion=None if same else known)
    if not INDEPENDENT_CHECKS:
        return Vouch()
    with ThreadPoolExecutor(1) as pool, httpx.Client(timeout=8, headers=HEADERS) as http:
        age_later = pool.submit(domain_age, base) if base else None
        entries = _saved("wikidata", core_name(company).casefold(), lambda: _wikidata(http, company)) or []
        age = age_later.result() if age_later else None
    if base and any(site == base or site in SISTER_DOMAINS.get(base, ()) for e in entries for site in e["sites"]):
        return Vouch(independent=True, source="Wikidata", age_days=age)
    wanted = core_name(company).casefold()
    named = next((e for e in entries if any(core_name(n).casefold() == wanted for n in e["names"])), None)
    return Vouch(age_days=age, suggestion=named["sites"][0] if named else None)
