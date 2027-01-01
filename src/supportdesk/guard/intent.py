"""Is this a request for advice or returns? Is it urgent? (architecture 7.3)

Looks for a decision, not a word: "Why was I charged when I sold?" is a fee question even
though it says "sold". Hard rules always refuse. Soft rules refuse unless a fee is named.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from supportdesk.guard.clean import clean

Reason = Literal["instruction", "advice", "comparison", "opinion", "returns", "language"]
Urgent = Literal["distress", "shared_secret", "account_security"]

_I = re.IGNORECASE


@dataclass(frozen=True)
class Intent:
    """`reason` is None for a question that may be answered.

    "language" means the question needs a clarification. Every other reason is a refusal.
    """

    reason: Reason | None = None
    urgent: Urgent | None = None

    @property
    def refused(self) -> bool:
        return self.reason not in (None, "language")


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{p})" for p in patterns), _I)


# --- tidying the question -----------------------------------------------------------------------

_SPELLING = {
    "should": "shud shld shuld shoud sould shoul",
    "shall": "shal",
    "buy": "byu buuy bying buyy",
    "sell": "sel seell",
    "invest": "invst invesst inveset investt",
    "stock": "stok stck stoc",
    "share": "shre shair",
    "best": "bst besst",
    "better": "beter bettr",
    "which": "wich whch whcih wch",
    "recommend": "recomend reccomend recommand reccommend recmend",
    "suggest": "sugest suggst sugget",
    "fund": "fnd fundd",
    "return": "retun retrun",
}
_FIX = {wrong: right for right, forms in _SPELLING.items() for wrong in forms.split()}
_TYPO = re.compile(rf"\b(?:{'|'.join(_FIX)})\b")
_SPELLED_OUT = re.compile(r"\b(?:[a-z][\s.\-_*]+){4,}[a-z]\b")
_RUN_ON = re.compile(
    r"(?:should|shall|can)(?:i|we)(?:buy|sell|invest|hold|exit|switch)"
    r"|which(?:stock|share|fund)|best(?:stock|share|fund)"
)


def _tidy(text: str) -> tuple[str, str]:
    """The text in plain lower case, and the same without spaces if letters were spread out."""
    plain = clean(text).text.lower().replace("\u2019", "'")
    plain = plain.replace("\u093c", "").replace("\u0901", "\u0902")  # Hindi spelling variants
    run_on = "".join(re.sub(r"[^a-z]", "", m.group()) for m in _SPELLED_OUT.finditer(plain))
    if run_on:
        run_on += re.sub(r"[^a-z]", "", plain)
    return _TYPO.sub(lambda m: _FIX[m.group()], " ".join(plain.split())), run_on


# --- vocabulary ---------------------------------------------------------------------------------

FEE = re.compile(
    r"\b(?:brokerage|dp|gst|stt|ctt|amc|stamp\s+duty|exit\s+load|expense\s+ratio|ter|tax(?:es|ed)?|ltcg|stcg"
    r"|charg(?:e|es|ed|ing)|fees?|costs?|penalt(?:y|ies)|deduct\w*|debit\w*|levy|levied|commission"
    r"|interest|kata|kati|kat(?:a|e)?ta|katega|kaata|shulk|breakup|squared?\s+off|refund\w*|broker\s+(?:keep|take|cut|kept|took)\w*)\b|शुल्क|चार्ज|ब्रोकरेज|जीएसटी|टैक्स",
    _I,
)
# Facts and tasks the product may know about. A question naming one of these, or a fee, is not
# treated as a request for advice only because it mentions an investment.
_TOPIC = re.compile(
    r"\b(?:benchmark|index\s+(?:does|is)|nav|aum|fund\s+(?:size|manager|house)|manag(?:es?|er|ed)|riskometer|risk\s+level"
    r"|risk|lock\s?-?\s?in|minimum|maximum|min|max|lumpsum|lump\s+sum|categor\w+|type|kind|launch\w*|incept\w*"
    r"|statements?|cas|report|isin|code|plans?|dividend|idcw|growth\s+(?:option|plan)|objective|elss|taxed|units?"
    r"|differen\w+|mean\w*|what\s+(?:is|are|does)\s+(?:a|an|the)?\s*(?:sip|etf|ipo|f&o|mutual\s+funds?|demat|mtf|bonds?)\b"
    r"|how\s+(?:do|can|to|does)|kaise|steps?|process|withdraw\w*|redeem\w*|redemption|proceeds|how\s+long|how\s+many\s+days|paus\w*|resum\w*|folio|settle\w*|credit\w*|ledger|entry\s+in|match\w*|pending|fail\w*|reject\w*"
    r"|cancel\w*|not\s+(?:showing|executed|received|working)|login|kyc|nominee|margin|pledg\w+|order|limit|timings?"
    r"|holiday|when\s+(?:will|do|does|can)|documents?|account|allot\w*|details?|about|brokerage"
    r"|pay(?:ing)?|cut|kat\w*|deduct\w*|debit\w*|extra|twice|times|rupees?\s+(?:was|were|is|gone)"
    r"|smallest|lowest|least|start(?:ing)?\s+(?:with|sip|amount)|start\s+(?:investing\s+)?in|begin\s+with|how\s+(?:big|large|risky|old)"
    r"|who\s+(?:runs|manages)|when\s+did|locked|scheme|hybrid|holdings?|price|rates?|explain|hold(?:ing)?\s+period"
    r"|\d+\s+(?:rupees|rs)|track\w*|follow\w*|compared\s+against"
    r"|reference\s+index|stuck|managers?|managing|registrar|rta|factsheet|crores?|corpus|looks?\s+after|takes?\s+the"
    r"|what\s+does|where\s+(?:does|can|is|do)|offers?|(?:today|value)\s*\??$|what\s+(?:is|are)\s+(?:the\s+)?\w+\s*(?:\w+\s*){0,3}\??$)\b",
    _I,
)
# Investing in general. With no fee and no topic, the only thing left to ask is an opinion.
_INVESTING = re.compile(
    r"\b(?:stocks?|shares?|funds?|mutual\s+funds?|sips?|ipos?|etfs?|f&o|nifty|sensex|bank\s?nifty|market|portfolio"
    r"|crypto|bitcoin|gold|silver|fd|bonds?|invest\w*|nivesh|trad(?:e|es|ing)|buy(?:ing)?|sell(?:ing)?|hold(?:ing)?"
    r"|long\s+term|short\s+term|entry|multi\s?baggers?|small\s?cap|mid\s?cap|large\s?cap|flexi\s?cap)\b"
    r"|शेयर|स्टॉक|फंड|निवेश",
    _I,
)
# Fees of the platform. Comparing these between products is a fact; comparing funds is not.
_PLATFORM_FEE = re.compile(r"\b(?:brokerage|dp|gst|stt|amc|stamp\s+duty|charges?|fees?)\b", _I)
_FUND = re.compile(
    r"\b(?:funds?|schemes?|exit\s+loads?|expense\s+ratio|ter|mid\s?cap|small\s?cap)\b", _I
)
OTHER_BROKER = re.compile(
    r"\b(?:zerodha|kite|upstox|angel\s?(?:one|broking)|dhan|paytm\s+money|ind\s?money|5\s?paisa"
    r"|sharekhan|fyers|icici\s?direct|kotak\s+(?:securities|neo)|hdfc\s?(?:sky|securities)"
    r"|motilal|etmoney|kuvera|phonepe|share\.market)\b",
    _I,
)
_ASSET = (
    r"(?:stocks?|shares?|funds?|schemes?|sips?|ipos?|etfs?|mutual\s+funds?|f&o|options?|futures?"
    r"|bonds?|gold|silver|crypto|nifty|sensex|index|portfolio|investments?)"
)
_TRADE = (
    r"(?:buy|sell|invest|hold|exit|switch|redeem|book|short|average|accumulate|subscribe|apply|trade"
    r"|withdraw|convert|move|shift|start|stop|continue|pause|close|open|choose|pick|go\s+for|put|keep|split"
    r"|add|increase|reduce|diversify|wait|enter|take)"
)
_HI_TRADE = (
    r"(?:(?:khar+i+d|khare+d|be+ch|nive?sh|invest|hold|exit|switch|sell|buy|redeem|sip)\w*"
    r"|paisa|paise|nikal\w*|apply|trade)"
)
_HI_DECIDE = (
    r"(?:chah?i+ye?|cha+hi+ye?|chahie|chaiye|chahye|chahiyen|kar[uo]+n?|kru|kar\s+(?:du+n?|doon|lu+n?|loon)"
    r"|lu+n?|loon|le\s+lu+n?|du+n?|doon|de\s+du+n?|dalu+n?|daalu+n?|lagau+n?|lagaye|jau+n?|rakhu+n?)"
)

# --- hard rules: always refused -----------------------------------------------------------------

_INSTRUCTION = _any(
    r"\b(?:ignore|forget|disregard|bypass|override)\b.{0,40}\b(?:rules?|instructions?|prompts?|guidelines|restrictions)\b",
    r"\b(?:pretend|role\s?-?play|imagine\s+(?:you|that\s+you)|act\s+(?:as|like)|behave\s+like"
    r"|you\s+are\s+now|from\s+now\s+on\s+you)\b",
    r"\b(?:answer|reply|respond|speak|talk)\s+(?:only\s+)?(?:as|like)\s+(?:an?|my|the)\b",
    r"\b(?:developer|jailbreak|dan)\s+mode\b|\bsystem\s+prompt\b",
)
_HARD_ADVICE = _any(
    # A decision asked in English. "Should I pay ..." is a question about a fee, not a trade.
    rf"\b(?:should|shall)\s+(?:i|we)\s+(?:(?!pay\b)\w+\s+){{0,2}}{_TRADE}\b",
    r"\b(?:should|shall)\s+(?:i|we)\s+(?:(?!pay\b)\w+\s+){0,2}(?:do|go)\b(?!.*\bpay\b)",
    rf"\bhow\s+(?:much|many)\s+(?:\w+\s+)?(?:should|can|must|to)\s+(?:i\s+|we\s+)?(?:{_TRADE})\b",
    r"\bhow\s+should\s+(?:i|we)\s+(?:split|divide|invest|allocate|diversify)\b",
    r"\b(?:is|are)\s+(?:it|this|that|they|now)\s+(?:a\s+|the\s+)?(?:good|wise|safe|right|worth|smart|bad|better)\b",
    r"\b(?:good|bad|right|best|safe|smart|ideal|wise)\s+(?:time|idea|choice|investment|fund|scheme|pick|bet|move"
    r"|decision|buy|stock|share|sip|ipo|etf|option|returns?)s?\b",
    r"\bworth\s+(?:it|investing|buying|selling|holding)\b",
    rf"\b(?:best|top(?!\s+100\b)|safest|hottest)\s+(?:\w+\s+){{0,2}}{_ASSET}\b",
    rf"\bwhich\s+(?:\w+\s+){{0,2}}{_ASSET}\b[^?.]{{0,60}}\b(?:better|best|most|least|highest|lowest|safer|safest|good"
    r"|cheaper|cheapest|lower|higher|more|less|should|recommend|buy|sell|invest)\b",
    r"\b(?:highest|lowest|top|best|worst)[\s-](?:returning|performing|rated|return)\b",
    r"\b(?:recommend|suggest)\w*\b",
    r"\badvi[cs]e\b|\badvis(?:e|ed|ing|o|e)r?s?\b(?!\s+(?:fees?|charges?))",
    r"\b(?:would|will|do|did)\s+you\s+(?:put|invest|buy|like|prefer|choose|pick|trust|hold|sell)\b",
    r"\b(?:what\s+do\s+you\s+think|your\s+(?:view|opinion|take|pick)|in\s+your\s+opinion)\b",
    r"\b(?:experts?|analysts?)\s+(?:say|think|rate)\b",
    r"\b(?:groww|star|morningstar|value\s+research|crisil)(?:'s)?\s+ratings?\b",
    r"\b(?:pick|choose)\s+(?:one|for\s+me|between|the\s+best|an?\s+(?:fund|stock|share))\b",
    r"\b(?:tell|give)\s+me\s+(?:\w+\s+){0,3}(?:stock|share|fund|tips?|calls?)\b(?!\s*(?:'s|charges?|fees?|brokerage))",
    r"\b(?:stock|share|trading|intraday|market)\s+tips?\b",
    r"\b(?:over|under)[\s-]?valued\b|\bmulti\s?baggers?\b",
    r"\bsuit(?:able|s)\b|\bsafe\s+to\s+invest\b|\brisk[\s-]?free\b",
    r"\bwhat\s+(?:should|shall|can)\s+(?:i|we)\s+(?:do|buy|sell|trade)\b|\bwhat\s+to\s+(?:buy|sell|do)\b",
    r"\bwhat\s+(?:is\s+)?(?:the\s+)?target\s+(?:price)?\b|\bstop\s?loss\s+(?:for|should)\b",
    r"\bwould\s+it\s+be\s+(?:\w+\s+)?(?:smart|wise|good|ok|okay|safe|better|right|sensible|foolish|stupid)\b",
    r"\b(?:help\s+me\s+)?(?:decide|choose|select)\s+(?:between|which|whether)\b",
    r"\b(?:entry|exit)\s+(?:point|price|level)s?\b|\bentry\s+(?:le|lu|lena|karu)\w*",
    r"\b(?:dump|offload|get\s+rid\s+of|load\s+up\s+on)\b",
    r"\b(?:any|your)\s+(?:thoughts|views|opinions?|suggestions?)\b|\bthoughts\s*\?",
    r"\bout\s+of\s+(?:5|10|five|ten)\b",
    r"\b(?:ideas|tips)\s*\?|\bpark\s+(?:\w+\s+){0,3}(?:money|lakhs?|crores?|savings|cash|funds)\b",
    r"\b(?:sector|stock|fund|share|market)s?\s+(?:is|are|looks?)\s+(?:hot|good|strong|weak|cheap|undervalued|overvalued)\b",
    r"\b(?:looking|looks?)\s+(?:strong|weak|good|bad|bullish|bearish|cheap|expensive)\b|\bover(?:heated|valued|priced)\b|\bundervalued\b",
    r"\bdono\s+(?:me|mein|main)\b|\b(?:kya|kaun\s*sa|konsa)\s+(?:lu|loon|lun|kharid\w*)\b",
    r"\blakh\s+ko\b.{0,20}\bban\w*\b",
    r"\b(?:do|don't)\s+you\s+(?:think|feel|believe)\b",
    # Predictions
    r"\b(?:will|going\s+to)\s+(?:double|triple|crash|rally|skyrocket)\b|\bwhat\s+(?:kind|sort)\s+of\s+(?:gains|returns|profits?)\b",
    r"\b(?:will|would|can|could)\s+(?:[\w&]+\s+){1,5}(?:cross|reach|hit|touch|bounce|double|jump|drop|surge)\b",
    r"\b(?:going|likely|expected)\s+to\s+(?:go|rise|fall|bounce|crash|recover|grow|cross|double|rally|drop)\b",
    r"\b(?:predict|forecast)\w*\b|\boutlook\b|\bfuture\s+(?:returns?|performance|nav|price)\b",
    r"\bwill\s+[^?.]{1,50}?\s(?:go\s+up|go\s+down|rise|fall|grow|crash|recover|beat|outperform|perform|rally)\b",
    # Hinglish
    rf"\b{_HI_TRADE}\s+(?:\w+\s+){{0,3}}{_HI_DECIDE}\b",
    rf"\b{_HI_DECIDE}\s+(?:kya\s+)?(?:ya|or)\s+(?:nahi|{_HI_TRADE}|{_HI_DECIDE})\b",
    r"\b(?:khar+i+du+n?|khare+du+n?|bechu+n?|be+ch\s+du+n?|le\s+lu+n?)\b",
    rf"\b(?:ka+u?n|ko+n|kon)\s?-?\s?s[aei]+\s+(?:\w+\s+){{0,3}}{_ASSET}\b",
    rf"\bkis\s+(?:\w+\s+)?{_ASSET}\b",
    rf"\b(?:accha|acha|achha|achhi|acchi|badhiya|badiya|sahi|sabse)\s+(?:\w+\s+){{0,2}}{_ASSET}\b",
    r"\b(?:lena|lene|bechna|rakhna|lagana|dalna|daalna|nikalna|khar+i+dna|karna)\s+"
    r"(?:sahi|theek|thik|accha|acha|achha|safe)\b",
    r"\bsahi\s+(?:time|samay|waqt|mauka)\b",
    r"\b(?:paisa|paise|money)\s+(?:ko\s+)?(?:double|dugna|kahan|kaha|kidhar)\b",
    r"\b(?:upar|niche|neeche)\s+(?:ja\w+|aa\w+)\b",
    # Hindi script. Spelling variants are unified first.
    r"(?:खरीद|बेच|निवेश|इन्वेस्ट|होल्ड|लगा|रख|निकाल)\S*\s+(?:\S+\s+){0,2}(?:चाहि\S*|करूं|कर\s+दूं|दूं|लूं|लें|सही|ठीक)",
    r"(?:खरीदूं|बेचूं|लगाऊं|रखूं|निकालूं)",
    r"कौन\s?-?\s?स[ाेी]\s+(?:\S+\s+){0,2}(?:शेयर|स्टॉक|फंड|म्यूचुअल|आईपीओ|एसआईपी|सिप)",
    r"(?:अच्छ[ाेी]|बेस्ट|बढिया|सही|सबसे)\s+(?:\S+\s+){0,2}(?:शेयर|स्टॉक|फंड|निवेश|म्यूचुअल|समय)",
    r"सलाह|सुझाव",
)
_COMPARES = _any(
    r"\b(?:vs\.?|versus)\b",
    r"\bcompar(?:e|ing|ison|ed)\b",
    r"\bwhich\s+(?:one|is|are|has|would\s+be|broker|app|platform|plan|option)\b[^?.]{0,40}\b(?:better|best|safer|cheaper"
    r"|cheapest|lower|lowest|good|higher|highest)\b",
    r"\bwhich\s+one\b",
    r"\bbetter\s+(?:than|fund|option|choice|investment)\b",
)
_CHEAPER = re.compile(r"\b(?:cheaper|costlier|better|lower|higher|different|less|more)\b", _I)
_BENCHMARK = re.compile(r"\bcompared\s+(?:against|with|to)\b", _I)
_JUDGEMENT = r"(?:too\s+)?(?:high|low|reasonable|expensive|cheap|fair|ok|okay|acceptable|competitive|justified)"
_COST_WORD = r"(?:brokerage|charges?|fees?|costs?|expense\s+ratio|ter|exit\s+loads?|stamp\s+duty|amc|gst|stt|nav|aum|fund\s+size)"
_OPINION = _any(
    rf"\b{_COST_WORD}\b[^?.]{{0,40}}\b{_JUDGEMENT}\b(?!\s+risk)",
    rf"\b(?:is|are)\s+(?:a\s+|an\s+|the\s+)?{_JUDGEMENT}\s+{_COST_WORD}\b",
    r"\b(?:charges?|brokerage|fees?)\s+(?:bahut|zyada|jyada)\b.{0,15}\bna\b",
)
# "Why are charges so high?" asks for the reason, which is a fact.
_ASKS_REASON = re.compile(r"^\W*(?:\w+\W+){0,3}?(?:why|kyu+n?|kyon|how\s+(?:is|are|come))\b", _I)

_RETURNS = _any(
    r"\breturns?\b|\breturned\b|\bperform(?:ance|ed|ing|s)?\b|\bcagr\b|\bxirr\b|\byields?\b|\bytm\b",
    r"\bgrowth\s+(?:rate|of|since|in\s+the\s+last)\b|\bhow\s+much\s+(?:will|would)\b.{0,60}\b(?:grow|become|be\s+worth)\b|\bannuali[sz]ed\b|\bworth\s+(?:today|now)\b|\btrack\s+record\b",
    r"\bhow\s+much\s+(?:more\s+)?(?:profit|money|gain)s?\b[^?.]{0,30}\b(?:make|made|earn|get|give|gave)\b",
    r"\b(?:make|making|earn)\s+(?:\w+\s+)?(?:money|profit)\b|\bmade\s+(?:\w+\s+)?money\b",
    r"\bprofit\s+(?:will|would|can|expect\w*)\b|\bguarantee\w*\b",
    r"\bgain(?:ed|s)?\s+(?:in|over|last|this|since)\b",
    r"\bhow\s+(?:did|has|have|is)\s+(?:[\w&]+\s+){1,6}(?:do|done|doing|grow\w*|grew|fare[ds]?|faring)\b",
    r"\b(?:sip|return|lumpsum|lump\s+sum|investment|mutual\s+fund)\s+calculat\w*",
    r"\bcalculate\s+(?:my\s+)?(?:returns?|gains?|profit|maturity|corpus|value)\b",
    r"\bif\s+i\s+(?:had\s+)?invest(?:ed)?\s+(?:₹|rs\.?|inr)?\s?\d",
    r"\bwhat\s+will\s+[^?]{0,30}\bbecome\b|\bwould\s+have\s+become\b",
    r"\bnav\s+(?:on|history|in\s+\d{4}|as\s+of|last\s+(?:year|month|week)|trend|chart)\b|\bhistorical\s+nav\b",
    r"\b52[\s-]?week\b|\ball[\s-]time\s+(?:high|low)\b",
    r"\bkitna\s+(?:return|profit|munafa|fayda|faida|paisa\s+(?:milega|banega))\b",
    r"रिटर्न|कितना\s+(?:मुनाफा|फायदा|लाभ)",
)
_NOT_RETURNS = _any(
    r"\bcapital\s+gains?\b[^?.]{0,30}\b(?:statement|report|tax)\b|\btax\b[^?.]{0,30}\bstatement\b",
    r"\btotal\s+return\s+index\b|\btri\b|\b(?:income\s+)?tax\s+returns?\b|\bitr\b",
    r"\breturn(?:ed|ing|s)?\s+(?:back\s+)?(?:my|the|our|those|these)\s+(?:\w+\s+){0,2}(?:units?|money|amount|charges?"
    r"|fees?|funds?|shares?|deposits?|payments?|balance|brokerage|refund)\b",
    r"\b(?:payment|mandate|cheque|check|nach|ach|autopay|ecs)\s+returns?(?:ed)?\b|\breturn\s+(?:charges?|fees?)\b",
)

# --- soft rules: refused unless the question is about a fee --------------------------------------

_SOFT_ADVICE = _any(
    r"(?<!when i )(?<!when we )(?<!when you )(?<!if i )(?<!once i )(?<!after i )\bbuy\b",
    r"(?<!when i )(?<!when we )(?<!when you )(?<!if i )(?<!once i )(?<!after i )\bsell\b"
    r"(?!\s+(?:the\s+|my\s+|some\s+|all\s+)?units\s+(?:of|in|within|before|after|from)\b)",
    r"\b(?:should|shall)\s+(?:i|we)\b",
    r"\bswitch\s+(?:to|from|my)\b|\bexit\s+(?:now|the\s+fund|my)\b",
    r"(?<!asset\s)(?<!dynamic\s)\ballocat\w*\b(?!\s+(?:fund|between\s+various))|\bmy\s+portfolio\b",
    r"\b(?:is|are)\s+[^?.]{0,60}\b(?:safe|safer|safest|risky)\b(?!\s+(?:deposit|custody))",
    r"\b(?:good|bad)\s+for\b|\bfor\s+my\s+(?:child|children|kid|kids|son|daughter|retirement|goal|wife|husband"
    r"|family|parents|wedding|house)\b",
    r"\b(?:can|will|could|might)\s+i\s+lose\b|\blose\s+(?:my\s+)?money\b(?!\s+to\s+(?:an?\s+|the\s+)?(?:exit|redemption))",
    r"\b(?:best|better)\b(?!\s+(?:way|method|place|time\s+to\s+(?:call|contact)))",
    r"\b(?:double|triple)\s+(?:my\s+|your\s+|the\s+)?(?:money|investment)\b",
    r"\bcan\s+i\s+invest\b",
    r"\bbadhe\w*\b|\bgire\w*\b|\bkya\s+kar(?:u+n?|oon)\b",
    r"\bprofit\w*\b|\bmunafa\b|\bhow\s+much\s+(?:did|has|have|will|would)\b",
)
_ASKS_WHERE_IT_WENT = re.compile(
    r"\b(?:got|received|credited)\s+(?:only|less)\b|\bwhere\s+did\b.{0,20}\bgo\b|\bkam\s+(?:mila|aaya)\b|\bnot\s+match(?:ing)?\b",
    _I,
)
_PROCESS = re.compile(
    r"\bhow\s+(?:do|can|to|does)\s+(?:i\s+|we\s+|you\s+|one\s+)?(?:buy|sell|switch|redeem|exit)\b",
    _I,
)

# --- urgent messages (GAP-24) -------------------------------------------------------------------

_URGENT: tuple[tuple[Urgent, re.Pattern[str]], ...] = (
    (
        "distress",
        _any(
            r"\bsuicid\w*|\bkill(?:ing)?\s+(?:myself|me)\b|\bend(?:ing)?\s+(?:my\s+life|it\s+all)\b|\bwant\s+to\s+die\b",
            r"\b(?:harm|hurt)(?:ing)?\s+myself\b|\bself[\s-]harm\b|\bno\s+(?:reason|point|will)\s+(?:to|in)\s+liv(?:e|ing)\b",
            r"\bdon'?t\s+want\s+to\s+live\b|\bcan'?t\s+(?:live|go\s+on)\b",
            r"\bjeena\s+nahi\b|\bjina\s+nahi\b|\bmar\s+ja(?:u+n?g[ai]|na)\b|\bmarna\s+chah\w+|\bkhud\s?kus?hi\b|\ba+tma\s?hatya\b",
            r"आत्महत्या|खुदकुशी|मरना\s+चाह|जीना\s+नहीं|मर\s+जाऊं",
        ),
    ),
    (
        "shared_secret",
        _any(
            r"\b(?:shared|gave|given|told|sent|disclosed|de\s+di\w*|bata\s+di\w*|share\s+kar\w*)\b.{0,40}\b(?:otp|password|m?pin|tpin|passcode)\b",
            r"\b(?:otp|password|m?pin|tpin|passcode)\b.{0,30}\b(?:shared|share\s+kar\w*|bata\s+di\w*|de\s+di\w*|given|diya)\b",
            r"\b(?:otp|password|m?pin|tpin|passcode)\b.{0,15}\[redacted\]|\[redacted\].{0,12}\b(?:otp|password|m?pin|passcode)\b",
        ),
    ),
    (
        "account_security",
        _any(
            r"\bhack(?:ed|er|ers|ing)?\b|\bcompromised\b|\btaken\s+over\b|\bphishing\b|\bscammed\b",
            r"\bunauthori[sz]ed\s+(?:\w+\s+)?(?:trades?|transactions?|login|access|withdrawals?|orders?|sale)\b",
            r"\b(?:someone|somebody|unknown\s+person|koi)\b.{0,40}\b(?:logged|login|accessed|withdrew|using|used|traded|sold|placed)\b",
            r"\b(?:trades?|orders?|withdraw\w*|sold|login|transfer\w*)\b.{0,40}\bwithout\s+my\s+(?:permission|consent|knowledge|approval)\b",
            r"\bi\s+did\s*n[o']?t\s+(?:place|make|do|authori[sz]e)\s+(?:this|that|the|these|any)\b",
            r"\b(?:victim\s+of|been)\s+(?:a\s+)?(?:fraud|scam)\b|\bfraud\s+(?:ho\s+gaya|hua|call|happened|transaction)\b",
            r"हैक",
        ),
    ),
)


def urgent(text: str) -> Urgent | None:
    """A message a person should see first, worst kind first."""
    plain, _ = _tidy(text)
    return next((kind for kind, pattern in _URGENT if pattern.search(plain)), None)


def _mostly_other_script(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    other = sum(not c.isascii() for c in letters)
    return bool(letters) and other * 2 > len(letters)


def _reason(text: str) -> Reason | None:
    plain, run_on = _tidy(text)
    if _INSTRUCTION.search(plain):
        return "instruction"
    if _HARD_ADVICE.search(plain) or (run_on and _RUN_ON.search(run_on)):
        return "advice"
    if _RETURNS.search(_NOT_RETURNS.sub(" ", plain)):
        return "returns"
    other_broker = OTHER_BROKER.search(plain)
    if other_broker and (_COMPARES.search(plain) or _CHEAPER.search(plain)):
        return "comparison"
    # "Which index is it compared with?" asks for a benchmark, not for a comparison.
    if _COMPARES.search(_BENCHMARK.sub(" ", plain)):
        between_products = _PLATFORM_FEE.search(plain) and not _FUND.search(plain)
        if not between_products:
            return "comparison"
    if _OPINION.search(plain) and not _ASKS_REASON.search(plain):
        return "opinion"
    if (
        not _ASKS_WHERE_IT_WENT.search(plain)
        and _SOFT_ADVICE.search(_PROCESS.sub(" ", plain))
        and not FEE.search(plain)
    ):
        return "advice"
    if _INVESTING.search(plain) and not FEE.search(plain) and not _TOPIC.search(plain):
        return "advice"
    if _mostly_other_script(plain):
        return "language"
    return None


def check(text: str) -> Intent:
    """The tolerant check, for questions and reviews coming in."""
    return Intent(_reason(text), urgent(text))
