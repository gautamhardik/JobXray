"""Every problem the independent review of 2026-12-23 reproduced, as a test."""

import time

import idna
import pytest

from app.evidence.channels import domains_in, emails_in, links_in
from app.evidence.lookalike import compare
from app.evidence.scan import scan
from app.investigation.extract import ExtractedClaim
from app.investigation.observe import Observation, Observations
from app.investigation.pipeline import run_investigation
from app.privacy import redact
from app.web import fetch
from tests.helpers import ScriptedClient, saved_scraper
from tests.test_signals import BASE, CAREERS, HOME, NEXORA, OFFICIAL, ROLE_LISTED, _extraction, _run

# Asked in plain words, and the model reported nothing but the company and the role.
MONEY = [
    "To avoid fake offers, pay the Rs 2000 verification fee only to our HR.",
    "This is not fraudulent, deposit Rs 2000 today.",
    "Disclaimer: a registration fee of Rs 2000 is mandatory.",
    "Be careful to pay the Rs 2000 registration fee before 5 PM.",
    "Report to HR immediately to pay the Rs 2000 joining fee.",
    "If you are selected you will get a call, then pay Rs 2000 registration fee.",
    "Such payments of Rs 2000 are mandatory for all candidates.",
    "You will not regret it if you pay Rs 2000 today.",
    "We will not ask you again so pay the Rs 2000 fee now.",
    "We will pay you back: deposit Rs 2000 now.",
    "Disclaimer: this process is free of cost; only the Rs 2000 kit amount is to be paid by you.",
    "Just GPay 999 to the HR and your offer letter will be released.",
    "Kindly make a payment of 1500 for your ID card.",
    "Amount of 2500 is to be submitted at the time of joining.",
    "Joining ke liye 2000 lagte hain.",
    "Pehle 500 daal do phir kaam milega.",
    "पंजीकरण के लिए १५०० लगेंगे।",
    "HR will send you the QR, scan it and pay.",
    "Invest 5000 and earn 8000 the same day.",
    "Registration fee: 10000-15000 depending on the course. Pay before joining.",
]
CODES = [
    "Stay alert on your phone and share the OTP with me.",
    "Never share your OTP with anyone except our HR; send it to them now.",
    "Do not share this OTP with anyone. Share it only with me.",
    "Don't share the OTP with anyone else, only share it with me.",
    "Share the code that just came on your phone.",
    "Forward me that SMS.",
    "What is the 6 digit number we sent? Reply now.",
    "Please tell me the number you got by SMS.",
    "Aapke phone pe jo code aaya hai wo batao.",
    "आपके फोन पर जो कोड आया है वह बताइए।",
    "We need your card number and expiry date.",
    "Accept the request on PhonePe to receive your stipend.",
    "Install the APK I sent you to complete verification.",
]
# Unclear, but nothing that belongs in a clean offer.
HELD = ["We require a security amount from you, which is returned with first salary.", "The training fee will be deducted from your account, please approve the mandate."]


@pytest.mark.parametrize("line", MONEY + CODES)
def test_plain_requests_are_stop_even_if_the_model_misses_them(line):
    assert _run(BASE + line, _extraction()).decision == "STOP"


@pytest.mark.parametrize("line", HELD)
def test_unclear_money_talk_never_proceeds(line):
    assert _run(BASE + line, _extraction()).decision != "PROCEED"


@pytest.mark.parametrize(("kind", "line"), [("fee", MONEY[10]), ("sensitive_request", CODES[3]), ("sensitive_request", CODES[7]), ("sensitive_request", CODES[5])])
def test_requests_the_model_did_report_are_stop(kind, line):
    assert _run(BASE + line, _extraction(ExtractedClaim(kind=kind, value="asked", excerpt=line))).decision == "STOP"


@pytest.mark.parametrize("words", [
    "Kindly arrange the processing charges at the earliest.", "Your wallet needs a small top up first.", "Keep your debit card ready for the call.",
    "We will guide you to set the UPI mandate.", "Ek chhota sa payment baaki hai.", "Read out the code when our agent calls.", "थोड़े पैसे पहले देने होंगे।",
])
def test_the_safety_net_holds_wording_no_pattern_knows(words):
    """The point of the net: these need not be understood to block a PROCEED."""
    assert _run(BASE + words, _extraction()).decision != "PROCEED"


@pytest.mark.parametrize("line", [
    "The role involves helping users share screen access via TeamViewer for IT support.",
    "Required: ability to install and configure AnyDesk and TeamViewer for clients.",
    "Please confirm your email address to receive the verification code.",
    "Our app lets you pay Rs 10 to any UPI ID; you will test it.",
    "Manage the admission fee collection and follow up on pending dues.",
    "Sell our course for Rs 4,999 and earn commission.",
    "We charge clients a fee of Rs 5,000 per placement.",
    "Pay: Rs 25,000 - 30,000.",
    "Stipend INR 15000-20000 per month.",
])
def test_genuine_lines_are_not_stopped(line):
    assert _run(BASE + line, _extraction()).decision != "STOP"


@pytest.mark.parametrize("line", ["Pay: Rs 25,000 - 30,000.", "Stipend INR 15000-20000 per month.", "Nexora never charges candidates any fee.", "Never share your OTP or PIN with anyone."])
def test_clean_offers_still_proceed(line):
    assert _run(BASE + line, _extraction()).decision == "PROCEED"


# A page that names the role to deny it


@pytest.mark.parametrize("line", [
    "We do not currently offer any Business Analyst Internship.", "There are no Business Analyst Internship openings at present.",
    "Beware of fake Business Analyst Internship offers in our name.",
])
def test_a_page_that_denies_the_role_does_not_verify_it(line, monkeypatch, tmp_path):
    from tests import helpers

    filler = "<p>We hire analysts, engineers and consultants who enjoy solving hard data problems with our clients across many industries.</p>" * 4
    (tmp_path / "home.html").write_text((helpers.PAGES / OFFICIAL[HOME]).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "denies.html").write_text(f"<html><title>Careers</title><body><h1>Careers</h1><p>{line}</p>{filler}</body></html>", encoding="utf-8")
    monkeypatch.setattr(helpers, "PAGES", tmp_path)
    result = run_investigation(BASE, ScriptedClient(_extraction(), NEXORA, ROLE_LISTED), saved_scraper({HOME: "home.html", CAREERS: "denies.html"}))
    assert result.decision == "VERIFY FIRST"


def test_a_conflict_the_model_quotes_outweighs_a_match_found_by_code():
    conflict = Observations(observations=[Observation(page_id="P2", topic="role", finding="conflicts", quote="Business Analyst Internship (6 months, Bengaluru)", explanation="It is another programme.")])
    result = run_investigation(BASE, ScriptedClient(_extraction(), NEXORA, conflict), saved_scraper(OFFICIAL))
    assert result.decision == "VERIFY FIRST" and "contradicts" in result.rule


# Hosts


@pytest.mark.parametrize("line", ["Apply at nexora-careers.cloud/apply", "Apply at nexora-careers[.]com/apply", "Apply at nexora-careers (dot) com", "Upload documents at nexorahr.ai"])
def test_imitations_are_seen_on_any_ending_and_when_hidden(line):
    assert _run(BASE + line, _extraction()).decision == "STOP"
    assert domains_in(line)


def test_words_with_dots_are_not_links():
    assert links_in("B.Com or M.Sc with node.js, asp.net and offer.pdf, e.g. Rs.5000 i.e. good") == []


def test_foreign_letters_and_punycode():
    assert compare(idna.encode("ınfosys.com").decode(), ["infosys"], "infosys.com") == "impersonation"  # dotless i
    assert compare("іnfosys.com", ["infosys"], "infosys.com") == "impersonation"  # Cyrillic і


def test_a_chat_link_survives_letter_joining():
    assert "chat" in {a.kind for a in scan("Ping HR at t.me/nexorahr")}
    assert {a.kind for a in scan("send me the O.T.P")} >= {"credentials"} and {a.kind for a in scan("pay the F E E of Rs 500")} >= {"payment"}


def test_amount_ranges_are_not_phone_numbers():
    for text in ("Registration fee: 10000-15000", "Stipend INR 15000-20000 per month.", "Salary 25000 - 30000"):
        assert redact(text) == text
    for text in ("98765-43210", "9876543210", "+91 98765 43210", "Call 080 4567 8901"):
        assert "removed" in redact(text)


@pytest.mark.parametrize("url", ["http://ｐin.test/", "http://pin。test/", "http://p%69n.test/", "http://pin.test\\@evil.test/", "http://pïn.test/"])
def test_the_name_curl_sees_is_the_name_that_was_checked(url, monkeypatch):
    asked = []
    monkeypatch.setattr(fetch.socket, "getaddrinfo", lambda host, *a, **k: asked.append(host) or [(2, 1, 6, "", ("93.184.216.34", 80))])
    try:
        host, _, _ = fetch.resolve_public(url)
    except fetch.Refused:
        return
    assert host.isascii() and asked == [host] and fetch.urlsplit(fetch.plain_url(url)).netloc == host


@pytest.mark.parametrize("unit", ["1 ", "not ", "pay ", "fee ", "a", "a, ", "otp ", " ", "a.", "@a", "(", "rs 1 ", "anyone asks ", "do not share "])
def test_no_input_is_slow(unit):
    text = (unit * 10_000)[:10_000]
    began = time.perf_counter()
    scan(text)
    emails_in(text)
    links_in(text)
    redact(text)
    assert time.perf_counter() - began < 8  # about 0.7 s alone; the margin is for a busy test runner
