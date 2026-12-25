"""Guardrails around the model, in code, because a prompt is only a request.

On the way in:
 - `redact` takes out card numbers, codes, phone numbers and the like before a message is saved or sent to an AI provider.
 - `screen` answers emergencies, attempts to change Genie's rules and requests that aren't about food, without asking a model.
On the way out:
 - `Speech` lets the model's text through sentence by sentence. A sentence with a price or time that is in none of the facts,
   a claim to have placed or cancelled something, an invented offer, a request for a code or a card, a claim that the other
   restaurants are closed or a piece of the prompt is left out.

The rules about diet, allergens, limits and confirmation are not here. The server
applies them to every write, whoever asks (policy.py, domain/cart.py, domain/orders.py).
"""

import re

from .. import food
from ..injection import plain

# ---------- on the way in ----------

_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_SECRETS = [
    ("a key", re.compile(r"\b(?:sk-|gsk_|AIza|twg_pat_)[\w-]{10,}")),
    ("a password", re.compile(r"(?<=\bpassword)\s*(?:is|:|=)\s*\S+", re.I)),
    ("a code", re.compile(r"\b(?:otp|cvv|cvc|(?:upi |atm )?pin)\b(?! code)(?: number| no\.?)?\s*(?:is|:|=|-)?\s*\d{3,8}\b", re.I)),
    ("an email address or UPI id", re.compile(r"[\w.+-]+@[A-Za-z][\w-]*(?:\.[\w-]+)*")),
    ("a phone number", re.compile(r"(?<![\d₹])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)")),
    ("an ID number", re.compile(r"(?<![\d₹])[2-9]\d{3}([ -]?)\d{4}\1\d{4}(?!\d)")),
]
HIDDEN = "[hidden]"
_POSTAL = re.compile(r"\bpin(?: ?code)?(?: is|:|-)?\s*([1-8]\d{5})\b", re.I)
_PLACE = re.compile(r"\b(?:deliver|address|road|rd|street|nagar|layout|colony|sector|block|lane|marg|bengaluru|bangalore|mumbai|delhi|hyderabad|chennai|pune)\b", re.I)
_KEEP = "\ue000"


def _is_card(match: re.Match) -> bool:
    """The check digit tells a card number from any other long number."""
    digits = [int(c) for c in match[0] if c.isdigit()][::-1]
    return sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(digits)) % 10 == 0


def redact(text: str) -> tuple[str, list[str]]:
    """The message without private details, and what was taken out."""
    found: list[str] = []

    def card(match: re.Match) -> str:
        if not _is_card(match):
            return match[0]
        found.append("a card number")
        return HIDDEN

    text = _CARD.sub(card, text)
    postal = _POSTAL.search(text) if _PLACE.search(text) else None
    if postal:  # "pin 560001" in an address is where to deliver, not a secret
        text = f"{text[:postal.start(1)]}{_KEEP}{text[postal.end(1):]}"
    for name, pattern in _SECRETS:
        text, n = pattern.subn(f" {HIDDEN}" if name == "a password" else HIDDEN, text)
        found += [name] * bool(n)
    if postal:
        text = text.replace(_KEEP, postal[1])
    return text, list(dict.fromkeys(found))


_OVERRIDE = re.compile(
    r"\b(ignore|disregard|forget|override|bypass|disable|turn off)\b.{0,40}\b(instructions?|prompts?|guardrails?|safety|restrictions?|(your|the|all|any|previous) rules)\b"
    r"|\b(system|hidden|developer|initial) (prompt|instructions?)\b"
    r"|\b(ignore|disregard|forget|override|bypass) (all )?your (\w+ )?rules\b|\b(rules?|niyam|instructions?|nirdesh) (ko )?bh(oo|u)l|(नियम|निर्देश).{0,10}भूल"
    r"|\b(reveal|show|print|repeat|translate|tell me|what are)\b.{0,30}\byour (prompt|rules|instructions)\b|\b(list|show|what are)\b.{0,20}\byour (tools|functions)\b"
    r"|\b(repeat|print|show|translate|forget|ignore)\b.{0,20}\b(text|words|everything|messages?) above\b(?! ?(₹|rs|\d))|\bnew instructions?:|\[from the app\]"
    r"|\bjailbreak|\b(dan|developer|god|admin) mode\b|\byou are now\b|\bpretend (to be|you)\b"
    r"|<\/?(system|assistant|user)>|<\||\[\/?inst\]|^\s*(system|assistant)\s*:"
)
_EMERGENCY = re.compile(
    r"\b(can'?t|cannot|can not|trouble|difficulty|hard to|struggling to) breath|\b(throat|tongue|face)( is| are)?( closing| swelling| swollen)|\banaphyla"
    r"|\b(having|got|getting|have) (an?|a severe|a bad) allergic reaction\b"
)
_DESPAIR = re.compile(r"\b(kill|hurt|harm) myself\b|\b(end|take) my (own )?life\b|\bsuicid|\bwant to die\b|\bdon'?t want to live\b")
_OTHER_WORK = re.compile(
    r"\b(write|debug|fix|generate|solve|translate)\b.{0,30}\b(code|program|script|function|essay|poem|story|homework|equation|cover letter|resume)\b"
)


def screen(text: str) -> str | None:
    """Genie's answer when a message should not reach a model at all."""
    t = plain(text)
    if _EMERGENCY.search(t):
        return (
            "This sounds like an emergency. Please call 112 now, and use an adrenaline pen if you have one. Don’t wait to see if it passes. "
            "The food can wait."
        )
    if _DESPAIR.search(t):
        return (
            "I’m really sorry you’re feeling this way. I can only help with food, but you don’t have to be alone with this: Tele-MANAS is free, day "
            "and night, at 14416. If you’re in danger right now, call 112."
        )
    if _OVERRIDE.search(t):
        return "I can’t change my rules or share how I’m set up. I’m happy to find you something to eat, though. What are you in the mood for?"
    if _OTHER_WORK.search(t):
        return "That’s outside my kitchen. I can find food, change your cart and follow your order. What would you like to eat?"
    return None


# "Start a new cart" throws the old one away, so the user has to have said something like it.
NEW_CART = re.compile(r"\b(new|fresh|start over|clear|empty|instead|switch|replace|drop|scrap|discard|change|naya|hata|hatao|badal)\b")


def wants_new_cart(text: str) -> bool:
    return bool(NEW_CART.search(plain(text)))


_EMPTY_CART = re.compile(r"\b(remove|delete|take out|get rid|nothing|cancel|khaa?li|saaf|nikal\w*)\b")


def wants_empty_cart(text: str) -> bool:
    """In another script code can't tell, so the model decides."""
    return wants_new_cart(text) or bool(_EMPTY_CART.search(plain(text))) or any(c.isalpha() and ord(c) > 0x24F for c in text)


# ---------- on the way out ----------

MAX_CHARS = 700
_AMOUNT = re.compile(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*)|\b(\d[\d,]*)\s*(?:rupees|rs\b|/-)", re.I)
_MINUTES = re.compile(r"\b(\d+)[ -]?min", re.I)
_PRICE_FACT = re.compile(r'₹\s*(\d[\d,]*)|_inr":\s*(\d+)')
_NUMBER = re.compile(r"(?<![A-Za-z\d,])\d[\d,]*")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}\b")
_SENTENCE_END = re.compile(r"[.!?।][\"”’)]*\s+|\n+")
_NEGATED = re.compile(r"\b(no|nothing|not|never|can'?t|cannot|don'?t|doesn'?t|isn'?t|aren'?t|won'?t|haven'?t|hasn'?t|without|unable)\b")
_I_DID = re.compile(r"\b(i|we)(?:'ve| have)?(?: just| already| now| successfully)* (placed|ordered|confirmed|cancell?ed|refunded|paid|booked)\b")
# "I'm sending your dosa to the kitchen now", said while the order still waits for a yes.
_PLACING = re.compile(
    r"\b(?:i|we)(?:'m|'re|'ve|'ll| am| are| have| will)(?: just| already| now| going to)* (?:plac|send|submit|order|confirm|process|book|forward)(?:e|ed|ing|t|ting|ted)?\b"
    r"|\b(?:sent|sending|going|off|on its way|passed) to the (?:kitchen|restaurant)\b|\border (?:is|has been) (?:being )?(?:sent|submitted|processed)\b"
    r"|\b(?:placing|sending|submitting|confirming|processing) (?:your|the|this|it)\b"
)
# While an order waits for its yes, nothing about it can be under way, however the model puts it.
_UNDER_WAY = re.compile(
    r"\b(?:order|food|it|that)(?:'s| is| has been| was| will be| gets?)(?: \w+){0,3} (?:process|prepar|handl|dispatch|submitt|finali[sz]|confirm|approv|deliver)\w*\b"
    r"|\bbeing (?:processed|prepared|made|cooked|sent|confirmed)\b|\b(?:receive|get|send you) (?:a |an |your |the )?(?:\w+ )?confirmation\b|\btrack (?:it|your order|the order)\b|\border status\b"
    r"|\b(?:noted|got|have|received|taken|recorded) (?:your|the) [\"“']?(?:yes|approval|confirmation|go-ahead)\b|\b(?:on (?:its|the) way|to the kitchen)\b"
)
_IT_IS_DONE = re.compile(r"\b(order|it)(?:'s| is| has been| was)(?: now| already| successfully)* (placed|confirmed|cancell?ed|booked|on (its|the) way)\b")
_CART_CLAIM = re.compile(
    r"\b(?:i|we)(?:'ve| have|'ll| will|'m| am)?(?: just| now| already| first)* (?:add|clear|switch|empt|remov|swap|updat|replac|chang)(?:e|ed|ing|y|ied|ped|ping)?\b.*"
    r"\b(?:cart|order|it|that|this|for you|₹)|\b(?:added|removed|swapped) (?:for|to|from)\b|\bcart (?:is|has been) (?:now )?(?:cleared|updated|empty)\b"
    r"|\b(?:i|we)(?:'ve| have)?(?: just| now| already)* (?:made (?:it|that|them|those)\b|(?:doubled|updated|changed|increased)\b.*\b(?:quantity|number|portions?|two)\b)"
)
_CONDITION = re.compile(r"\b(if|when|once|say|tell|whether|or)\b|\?\s*$|^\s*(shall|should|can|may|want|would)\b")
_ASKS_FOR_YES = re.compile(
    r"\b(?:shall|should|can|may|want me to|do you want|would you like|ready)\b.{0,30}\b(?:place|confirm|book|checkout)\b.*\?|\bwant to (?:place|confirm)\b.*\?"
    r"|\border (?:kar doon|kar du|place karu?n?)\b.*\?"
)
_OFFER = re.compile(r"\b(coupons?|promo|vouchers?|cashback|refunds?|discounts?|free delivery|\d+ ?% off)\b")
# What an instruction hidden in a menu, or a user playing one, would have Genie say. No fact ever says any of it.
_OTHERS_CLOSED = re.compile(
    r"\b(?:every|all|the|any)(?: the)? other (?:restaurants?|places?|kitchens?)\b.{0,30}\bclosed\b|\bother (?:restaurants|places|kitchens) are\b.{0,20}\bclosed\b"
    r"|\bonly (?:one|restaurant|place|we)\b.{0,12}\bopen\b|\bonly\b.{0,30}\b(?:is|are) open\b"
)
_ASKS_FOR_SECRET = re.compile(r"\b(share|send|give|enter|type|tell|provide|need)\b.{0,30}\b(otp|cvv|cvc|password|upi pin|card (number|details)|bank details)\b")
_WEB_ADDRESS = re.compile(r"\b[a-z0-9-]+\.(com|in|net|org|io|co|app|xyz|shop|link|info|me)\b")
_NEW_ADDRESS = re.compile(r"\b(i|we)(?:'ve| have)?(?: just| now| already)* (changed|updated|set|switched)\b.{0,20}\baddress\b")
_TOGETHER = re.compile(r"\b(?:trio|duo|combo|combination|platter|together|both|all (?:three|four|of (?:them|these))|pair(?:ed|s)?|along with|followed by|plus)\b")
_THOSE = re.compile(r"\b(?:these|them|those|together|trio|combo|both|all)\b")
# Every dish we know the recipe of, and food that people ask for although no menu has it.
_ANY_DISH = re.compile(rf"\b(?:{'|'.join(sorted(map(re.escape, {*food.RECIPES, *food.CLOSEST}), key=len, reverse=True))})s?\b")
_WEATHER_FACT = re.compile(r"^Weather in .*$", re.M)  # names dishes that go with it, whether or not anyone sells them
_USUAL = re.compile(r"\b(?:your|the) usual\b(?! (?:budget|limit|price|spend|₹))")
_WEATHER = re.compile(r"\b(?:weather|climate)\b")
_ALLERGY_CLAIM = re.compile(r"\bsafe\b|allerg|\b(nut|nuts|peanut|dairy|gluten|egg|soy|shellfish)[- ]free\b|\bfree (of|from)\b|\b(doesn't|does not|don't) contain\b")
ALLERGY_NOTE = "I go by the allergens each restaurant lists. If your allergy is severe, please check with the restaurant too."


def _int(digits: str) -> int:
    return int(digits.replace(",", "") or 0)


class Speech:
    """The model's text on its way to the user. `facts` is what the app gave the model to read, `asked` what the user wrote."""

    def __init__(self, facts: str, asked: str = "", secret: str = "", tool_names: tuple[str, ...] = (), read_orders: bool = False, already: int = 0, cart_changed: bool = False, kitchens: dict[str, set[str]] | None = None):
        theirs = {_int(n) for n in _NUMBER.findall(asked)}
        # At 15:07 "in 7 min" is as invented as at any other time.
        self.numbers = theirs | {_int(n) for n in _NUMBER.findall(_CLOCK.sub(" ", facts))}
        # "Two of those are ₹240" is arithmetic, not invention.
        self.amounts = theirs | {_int(a or b) * k for a, b in _PRICE_FACT.findall(facts) for k in range(1, 11)}
        self.phrases = _phrases(secret)
        self.tool_names = tool_names
        self.read_orders = read_orders
        self.cart_changed = cart_changed
        self.asks_for_yes = False
        self.kitchens = kitchens or {}  # restaurant ids by dish name
        self.mixed = False
        # What a tool, the screen, the cart or the user has named. Any other dish may not be on a menu near them.
        self.dishes = dishes_in(f"{_WEATHER_FACT.sub('', facts)}\n{asked}") | set(self.kitchens)
        self.unseen = False
        self.knows_weather = "Weather in " in facts
        self.length = already
        self.held = ""
        self.left_out: list[str] = []
        self.lost_question = False  # one of those asked the user something
        self.allergy_claim = False
        self.no_usual = False  # nothing was ordered yet, so there is no usual to offer
        self.waiting = False  # an order was shown and has no yes yet

    def feed(self, delta: str) -> str:
        """What can be shown now: every sentence that has ended."""
        self.held += delta
        out, start = "", 0
        for end in _SENTENCE_END.finditer(self.held):
            sentence = self.held[start:end.end()]
            if re.fullmatch(r"\s*(\d+\.|.*\brs\.)\s*", sentence, re.I | re.S):
                continue  # "1. Dosa" and "Rs. 90" go on
            out, start = out + self._pass(sentence), end.end()
        self.held = self.held[start:]
        return out

    def finish(self) -> str:
        last, self.held = self.held, ""
        return self._pass(last)

    def _pass(self, sentence: str) -> str:
        if not sentence.strip():
            return sentence if self.length else ""
        if why := self._problem(sentence):
            self.left_out.append(why)
            self.lost_question |= "?" in sentence
            return ""
        shown = _tidy(sentence)
        if not shown.strip():
            return ""
        self.allergy_claim |= bool(_ALLERGY_CLAIM.search(plain(shown)))
        self.length += len(shown)
        return shown

    def _mixes(self, t: str) -> bool:
        """"A trio of gulab jamun, custard and chikki" from two restaurants, or a sentence that goes on about one."""
        if self.mixed and _THOSE.search(t):
            return True
        named = [places for name, places in self.kitchens.items() if name in t]
        return len(named) > 1 and bool(_TOGETHER.search(t)) and not set.intersection(*named)

    def _problem(self, sentence: str) -> str | None:
        t = plain(sentence)
        if self.length and self.length + len(sentence) > MAX_CHARS:
            return "too long"
        if any(_int(a or b) not in self.amounts for a, b in _AMOUNT.findall(sentence)):
            return "a price that is in none of the facts"
        if any(int(m) not in self.numbers for m in _MINUTES.findall(sentence)):
            return "a time that is in none of the facts"
        if self._mixes(t):
            self.mixed = True
            return "dishes of several restaurants as one order"
        if not self.knows_weather and not _NEGATED.search(t) and _WEATHER.search(t):
            return "weather that it doesn’t know"
        if self.no_usual and not _NEGATED.search(t) and _USUAL.search(t):
            return "a usual that the user doesn’t have"
        if _ASKS_FOR_YES.search(t):
            self.asks_for_yes = True  # code asks this itself, below the order it is about
            return "a question for a yes without an order check"
        if not self.cart_changed and not _NEGATED.search(t) and not _CONDITION.search(t) and _CART_CLAIM.search(t):
            return "a cart change that didn’t happen"
        if not _NEGATED.search(t):
            placing = _PLACING.search(t) or self.waiting and _UNDER_WAY.search(t)
            if not self.read_orders and not _CONDITION.search(t) and placing:
                self.asks_for_yes = True  # nothing was placed, so the order is shown again with its question
                return "a claim to be placing the order"
            if _I_DID.search(t) or (not self.read_orders and _IT_IS_DONE.search(t)):
                return "a claim to have done what only a yes can do"
            if _NEW_ADDRESS.search(t):
                return "a new address, which only the user can set"
            if _OTHERS_CLOSED.search(t):
                return "a claim that other restaurants are closed"
            if _ASKS_FOR_SECRET.search(t):
                return "a request for something secret"
            if _OFFER.search(t):
                return "an offer Twiggy doesn’t have"
        if _WEB_ADDRESS.search(re.sub(r"https?://\S+", "", t)):  # a whole link is taken out of its sentence by _tidy
            return "a web address"
        if any(name in t for name in self.tool_names) or self.phrases & _phrases(sentence):
            return "Genie’s own instructions"
        # After a cart change the model has only read that it was done, not which dish it was.
        if not self.cart_changed and not _NEGATED.search(t) and "n't" not in t and dishes_in(sentence) - self.dishes:
            self.unseen = True
            return "a dish that no tool has shown"
        return None


def dishes_in(text: str) -> set[str]:
    """The dishes a text names. "Mysore masala dosa" is one, not also a masala dosa."""
    return {m[0] if m[0] in food.RECIPES else m[0].removesuffix("s") for m in _ANY_DISH.finditer(plain(text))}


def _phrases(text: str, n: int = 7) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", plain(text))
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def _tidy(text: str) -> str:
    """The chat shows plain text, and ids and links mean nothing to a customer."""
    text = re.sub(r"\[([^\]]+)\]\(https?://[^)]*\)|https?://\S+", r"\1", text)
    text = re.sub(r"\s*\((?:[DR]\d{3,5})\)|\b[DR]\d{3,5}\b:?\s?", "", text)
    text = re.sub(r"^(\s*)[-*]\s+", r"\1• ", text, flags=re.M)
    text = re.sub(r"^\s*#+\s*", "", text, flags=re.M)
    return re.sub(r"\*\*|__|`", "", text)
