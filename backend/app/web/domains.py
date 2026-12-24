"""Host names: who owns which domain, and which hosts belong to everybody.

The registrable domain comes from the Public Suffix List (the copy shipped with
tldextract, never downloaded), so firm.in or vercel.app is a suffix, not a company.
"""

from functools import lru_cache
from urllib.parse import urlsplit

import tldextract

_extract = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True, cache_dir=None)

# Hosts where anyone can publish a page; they never count as a company's own domain.
HOSTING_PLATFORMS = (
    "wixsite.com", "blogspot.com", "wordpress.com", "github.io", "gitlab.io", "sites.google.com", "forms.gle",
    "docs.google.com", "linktr.ee", "carrd.co", "weebly.com", "notion.site", "vercel.app", "netlify.app", "web.app",
    "firebaseapp.com", "pages.dev", "onrender.com", "herokuapp.com", "webflow.io", "square.site", "myshopify.com",
    "godaddysites.com", "000webhostapp.com", "framer.website", "framer.app", "lovable.app", "replit.app", "hf.space",
)
ATS_HOSTS = (
    "greenhouse.io", "lever.co", "myworkdayjobs.com", "smartrecruiters.com",
    "ashbyhq.com", "workable.com", "icims.com", "successfactors.com", "successfactors.eu", "taleo.net",
)
# Places where real companies also post jobs; a link there is not a mismatch by itself.
JOB_PLATFORMS = (
    "linkedin.com", "lnkd.in", "naukri.com", "internshala.com", "indeed.com", "glassdoor.com", "glassdoor.co.in",
    "foundit.in", "unstop.com", "wellfound.com", "instahyre.com", "cutshort.io", "hirist.tech", *ATS_HOSTS,
)
CHAT_HOSTS = ("whatsapp.com", "wa.me", "t.me", "telegram.me", "telegram.org", "discord.gg", "discord.com", "signal.me", "signal.group")

# Genuine company sites that live on a second domain. Checked by hand; add to it only after checking.
SISTER_DOMAINS: dict[str, tuple[str, ...]] = {
    "amazon.com": ("amazon.jobs", "amazon.in", "aboutamazon.com", "aboutamazon.in"),
    "meta.com": ("metacareers.com", "facebook.com", "fb.com"),
    "flipkart.com": ("flipkartcareers.com",),
    "hcltech.com": ("hcl-software.com", "hcl.com"),
    "google.com": ("withgoogle.com", "about.google"),
}
# Where those companies list their jobs, when the homepage does not lead there.
CAREERS_SITES = {
    "amazon.com": "https://www.amazon.jobs/",
    "meta.com": "https://www.metacareers.com/jobs",
    "flipkart.com": "https://www.flipkartcareers.com/",
}

# Large employers often named in scams, so the check does not depend on an outside service being up.
KNOWN_COMPANIES = {
    "infosys": "infosys.com", "tcs": "tcs.com", "tata consultancy services": "tcs.com", "wipro": "wipro.com", "hcl": "hcltech.com",
    "hcltech": "hcltech.com", "hcl technologies": "hcltech.com", "tech mahindra": "techmahindra.com", "cognizant": "cognizant.com",
    "accenture": "accenture.com", "capgemini": "capgemini.com", "ltimindtree": "ltimindtree.com", "amazon": "amazon.com", "microsoft": "microsoft.com",
    "google": "google.com", "meta": "meta.com", "apple": "apple.com", "ibm": "ibm.com", "oracle": "oracle.com", "sap": "sap.com",
    "deloitte": "deloitte.com", "pwc": "pwc.com", "ey": "ey.com", "kpmg": "kpmg.com", "flipkart": "flipkart.com", "swiggy": "swiggy.com",
    "zomato": "zomato.com", "paytm": "paytm.com", "phonepe": "phonepe.com", "razorpay": "razorpay.com", "zoho": "zoho.com",
    "freshworks": "freshworks.com", "airtel": "airtel.in", "jio": "jio.com", "hdfc bank": "hdfcbank.com", "icici bank": "icicibank.com",
    "axis bank": "axisbank.com", "adobe": "adobe.com", "salesforce": "salesforce.com", "intel": "intel.com", "nvidia": "nvidia.com",
    "cisco": "cisco.com", "dell": "dell.com", "qualcomm": "qualcomm.com", "samsung": "samsung.com", "siemens": "siemens.com",
    "uber": "uber.com", "netflix": "netflix.com", "goldman sachs": "goldmansachs.com", "jpmorgan chase": "jpmorganchase.com",
}


def host_of(url: str) -> str:
    """The lower-case host without www., or "" when the address is not valid."""
    try:
        host = (urlsplit(url if "//" in url else f"//{url}").hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    return host.removeprefix("www.")


def valid_url(url: str) -> bool:
    """An http(s) address with a real host and port."""
    try:
        parts = urlsplit(url)
        _ = parts.port
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def on_domain(host: str, domains) -> bool:
    """host is one of domains or below it. clever.co is not on lever.co."""
    return any(host == d or host.endswith(f".{d}") for d in domains)


@lru_cache(maxsize=4096)
def registrable(host: str) -> str:
    """example.com, example.co.in, acme.firm.in, acme.vercel.app."""
    host = host.lower().strip(".").removeprefix("www.")
    found = _extract(host)
    if found.domain and found.suffix:
        return f"{found.domain}.{found.suffix}"
    return ".".join(host.split(".")[-2:])  # names outside the public list, such as nexora.example


def is_public_name(host: str) -> bool:
    """host has a name and a real public ending (or .example, used in tests and documentation)."""
    found = _extract(host.lower())
    return bool(found.domain and found.suffix) or host.lower().endswith(".example")


def label_of(host: str) -> str:
    """The name part: "infosys" for careers.infosys.com."""
    return registrable(host).split(".")[0]


def same_site(url: str, domain: str) -> bool:
    host = host_of(url)
    return bool(host) and registrable(host) == registrable(domain)


def same_company(url: str, domain: str) -> bool:
    """The official site, or a second site known to belong to the same company."""
    base = registrable(domain)
    host = host_of(url)
    return bool(host) and (registrable(host) == base or registrable(host) in SISTER_DOMAINS.get(base, ()))
