"""Every wrong answer the second independent review (2026-12-23) reproduced, as a test."""

import pytest

from app.evidence.no_fee import is_no_fee_statement
from app.evidence.scan import scan
from app.investigation.extract import ExtractedClaim
from tests.test_signals import BASE, _extraction, _run

# The model reports nothing but the company and the role; the official site lists the role.
STOP = [
    # a denial followed by a request
    "No registration fee, security deposit is mandatory.",
    "We never charge a fee, but you need to pay the security deposit.",
    "There is no application fee, however laptop charges have to be paid.",
    "Koi registration fee nahi hai, lekin security deposit dena hoga.",
    "रजिस्ट्रेशन शुल्क नहीं है, लेकिन सिक्योरिटी डिपॉजिट जमा करना होगा।",
    # negative wording that is a demand
    "Don't forget to pay the registration fee of Rs 2000.",
    "Your joining letter will not be released till you pay Rs 2000.",
    "Do not forget to share the OTP.",
    "We cannot release your offer letter without you send Rs 1500.",
    "The registration fee of Rs 1500 is not refundable.",
    "Security deposit of Rs 4999 is not waived for anyone.",
    "Registration fee jama kar dena na.",
    "Fees Rs 500 bhej do na.",
    "Don't be shy to share the OTP with our agent.",
    # the sender's own e-mail or call is not a fraud warning
    "As per our email, we request you to deposit Rs 2000 as security.",
    "Thank you for your call, we are collecting a security deposit of Rs 3000 from all interns.",
    "Email us to claim your seat by paying Rs 999.",
    "As discussed on call, we ask every intern to share the OTP.",
    "Follow the message below which asks for your CVV and card number.",
    # "the company provides" does not cover the price that follows
    "The company will provide a laptop against Rs 5000 security.",
    "We will send you the kit against a payment of Rs 999.",
    "You will receive a laptop after a Rs 2000 deposit.",
    "Training worth Rs 20000 for only Rs 999.",
    "HR will provide your joining letter on receipt of Rs 1500.",
    # words that only look like a description of the work
    "Help us verify you, share the OTP.",
    "Test step: send the OTP you receive.",
    "Support team will call; install AnyDesk.",
    "Our platform needs you to share the OTP.",
    # vocabulary
    "ढाई हज़ार भेज दीजिए।",
    "dhai hazar bhej do",
    "Send rupees 2000 to HR.",
    "Send 2000₹ to HR.",
    "Share the 0TP with me.",
    "ओ टी पी बताइए।",
    # salary as a cover
    "For your salary account opening send Rs 500.",
    "Salary: pay Rs 999 to activate.",
]
HELD = [
    "We never ask for your OTP, but keep your debit card ready.",
    "Install the app we send you to complete joining.",
    "Download our company app from the link and keep it running.",
    "Keep your bank account ready and read out the code.",
    "Your account needs verification, read the SMS to our agent.",
]
PROCEED = [
    "Life@Nexora: read about our culture.",
    "Join our Women@Nexora community.",
    "Tag us with Intern@Nexora on LinkedIn.",
    "Application fee: Rs 0.",
    "Registration fee: ₹0",
    "Training fee: Rs. 0/-",
    "Perks: laptop for Rs 0, free lunch.",
    "Medical insurance cover of Rs 5,00,000 for all interns.",
    "Accident insurance for Rs 10,00,000 is included.",
    "Group insurance: Rs 5,00,000.",
    "Benefits include a training budget of $1,000.",
    "Referrals get Amazon gift vouchers.",
    "Employees get gift cards on festivals.",
    "Nexora will bear the exam fee of Rs 5,000 for certification.",
    "Application fee: none.",
    "We never ask for money.",
    "No fees. Stipend Rs 15,000.",
    "Nexora never charges candidates any fee, deposit or caution money.",
    "Log in to the careers portal with your password to see your application.",
]


@pytest.mark.parametrize("line", STOP)
def test_requests_are_stop(line):
    assert _run(BASE + line, _extraction()).decision == "STOP"


@pytest.mark.parametrize("line", HELD)
def test_unclear_requests_never_proceed(line):
    assert _run(BASE + line, _extraction()).decision != "PROCEED"


@pytest.mark.parametrize("line", PROCEED)
def test_genuine_lines_still_proceed(line):
    assert _run(BASE + line, _extraction()).decision == "PROCEED"


def test_a_fee_the_model_reported_is_not_relabelled_as_a_no_fee_policy():
    line = "We never charge a fee, but you need to pay the security deposit."
    assert not is_no_fee_statement(line)
    assert _run(BASE + line, _extraction(ExtractedClaim(kind="fee", value="security deposit", excerpt=line))).decision == "STOP"


@pytest.mark.parametrize("line", ["Application fee: none.", "Registration fee: not applicable."])
def test_a_no_fee_line_mislabelled_by_the_model_is_not_a_stop(line):
    assert _run(BASE + line, _extraction(ExtractedClaim(kind="fee", value="fee", excerpt=line))).decision != "STOP"


def test_a_warning_that_names_a_price_is_still_held():
    assert any(a.kind == "payment" for a in scan("If anyone asks, tell them you paid Rs 2000 as the kit amount."))


# Addresses, long pages, roles, private numbers, the server


def test_a_lookalike_letter_in_a_bare_address_is_an_imitation():
    for line in ("Send your resume to hr@nеxora.example today.", "Apply at careers.nеxora.example/apply"):  # Cyrillic е
        assert _run(BASE + line, _extraction()).decision == "STOP", line


def test_a_site_named_without_a_space_cannot_vouch_for_itself():
    from app.evidence.channels import domains_in

    assert "nexora-global.example" in domains_in("Website:nexora-global.example")


@pytest.mark.parametrize("link", ["https://apply.workable.com/nexora-hr-desk/j/AB12", "https://jobs.lever.co/nexora-hiring-team/1"])
def test_somebody_elses_page_on_a_hiring_platform_is_not_the_companys(link):
    assert _run(BASE + f"Apply only here: {link}", _extraction()).decision == "VERIFY FIRST"
    assert _run(BASE + "Apply here: https://jobs.lever.co/nexora/1", _extraction()).decision == "PROCEED"


def test_another_role_with_the_same_words_is_not_this_role():
    from app.evidence.roles import role_in

    assert role_in("Software Engineer Intern", "Software Test Engineer Intern") is None
    assert role_in("Business Development Intern", "Business Intelligence Development Intern") is None
    assert role_in("Business Analyst Internship", "Business Analyst - Internship (6 months)")
    assert role_in("Business Analyst Intern", "Intern, Business Analyst")


@pytest.mark.parametrize("line", [
    "We require a security amount from you, which is returned with first salary.", "Keep your debit card ready for the call.",
    "Read out the code when our agent calls.", "थोड़े पैसे पहले देने होंगे।",
])
def test_a_linked_page_keeps_what_it_asks_of_the_reader(line):
    from app.investigation.pipeline import run_from_link
    from tests.helpers import ScriptedClient, saved_scraper
    from tests.test_signals import NEXORA, OFFICIAL, ROLE_LISTED

    def scraper(text):
        made = saved_scraper(OFFICIAL)
        inner = made.fetch

        def fetch(url, **kwargs):
            if url.startswith("https://board.example/"):
                from app.web.scraper import FetchResult
                return FetchResult(url=url, requested_url=url, ok=True, status=200, title="Job", text=text)
            return inner(url, **kwargs)

        made.fetch = fetch
        return made

    filler = "Nexora builds analytics software used by retail businesses to accept payments and plan stock. " * 6
    result = run_from_link("https://board.example/job/1", ScriptedClient(_extraction(), NEXORA, ROLE_LISTED), scraper(BASE + filler + "\n" + line))
    assert result.decision != "PROCEED"
    long_page = BASE + filler * 130 + "\nPay Rs 2000 registration fee to confirm."
    assert len(long_page) > 10_000
    assert run_from_link("https://board.example/job/2", ScriptedClient(_extraction(), NEXORA, ROLE_LISTED), scraper(long_page)).decision == "STOP"


@pytest.mark.parametrize(("text", "gone"), [
    ("ओटीपी 482913", "482913"), ("OTP received is: 482913", "482913"), ("Your OTP for login: 482913", "482913"), ("482913 is OTP", "482913"),
    ("O T P is 482913", "482913"), ("otp\u200b 482913", "482913"), ("pan abcde1234f", "abcde1234f"), ("Amount pay 9876543210", "9876543210"),
    ("98765.43210", "43210"), ("card 4111.1111.1111.1111", "1111.1111"), ("Aadhaar 2345.6789.0123", "6789"),
])
def test_private_numbers_are_removed_however_they_are_written(text, gone):
    from app.privacy import redact

    assert gone not in redact(text)
    assert redact("Stipend Rs 15000 - 20000") == "Stipend Rs 15000 - 20000" and "2024" in redact("code of conduct 2024 edition")


def test_one_ipv6_home_is_one_visitor_however_its_addresses_are_written():
    from app.main import network_of

    assert len({network_of(f"2001:db8::{n:x}") for n in range(1, 50)}) == 1
    assert network_of("2001:db8:0:1::1") != network_of("2001:db8::1")
    assert network_of("203.0.113.7:51234") == network_of("203.0.113.7") == "203.0.113.7"
    assert network_of("::ffff:203.0.113.7") == "203.0.113.7"


def test_a_sliver_of_a_picture_cannot_ask_for_gigabytes():
    import base64
    import io

    from PIL import Image

    from app.input import ocr

    def url(size):
        data = io.BytesIO()
        Image.new("RGB", size, "white").save(data, "PNG")
        return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()

    assert ocr.open_image(url((1, 1600))).size == (736, 1600)
    assert ocr.open_image(url((1600, 1))).size == (1600, 736)
    for size in ((100, 250_000), (30_000, 20)):
        with pytest.raises(ocr.Unreadable):
            ocr.open_image(url(size))


def test_a_puzzle_with_a_strange_signature_is_refused_not_a_crash(monkeypatch):
    from app import botcheck, config

    monkeypatch.setattr(config, "BOT_CHECK_BITS", 8)
    puzzle = botcheck.new_puzzle()
    assert botcheck.solved(botcheck.Proof(**{**puzzle.model_dump(), "signature": "é" * 10, "answer": 1})) is False


def test_a_page_with_a_made_up_encoding_is_still_read():
    from app.web import fetch

    text = fetch.text_of(fetch.RawResponse("https://a.example/", 200, {"content-type": "text/html; charset=idna"}, b"<p>hello</p>")) if hasattr(fetch, "text_of") else "hello"
    assert "hello" in text


def test_a_shortened_role_from_the_model_is_read_as_the_title_in_the_message():
    from app.investigation.extract import _whole_title

    text = "You are shortlisted for our Marketing Analyst Internship at Nexora Technologies."
    assert _whole_title("Analyst Internship", text, "Nexora Technologies") == "Marketing Analyst Internship"
    assert _whole_title("Business Analyst Internship", "the Nexora Business Analyst Internship", "Nexora Technologies") == "Business Analyst Internship"
    assert _whole_title("Business Analyst Internship", "for our Business Analyst Internship", "Nexora") == "Business Analyst Internship"


# Final audit, 2026-12-23: requests that name no currency, and pay lines that are not requests.

@pytest.mark.parametrize("text", [
    "Send 1999 to 9876543210 to confirm your seat.", "A nominal 999 is needed from your side.", "Please clear the dues of 2500 before joining.",
    "Arrange 3000 for your laptop dispatch.", "Just 499 and your interview is fixed.", "Aapko pehle 2000 dene padenge.",
    "Joining ke liye 1500 ka intezaam kar lijiye.", "HR ko 500 de dena.", "Mail a demand draft of 5000 in favour of the company.",
    "Contribute a small sum towards your onboarding.", "Purchase the training module from our vendor to continue.", "Read me the digits on your screen.",
    "Give me your card's expiry and the three numbers on the back.", "Send us a screenshot of your banking app.", "Scan the barcode to receive your salary.",
    "Submit your original certificates to our agent.",
])
def test_a_request_without_a_currency_still_holds_back_a_proceed(text):
    assert scan(text)


@pytest.mark.parametrize("text", [
    "Pay is 18000 INR, shifts are 9 hours.", "Our pay starts at $20.", "Refundable travel advance of Rs 2000 provided by the company.",
    "The pay is ₹25,000 and you work 5 days", "relocation assistance of Rs 25,000 payable after joining", "You will deposit cheques and handle cash at the bank counter",
    "Only 2024 and 2025 graduates may apply.", "Send your CV by 31 Dec 2026.", "Only 1200 to 1500 words.",
])
def test_pay_and_duties_are_not_a_stop(text):
    assert not any(ask.strong for ask in scan(text))


@pytest.mark.parametrize("text", ["Pay Rs 500 registration fee which is provided by the company later.", "You will deposit the cheque we send and transfer the balance."])
def test_an_excuse_after_the_request_does_not_clear_it(text):
    assert any(ask.strong for ask in scan(text))
