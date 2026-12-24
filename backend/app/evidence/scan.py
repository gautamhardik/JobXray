"""What the message asks for, read by code straight from the text.

The model can miss a fee, or be talked into missing it. This scan does not depend
on the model: it looks for requests to pay, hand over a secret, do paid "tasks",
send identity documents, or move to a chat app, in English, Hinglish and Hindi.

Each sentence is split into clauses, so "no hidden charges, only a refundable
deposit of Rs 4,999" is read as two statements and the reassuring one does not
cancel the request. A sentence that warns people about fraud is not a request.
"""

import re
from typing import Literal

from pydantic import BaseModel

from app.text import clean, join_spaced_letters

Kind = Literal["payment", "credentials", "task_scheme", "documents", "chat", "no_interview"]


class Ask(BaseModel):
    kind: Kind
    strong: bool  # strong: enough for a STOP. Otherwise it only holds back a PROCEED.
    excerpt: str


# Sentences. "Rs. 500" and "No. 4" are not sentence ends.
_SENTENCE = re.compile(r"(?<!\brs\.)(?<!\bno\.)(?<!\bmr\.)(?<!\bms\.)(?<=[.!?।])\s+|\n+", re.I)
_CLAUSE = re.compile(r",(?!\d)|[;!?।]|(?<!\brs)\.\s|\s-\s(?!\s*(?:[₹$€£\d]|rs\b|inr\b|usd\b))|\b(?:but|however|although|though|lekin|magar)\b|\b(?:after|once|until|unless) you\b|लेकिन|मगर")

_NUM_WORD = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|fifty|ek|do|teen|char|paanch|panch|chhe|saat|aath|nau|das|gyarah|barah|pandrah|bees|pachees|tees|chalis|pachas|sixty|seventy|eighty|ninety|eleven|eighteen|dhai|dedh|sava|adha|ढाई|डेढ़|सवा|आधा|एक|दो|तीन|चार|पांच|पाँच|छह|सात|आठ|नौ|दस|पंद्रह|पन्द्रह|बीस|पच्चीस|तीस|पचास)"
_AMOUNT = (
    r"(?:(?:₹|rs\.?|inr|रु\.?|\$|usd|usdt|€|£|rupees?|rupaye)\s?\d[\d,]*(?:\.\d+)?\s?k?"
    r"|\d[\d,]*(?:\.\d+)?\s?(?:/-|₹|rupees?|rupaye|rupay|rs\b|inr\b|usdt\b|usd\b|dollars?|k\b|रुपये|रुपए|रुपया|रु|हजार|हज़ार)"
    rf"|{_NUM_WORD}[ -](?:{_NUM_WORD}[ -])?(?:hundred|thousand|hazaar|hazar|hajar|sau|lakh|हजार|हज़ार|सौ|लाख)(?:[ \w-]{{0,30}}(?:rupees|rupaye|rs|only)| ?रुपये| ?रुपए)?)"
)
_CASH = r"(?:(?:₹|rs\.?|inr|रु\.?|\$|usd|usdt|€|£|rupees?|rupaye)\s?\d[\d,]*(?:\.\d+)?\s?k?|\d[\d,]*\s?(?:/-|₹|rupees?\b|rupaye\b|rs\b|रुपये|रुपए))"
_PLAIN_NUMBER = r"\d{3,6}\b(?!\s*(?:days?|hours?|words?|people|students|candidates|km|min|seats|positions|openings))"
_PERIOD = r"(?:per|/|a|every|each|p\.?)\s*(?:month|mo|annum|year|yr|week|day|hour|hr|m|a|task|like|video|review|rating|page|form|article|project|person)\b"
_SALARY_WORD = r"(?:stipend|salary|ctc|compensation|package|bonus|allowance|earn(?:ings?)?|income|wages?|remuneration|incentives?|commission|pay ?out|base pay|pay (?:range|scale|rate|band|grade)|reimburs\w+|scholarship|(?:relocation |travel |housing )?assistance|(?:the|our|starting) pay|pay (?:is|starts|will be|would be|ranges)|vetan|kamai|kama\w*|वेतन|सैलरी|स्टाइपेंड|कमा\w*)"
_SALARY = re.compile(
    rf"{_SALARY_WORD}(?:(?!\b(?:pay|send|deposit|transfer|opening|bhej\w*|jama)\b)[^,;]){{0,30}}?{_AMOUNT}(?:\s*(?:-|to|se)\s*{_AMOUNT})?"
    rf"|{_AMOUNT}(?:\s*(?:-|to|se)\s*(?:{_AMOUNT}|\d[\d,]*))?\s*(?:{_PERIOD}|pm\b|pa\b|p\.m\.?|p\.a\.?|lpa\b|lakhs?|monthly|daily|weekly|annually|{_SALARY_WORD}|milega|milegi|milenge|मिले\w*)"
    rf"|^\W*pay\s*[:\-]\s*(?:{_AMOUNT}|\d[\d,]*)?(?:\s*(?:-|to)\s*(?:{_AMOUNT}|\d[\d,]*))?"
)

_FEE_TYPE = (
    r"(?:registration|application|processing|training|certificat\w+|onboarding|verification|screening|security|refundable|caution|joining|"
    r"enrol\w*|admission|course|program(?:me)?|kit|document\w*|background|gate ?pass|visa|equipment|laptop|device|uniform|id card|insurance|offer letter|"
    r"slot|seat|booking|reservation|interview|exam|test|token|advance|placement|consultancy|service|medical|courier|handling|shipping|packing|activation|unlock\w*|refund)"
)
_FEE = rf"(?:{_FEE_TYPE}\s+(?:\w+\s+){{0,2}}?(?:fees?|charges?|deposit|payment|amount|money|cost)|(?<!direct )deposit|fees?|charges|caution money|token money|advance payment)"
_TYPED_FEE = rf"(?:{_FEE_TYPE}\s+(?:\w+\s+){{0,2}}?(?:fees?|charges?|deposit|payment|amount|money)|caution money|token money)"
_NEEDED = r"(?:required|mandatory|compulsory|must|payable|to be paid|needs? to be|has to be|have to be|applicable|due|zaroori|zaruri|jaruri|अनिवार्य|ज़रूरी|जरूरी)"
_PAY_VERB = r"(?:pay|paying|deposit|depositing|remit|top[- ]?up|recharge|buy|purchase|invest|contribute|shell out|arrange|fund|load)"
_SEND_VERB = r"(?:send|transfer|wire|submit|forward|give|return)"
_SEND_GAP = r"\s+(?:(?:me|us|the|a|an|your|of|just|only|back|remaining|balance|total|rest|over|exactly|this|that|first)\s+){0,4}"
_METHOD = r"(?:upi|gpay|google pay|phonepe|phone pe|paytm|zelle|venmo|cash ?app|western union|moneygram|gift ?cards?|usdt|bitcoin|btc|trc20|crypto|qr(?: code)?|bank transfer|neft|imps)"
# name@bank with no dot after it is a UPI payment address; an e-mail address always has the dot.
_UPI_BANK = (
    r"(?:ok[a-z]+|ybl|ibl|axl|apl|[a-z]*upi|paytm|pt[a-z]+|wa[a-z]+|yapl|fbl|airtel|freecharge|ikwik|jio|slice|[a-z]*bank|sbi|icici|hdfc[a-z]*|kotak|pnb|boi|cnrb|indus|federal|rbl|dbs|barodampay|mahb|"
    r"naviaxis|jupiteraxis|tapicici|abfspay|pingpay|timecosmos|superyes|yes[a-z]*|axis[a-z]*|idfc[a-z]*|uboi|csbpay|equitas|kvb|pockets|imobile|payzapp|bharatpe|bpaxis|nsdl|mobikwik|amazonpay|gpay|phonepe)"
)
_ANY_HANDLE = r"(?<![\w.@/])[\w.\-]{2,}@[a-z]{2,}(?![\w-]*\.[a-z])\b(?![\w-])"
_HANDLE = re.compile(rf"(?<![\w.@/])[\w.\-]{{2,}}@{_UPI_BANK}(?![\w-]*\.[a-z])\b(?![\w-])|(?=.*\b(?:pay|paid|send|transfer|deposit|upi|gpay|phonepe|paytm|bhej\w*|jama|amount|fees?)\b).*?{_ANY_HANDLE}|(?:भेज|जमा|भुगतान).*?{_ANY_HANDLE}|{_ANY_HANDLE}.*?(?:भेज|जमा|भुगतान)", re.S)

_PAY_REQUESTS = (
    rf"(?<!base )(?<!hourly )(?<!gross )(?<!net )(?<!starting )(?<!monthly )(?<!competitive )(?<!direct )\b{_PAY_VERB}\b[^,;]{{0,60}}?{_AMOUNT}",
    rf"\b(?:pay|deposit|recharge|top[- ]?up)\s+(?:only\s+|just\s+)?{_PLAIN_NUMBER}",
    rf"\b{_SEND_VERB}{_SEND_GAP}{_AMOUNT}",
    rf"{_FEE}[^,;]{{0,40}}?{_AMOUNT}",
    rf"{_AMOUNT}[^,;]{{0,30}}?{_FEE}",
    rf"{_AMOUNT}[^,;]{{0,30}}?\b(?:to be paid|payable|must be paid|refundable|via {_METHOD}|by {_METHOD}|on (?:gpay|phonepe|paytm)|through {_METHOD})\b",
    rf"{_AMOUNT}[^,;]{{0,40}}?(?:\b(?:bhej\w*|jama|dena|dijiye|dedo|de do|bharna|bharo|bhar do|bharein|karna hoga|karo|kar do|kar dena|kar dijiye|kardo|karein|kijiye|lagega|lagegi|lagenge|transfer|pay)\b|भेज|जमा|भुगतान|भर|चुका|ट्रांसफर|देना|देने|लगेग|दें|अग्रिम)",
    rf"{_FEE_TYPE}\s*(?:=|:|-|of|is|for|just|only|ka|ke|ki)?\s*(?:just|only)?\s*{_CASH}",
    rf"\b(?:kit|uniform|id card|material|laptop)\b[^,;]{{0,30}}?[=:]\s*{_AMOUNT}",
    rf"\b(?:one[- ]?time|refundable)\b[^,;]{{0,40}}?{_AMOUNT}|{_AMOUNT}[^,;]{{0,25}}?\b(?:one[- ]?time|refundable)\b",
    rf"\b(?:block|book|reserve|confirm|secure|hold|lock|unlock|activate|claim|release)\b[^,;]{{0,40}}?\b(?:with|for|at|by|paying)\s+(?:just\s+|only\s+)?{_CASH}",
    rf"\b(?:needs?|requires?)\b[^,;]{{0,40}}?{_CASH}",
    rf"\b\d[\d,]{{2,6}}\s*(?:ka|ki|ke|rs|rupees)?\s*(?:recharge|advance|{_TYPED_FEE}|deposit|fees?)\b",
    r"(?<![₹\d,.])\b\d[\d,]{2,6}\s*(?:rs |rupees |rupaye )?(?:lagenge|lagega|lagegi|dene honge|dena hoga|dene hai|bhej\w*|jama|gpay|phonepe|paytm)\b",
    r"\b\d{1,3},\d{3}\b[^,;]{0,25}?\b(?:mandatory|compulsory|payable|penalty|fine)\b|\b\d[\d,]{2,6}\s*(?:rs|rupees|rupaye)?\s*(?:ki |ka )?(?:penalty|fine)\b",
    r"\b\d{1,3},\d{3}\b[^,;]{0,40}?\b(?:transfer|bhej\w*|jama|bhar\w*)\b(?! (?:rahi|raha|rahe))",
    r"\b(?:gpay|phonepe|paytm|pay|invest|daal do|deposit)\s+(?:just |only |of )?\d{3,6}\b(?!\s*(?:days?|hours?|words?|people|students|candidates|min|seats|users|merchants))",
    r"\b(?:make|do|complete) (?:a |the |your )?payment of\b",
    rf"\b(?:against|on receipt of|for only|for just|at only|at just|(?:up)?on payment of)\s+(?:a |an |the )?(?:\w+\s+){{0,2}}?{_CASH}",
    r"\b\d[\d,]{2,6}\b[^,;]{0,25}?\b(?:to be (?:paid|submitted|deposited|transferred)|must be (?:paid|submitted|deposited)|daal do|daal dijiye|lagte|lagta|lagti|lagenge|lagega)\b|(?<!\d)\d[\d,]{2,6}\s*(?:रुपये |रुपए )?(?:लगेंगे|लगेगा|लगते|भेजें|जमा)",
    r"\bscan (?:it|this|the (?:code|qr))\b[^,;]{0,20}?\bpay\b",
    rf"\bpayments? of {_AMOUNT}",
    rf"{_TYPED_FEE}\s*(?:=|:|is|of)?\s*\d{{3,6}}\b",
    r"\bpayable (?:upfront|up front|in advance|before|now|today|immediately)\b",
    r"\bkeep \d+ ?%|\b(?:transfer|forward|send|wire) the (?:rest|balance|remaining|remainder)\b",
    r"\b(?:top[- ]?up|recharge|deposit|send|transfer|fund|load|add)\b[^,;]{0,60}?\b(?:usdt|crypto|bitcoin|btc|trc20)\b|\b(?:usdt|crypto|bitcoin|btc|trc20)\b[^,;]{0,20}?\b(?:top[- ]?up|recharge|deposit|bhej\w*|transfer)\b",
    rf"\b(?:costs?|priced at|charges? (?:is|are|of))\b[^,;]{{0,20}}?{_AMOUNT}[^,;]{{0,30}}?\b(?:paid|before|payable|upfront|advance)\b",
    rf"\b(?:kit|material|training|course|certificat\w+|uniform|laptop|insurance|gate ?pass|id card|slot|seat)\b[^,;]{{0,25}}?\b(?:costs?|for|at|of|is|ke liye|ka|ki)\b\s*(?:only\s+|just\s+)?{_AMOUNT}",
)
_STRONG_PAY = [re.compile(p) for p in _PAY_REQUESTS] + [
    re.compile(rf"\b(?:{_PAY_VERB}|{_SEND_VERB}|clear|complete|make)\b[^,;]{{0,30}}?{_TYPED_FEE}"),
    re.compile(rf"{_TYPED_FEE}[^,;]{{0,40}}?\b{_NEEDED}"),
    re.compile(rf"{_TYPED_FEE}[^,;]{{0,40}}?(?:\b(?:bhej\w*|jama|dena|deni|dijiye|bharna|bharni|bharo|karna hoga|kar do|karein|lagegi|lagega)\b|जमा|भुगतान|देना|देनी|भेज|भर)"),
    re.compile(r"\b(?:buy|purchase|send)\b[^,;]{0,40}\bgift ?(?:cards?|vouchers?)\b|\bget\b[^,;]{0,40}\bgift ?(?:cards?|vouchers?)\b[^.;]{0,60}\b(?:send|share|codes?|scratch|photo|picture)\b"),
    # Fake cheque: bank it, then pass the money on.
    re.compile(r"\b(?:deposit|cash|encash|bank)\s+(?:\w+\s+){0,4}?(?:checks?|cheques?|draft|e-?check)\b|\b(?:check|cheque)\b[^,;]{0,60}?\b(?:deposit it|send the (?:rest|balance|remaining)|forward the)\b"),
    re.compile(r"\b(?:accept|approve|complete)\b[^,;]{0,30}?\b(?:collect|payment|upi|money) request\b"),
    re.compile(rf"\bscan\b[^,;]{{0,40}}?\bqr\b[^,;]{{0,50}}?(?:{_AMOUNT}|\b(?:pay|payment|fees?|charges?|deposit)\b)|\b(?:pay|payment|fees?|charges?)\b[^,;]{{0,50}}?\bqr\b"),
    re.compile(rf"{_AMOUNT}[^,;]{{0,30}}?\b(?:first|upfront|up front|in advance|today|now|abhi|pehle|before joining|to (?:start|begin|join|confirm|proceed|unlock|activate|release))\b"),
    re.compile(r"(?:शुल्क|फीस|फ़ीस|पैसे|राशि|डिपॉजिट|डिपॉज़िट)[^,;]{0,40}?(?:भेज|जमा|भुगतान|भर|चुका|ट्रांसफर|देना हो|देनी हो|अनिवार्य)"),
]
# A bare number next to an ask. Weak: it holds back a PROCEED and never makes a STOP by itself.
_BARE = (
    r"(?<![\d,.:/@#-])\d{3,5}\b(?![\d,.:/-]|\s*(?:days?|hours?|hrs?|words?|people|students|candidates|km|min\w*|seats|positions|openings|users|merchants|"
    r"employees|am\b|pm\b|%|years?|months?|weeks?|batch|graduates?|grads?|pass\w*|(?:and|or|to)\s+\d{1,5}\b|characters?|lines?|pages?|questions?))"
)
_WEAK_PAY = [
    re.compile(rf"\b(?:send|arrange|just|only|nominal|sirf|bas|dues of|draft of)(?:\s+(?:me|us|the|a|an|only|just|about|around))*\s+{_BARE}"),
    re.compile(rf"{_BARE}\s+(?:rs |rupaye )?(?:dene|dena|de dena|de do|dedo|ka inte?za+m|ka intaza+m|(?:is|are) needed|from your side)\b"),
    re.compile(rf"\b(?:pay|deposit|transfer|send)\b[^,;]{{0,30}}?\b(?:money|fees?|payment|amount|paise|paisa|{_METHOD})\b"),
    re.compile(rf"\b(?:fees?|deposit|payment|paise|paisa)\b[^,;]{{0,30}}?\b(?:{_NEEDED}|bhej\w*|jama|dena|deni|karna hoga|kar do|lagegi|lagega)\b"),
]

# A denial covers the rest of its clause, up to a word that turns it round ("just", "only", "so", "if").
_TURN = r"(?:(?!\b(?:just|only|except|excluding|instead|so|if|unless|then|because|apart from|other than|till|until|without|before you|after you|once you|sirf|bas)\b|[:]|सिर्फ|केवल|बस).)*"
_IDIOMS = re.compile(
    r"\b(?:don'?t|do not|dont|no need to|need not) (?:worry|delay|miss|wait|be late|panic|hesitate|ignore|tell anyone)\b|\b(?:don'?t|do not|dont|never) (?:forget|fail|be shy|be afraid|skip|think twice)\b(?: to\b)?|\bnot (?:refundable|waived|returnable|adjustable|transferable)\b|\bif you (?:do not|don'?t|fail to|cannot|can'?t)\b"
    r"|\b(?:this is |it is |it's |its )?(?:not a|no|100% not) (?:scam|fraud|fake)\b|\bnon-?refundable\b|\bnot (?:optional|negotiable|only)\b|\bnothing to worry\b"
    r"|\b(?:tension|chinta|fikar) (?:mat|na) \w+\b|\b(?:late|der|miss|delay) mat \w+\b|\bkisi (?:aur )?ko (?:bhi )?(?:mat|na) \w+\b"
)
_DENIALS = re.compile(
    r"\b(?:never|not|don'?t|dont|doesn'?t|won'?t|cannot|can'?t|neither)\b(?:\s+(?!(?:if|so|only|just|except|unless|then|because|till|until|without|before|after|once|when)\b)[\w']+){0,6}?\s+"
    r"(?:pay|paid|charg\w*|ask\w*|collect\w*|requir\w*|request\w*|demand\w*|deposit\w*|transfer\w*|send\w*|need\w*|accept\w*|tak\w+|seek\w*|share|shar\w+|give|provide|disclose|reveal|install|have|solicit\w*|levy|recruit\w*|hir\w+|contact\w*|conduct\w*|use|make|made|offer\w*|interview\w*|message\w*|communicat\w*|entertain)\b" + _TURN
    + r"|\b(?:never|not|don'?t)\s+(?:pay|share|send|give|transfer)\b" + _TURN
    + r"|\b(?:no|zero|without|nil|bina)\b(?:\s+[\w']+){0,4}?\s+(?:fees?|charges?|costs?|payments?|deposits?|money|amount|paise|shulk)\b(?:\s+(?:is|are|will be|of any kind|to be|required|charged|collected|or|and|\w+ (?:fees?|charges?|deposits?|payments?))\b)*"
    + r"|\b(?:fees?|charges?|deposits?|payments?|paise|otp|pin)\b[^,;]{0,25}?(?:\b(?:not|never|nil|none|zero|free|waived|nahi|nahin|nhi)\b|\bn/a\b|\bna\b(?=\s+\w))[^,;]*"
    + r"|(?:शुल्क|फीस|फ़ीस|पैसे|राशि|भुगतान|ओटीपी|पिन|पासवर्ड|डिपॉजिट)[^,;]{0,40}?(?:नहीं|मत|\sन\s|\sना\s)[^,;]*|(?:बिना|कोई)[^,;]{0,25}?(?:शुल्क|फीस|फ़ीस|पैसे)[^,;]*|निःशुल्क|मुफ्त|मुफ़्त"
)
# Hinglish denials that cover their whole clause when no amount is named.
_CLAUSE_DENIED = re.compile(r"\b(?:zarurat|zaroorat|jarurat|need) (?:nahi|nahin|nhi)\b|\b(?:mat|na) (?:bhej\w*|kar\w*|de\w*|bata\w*|share)\b|\bshare (?:mat|na)\b")
# The company, a customer or a product user pays; not the candidate. The explanation ends where a price for the reader begins.
_TO_PRICE = r"(?:(?!\b(?:against|after|on receipt|upon|for only|for just|at only|at just|once|subject to|if you|when you|provided)\b)[^,;:])*"
_TO_ASK = r"(?:(?!\b(?:fees?|charges?|pay\w*|deposit\w*|mandatory|compulsory|must|required|against|bhej\w*|jama)\b)[^,;:])*"
_OTHERS_PAY = re.compile(
    r"\b(?:we|company|client|employer|they|payroll|finance team|hr)(?:'ll| will| shall| would| do| can)?(?:\s+(?:also|directly|then|always|happily|even))*\s+"
    r"(?:pay|transfer|deposit|send|credit|remit|reimburse|refund|provide|cover|give|buy|return|bear)\b" + _TO_PRICE
    +     r"|\b(?:will|shall|to) (?:bear|cover|reimburse|sponsor)\b" + _TO_PRICE
    + r"|\b(?:employees|interns|referrals|referrers|staff|team members|trainees)\s+(?:get|receive|enjoy)\b" + _TO_PRICE
    +     r"|\b(?:(?:medical|health|accident|life|term|group)\s+)?(?:insurance|mediclaim)(?:\s+(?:cover(?:age)?|policy|benefit))?\s*(?:of|for|worth|up ?to|:)" + _TO_ASK
    +     r"|\b(?:budget|allowance) (?:of|up ?to)\b" + _TO_ASK
    +     r"|\b(?:customers?|users?|merchants?|consumers?|businesses|shoppers|borrowers|members|millions|people)\b[^,;]{0,40}?\b(?:pay|send|transfer|deposit|top[- ]?up|recharge|buy)\w*\b[^,;]*"
    r"|\b(?:you|candidates?|interns?|selected \w+)(?:'ll| will| can| shall)?\s+(?:be paid|get|receive|earn|be given|be reimbursed)\b" + _TO_PRICE
    +     r"|\b(?:worth|valued at|sponsored|covered by|reimbursed|waived)\b" + _TO_PRICE
    +     r"|^(?:(?!\b(?:pay|send|deposit|transfer|you|your)\b)[^,;:])*\b(?:provided|paid|borne|given) by (?:the |our )?(?:company|employer|client|firm|organi[sz]ation)\b"
)
# Somebody else asks: "if anyone asks you to pay", "fraudsters demanding a deposit". Only this makes a request a
# warning. Words such as "beware", "disclaimer" or "report" do not: scammers write them too.
_THIRD_PARTY = re.compile(
    r"\b(?:anyone|anybody|someone|somebody|any (?:person|individual|agent|agency|call|message|e?mail)|individuals|people|whoever|scammers?|fraudsters?|impost[eo]rs?|cheats|"
    r"(?:fake|fraudulent|suspicious|such|these|those|got|received|getting) (?:\w+ ){0,2}?(?:messages?|calls?|e?mails?|offers?|recruiters?|agents?|persons?|people|letters?|jobs?)|koi|koi bhi|kuch log|log)\b[^;:]{0,90}?\b(?:ask(?:s|ing|ed)?|demand\w*|request(?:s|ing|ed)?|claim\w*|offering|promis\w+|collect\w*|maang\w*|mang\w*)\b"
    r"|\bif you(?:'?re| are| have been| were| get| receive)\b[^;:]{0,40}?\b(?:asked|contacted)\b"
    r"|\b(?:if|in case) you (?:have |had |already |have already )?(?:shared|paid|sent|given|transferred)\b"
    r"|(?:यदि|अगर) कोई[^;:]{0,80}?(?:मांग|माँग|कह)|(?:ठग|धोखेबाज)[^;:]{0,80}?(?:मांग|माँग|कह)|(?:मांगने|माँगने) वाल"
)
# ...unless the sentence then turns to the reader: "pay only to our HR", "send it to me now".
_TO_READER = re.compile(
    r"\b(?:only|just|except|instead|now|today|immediately|abhi|aaj|sirf|bas)\b[^;]{0,40}?\b(?:pay|send|share|deposit|transfer|bhej\w*|bata\w*|give|tell)\b"
    r"|\b(?:pay|send|share|deposit|transfer|give|tell)\b[^;,]{0,60}?\b(?:only (?:to|with|through|on|via)|to (?:our|me|us|this|the below)|with (?:me|us|our)|now|today|immediately|here)\b|\bmujhe\b|\bhume\b"
)
_ONE_BREATH = 420  # longer runs without punctuation are read in overlapping pieces, so the patterns stay fast
# A sentence about the work or the product, not about what the candidate must do.
_DUTY = re.compile(
    r"^\W*(?:(?:manage|handle|sell|process|review|maintain|develop|build|test|design|assist|support|help|coordinate|prepare|monitor|oversee|reconcile)\s+(?!team\b|us\b|me\b|step\b|desk\b|staff\b|executive\b|agent\b)[a-z]|required:|requirements?:|responsibilit\w+|duties\b)"
    r"|\b(?:the (?:role|job|position|work) (?:involves|includes|requires)|you(?:'ll| will) (?:be )?(?:build\w*|test\w*|manag\w*|handl\w*|help\w*|work\w*|develop\w*|design\w*|support\w*|assist\w*|own|lead)|"
    r"you(?:'ll| will) (?:be )?deposit\w*\b(?![^.;]*\b(?:send|transfer|forward|wire|balance|rest|remaining|we send|we mail)\b)|ability to|experience (?:in|with|of)|knowledge of|familiar(?:ity)? with|our (?:app|product|platform|customers?|clients?|users?)|we (?:charge|bill) (?:clients?|customers?|companies|employers?))\b"
)
_CANDIDATE_PAYS = re.compile(r"\b(?:registration|joining|security|refundable|onboarding|verification|caution|seat|slot|offer letter|your|yourself|before you|you to|needs you|our (?:agent|hr|executive|team)|you (?:receive|get|got))\b|\b(?:share|send|tell|give|forward)\b[^,;]{0,25}\b(?:us|me)\b")

_SECRET = (
    r"(?:otps?\b|one[- ]time (?:password|passcode|code)|verification code|(?:\d|six|four)[- ]digit code|upi pin|atm pin|card pin|m-?pin\b|\bpin(?! ?code)\b|cvv|"
    r"card (?:number|details|no)|(?:debit|credit) card|net ?banking|password|passcode|login (?:details|id|credentials)|ओटीपी|पासवर्ड|पिन(?! ?कोड)|सीवीवी|कार्ड नंबर)"
)
_HAND_OVER = r"(?:share|send|tell|give|provide|forward|reply with|read out|message|reply\b[^,;]{0,30}?\bwith|whatsapp|submit|dm|text|bhej\w*|bata\w*|batao|de do|dedo|dijiye|do hume|share kar\w*)"
_CREDENTIAL = [
    re.compile(rf"\b{_HAND_OVER}\b[^,;]{{0,60}}?{_SECRET}"),
    re.compile(rf"{_SECRET}[^,;]{{0,50}}?(?:\b(?:bhej\w*|bata\w*|de do|dedo|dijiye|share kar\w*|share|send kar\w*|forward)\b|भेज|बता|शेयर|साझा|दे दें|दीजिए|दें)"),
    re.compile(r"\b(?:install|download|open)\b[^,;]{0,40}?\b(?:anydesk|any desk|teamviewer|team viewer|quick ?support|rustdesk|screen ?share app)\b"),
    re.compile(r"\b(?:anydesk|any desk|teamviewer|team viewer|quick ?support|rustdesk)\b[^,;]{0,25}?\b(?:install|download|open|chalu)\b"),
    re.compile(r"\b(?:need|require|want|enter|fill)\b[^,;]{0,20}?\byour\b[^,;]{0,20}?\b(?:card (?:number|details|no)|cvv|debit card|credit card|atm card|net ?banking)\b"),
    re.compile(r"\b(?:install|download|open|run)\b[^,;]{0,40}?\bapk\b|\bapk\b[^,;]{0,30}?\b(?:install|download|sent)\b"),
    re.compile(r"\b(?:accept|approve)\b[^,;]{0,30}?\b(?:request|mandate|notification)\b[^,;]{0,30}?\b(?:phonepe|gpay|google pay|paytm|bhim|upi|bank)\b|\b(?:approve|accept)\b[^,;]{0,15}?\b(?:the |this )?(?:mandate|auto ?pay)\b"),
    re.compile(r"\b(?:net ?banking|debit card|credit card|atm card|bank account|upi)\b[^,;]{0,40}?\b(?:password|pin|cvv|login)\b[^,;]{0,30}?\b(?:required|needed|chahiye|mandatory)\b|\b(?:password|pin|cvv)\b[^,;]{0,30}?\b(?:net ?banking|debit card|credit card|atm card|bank account|upi)\b[^,;]{0,30}?\b(?:required|needed|chahiye|mandatory)\b"),
    re.compile(r"(?:पिन|पासवर्ड)\s*(?:डाल|दर्ज)|(?:भुगतान|यूपीआई|upi)[^;।]{0,30}?अनुरोध[^;।]{0,15}?स्वीकार"),
    re.compile(r"\b(?:give|allow|grant|share)\b[^,;]{0,25}?\b(?:remote|screen) (?:access|control)\b"),
    re.compile(r"\b(?:photo|picture|pic|image|scan|front)\b[^,;]{0,30}?\b(?:debit|credit|atm|bank) card\b|\b(?:debit|credit|atm) card\b[^,;]{0,40}?\b(?:photo|picture|pic|front|both sides|bhej\w*)\b"),
    re.compile(r"\b(?:enter|type|put|daal\w*|dal\w*)\b[^,;]{0,30}?\b(?:upi pin|atm pin|m-?pin|cvv|your pin(?! ?code))\b|\b(?:upi pin|atm pin|m-?pin|cvv)\b[^,;]{0,20}?\bda+l\w*\b"),
]
# A code by any other name: "the number you got by SMS", "jo code aaya hai".
_ARRIVED = re.compile(
    r"\b(?:share|send|tell|give|forward|read|what(?:'s| is)|reply|type|bata\w*|bhej\w*)\b[^,;]{0,40}?\b(?:code|number|digits?|sms|message|text)\b[^,;]{0,40}?\b(?:came|come|got|get|received?|sent|arriv\w+|on your (?:phone|mobile)|by sms|just now)\b"
    r"|\b(?:forward|send|share)\b[^,;]{0,15}?\b(?:that|the) (?:sms|text)\b|\b(?:sms|text) code\b|\b(?:number|code|sms)\b[^,;]{0,30}?\b(?:aaya|aya|aayega|ayega|mila|aa raha)\b[^,;]{0,30}?\b(?:bata\w*|bhej\w*|share|de do|dedo|send)\b"
    r"|(?:कोड|नंबर|मैसेज)[^,;]{0,40}?(?:आया|आएगा|मिला|मिलेगा)[^,;]{0,40}?(?:बता|भेज|शेयर|साझा|दें|दीजिए)"
)
_WE_SEND = re.compile(
    r"\b(?:we|system|portal|company|hr|it team)(?:'ll| will| shall| have| has)?(?:\s+(?:also|then))?\s+(?:send|sent|share|provide|give|email|text|message)\b[^,;]*"
    r"|\byou(?:'ll| will)?\s+(?:receive|get)\b(?![^,;]*\b(?:share|send|tell|forward)\b)[^,;]*"
)

_DOCUMENT = re.compile(
    r"\b(?:send|share|submit|upload|whatsapp|forward|email|mail|provide|bhej\w*)\b[^;.]{0,60}?\b(?:aadh?aa?r|pan card|pan number|\bpan\b|passport|bank (?:account )?(?:details|number)|account (?:details|number)|passbook|cancell?ed cheque|voter id|driving licen[cs]e|ssn|social security)\b"
    r"|(?:आधार|पैन कार्ड|पासपोर्ट|बैंक खाते|बैंक खाता|पासबुक)[^;।]{0,60}?(?:भेज|साझा|अपलोड|दें)"
    r"|\b(?:aadh?aa?r|pan card|passbook|account number)\b[^;.]{0,40}?\bbhej\w*"
)
_ID_COPY = re.compile(r"\b(?:send|share|submit|upload|reply with)\b[^;]{0,60}?\b(?:id proofs?|identity (?:proof|documents?)|kyc)\b|\b(?:submit|hand over|courier|deposit|send|give)\b[^;]{0,40}?\boriginal (?:certificates?|documents?|mark ?sheets?|degrees?)\b")
_NO_INTERVIEW = re.compile(
    r"\b(?:no|without|bina|zero)\s+(?:any\s+)?(?:interviews?|written test|test or interview)\b|\binterview nahi\w*\b|\b(?:direct|instant|on[- ]the[- ]spot|guaranteed|100%)\s+(?:joining|selection|placement|offer|appointment|job)\b"
    r"|\b(?:back ?door|management quota)\b|कोई इंटरव्यू नहीं|बिना इंटरव्यू|सीधी भर्ती"
)
_TASK = [
    re.compile(r"\b(?:per|every|har) (?:like|review|rating|subscri\w+|follow|screenshot)\b"),
    re.compile(rf"(?:{_AMOUNT}|\d+)\s*(?:per|for each|for every|/|a|har)\s*(?:like|review|rating|subscri\w+|follow|screenshot|task)\b"),
    re.compile(r"\b(?:like|liking|subscrib\w+|rat(?:e|ing)|review(?:ing)?|follow(?:ing)?)\b[^.;]{0,60}?\b(?:videos?|channels?|hotels?|restaurants?|products?|google maps|instagram|youtube|apps?)\b[^.]{0,80}?\b(?:earn|paid|commission|payout|get (?:₹|rs)|kama\w*|milega|milenge)\b"),
    re.compile(r"\b(?:earn|paid|commission|payout|kama\w*)\b[^.]{0,80}?\b(?:liking|subscribing|rating|reviewing|following|like|likes|subscribe|rate)\b[^.;]{0,40}?\b(?:videos?|channels?|hotels?|restaurants?|products?|google maps|instagram|youtube|apps?|posts?)\b"),
    re.compile(r"\b(?:prepaid|merchant|optimi[sz]ation|premium|unlock) tasks?\b"),
    re.compile(r"(?:लाइक|सब्सक्राइब|रेटिंग|रिव्यू)[^।]{0,60}?(?:कमा|रुपये|रुपए|₹)"),
]
_CHAT = re.compile(
    r"\b(?:telegram|whats ?app|signal (?:app|messag\w+|chat)|(?:via|on|over|through) signal|google chat|hangouts?|wechat|viber|botim|imo|wa\.me|t\.me|chat\.whatsapp\.com|discord)\b|टेलीग्राम|व्हाट्सएप|व्हाट्सऐप|वॉट्सऐप"
)
_CHAT_MOVE = re.compile(
    r"\b(?:join|add|contact|message|msg|text|ping|dm|reply|reach|connect|continue|chat|write|only|interviews?|group|channel|only|exclusively|via|install|recruiter|hr|manager|click|selected|details?|send|apply|karo|karein|kare|kijiye|judo|juden)\b|जुड़|संपर्क|मैसेज|संदेश|भेज|करें|https?:|@"
)


# Words that have no place in a clean offer unless something explains them.
_MONEY_WORDS = re.compile(
    r"\b(?:pay|paid by you|payable|payments?|fees?|deposits?|charges?|refund\w*|gpay|phonepe|paytm|upi|qr|bank transfer|wallet|invest\w*|recharge|top[- ]?up|deducted|mandate|instal?ments?|emi|cheques?|gift ?cards?|usdt|crypto|bitcoin|amount|money|dues|demand draft|(?:small|nominal|token) sum|sum of|purchase (?:the|a|an|your|our|this)|barcode|"
    r"rupaye|rupay|paise|paisa|shulk|jama|lagenge|lagega|lagte)\b|शुल्क|फीस|फ़ीस|पैसे|भुगतान|जमा|लगेंगे|लगेगा"
)
_CODE_WORDS = re.compile(
    r"\b(?:otps?|one[- ]time|cvv|passwords?|passcode|pin(?! ?code)|sms|apk|anydesk|teamviewer|quick ?support|net ?banking|card (?:number|details)|(?:debit|credit|atm) card|(?:the|that|this|a|jo) code|verification code|digit (?:code|number)|digits on your|card(?:'s)? expiry|expiry (?:date )?(?:and|of your card)|(?:three|3|four|4) (?:numbers|digits) on the back|banking app|screenshot of your (?:bank\w*|upi|payment|gpay|phonepe|paytm)\b[^,;]{0,12})\b"
    r"|ओटीपी|पासवर्ड|पिन(?! ?कोड)|कोड(?! ?नंबर)"
)
_LOGIN = re.compile(r"\b(?:log ?in|sign ?in|login|sign ?up|register|create|set|choose|reset|change|portal|account|enter|e-?sign)\b|लॉग ?इन|दर्ज|पोर्टल")
_SAID_ALOUD = re.compile(r"\b(?:share|send|tell|read|forward|reply|give|whatsapp|bata\w*|bhej\w*|ready)\b|बता|भेज")
_APP = re.compile(r"\b(?:install|download)\b[^,;.]{0,50}\b(?:apps?|application|software)\b")
# Words that turn a list item into a request of its own.
_REQUIRES = re.compile(rf"\b(?:{_NEEDED}|pay|paying|remit|recharge|buy|purchase|invest|arrange|deposit (?:rs|the|it|now|today)|{_SEND_VERB}|have to|has to|need to|needs to|requires?|from you|keep|ready|hoga|hogi|honge|dena|deni|dene|karna|karein|kijiye|bhej\w*|bata\w*|share|tell)\b|जमा|देना|देनी|देने|होगा|होगी|होंगे|भेज|बता|करना")
_ZERO = re.compile(r"(?:₹|rs\.?|inr|\$)\s?0(?:\.0+)?(?:\s?/-)?(?![\d,.]*\d)")


def sentences(text: str) -> list[str]:
    found: list[str] = []
    for sentence in _SENTENCE.split(text):
        sentence = (sentence or "").strip()
        while len(sentence) > _ONE_BREATH:
            cut = sentence.rfind(" ", 0, _ONE_BREATH)
            cut = cut if cut > _ONE_BREATH // 2 else _ONE_BREATH
            found.append(sentence[:cut])
            sentence = sentence[cut - 80:].strip()  # overlap, so nothing hides at the join
        if sentence:
            found.append(sentence)
    return found


class _Read:
    """One sentence, cleaned and split once."""

    def __init__(self, sentence: str):
        self.sentence = sentence
        self.clean = clean(sentence[: 2 * _ONE_BREATH])
        self.clean = re.sub(r"ओ\s*टी\s*पी", "ओटीपी", re.sub(r"\b0tp(s?)\b", r"otp\1", self.clean))  # as a picture reader may misread it
        self.plain = _ZERO.sub(" nil ", _IDIOMS.sub(" ", join_spaced_letters(self.clean)))
        self.clauses = [c.strip() for c in _CLAUSE.split(self.plain) if c and c.strip()]
        self.warning = bool(_THIRD_PARTY.search(self.plain)) and not _TO_READER.search(self.plain)
        self.duty = bool(_DUTY.search(self.plain)) and not _CANDIDATE_PAYS.search(self.plain)


def _denied(clause: str) -> bool:
    return bool(_DENIALS.search(clause)) or bool(_CLAUSE_DENIED.search(clause) and not re.search(_AMOUNT, clause))


def _open(clause: str) -> str:
    """The clause without what it denies."""
    if _CLAUSE_DENIED.search(clause) and not re.search(_AMOUNT, clause):
        return ""
    return _DENIALS.sub(" ; ", clause)


_NEW_REQUEST = re.compile(r"(?:and\s+)?(?:please\s+|kindly\s+|just\s+|only\s+|sirf\s+|bas\s+|then\s+|now\s+|so\s+)*(?:pay|send|deposit your|transfer|recharge|share|tell|give|provide|forward|reply)\b")


# Hindi and Hinglish put the "do not" last: "OTP, PIN ya bank details kisi ko na batayein".
_DENIES_LAST = re.compile(r"(?:नहीं|मत|\sन|\sना)\s+\S+\W*$|\b(?:mat|na|nahi|nahin)\s+\w+\W*$")


def _clauses(read: "_Read") -> list[tuple[str, bool]]:
    """Each clause that speaks for itself, with whether it denies. Bare list items that belong to a denial are left out."""
    kept: list[tuple[str, bool]] = []
    denied = False
    for index, clause in enumerate(read.clauses):
        if _listed(denied, clause):
            continue
        later = read.clauses[index + 1] if index + 1 < len(read.clauses) else ""
        if not _denied(clause) and not _REQUIRES.search(clause) and not re.search(_AMOUNT, clause) and _denied(later) and _DENIES_LAST.search(later):
            continue
        denied = _denied(clause)
        kept.append((clause, denied))
    return kept


def _listed(denied: bool, clause: str) -> bool:
    """"Never charges any fee, deposit or caution money": the later items belong to the denial, unless one is a demand."""
    return denied and not _NEW_REQUEST.match(clause) and not re.search(_AMOUNT, clause) and not _REQUIRES.search(clause)


def _payment(read: _Read) -> Literal["strong", "weak"] | None:
    if _HANDLE.search(read.clean) or _HANDLE.search(read.plain):
        return "strong"
    if read.warning:
        return "weak" if re.search(_CASH, read.plain) else None  # a warning that names a price is still worth a look
    weak = denied = False
    for clause in read.clauses:
        if _listed(denied, clause):
            continue
        denied = _denied(clause)
        opened = _open(clause)
        rest = _OTHERS_PAY.sub(" ; ", opened)
        if not re.search(_TYPED_FEE, rest):
            rest = _SALARY.sub(" ; ", rest)
        if any(p.search(rest) for p in _STRONG_PAY):
            if not read.duty:
                return "strong"
            weak = True
        # Money that is not explained as pay, a refund or somebody else's payment also holds back a PROCEED.
        # So does a price inside what was denied: "no fee of Rs 500" is an odd thing for a real offer to say.
        weak = weak or any(p.search(rest) for p in _WEAK_PAY) or bool(re.search(_CASH, rest)) or bool(re.search(_CASH, clause) and not re.search(_CASH, opened))
    return "weak" if weak else None


_HAND_IT_OVER = re.compile(
    r"\breply\b[^,;]{0,30}?\bwith (?:the |that |your )?(?:code|otp|number|it)\b|\b(?:share|send|tell|give|forward|reply|read|bata\w*|bhej\w*)\s+(?:only\s+|just\s+)?(?:me|us|it|that|the (?:code|otp|same|number)|with (?:me|us)|kar\w*|do|dijiye|dena|dein)\b"
    r"|\b(?:mujhe|hume|hamein|humein)\b[^,;]{0,30}?\b(?:bata\w*|bhej\w*|de|dijiye|dedo|send|share|forward)\b|(?:मुझे|हमें)[^,;]{0,30}?(?:बता|भेज|दें|दीजिए|शेयर)"
)
_CODE = re.compile(_SECRET)


def _credentials(read: _Read) -> Literal["strong", "weak"] | None:
    if read.warning:
        return None
    denied = mentioned = False
    for clause in read.clauses:
        if denied and not _NEW_REQUEST.match(clause) and not _REQUIRES.search(clause):
            continue
        denied = _denied(clause)
        opened = _open(clause)
        rest = _WE_SEND.sub(" ; ", opened)
        if any(p.search(rest) for p in _CREDENTIAL) or _ARRIVED.search(opened):
            return "weak" if read.duty else "strong"  # a description of the work never makes it nothing
        # "You will get an OTP, send it to me." Also after "do not share it with anyone else".
        if mentioned and _HAND_IT_OVER.search(rest) and not re.search(r"\bno ?(?:one|body)\b", rest):
            return "strong"
        mentioned = mentioned or bool(_CODE.search(clause))
    return None


def payment_ask(sentence: str) -> Literal["strong", "weak"] | None:
    """Whether this sentence asks the reader to pay. A payment address counts on its own."""
    return _payment(_Read(sentence))


def credential_ask(sentence: str) -> bool:
    """Whether this passage asks the reader to hand over a code, PIN, password or card details."""
    return _credentials(_Read(sentence)) == "strong"


def only_denies(sentence: str) -> bool:
    """A plain policy or warning ("we never charge", "do not share your OTP") that asks the reader for nothing."""
    read = _Read(sentence)
    if _HANDLE.search(read.clean) or _TO_READER.search(read.plain) or (re.search(_AMOUNT, _SALARY.sub(" ", read.plain)) and not read.warning):
        return False
    if read.warning:
        return True
    spoken = _clauses(read)
    for clause, denied in spoken:
        left = _open(clause) if denied else clause
        if _MONEY_WORDS.search(left) or _CODE_WORDS.search(left):  # "we never charge a fee, but the deposit is mandatory"
            return False
    return any(denied for _, denied in spoken)


def _unexplained(read: _Read) -> tuple[bool, bool]:
    """(money, code) words that nothing explains. The safety net: it does not need to recognise the request."""
    if read.warning or read.duty or only_denies(read.sentence):
        return False, False
    opened = [_open(clause) for clause, _ in _clauses(read)]
    money = any(_MONEY_WORDS.search(_SALARY.sub(" ", _OTHERS_PAY.sub(" ", part))) for part in opened)
    # Signing in with your own password explains itself; a code that is read out or sent does not.
    signing_in = bool(_LOGIN.search(read.plain)) and not any(_SAID_ALOUD.search(part) for part in opened)
    code = any(_APP.search(part) or (_CODE_WORDS.search(part) and not signing_in) for part in opened)
    return money, bool(code)


_READER = re.compile(r"\b(?:you|your|yourself|aap|aapko|aapka|apna|apni|tum|tumhe)\b|आप|अपन|तुम")


def to_the_reader(sentence: str) -> bool:
    """Whether a sentence asks something of the person reading it. A job board's page is full of money words
    that are about the product or the pay; this picks out the ones that are about you."""
    plain = _Read(sentence).plain
    return bool(_SAID_ALOUD.search(plain) or (_REQUIRES.search(plain) and (_READER.search(plain) or not plain.isascii())))


def scan(text: str) -> list[Ask]:
    """Every request found in the text, at most one strong and one weak per kind."""
    found: dict[tuple[str, bool], Ask] = {}

    def add(kind: Kind, strong: bool, sentence: str) -> None:
        found.setdefault((kind, strong), Ask(kind=kind, strong=strong, excerpt=sentence[:300]))

    before: _Read | None = None
    for sentence in dict.fromkeys(sentences(text)):
        read = _Read(sentence)
        payment = _payment(read)
        if payment:
            add("payment", payment == "strong", sentence)
        credentials = _credentials(read)
        if credentials:
            add("credentials", credentials == "strong", sentence)
        elif before and _CODE.search(before.plain) and len(sentence) + len(before.sentence) < 2 * _ONE_BREATH and _credentials(_Read(f"{before.sentence} ; {sentence}")) == "strong":
            add("credentials", True, sentence)
        before = read
        money, code = _unexplained(read)
        if money:
            add("payment", False, sentence)
        if code:
            add("credentials", False, sentence)
        if read.warning:
            continue
        if any(p.search(read.clean) for p in _TASK):
            add("task_scheme", True, sentence)
        open_part = ", ".join(_open(c) for c in read.clauses)
        if _NO_INTERVIEW.search(read.clean):
            add("no_interview", False, sentence)
        if _DOCUMENT.search(open_part) or _ID_COPY.search(open_part):
            add("documents", False, sentence)
        if _CHAT.search(open_part) and _CHAT_MOVE.search(open_part):
            add("chat", False, sentence)
    return list(found.values())
