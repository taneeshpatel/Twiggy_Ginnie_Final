"""What people say to Genie that isn't an order: questions about Twiggy, about a dish they are looking at, and complaints.

`service` answers what has one true answer (paying, delivery fees, coupons), so it runs before any model. A model knows
nothing about these and would have to guess. `about_dish`, `which_one` and `chat` are for the turns that rules.py takes
when no model answers: a model gets the same facts and words them better itself.

Nothing here promises what Twiggy can't do, and every answer ends with something the user can do next.
"""

import re

from .. import food
from ..policy import ALLERGEN_LABEL
from ..util import format_inr
from .guard import ALLERGY_NOTE, plain

Words = tuple[str, str]  # in Hinglish and in English

_SERVICE: list[tuple[str, Words]] = [
    (r"\b(coupons?|promo(?: ?codes?)?|vouchers?|discounts?|offers?|cashback|deals?)\b", (
        "Abhi koi coupon ya offer nahi hai, lekin delivery free hai. Budget batao, usmein sabse accha dhoond deta hoon.",
        "There are no coupons or offers right now, but delivery is free. Tell me a budget and I’ll find the best that fits it.",
    )),
    (r"\bhow much (?:is|for|do you charge for)\b.{0,10}\bdelivery\b|\bdelivery\b.{0,20}\b(charges?|fees?|cost|price|free|kitna|kitne)\b|\b(charges?|fees?|cost)\b.{0,20}\bdelivery\b", (
        "Delivery free hai. Jo total main dikhata hoon, wahi dena hai.",
        "Delivery is free. The total I show you is all you pay.",
    )),
    (r"\b(how|kaise)\b.{0,20}\b(pay|payment)\b|\b(cod|cash on delivery|upi|gpay|google pay|phonepe|paytm|credit card|debit card|net ?banking|payment (?:options?|methods?|modes?))\b|\bpay (?:by|with|in|using|online)\b", (
        "Paise delivery par dene hain, abhi kuch nahi. Card ya UPI details yahan mat bhejna.",
        "You pay when the food arrives, so there’s nothing to pay now. Please don’t send card or UPI details here.",
    )),
    (r"\b(schedule|pre-?order|order (?:it )?for later|deliver (?:it )?(?:later|tomorrow))\b|\b(?:deliver|send|order)\b.{0,20}\b(?:at|for|by) \d{1,2}(?::\d\d)? ?(?:am|pm|baje)\b", (
        "Baad ke liye schedule nahi kar sakta, order turant kitchen ko jaata hai. Cart taiyaar rakh sakte ho aur sahi time par “order kar do” bolo.",
        "I can’t schedule an order: it goes to the kitchen as soon as you say yes. You can fill the cart now and tell me to place it when it’s time.",
    )),
    (r"\b(?:share|send|give|invite)\b.{0,40}\blink\b|\blink\b.{0,30}\b(?:cart|friends?)\b|\bshare\b.{0,15}\bcart\b|\border(?:ing)? (?:together )?with (?:my |a |some )?(?:friends?|colleagues)\b|\bstart a group order\b", (
        "Haan, link se saath mein order kar sakte ho: cart mein ek dish daalo, cart kholo aur “Order with friends” dabao. Dost apni dishes khud add karte hain, order aap place karte ho.",
        "Yes, you can share your cart: put a dish in it, open the cart and press “Order with friends”. You get a link, your friends add their own dishes, and you place the order.",
    )),
]
SERVICE = [(re.compile(pattern), words) for pattern, words in _SERVICE]


def service(text: str) -> Words | None:
    """The answer to a question about how Twiggy works."""
    t = plain(text)
    return next((words for pattern, words in SERVICE if pattern.search(t)), None)


# ---------- complaints and small talk ----------

REFUND = re.compile(r"\b(refund|money back|paise wapas|compensat\w*)\b")
_BAD_FOOD = re.compile(
    r"\b(food|order|dish|it|khana|meal|biryani|dosa)\b.{0,25}\b(was|were|is|came|arrived|tha|thi)\b.{0,20}\b(cold|bad|awful|terrible|horrible|stale|spoil\w*|wrong|missing|disgusting|spilled|raw|"
    r"undercooked|tasteless|bekaar|bekar|thanda|kharab|ganda)\b|\b(wrong|missing|spoiled|stale) (order|item|dish|food|thing)\b|\b(complain|complaint)\b"
)
LATE = re.compile(r"\b(late|delayed|taking (?:so|too|very) long|still waiting|not (?:arrived|come|reached|delivered)|hasn'?t (?:arrived|come|reached)|nahi aaya|der ho|deliver (?:it )?(?:fast|quick|soon)\w*|jaldi (?:bhej|la)\w*|hurry up|is (?:it|my order|my food) (?:cooking|ready|coming|on its way))\b")
_HUMAN = re.compile(r"\b(human|real person|phone number|call (?:me|(?:the |my )?(?:rider|driver|delivery|restaurant))|contact|customer (?:care|support|service)|support team|call centre|call center|helpline|agent|manager)\b")
_WHO = re.compile(r"\b(who are you|what are you|which ai|chat ?gpt|are you (?:a |an )?(?:real|gemini|human|bot|robot|ai|person)|your name|kaun ho)\b")
_CROSS = re.compile(r"\b(useless|stupid|idiot|dumb|pathetic|worst|hate (?:this|you)|rubbish|bakwas|bewakoof|not helpful|wrong things?|bad suggestions?|waste of time|doesn'?t work|not working)\b")
_SAFE = re.compile(r"^(?:is|are|kya)\b.*\bsafe\b")
_OFF_TOPIC = re.compile(r"\b(joke|news|cricket|score|movie to watch|sing|song|capital of|president|prime minister|stock|bitcoin)\b")


def is_complaint(text: str) -> bool:
    t = plain(text)
    return bool(REFUND.search(t) or _BAD_FOOD.search(t))


def complaint(text: str, delivered: bool) -> Words:
    after = " You can also note it in your rating on the order’s page." if delivered else ""
    if REFUND.search(plain(text)):
        return (
            "Sorry ki aisa hua. Main yahan se refund nahi de sakta. Kuch aur accha dhoond doon?",
            f"I’m sorry about that. I can’t give refunds from here.{after} If you’re still hungry, tell me what you’d like and I’ll look for a better place.",
        )
    return (
        "Sorry, aisa nahi hona chahiye tha. Main ise yahan se theek nahi kar sakta, lekin kisi aur jagah se kuch accha dhoond sakta hoon. Kya khaoge?",
        f"I’m sorry, that’s not how it should have been. I can’t replace it from here.{after} Shall I find you something from a better rated place? Tell me what you feel like.",
    )


def chat(text: str) -> Words | None:
    """An answer to what isn't about food."""
    t = plain(text)
    if _WHO.search(t):
        return (
            "Main Genie hoon, Twiggy ka AI assistant. Aapki diet, budget aur time ke hisaab se khana dhoondta hoon, aur aapke haan ke bina kuch order nahi karta. Kya khaoge?",
            "I’m Genie, Twiggy’s AI assistant, not a person. I find food that fits your diet, budget and time, and I never order without your yes. What do you feel like?",
        )
    if _SAFE.search(t):
        return (
            "Jin dishes mein restaurant ne aapki allergy wali cheez likhi hai, unhe main hata deta hoon, lekin safe hone ka vaada nahi kar sakta. " + ALLERGY_NOTE + " Aapko kis cheez se allergy hai?",
            "I leave out every dish whose restaurant lists what you’re allergic to, but I can’t promise that a dish is safe. " + ALLERGY_NOTE + " What are you allergic to?",
        )
    if _HUMAN.search(t):
        return (
            "Main AI hoon aur yahan se kisi insaan se connect nahi kar sakta. Order track karna, cancel karna ya cart badalna main kar sakta hoon. Kya hua?",
            "I’m an AI and can’t connect you to a person from here. I can track your order, cancel it before cooking starts, or change your cart. What went wrong?",
        )
    if _CROSS.search(t):
        return (
            "Sorry, main theek se madad nahi kar paaya. Ek dish ya budget batao, main dobara koshish karta hoon.",
            "I’m sorry, that wasn’t good enough. Tell me one dish or a budget, and I’ll try again.",
        )
    if _OFF_TOPIC.search(t):
        return (
            "Ismein main kaccha hoon, khane mein pakka. Kya khaoge?",
            "I only know food, so I’ll leave that one to others. What do you feel like eating?",
        )
    return None


# ---------- a dish they are looking at ----------

_THIS = r"(?:it|this|that|they|these|those|the (?:dish|food)|ye|yeh|isme|ismein)"
_SPICY = re.compile(rf"\bspice level\b|\bhow (?:spicy|hot)\b|\b(?:is|are) {_THIS}\b.{{0,15}}\b(?:spicy|hot|mild)\b|\bkitn[aie] (?:teekha|spicy)\b|\bteekha hai\b")
_INSIDE = re.compile(
    rf"\bwhat(?:'?s| is| are) {_THIS}\s*\??$|\bwhat(?:'?s| is| are)? in(?:side)? {_THIS}\b|\bingredients?\b|\b(?:ye|yeh|isme|ismein) (?:kya|kya kya)\b|\b(?:does|do|is|are) (?:{_THIS}|there)\b.{{0,15}}\b(?:have|has|contain|made|any|safe|with|nuts?|peanuts?|dairy|milk|"
    r"egg|gluten|soy|onion|garlic)\b|\bkya (?:isme|ismein)\b|\ballergens?\b|\ballerg(?:y|ies) (?:info|information|details)\b"
)
_RATED = re.compile(rf"\b(?:reviews?|ratings?|rated)\b|^(?:is|are) {_THIS}\b(?: \w+)? (?:any )?good$|^is (?:it|this|that) (?:from )?(?:a )?good (?:place|restaurant)$")
_FROM = re.compile(rf"\bwhere(?:'?s| is| are)? {_THIS} from\b|\bwhich (?:restaurant|place)\b|\bwhat(?:'?s| is) the (?:restaurant|place)\b|\bkahan se\b")
MISTAKE = re.compile(r"\bi (?:ordered|placed|got) .{0,20}\bwrong\b|\bby mistake\b|\bgalti se\b")
OTHER_PLACE = re.compile(r"\bnot (?:from )?(?:this|that|the same) (?:restaurant|place)\b|\b(?:another|different|other|new|some other|better|closer) (?:restaurant|place)\b|\bfrom somewhere else\b")
_WHY = re.compile(rf"^(?:but |ok )?why (?:{_THIS}|only this)\b")
_PORTION = re.compile(r"^(?:is|are|will|does|do|how|kya)\b.*\b(?:enough|for (?:one|1|two|2|a) (?:person|people)|big|many people|serves?|portions?)\b|^(?:any )?(?:big|bigger|large|larger) (?:portions?|size|one)$")
_HEALTHY = re.compile(rf"\b(?:is|are) {_THIS}\b.{{0,15}}\b(?:healthy|oily|light|heavy|fattening|good for)\b|\bhow (?:many calories|healthy|heavy|oily)\b|\bcalories in\b")
_PRICE = re.compile(r"\bhow much (?:is|does|for|will)\b|\bwhat(?:'?s| is) the (?:price|total|cost)\b|\bkitne k[aei]\b|\bkitna hua\b|\btotal kitna\b|^(?:how much|price|total|kitna)(?: now| total| in total| altogether)?\W*$")
_TIME = re.compile(r"\bhow (?:long|soon|fast|much time)\b|\bkitna (?:time|der)\b|\bkitni der\b|\bkab tak\b|\bwhen will\b|\b(?:can|will|could) (?:it|they|you) (?:come|arrive|be here|deliver|reach)\b|\bcan you hurry\b|^(?:please |thoda |bhai )*(?:jaldi|quick|quickly|fast|asap|hurry)(?: please| bhai| karo| karna)*$")
# The words of the dish cards (marks.tsx), so a card and a sentence never disagree.
SPICE = ("not spicy at all", "mild", "mild", "medium", "hot", "very hot")


def _and(words: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(words[:-1]), words[-1]])) if words else ""


def listed(d: dict) -> str:
    """The allergens a restaurant lists for a dish, never as a promise."""
    names = [ALLERGEN_LABEL[a].lower() for a in d.get("allergens", [])]
    return f"The restaurant lists {_and(names)} for it." if names else "The restaurant lists no allergens for it."


def about_dish(text: str, d: dict) -> str | None:
    """An answer about one dish, from what is known about it: the cart line or a card on the screen."""
    t, name = plain(text), d["name"]
    if _SPICY.search(t):
        level = d["spice_level"]
        return f"{name} is {SPICE[max(0, min(level, 5))]}, {level} out of 5."
    if re.search(r"\b(?:does|do|will|is) \w+(?: \w+)? (?:come|served?) with\b|\bcomes? with (?:it|this|that)\b", t):
        return f"The menu only says “{name}”, so I can’t promise that anything comes with it."
    if _FROM.search(t) and d.get("restaurant_name"):
        return f"{name} is from {d['restaurant_name']} and takes about {d['eta_minutes']} min."
    if _RATED.search(t) and d.get("rating"):
        return f"{name} is rated {d['rating']} out of 5."
    if _WHY.search(t) and d.get("rating"):
        return f"{name} is rated {d['rating']}, takes about {d['eta_minutes']} min and costs {format_inr(d['price_inr'])}. Among the dishes that fit you, I go by rating and time."
    if re.search(r"\b(?:is|are|sure)\b.*\b(?:pure )?(?:veg|vegetarian|non[- ]?veg)\b", t) and d.get("veg_type"):
        return f"{name} is marked {dict(veg='vegetarian', egg='with egg', nonveg='non-veg')[d['veg_type']]} on the menu."
    if _PORTION.search(t):
        return "Restaurants don’t say how big a portion is, so I can’t promise that it fills you up. To get more, say “make it two”."
    if _HEALTHY.search(t):
        fried = "fried" in food.recipe(name)[0]
        hint = "is usually fried, so it’s not the lightest" if fried else "is a sweet, so it’s more of a treat" if food.is_sweet(name) else "isn’t a deep-fried dish" if food.made_of(name) else ""
        lead = f"{name} {hint}, but restaurants" if hint else "Restaurants"
        return f"{lead} don’t list calories, so I can’t promise more. For something lighter, just say so."
    if re.search(r"\b(?:is|are)\b.{0,25}\bjain\b|\bjain hai\b", t) and "jain_friendly" in d:
        return f"{name} is {'marked as' if d['jain_friendly'] else 'not marked as'} Jain by the restaurant."
    if _INSIDE.search(t) or re.search(r"\bsure\b.*\b(?:no|free|without)\b", t):
        usual = food.made_of(name)
        made = f"{name} is usually made with {_and(usual)}. " if usual else ""
        return f"{made}{listed(d)} {ALLERGY_NOTE}"
    return None


def usual_recipe(text: str, name: str | None) -> str | None:
    """"What's in pav bhaji?", about a dish that isn't on the screen."""
    usual = food.made_of(name) if name and re.search(rf"^(?:what(?:'?s| is| are)|tell me about) (?:an? |the )?{re.escape(name)}s?$|\bwhat(?:'?s| is) (?:in|inside)\b|\bingredients?\b|\bmade (?:of|with)\b|\bkya hota hai\b", plain(text)) else []
    return f"{name.capitalize()} is usually made with {_and(usual)}." if usual else None


_ABOUT = re.compile(
    r"^(?:is|are|does|kya|will)\b(?! (?:there|any|you|it|this|that)\b).*\b(?:\w+ free|jain|spicy|hot|mild|contains?|have|has|healthy|oily|light|heavy|nuts?|dairy|egg|gluten|onion|garlic|safe)\b|\bhow (?:spicy|hot|healthy|heavy|oily|big)\b"
)


def asks_about(text: str) -> bool:
    """"Is masala dosa gluten free?" or "how much is it?" asks, and orders nothing."""
    return asks_price(text) or bool(_ABOUT.search(plain(text)))


def about_named(text: str, name: str, d: dict) -> str:
    """The answer to such a question, from the best dish of that name."""
    about = re.sub("|".join(rf"\b{re.escape(w)}s?\b" for w in name.split()), "it", plain(text))
    price = f"{d['name']} from {d['restaurant_name']} is {format_inr(d['price_inr'])}."
    if recipe := usual_recipe(text, name):
        return f"{recipe} {price}"
    return price if asks_price(text) else about_dish(re.sub(r"\bit(?: it)+\b", "it", about), d) or f"{price} {listed(d)}"


def asks_price(text: str) -> bool:
    return bool(_PRICE.search(plain(text)))


def asks_time(text: str) -> bool:
    return bool(_TIME.search(plain(text)))


_WHICH = re.compile(
    r"\b(?:which|what|kaunsa|kaun sa|konsa)\b.{0,30}\b(?:best|better|good|recommend|suggest|should i|would you|lightest|healthiest|mildest|spiciest|cheapest|fastest|quickest|accha|sabse)\b"
    r"|\b(?:you|u) (?:choose|pick|decide|recommend|suggest)\b.{0,15}$|\b(?:can'?t|cannot) (?:decide|choose)\b|\bhelp me (?:choose|decide|pick)\b"
)


def which_one(text: str, shown: list[dict]) -> tuple[dict, str] | None:
    """One of the dishes on the screen, and why, for someone who can't choose."""
    t = plain(text)
    named = [d for d in shown if any(w in t.split() for w in food.base_name(d["name"]).split())]
    shown = named or shown  # "idli or dosa, which is better?"
    if len(shown) < 2 or not _WHICH.search(t):
        return None
    if re.search(r"\b(light\w*|health\w*)\b", t):
        return min(shown, key=lambda d: (-food.lightness(d["name"]), d["spice_level"])), "is the lightest of these"
    if re.search(r"\bmild\w*|less spicy\b", t):
        d = min(shown, key=lambda d: d["spice_level"])
        return d, f"is the mildest, {d['spice_level']} out of 5"
    if re.search(r"\bspic\w*\b", t):
        d = max(shown, key=lambda d: d["spice_level"])
        return d, f"is the spiciest, {d['spice_level']} out of 5"
    if re.search(r"\b(cheap\w*|sasta)\b", t):
        d = min(shown, key=lambda d: d["price_inr"])
        return d, f"costs the least, {format_inr(d['price_inr'])}"
    if re.search(r"\b(fast\w*|quick\w*)\b", t):
        d = min(shown, key=lambda d: d["eta_minutes"])
        return d, f"is the quickest, about {d['eta_minutes']} min"
    d = max(shown, key=lambda d: (d["rating"], -d["eta_minutes"]))
    return d, f"has the best rating of these, {d['rating']}"


# ---------- what only the kitchen can do ----------

_EXTRAS = r"(?:chutney|sauce|ketchup|mayo\w*|pickle|achaar|salt|oil|butter|ghee|sugar|masala|gravy|sambar|raita|cutlery|spoons?|forks?|plates|napkins?|tissues?|lemon|salad)"
_FOR_KITCHEN = re.compile(rf"\b(?:extra|less|more|no|without|add|kam|zyada|thoda) {_EXTRAS}\b|\b{_EXTRAS} (?:kam|zyada|extra|alag|on the side|separate\w*)\b|\bpack\w* (?:it |them )?(?:separate\w*|well)\b|\bwell done\b|\bbone ?less\b|\bhalf (?:plate|portion)\b|\badd (?:a )?(?:note|instructions?)\b")


_MAKE_IT = re.compile(r"\bmake (?:it|them) (?:\w+ )?(?:crispy|crisp|crunchy|soft|fresh)\b|\bmake (?:it|them) (?:more |extra |really |very )?(?:spicy|spicier|hotter)\b|\bextra (?:crispy|crisp|crunchy)\b")


def for_kitchen(text: str) -> bool:
    """"Extra chutney please" is for the cook. Nothing on a menu matches it."""
    return bool(_FOR_KITCHEN.search(plain(text)))


def without_kitchen(text: str) -> str:
    """What is left to order when the words for the cook are taken out."""
    return _FOR_KITCHEN.sub(" ", plain(text))


def made_to_order(text: str) -> bool:
    """"Make it extra crispy" names a kind of food and still asks for none."""
    return bool(_MAKE_IT.search(plain(text)))


_WITH_MORE = re.compile(rf"\b{_THIS} with (?:some |extra |more |a little )?(?:cheese|onions?|peanuts|nuts|cream|paneer|curd|coriander|chilli|{_EXTRAS})(?: please)?$")


def topped(text: str) -> bool:
    """"Can I have it with cheese" is about the dish that waits, not about another one."""
    return bool(_WITH_MORE.search(plain(text)))


KITCHEN_NOTE: Words = (
    "Ye main yahan se nahi badal sakta, lekin cart page par “Add a note for the kitchen” mein likh do aur wahin se order karo.",
    "I can’t change how the kitchen makes it, but you can write that in “Add a note for the kitchen” on the cart page and place the order there.",
)
