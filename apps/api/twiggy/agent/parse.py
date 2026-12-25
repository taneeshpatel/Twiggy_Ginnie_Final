"""Reads limits, approvals and dish names out of a message, without a model.

The agent uses it to recognise a yes or no and to capture stated limits, so the
model can't drop them. The rule-based fallback (rules.py) uses all of it.
Mirrors apps/genie/lib/agent/parse.ts, which serves the browser-only demo mode.
"""

import re
from typing import Literal

from pydantic import BaseModel

from ..food import _MEANING, RECIPES, _WITH_A_DRINK, asked_for, near, respell, usual_spelling, without_food
from ..policy import CUISINE_WORDS, canonical_allergens, split_allergies
from ..schemas import Allergen, Cuisine, Diet

Kind = Literal[
    "order", "confirm", "decline", "quantity", "swap", "cheaper", "track", "cancel", "cart", "preview", "usual", "greeting", "help", "remove", "clear",
    "restaurants", "thanks", "limits", "more", "undo", "unsure", "pardon",
]


class NamedItem(BaseModel):
    """A dish named in the message. Without `name`, the words matched nothing we have."""

    name: str | None = None
    words: str
    quantity: int | None = None
    dish_id: str | None = None  # the very one on the card, not only its name


class Intent(BaseModel):
    kind: Kind = "order"
    quantity: int | None = None
    too_many: int | None = None  # a quantity over MAX_QUANTITY
    max_total: int | None = None
    max_eta: int | None = None
    diet: Diet | None = None
    exclude: list[Allergen] = []
    # Allergies that no restaurant lists ("fish"). They can't be checked, only left out by the usual recipe.
    other_allergies: list[str] = []
    # Nothing but "I'm allergic to fish": something to keep, not something to order by.
    only_allergy: bool = False
    spice: Literal["hot", "mild"] | None = None
    less_spicy: bool = False
    cuisine: Cuisine | None = None
    # The food words of the message as a search ("potato snack", "noodles or rice"), the same one by one, and what shouldn't be in it.
    food: str = ""
    terms: list[str] = []
    unwanted: list[str] = []
    # "Apart from my favourites", "not my usual", "not from this place": what these are is known to the app, see `RulesAgent.left_out`.
    apart: list[Literal["favourites", "places", "usual", "here"]] = []
    # "I said ...": the last answer missed what they meant.
    corrects: bool = False
    # "Show me something with aloo" wants a list, not a dish in the cart.
    look: bool = False
    restaurant: str | None = None
    light: bool = False
    meal: Literal["breakfast", "lunch", "dinner", "snack"] | None = None
    recommend: bool = False
    # "My favourites" are the dishes, or the restaurants, saved with a heart. "Add it to my favourites" is a change to them.
    favourite: Literal["dish", "place", "change"] | None = None
    # "Something else", "another sweet": dishes that weren't shown yet.
    other: bool = False
    # "What else do they have?", about the restaurant of the dish on the screen.
    same_place: bool = False
    # "Two of each": a new amount for every dish in the cart.
    each: bool = False
    # "Make it combo", "the large one": another size of the dish on the screen.
    size: str | None = None
    # "Add one more" is 1 and "one less" is -1, counted from what is in the cart.
    change: int | None = None
    # What matters most, when they say so: "the cheapest thing you have".
    prefer: Literal["price", "speed", "rating"] | None = None
    # How many people eat, when they say so ("we are 5").
    people: int | None = None
    # "Surprise me": they want Genie to choose, not to be asked.
    surprise: bool = False
    # They name the weather and want food that goes with it.
    weather: bool = False
    # How many concrete things the user told us. 0 means we should ask.
    signals: int = 0
    # "yes, but cheaper" carries an edit as well as a yes.
    with_edit: bool = False
    # "Also a brownie" goes into the same order; "I want a pizza" may start another one.
    adds: bool = False
    # "Forget the budget": the price and time limits no longer apply.
    drops_limits: bool = False
    hinglish: bool = False
    # They typed where to deliver. Nothing in the chat can change that, so they are told.
    address: bool = False
    items: list[NamedItem] = []
    # "Remove the first item", "make the second one two": a line of the cart by its place, from 0. -1 is the last.
    place: int | None = None


# Words that never name food on their own.
FILLER = set(
    "a an the some one ek please pls me i want would like get order give send add also and with plus aur bhi "
    "for of to my our us can you could need chahiye mangwa manga do de dena kar karo bhej hey hi genie piece pieces plate plates "
    "portion portions extra side sides more remove delete take out off hata hatao nikal from cart order it".split()
)
# Common Hindi words in romanised food orders. Two or more make a message Hinglish.
HINGLISH = re.compile(
    r"\b(kuch|kya|hai|haan|nahi|nahin|chahiye|manga|mangwa|mangao|de|do|dena|kar|karo|wala|wali|tak|se|kam|jaldi|teekha|sasta|wahi|bhai|yaar"
    r"|khana|aur|bhi|mujhe|abhi|kitna|kab|aayega|mat|bina|thoda|zyada|accha|theek|chalega|nashta"
    r"|khau|khaun|khila|meetha|chatpata|garam|halka|andar|bhook|lagi|jaye|ho|batao|dikhao|ke|ka|ki)\b"
)
NUMBER_WORDS = {
    "one": 1, "ek": 1, "a": 1, "an": 1, "two": 2, "do": 2, "couple": 2, "three": 3, "teen": 3, "four": 4, "char": 4, "chaar": 4, "five": 5,
    "paanch": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "das": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
}
CONFIRM = re.compile(
    r"^(yes|yep|yeah|ya|yup|haan|han|ha|haan ji|ji|ok|okay|okk|sure|confirm|confirmed|place it|place the order|go ahead|do it|theek hai"
    r"|thik hai|chalega|kar do|order it|book it|get (?:it|that|this)|take it|go for it|go$|y$|(?:de|bhej) do$|(?:sounds|looks) good$)\b"
)
LOOK = re.compile(r"^(show|list|suggest|compare)\b|\b(show me|options?|suggestions|dikha|dikhao|dikhaiye|dikhana|batao)\b|\b(what|which|kya)\b.*\b(have|there|available|hai|milega)\b|\bdo you have\b")
# "10 of those", "I want three of them": a new amount of what is in the cart.
_OF_THOSE = re.compile(r"\b(\d+|[a-z]+) (?:of (?:those|these|them|that|this|it)|(?:wahi|aise|same))\b(?!\s+(?!please|pls|now|instead|thanks|then|bhai|yaar)[a-z])")
# "Order 2", "okay make it two", "keep one", "ok 2 kar do": nothing but a new amount of the dish in the cart.
_PLAIN_QUANTITY = re.compile(
    r"^(?:(?:ok|okay|sure|yes|yeah|fine|it'?s fine|that'?s fine|alright|accha|theek hai|then|so|please)\s+)*"
    r"(?:(?:(?:reduce|change|increase|bring|cut)(?: (?:it|that|them))?(?: down)? to|make (?:it|that|them)|make|just|only|keep|keep it at|order|get|get me|give me|i want|i'll take|i'll have|take)\s+)*"
    r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|chaar|paanch)"
    r"(?:\s+(?:please|pls|now|instead|only|plates?|pieces?|portions?|kar do|kardo|karo|de do|bhej do|bhejo|mangwa do|order karo|order kar do|chahiye|bhai|yaar|then))*$"
)
# These start with "no" and mean "fine".
_REASSURING = re.compile(r"\b(?:no (?:worr(?:y|ies)|problems?|issues?|prob|probs)|not a problem|koi (?:baat|dikkat|problem) nahi)\b", re.I)
_RAISES = re.compile(r"^(?!.*\b(?:not|don'?t|never|no|mat)\b).*\b(?:raise|increase|extend|bump|badha|badhao|badhado|go over)\b")
DECLINE = re.compile(r"^(?:hmm+ |oh |ok |okay |fine |alright )?(no|nope|nah|nahi|nahin|not now|not yet|stop|don'?t|wait|hold on|leave it|never ?mind|forget it|rehne do|(?:i|i've|i have) changed my mind|mat karo|mat|ruko|abhi nahi|later|baad mein)\b")

# "None of these", "what else": other dishes than the ones just shown.
_MORE_LIKE_IT = re.compile(
    r"^(?:ok(?:ay)? |no |hmm+ |nah |nahi |nahin )*(?:(?:none|not any|not one|not) (?:of )?(?:these|those|them)|not (?:that|this)(?: one)?|(?:what'?s|anything|something) (?:similar|like (?:it|that|this))|(?:(?:show|give|find|get|suggest)(?: me)? )?(?:what|anything|something|kuch) (?:else|aur|alag|different)|(?:show|give|suggest|see|any|dikhao|give me|show me)?(?: me)? ?"
    r"(?:some |any |the )?(?:more|other|another|different)(?: (?:ones?|options?|dish(?:es)?|choices?|suggestions?|things?))?|aur (?:kuch|dikhao|options?)(?: dikhao| batao)?|next)"
    r"(?: (?:do you have|is there|you have|please|pls|instead|to eat|dikhao|batao|hai|then|(?:for|under|below|within) (?:₹ ?)?\d+))*$"
)
# The same said in other words: nothing in the message but small words, and one that asks for something new.
_OTHER = re.compile(r"\b(?:else|another|other|different|alag|naya|kuch aur|aur kuch|(?:something|anything|some|dish|dishes) new|new (?:one|ones|thing|things|dish|dishes|options?|suggestions?|ideas?))\b")
_NO_MORE = re.compile(r"\b(?:nothing|not? anything|no(?:body|thing)?) else\b|\b(?:don'?t|do not|didn'?t) (?:want|need) (?:any|some|another|other)|\bthat'?s (?:all|it)\b|\bkuch (?:aur )?nahi\b")
_AROUND_OTHER = set(
    "ok okay no nah nahi nahin hmm hm please pls plz can could will would you u i me us my want wanna like to need get give show see suggest suggestion suggestions recommend recommendation "
    "recommendations find tell try have eat some something anything any thing things the a an one ones option options choice choices idea ideas dish dishes food else other another different "
    "new more aur kuch alag naya dikhao dikha batao do de karo kar mujhe chahiye hai then instead now again genie yaar bhai don't dont not this these those that it none of from what what's is "
    "there but also too still really totally completely bored already saw seen just".split()
)

# "My favourites", "the dishes I liked": what the user has saved with a heart. "A crowd favourite" and "my favourite is dosa" are something else.
_FAV = r"(?:favou?rites?|favou?rate|fav(?:e|s|es)?)"
_SAVED = r"(?:dish(?:es)?|foods?|items?|ones?|things?|meals?|places?|restaurants?|list)"
_FAVOURITES = re.compile(
    rf"(?<!your )(?<!their )(?<!his )(?<!her )(?<!'s )(?<!s' )(?<!crowd )(?<!all time )(?<!\ba )(?<!an )\b{_FAV}\b(?! (?:\w+ )?(?:is|was)\b)(?! (?:\w+ )?(?:of|in|among|for) (?!mine\b|all\b))"
    rf"|\b(?:which|what|any|one|some|cheapest|fastest|best) (?:(?:one|dish) )?(?:of|from|in|among) (?:all )?my (?:\w+ )?{_FAV}\b"  # "which of my favourites is the cheapest?"
    rf"|\b(?:my|the|mere|meri) (?:liked|loved|saved|hearted) {_SAVED}\b|\b(?:from|of|in) (?:my |the )?(?:likes|liked|hearts|hearted)\b|\b{_SAVED} (?:that |which )?i(?: have|'ve)? (?:liked|loved|saved|hearted|favou?rited)$"
)
_NO_BUT = re.compile(r"(?:no|nah|nahi|wait|don'?t forget) (?!more\b)")
_FAVOURITE_PLACE = re.compile(rf"\b(?:{_FAV}|liked|loved|saved|hearted) (?:restaurants?|restos?|places?|hotels?)\b|\b(?:restaurants?|places?) (?:that |which )?i(?: have|'ve)? (?:liked|loved|saved|hearted)$")
_CHANGE_FAVOURITES = re.compile(
    rf"\b(?:add|save|put|keep|mark|set)\b.*\b(?:to|in|into|as|on)(?: my| the| a| an)? {_FAV}\b|\b(?:remove|delete|take)\b.*\b(?:from|off|out of)(?: my| the)? {_FAV}\b|\b(?:remove|delete|clear|empty)(?: all)?(?: my| the)? {_FAV}$|\bun{_FAV}\b"
)
_ALL_OF_THEM = re.compile(
    r"^(?:(?:ok|okay|yes|yeah|sure|please|haan|i want|i'?ll (?:take|have)|give me|get me|get|take|add|order|then) )*(?:all(?: of)?(?: (?:them|these|those|it))?(?: (?:two|three|four|five|six|[2-6]))?|both(?: of (?:them|these|those))?|everything|sab(?: kuch)?|saare|dono)"
    r"(?: (?:please|pls|chahiye|de do|kar do|add karo|add kar do|bhej do|to (?:my |the )?cart))*$"
)


def all_of_them(raw: str) -> bool:
    """"All of them", about the dishes on the screen."""
    return bool(_ALL_OF_THEM.match(normalise(raw)))


def wants_other(t: str) -> bool:
    return bool(_OTHER.search(t)) and not _NO_MORE.search(t)


def without_other(raw: str) -> str:
    """The rest of "something else, but spicy"."""
    return re.sub(r"\b(?:else|another|other|different|new|but|alag|naya|suggest|recommend|something|anything)\b", " ", usual_spelling(raw.lower()))


_PARDON = re.compile(r"^(?:sorry |ok |what )?(?:huh|pardon(?: me)?|come again|what|kya|(?:repeat|say) (?:that|it)(?: again)?|say again|samajh nahi aaya|(?:i )?(?:don'?t|didn'?t) (?:understand|get it|get that))$")
# "No, 3" corrects the amount. Without the comma it could be "number 3", but only when there is a list to count.
_NOT_BUT = re.compile(r"^(?:no|nahi|nah|sorry|oh|actually|wait) (?:(?:no|sorry|actually|make it|only|just|i want|sirf|bas) )*(\d{1,2}|two|three|four|five|six|ek|do|teen|char)(?: (?:hi|total|only|please|chahiye|bas))*$")
_EACH = re.compile(r"\b(\d{1,2}|one|two|three|four|five|six|do|teen) (?:of )?(?:each|both)\b")
_SAME_PLACE = re.compile(
    r"\bwhat (?:else |all )?(?:do|does|can) (?:they|this (?:place|restaurant)|that (?:place|restaurant)) (?:have|sell|serve|make|offer)\b|\b(?:from|at) (?:the )?(?:same|this|that) (?:place|restaurant)\b|\b(?:their|the|the restaurant'?s) menu\b|\b(?:recommend|suggest|goes|go|have|good|nice|sides?|side dish) (?:well )?(?:along )?with (?:it|this|that)$"
)
_ONE_MORE = re.compile(r"^(?:(?:ok|and|please|actually|no) )*(?:add |give me |get |order )?(\d{1,2}|one|two|three|four|five|ek) (?:plate |piece |portion )?(more|less|fewer|aur)(?: (?:of )?(?:it|that|this|those|them|plates?|pieces?))?(?: please)?$")
_SIZES = r"(regular|large|combo|special|small|medium|bigger|smaller)"
_SIZE = re.compile(rf"\bmake (?:it|that|them) (?:a |the )?{_SIZES}\b|\b{_SIZES} (?:ones?|size|wala)\b|^(?:in |the |a )*{_SIZES}(?: please)?$")
_OUT_AND_IN = re.compile(r"^(?:please )?(?:remove|delete|drop) (.+?) (?:and |then )*(?:add|get|give me|put) (.+)$")
_KEEP = re.compile(r"^(?:(?:no|ok|okay|actually|please) )*(?:just )?keep (?!it at)(?:the|my|it|that|this)\b")
_NONE_OF_IT = re.compile(r"^(?:make|set|change) (?:it|that|this)(?: to)? (?:0|zero|none|nothing)$")
_ONLY_SO_MANY = re.compile(r"^(?:no )?(?:only|just) (\d{1,2}|one|two|three|four|five|six) [a-z]")
_COUPLE = re.compile(r"\b(?:me and my|my) \w+ and (?:me|i)\b|\bme and my (?!friends|family|kids|colleagues|parents)\w+|\bfor both of us\b")
_UNDO = re.compile(r"\b(?:undo|(?:add|put|bring) (?:it|that|them) back|wapas (?:add|daal|rakh)\w*)\b")
_UNSURE = re.compile(r"^(?:(?:h+m+|u+m+|well|maybe|i'?m|i am|still|let me|i|need to|shayad|not) ?)*(?:h+m+|u+m+|sure|unsure|maybe|don'?t know|dunno|idk|think|confused|can'?t decide|pata nahi|sochne do)(?: (?:about it|yet|abhi|yaar))?$")
_COUNT = r"(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
_GROUP = re.compile(r"\b(?:we(?:'re| are)|hum|party of|family of|group of|team of|table for)\s+(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\b|\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|do|teen|char|chaar|paanch) (?:of us|people|persons|friends|guests|log|logon)\b")

PLACES = {w: n for n, words in enumerate(("first 1st pehla pehli", "second 2nd doosra doosri dusra dusri", "third 3rd teesra teesri tisra", "fourth 4th", "fifth 5th", "sixth 6th")) for w in words.split()}
_PLACE = re.compile(rf"\b(?:({'|'.join(PLACES)}|last)(?: (?:one|item|dish|wala))?|(?:item|number|no) ([1-9]))\b")
_NEW_AMOUNT = re.compile(rf"^(?:make|change|set) (?:the )?(?:{'|'.join(PLACES)}|last) (?:one|item|dish) (?:to )?(\d{{1,2}}|{_COUNT})$")

# Tried in order; the first that matches says what the message is about.
KINDS: list[tuple[str, Kind]] = [
    (r"\b(track|what did i order|did (?:you|it) (?:place|order|send|go through)|is (?:it|the order|my order) (?:placed|ordered|confirmed)|where(?: is|'s)(?! (?:it|this|that) from)|how much longer|how much more time|status|on (?:the|its) way|when will (?:it|my \w+|they) (?:come|arrive|reach|be here)|kahan|kab aayega|kab tak|kitna time|how long)\b", "track"),
    (r"\bcancel\b", "cancel"),
    (r"\b(clear|empty)\b.*\bcart\b|\b(?:clear|empty) (?:everything|all|it)\b|\b(remove|delete) (everything|all)\b|\bstart over\b", "clear"),
    (r"\b(remove|delete|take (?:out|off) (?:the|my|that|one)|hata do|hatao|hata|nikal do)\b", "remove"),
    (r"\b(what|which|show|list|any|see|tell me)\b.*\b(restaurants?|places)\b|\brestaurants? (near|around|available|in|open)\b|\bopen restaurants?\b|\brestaurants?\b.{0,12}\bopen\b", "restaurants"),
    (r"\b(preview|checkout|check out|review (my )?(cart|order)|place my order)\b", "preview"),
    (r"\b(?:what'?s|what is|show|tell me) (?:the |my )?(?:total|bill)\b|^(?:total|bill)$|\b((?<!in )(?<!to )(?<!into )my cart|show cart|view cart|(show|see|check|view|open)\b.{0,20}\bcart|what'?s in (?:my |the )?(?:cart|bag|basket)|what (?:do i have|is|all is|have i got|did i add) in (?:my |the )?(?:cart|bag|basket))\b", "cart"),
    (r"\b(?<!with my )(?<!of my )(usual|same as (?:last|before|yesterday)|same order|repeat|(?<!suggest )again|wahi|wohi|phir se)\b", "usual"),
]


def match_dish_name(phrase: str) -> str | None:
    """The longest catalogue dish whose words all appear in the phrase."""
    words = phrase.split(" ")
    found = [name for name in RECIPES if all(any(near(w, part) for w in words) for part in name.split(" "))]
    return max(found, key=lambda name: len(name.split(" ")), default=None)


def usual_name(phrase: str) -> str | None:
    """"Idli" and "vada" next to another dish: the plainest dish that people call that. "Paneer" is no dish."""
    words = [w.removesuffix("s") for w in phrase.split(" ") if w not in FILLER and w not in ("swap", "replace", "change", "only", "just") and w not in NUMBER_WORDS and not w.isdecimal()]
    if len(words) == 2:  # "fried rice"
        called = [n for n in RECIPES if n.endswith(" ".join(words))]
        return min(called, key=lambda n: ("egg" in n or "chicken" in n, len(n)), default=None)
    if len(words) != 1 or words[0] in _MEANING and words[0] not in ("dal", "chole"):
        return None
    called = [n for n in RECIPES if n.split(" ")[-1] == words[0]] or [n for n in RECIPES if n.split(" ")[0] == words[0]]
    return min(called, key=len, default=None)


def normalise(text: str) -> str:
    text = re.sub(r"₹|(?<![a-z])(?:rs\.?|inr|rupees?)(?![a-z])", " ₹", usual_spelling(text.lower()))  # not the "rs" in "first" or "burgers"
    text = re.sub(r"\s+", " ", re.sub(r"[^\w₹\s'-]|_", " ", text)).strip()
    return re.sub(r"^k+(?= |$)", "ok", re.sub(r"\byea+h+\b", "yeah", re.sub(r"\bye+s+\b", "yes", text)))


def as_number(token: str | None) -> int | None:
    if not token:
        return None
    return int(token) if token.isdecimal() else NUMBER_WORDS.get(token)


def _first(text: str, *patterns: str) -> str | None:
    for p in patterns:
        if m := re.search(p, text):
            return m[1]
    return None


def plain_quantity(raw: str) -> int | None:
    """The new amount, when a message says nothing else."""
    m = _PLAIN_QUANTITY.match(normalise(_REASSURING.sub(" ", raw.replace("’", "'"))))
    return as_number(m[1]) if m and m[0].strip() not in ("do", "ek", "char") else None


def raises_limit(raw: str, quantity: int, total: int) -> bool:
    """The answer to "₹296 is over the ₹200 you set. Shall I raise it?". Asking again for the same amount, knowing the total, is a yes too."""
    plain = normalise(_REASSURING.sub(" ", raw.replace("’", "'")))
    if (amount := plain_quantity(raw)) is not None:
        return amount == quantity
    intent = parse(raw)
    if intent.max_total and intent.max_total < total:
        return False
    if not plain or _RAISES.search(plain) or re.fullmatch(r"(?:it'?s |that'?s |all )?(?:fine|good|alright|right)|chalo", plain):
        return True
    return parse_answer(plain, "raise", total).kind == "confirm"


# What may stand beside a yes. Any other word means the message is about something else: "ok show me desserts" is no approval.
_YES_WORDS = set(
    "yes yep yeah ya yup haan han ha ji ok okay okk sure confirm confirmed place it that this the order go ahead do theek thik hai chalega kar book buy "
    "please pls thanks thank you now my for me and pakka bilkul genie bhai yaar looks look sounds is fine good great perfect nice cool correct right absolutely "
    "definitely done deliver send i want dijiye do de dena karo kardo kariye krdo kr abhi all let's lets proceed checkout with bro dear so then well of everything both y mangwa mangwao mangao bhej bhejo bhejdo get take i'll".split()
)
# Words that ask for the order themselves, so "order karo" needs no yes in front.
_ORDER_WORDS = {"order", "place", "confirm", "confirmed", "book", "buy", "proceed", "mangwa", "mangwao", "mangao", "bhejdo", "bhejo", "bhej"}
_ALSO = {"cancel": {"cancel", "stop"}, "switch": {"clear", "start", "new", "cart", "a", "switch"}, "suggest": {"one", "add", "take", "i'll", "get", "have"}}


# "Ok thanks" is politeness, "ok is this good?" a question and "ha ha" a laugh. None of them may spend money.
_WEAK_YES = {"ok", "okay", "okk", "yeah", "ya", "ha", "han", "yup", "yep", "so", "well", "then"}
_POLITE = {"thanks", "thank", "you", "good", "great", "perfect", "nice", "cool", "right", "bro", "dear", "bhai", "yaar", "and", "genie", "now"}
_ASKS = re.compile(r"\b(?:is|do|will|sounds?|looks?) (?:it|this|that|the)\b(?! (?:now|please|pls|order))|^(?:ha ?){2,}$|^(?:yeah|ya|ok|okay) right\b")
# "Okay, I get it" is understanding, and "ok so" or "ok let's" is only the start of a sentence.
_NOT_YET = re.compile(r"\bi (?:get|take) (?:it|this|that)\b|.\b(?:so|well|let'?s|and|with|for|the|my|i)$")


def clear_yes(raw: str) -> bool:
    """Whether a message made of yes words really is a yes."""
    words = normalise(raw.replace("’", "'")).split(" ")
    polite = words[0] in _WEAK_YES and any(w in _POLITE for w in words) and all(w in _WEAK_YES | _POLITE for w in words)
    asks = _ASKS.search(" ".join(words)) and not re.search(r"\bdo (?:it|this|that)\b", " ".join(words))
    return "?" not in raw and not polite and not asks and not _NOT_YET.search(" ".join(words)) and "both" not in words  # both of what?


def half_yes(raw: str) -> bool:
    """Starts like a yes and says nothing else, but isn't clearly one, so Genie asks again."""
    t = normalise(raw.replace("’", "'"))
    if not t:
        return bool(re.search("[👍👌✅🆗]", raw))
    return bool(CONFIRM.search(t)) and all(w in _YES_WORDS for w in t.split(" ")) and not clear_yes(raw)


# Said about what Genie has just shown, not about an order that was placed.
_DROP_IT = re.compile(
    r"^(?:(?:actually|please|pls|oh|ok|okay|yes|sorry|hmm+|no|and|just) )*(?:cancel (?:it|that|this|them|all of (?:it|that))|never ?mind|forget (?:it|that|about it)|(?:i )?(?:don'?t|do not) (?:want|order|need) (?:it|that|this|them|any(?:thing)?|any of (?:it|them|these|those))"
    r"|(?:skip|drop) (?:it|that|this))(?: (?:please|pls|now|anymore|any more|bhai|yaar|(?:and )?(?:i )?(?:don'?t|do not) (?:want|order|need) (?:it|that|this|anything)(?: now)?))*$"
)
_TAKE_AWAY = re.compile(r"^(?:please )?(?:remove|delete) (?:it|that|this|them|those|these)(?: please)?$")


# About the dish that Genie has just suggested: not an order yet, that still gets its own question.
_TAKE_IT = re.compile(
    r"^(?:(?:ok|okay|yes|yeah|sure|fine|alright|great|good|done|perfect|haan|han|then|please|cool|hmm+) )*(?:i'?ll (?:take|have|go with|try) |let'?s (?:try|go with|get|have|take) |(?:go|going) (?:for|with) |get me |give me |add |get |take )?"
    r"(?:(?:that|this|it)(?:'s| is)? ?)?(?:works|fine|sounds good|looks good|good|perfect|great|nice|okay|will do)$|^(?:(?:ok|okay|yes|yeah|sure|fine|alright|great|good|done|perfect|haan|han|then|please|cool|hmm+) )*"
    r"(?:i'?ll (?:take|have|go with|try) |let'?s (?:try|go with|get|have|take) |(?:go|going) (?:for|with) |get me |give me |add |get |take )?"
    r"(?:it|that|this|that one|this one|(?:ye|yeh|wo|woh|wahi) ?(?:wala|wali|hi)?)(?: (?:please|pls|then|chalega|sounds good|de do|kar do|dedo))*$|^(?:ok|okay|yes|yeah|fine|sure|great) (?:add|take|get)$"
)


# "No, keep my cart", also the page's own button. "Keep" alone reads as "show me my order again".
_KEEP_IT = re.compile(r"^(?:(?:no|nope|nah|nahi|please) )*keep (?:it|(?:my|the|this|that)(?: (?:old|current|first|existing))? (?:cart|order|limit|budget|one))(?: as (?:it )?is)?(?: please)?$")


# "Don't cancel it", "no, I said yes": taken for a no by its first word.
_NO_TO_A_NO = re.compile(r"\b(?:don'?t|do not|never) (?:stop|cancel|remove|drop|skip|clear|delete)\b|\b(?:cancel|remove|delete) (?:mat|nahi)\b|\bno i said (?:yes|haan)\b")


def parse_answer(raw: str, waiting_for: str | None, total: int | None = None) -> Intent:
    """A message while something waits for a yes. Only a plain yes counts as one, because it can spend money."""
    if (rest := _REASSURING.sub(" ", raw)).strip(" ,.!"):
        raw = rest
    intent, t = parse(raw), normalise(raw.replace("’", "'").replace(",", ""))
    if waiting_for in ("preview", "choose", "suggest") and _NO_TO_A_NO.search(t):
        return intent.model_copy(update={"kind": "order", "with_edit": False})  # it is neither a no nor a clear yes, so it is asked again
    dropped = _DROP_IT.search(t) or waiting_for in ("choose", "suggest") and _TAKE_AWAY.search(t)
    if waiting_for and waiting_for != "cancel" and dropped:
        return intent.model_copy(update={"kind": "decline"})
    if waiting_for in ("switch", "raise", "cancel") and _KEEP_IT.match(t):
        return intent.model_copy(update={"kind": "decline"})
    if waiting_for and half_yes(raw):
        return intent.model_copy(update={"kind": "order", "with_edit": False})
    if waiting_for in ("preview", "choose", "suggest") and orders_it(raw) or waiting_for in ("choose", "suggest") and _TAKE_IT.match(t):
        return intent.model_copy(update={"kind": "confirm", "with_edit": False})
    if intent.kind == "confirm" and intent.with_edit:  # "yes, but add an idli" is about the idli
        again = parse(re.sub(r"^(?:but|and|just|please) ", "", CONFIRM.sub("", t).strip()))
        return again if again.kind != "order" or again.signals else intent
    if intent.kind != "confirm":
        return intent
    if not waiting_for:
        rest = CONFIRM.sub("", t).strip()  # "ok what's for lunch" only starts like a yes
        again = parse(rest) if rest else intent
        return again if rest and not all(w in _YES_WORDS for w in rest.split(" ")) else intent
    if waiting_for == "switch" and re.match(r"yes switch to\b", t):  # the button
        return intent
    allowed = _YES_WORDS | _ALSO.get(waiting_for, set()) | ({f"₹{total}", str(total), "₹"} if total else set())
    if all(word in allowed for word in t.split(" ")):
        return intent
    rest = CONFIRM.sub("", t).strip()
    again = parse(rest)
    return again if again.kind != "confirm" else again.model_copy(update={"kind": "order"})


def corrects_amount(raw: str) -> bool:
    """"No, 3" about the order that waits for a yes."""
    return bool(_NOT_BUT.match(normalise(raw)))


def orders_it(raw: str) -> bool:
    """"Order karo", "place my order", "okay order": the user wants what is in the cart, and nothing else is said."""
    words = normalise(raw.replace("’", "'")).split(" ")
    if words[:2] == ["i", "said"]:
        words = words[2:]
    if len(words) > 2 and words[0] in ("great", "good", "perfect", "nice", "cool"):  # "great order" is praise
        words = words[1:]
    while words and words[0] in ("fine", "alright", "done", "please", "pls", "ab", "and", "so", "then", "now", "just"):
        words = words[1:]
    starts = bool(words) and (words[0] in _ORDER_WORDS or bool(CONFIRM.search(" ".join(words))) or words[0] in ("let's", "lets", "i"))
    asks = any(w in _ORDER_WORDS for w in words) or bool(re.match(r"(?:get|take) (?:it|this|that)\b|go for it$", " ".join(words)))
    return "?" not in raw and starts and all(w in _YES_WORDS for w in words) and asks


MAX_QUANTITY = 50
_WHERE = r"(?!(?:me|us|everyone|the door|night|noon|midnight|any time|this (?:time|hour)|\d{1,2} ?(?:am|pm|o'?clock))\b)(?P<where>[^.!?;\n]+?)(?=$|[.!?;\n]|,? (?:and )?(?:get|order|add|make|give|i want|i'd like|please|under|within|with|asap)\b)"
_ADDRESS = [
    re.compile(rf"\b(?:deliver|send|bring|ship)(?: (?:it|this|that|them|food|(?:my |the )?order))? (?:to|at) {_WHERE}"),
    re.compile(r"\b(?:to|at) (?P<where>(?:flat|house|plot|door|no\.?|#)? ?\d[^.!?;\n]*?\b(?:road|rd|street|st|\w*nagar|layout|colony|sector|\d+(?:st|nd|rd|th) (?:cross|main)|block|lane|marg|chowk|phase|apartments?)\b[^.!?;\n]*)"),
    re.compile(rf"\b(?:my |the |delivery )*address (?:is|to|:) (?!(?:right|correct|fine|ok|okay|good|same|the same)\b){_WHERE}"),
    re.compile(r"\b(?:change|update|edit|set|new|wrong) (?:my |the |delivery )*(?P<where>address)\b"),
    re.compile(r"\b(?:pin|pin ?code|postal code)(?: is|:|-)? ?(?P<where>[1-8]\d{5})\b"),
]


def without_address(raw: str) -> tuple[str, bool]:
    """"Deliver to 12 MG Road, pin 560001" has two numbers, and neither is a quantity."""
    found = False
    for pattern in _ADDRESS:
        while m := pattern.search(raw.lower()):
            raw, found = f"{raw[:m.start()]} , {raw[m.end():]}", True
    return raw, found


# "Allergic to fish and sesame, so no sushi": the list ends where the next thought begins.
_ALLERGY_LIST = r"(?P<what>[^\W\d_]+(?:(?:\s*[,/&]\s*|[ -])[^\W\d_]+)*)"
_ALLERGIES = [
    re.compile(rf"(?P<own>\b(?:i'?m|i am|im)(?: (?!not\b|no\b)\w+){{0,2}} )?(?<!not )\b(?:allergic|allergy) to {_ALLERGY_LIST}"),
    re.compile(rf"(?P<own>\b(?:i|i've|i also) (?:have|got|have got) )(?:an? |my )?{_ALLERGY_LIST}[ -]allerg(?:y|ies)\b"),
    re.compile(rf"(?P<own>\b(?:mujhe|mujhko|muje) ){_ALLERGY_LIST} (?:se|ki) allergy\b"),
    re.compile(r"(?P<own>\bmy )?\b(?P<what>[^\W\d_]+) (?:se|ki) allergy\b"),
    re.compile(r"(?P<own>\bmy )?\b(?P<what>[^\W\d_]+) allergy\b"),
]
_NEXT_THOUGHT = re.compile(
    r"\b(?:so|but|please|pls|can|could|which|what|under|below|within|i|give|show|my|is|are|it|because|want|need|something|anything|order|get|find|suggest|recommend|make|add|with|"
    r"for|then|that|hai|then|this|snacks?|dinner|lunch|breakfast|meal|dessert|sweets?|curry|these|those|if|when|also want|to|from|in|on|kuch|bina|without)\b"
)
_NO_ALLERGEN = set(
    "a an the all any some no not nothing none many several few other certain different severe severely bad serious mild food foods stuff things thing product products item items "
    "dish dishes seed seeds oil kind kinds of type types every bad terrible have has your this that these causes cause about allergic".split()
)


def allergies(raw: str) -> tuple[list[str], list[str], str]:
    """The allergies a message names, the user's own among them, and the message without them. Slips of the typing are put right."""
    raw = respell(raw.replace("’", "'"))
    raw = re.sub(r"\bi(?:'m| am|'ve| have)(?: got)?(?: an?)? co?eliac(?: disease)?\b", "I'm allergic to gluten", raw, flags=re.I)
    raw = re.sub(r"\bintolerant to\b", "allergic to", re.sub(r"\b(\w+)[ -]intolerant\b", r"allergic to \1", raw, flags=re.I), flags=re.I)
    raw = re.sub(r"\b(\w+) intolerance\b", r"\1 allergy", raw, flags=re.I)
    text = raw.lower()
    named: list[str] = []
    own: list[str] = []
    for pattern in _ALLERGIES:
        spans = []
        for m in pattern.finditer(text):
            what = _NEXT_THOUGHT.split(m["what"])[0]
            words = what.split()
            if {"no", "not"} & set(words) or re.search(r"\b(?:no|not|don't have(?: an?| any)?) $", text[:m.start("what")]):
                continue
            found: list[str] = []
            for part in re.split(r"\s*[,/&]\s*|\b(?:and|or|aur|ya|nor)\b", what):
                rest = [w for w in re.split(r"[\s-]+", part) if w and w not in _NO_ALLERGEN]
                # "Peanuts milk" without a comma is two, "tree nuts" is one, and what we don't know stays together.
                unknown: list[str] = []
                while rest:
                    size = 2 if canonical_allergens(" ".join(rest[:2])) else 1
                    word = " ".join(rest[:size])
                    if canonical_allergens(word) or word in _MEANING:
                        found.append(word)
                    else:
                        unknown.append(word)
                    rest = rest[size:]
                if unknown:
                    found.append(" ".join(unknown[:2]))
            if found:
                named += found
                own += found if m["own"] else []
                end = m.start("what") + len(what) if len(what) < len(m["what"]) else m.end()
                spans.append((m.start(), end))
        for start, end in reversed(spans):
            text, raw = text[:start] + " , " + text[end:], raw[:start] + " , " + raw[end:]
    return list(dict.fromkeys(named)), list(dict.fromkeys(own)), raw


def own_allergies(raw: str) -> tuple[list[str], list[str]]:
    """Allergies the user says they have themselves: those that restaurants list, and the others."""
    return split_allergies(allergies(raw)[1])


# Words that state a limit or a wish `parse` reads, next to the names of food, cuisines and allergens.
_LIMIT_WORDS = set(
    "jain veg veggie vegetarian vegan eggetarian non plant based shakahari khana food meal lunch dinner breakfast snack nashta under below less than within max upto up "
    "budget tak se kam ke andar in min mins minutes minute quick fast jaldi asap no not without avoid bina free nut nuts tree light halka healthy mild spicy "
    "that which arrives made out other than but office home family friends hot teekha very really nice good tasty surprise something anything kuch bhi "
    "people persons person today tonight now fiery masaledar mujhe hume hai am "
    "suggest recommend eat so said say savoury savory".split()
)


def understood(raw: str) -> bool:
    """Whether every word of a wish means something here, so code can carry it out as well as a model could."""
    rest = normalise(without_food(allergies(raw)[2]))
    for pattern, _ in CUISINE_WORDS:
        rest = pattern.sub(" ", rest)
    known = FILLER | _LIMIT_WORDS
    return all(w in known or w in NUMBER_WORDS or w.strip("₹").isdecimal() or w in ("₹", "-") or canonical_allergens(w) for w in re.split(r"[\s-]+", rest) if w)


# Words that carry a request without being food, next to those that `understood` knows.
_ASKING_WORDS = set(
    "yes yeah yep yup haan han ha ji theek thik hai sahi accha acha ok okay please pls plz thanks sure fine hmm hm oh so then now again also too only just both all each of it its is are these those them they this that there here my mine mere meri mera "
    "favourite favourites favorite favorites fav favs liked loved saved hearted what what's which can you show see find choose pick between cheap cheaper cheapest costly expensive less more milder "
    "spicier fast faster fastest quicker quickest best rated top first second third fourth last item items list new different else other another any option options cart instead swap replace change "
    "restaurant restaurants place menu usual usually no not don't dont never mind i'll i'd i'm add make have want like on at same by myself hey bhai yaar dikhao dikha batao none one of us such similar aur alag naya ke ka ki karo kardo do se mein".split()
)


def reads_all(raw: str) -> bool:
    """Whether code knows every word of a message. One unknown word can turn the rest around ("my favourites are boring now"), so then a model reads it."""
    if _TWO_THOUGHTS.search(normalise(without_left_out(raw))):
        return False
    rest = normalise(without_food(without_left_out(raw))).replace("-", " ")
    unknown = [w for w in rest.split() if w not in _ASKING_WORDS and w not in PLACES]
    return understood(" ".join(unknown))


# "If", "because" and "not this, the other" join two thoughts, which word lists can't put together.
_TWO_THOUGHTS = re.compile(r"\b(?:if|unless|because|since|although|why)\b|\bnot (?:that|this|these|those|the)\b.*\bthe\b"
    r"|\b(?:\d+|two|three|four|do|teen) (?:different|alag|types?|kinds?)\b")
_JUST_NO = set(
    "no nope nah nahi nahin not now yet stop don't dont do wait hold on leave it never mind nevermind forget that this them these those thanks thank you please pls ok okay fine at sorry hmm hm oh actually "
    "order place want need any anything i i've have changed my mind rehne mat karo ruko abhi later baad mein cancel skip drop remove for the one genie bhai yaar said just keep old cart".split()
)


def just_no(raw: str) -> bool:
    """A no and nothing else. "No, I wanted the smoky one" says more than that."""
    return all(w in _JUST_NO or w.isdecimal() for w in normalise(_SAID.sub("", raw).replace("’", "'")).split())


_CANT_EAT = re.compile(
    r"\b(?:(?:can'?t|cannot|can not|never) (?:eat|have|take|drink|tolerate|digest|handle)|(?:don'?t|do not|doesn'?t|does not) (?:eat|drink|tolerate|digest))"
    r"((?: (?!(?:but|so|give|show|want|suggest|something|anything|please|for|in|with|i|make|order|get|then|because|just|only)\b)\w+){1,5})|\b(\w+) nahi+n? (?:kha|pee)\w*"
)

# The words around "weather" in a wish that says nothing else.
_ABOUT_WEATHER = re.compile(
    r"\b(?:weather|mausam|raining|outside|according|accordingly|as per|based|suits?|suitable|suited|goes|go|fits?|matches|perfect|right|current|outside|what|what.s|which|should|do|does|have|can|you|is|the|this|it|on|like|well|with|today.s|hisaab|hisab|mein|me|ke|jo|kya|khau|khaun|khaye|batao|dikhao)\b"
)


def by_weather(intent: Intent, raw: str) -> bool:
    """"Suggest something for this weather, under 500": code knows the weather and all of the wish. A named dish or a question about an order is for others."""
    return intent.weather and intent.kind == "order" and not any(i.name for i in intent.items) and not intent.restaurant and understood(_ABOUT_WEATHER.sub(" ", raw.lower()))


def stray_number(raw: str) -> int | None:
    """"Yes, order 240": a yes with a number that is no amount and no stated limit. Often misheard, so it is asked about."""
    words = normalise(raw.replace("’", "'").replace(",", "")).split(" ")
    numbers = [w.lstrip("₹") for w in words if w.lstrip("₹").isdecimal()]
    others = [w for w in words if not w.lstrip("₹").isdecimal() and w != "₹"]
    if len(numbers) != 1 or int(numbers[0]) <= MAX_QUANTITY or not others or "for" in others:
        return None
    return int(numbers[0]) if all(w in _YES_WORDS for w in others) and (others[0] in _ORDER_WORDS or CONFIRM.search(" ".join(others))) else None


def only_limits(intent: Intent, raw: str) -> bool:
    """"Jain food, gluten free" or "something under 200": no dish is named, but it is enough to choose one by. "I'm jain" is no order."""
    limit = intent.diet or intent.exclude or intent.max_total or intent.max_eta
    return intent.kind == "order" and bool(limit) and understood(raw) and not allergies(raw)[1] and not re.search(r"\b(i['’]?m|main|mai)\b", raw, re.I)


_NOT_THAT_KITCHEN = re.compile(
    r"\b(?:but|except|not|no|other than|apart from|besides|without|(?:bored|tired|sick) of)(?: (?:any|more|another))?\s+(south indian|north indian|chinese)\b(?: (?:food|again|please))*", re.I,
)


# "Apart from ...": what follows is what they don't want, and it must never be read as a wish for it.
_APART = r"(?:apart from|aside from|other than|except(?: for)?|excluding|besides|rather than|instead of|(?:any|every|some)thing but|but not)"
_NOT = (
    rf"(?:{_APART}|(?<!why )(?:not|nothing)|without|skip|avoid|ignore|leave out|(?:tired|bored|sick) of"
    r"|(?:don'?t|do not|didn'?t|never) (?:want|show|suggest|give|recommend|need|order|like|feel like|ask for|pick|choose))"
)
_BETWEEN = r"(?: (?:from|in|on|of|among|any|anything|something|one|ones|dish|dishes|items?|me|to|eat|have|order|show|want|give|suggest|again|all|the|my|mine|mere|meri|your|these|those|same|old))*"
_THEN = r"(?: (?:again|this time|today|now|please|pls|list|ones?|dish(?:es)?|food|items?|order))*"
_SAVED_ONES = rf"(?:{_FAV}(?: {_SAVED})?|(?:liked|loved|saved|hearted) {_SAVED}|usuals?)"
_HERE = r"(?:from|at) (?:here|there|(?:this|that|the same) (?:place|restaurant|one))"
_ALAWA = r"(?: (?:dish(?:es)?|khana|restaurants?))?(?: (?:ke (?:alawa|siwa|bina)|(?:ko )?chh?od (?:ke|kar|kr)|nahi|nahin|mat))"
_LEFT_OUT = [
    re.compile(rf"\b{_NOT}{_BETWEEN} (?P<what>{_SAVED_ONES})\b{_THEN}", re.I),
    re.compile(rf"\bno (?:more )?(?P<what>{_SAVED_ONES})\b{_THEN}", re.I),
    re.compile(rf"\b(?:(?:my|mere|meri|mera) )?(?P<what>{_SAVED_ONES}){_ALAWA}\b", re.I),
    re.compile(rf"\b{_NOT}(?: (?:something|anything|any|food|dish(?:es)?|to|order|eat))* (?P<what>{_HERE})\b", re.I),
]
_DISH_NAMES = "|".join(sorted((re.escape(n) for n in RECIPES), key=len, reverse=True))
_LEFT_DISHES = [
    re.compile(rf"\b(?:{_APART}|(?<!why )not)(?: (?:the|any|a))? (?P<what>(?:{_DISH_NAMES})(?:(?:,| and| or|, and|, or) (?:{_DISH_NAMES}))*)\b", re.I),
    re.compile(rf"\b(?:don'?t|do not) want(?: (?:the|any|a))? (?P<what>{_DISH_NAMES})\b", re.I),
]
# A restaurant, as it is written ("Tadka Express") or with its number ("tadka express 33").
_LEFT_PLACE = re.compile(rf"\b(?i:{_NOT})(?i:(?: (?:from|at|in|the|anything|something|food|dish(?:es)?))*) (?P<what>[A-Z][\w'&]*(?: [A-Z][\w'&]*)+(?: \d{{1,3}})?|[a-z][a-z'&]+(?: [a-z][a-z'&]+){{1,2}} \d{{1,3}})\b")
# "From tadka express 33", also without capitals.
_NUMBERED_PLACE = re.compile(r"\b(?:from|at)\s+((?!(?:my|the|home|office|under|here|there)\b)[a-z][\w'&]*(?:\s+[a-z][\w'&]*){1,2}\s+\d{1,3})\W*$", re.I)
_SAID = re.compile(r"^\W*(?:(?:no|nahi|but|arre|hey|genie)\W+)*(?:i|i'?m|i am) (?:said|told you|meant?|asked(?: for)?|asking for|saying)(?: (?:that|to))?\W+(?=\w)", re.I)


def left_out(raw: str) -> tuple[list[str], list[str], str]:
    """What a message rules out by a name only the app can look up ("my favourites"), the dishes and restaurants it rules out, and the rest of it."""
    apart: list[str] = []
    names: list[str] = []

    def saved(m: re.Match) -> str:
        what = m["what"].lower()
        apart.append("usual" if what.startswith("usual") else "here" if re.match(r"(?:from|at) ", what) else "places" if _FAVOURITE_PLACE.search(what) else "favourites")
        return " "

    def dishes(m: re.Match) -> str:
        names.extend(re.split(r",? (?:and|or) |, ", m["what"].lower()))
        return " "

    def place(m: re.Match) -> str:
        words = m["what"].lower().split()
        if set(words) & (_LIMIT_WORDS | FILLER | set(NUMBER_WORDS)) or all(w.isdecimal() or w in _MEANING for w in words):
            return m[0]
        names.append(" ".join(words))
        return " "

    for pattern in _LEFT_OUT:
        raw = pattern.sub(saved, raw)
    for pattern in _LEFT_DISHES:
        raw = pattern.sub(dishes, raw)
    raw = _LEFT_PLACE.sub(place, raw)
    return list(dict.fromkeys(apart)), list(dict.fromkeys(names)), raw


def without_left_out(raw: str) -> str:
    """The rest of a wish that rules something out, to see whether all of it is understood."""
    said = _SAID.sub("", raw)
    return left_out(said)[2]


def parse(raw: str) -> Intent:
    named, _, raw = allergies(raw)  # what is left names food to eat
    if corrects := (said := _SAID.sub("", raw)) != raw and not CONFIRM.search(normalise(said)):
        raw = said  # "I said apart from my favourites" is a wish, but "I said yes" stays as it is
    apart, gone, raw = left_out(raw)
    raw = re.sub(rf"\b{_APART} (?:too )?(?=(?:spicy|hot|teekha)\b)", "not ", raw, flags=re.I)
    raw, address = without_address(raw)
    raw = re.sub(r"\b(\d+)\.\d+\b", r"\1", raw)  # half a plate isn't sold, and "1.5" isn't 15 or 5
    not_from = [m[1].lower() for m in _NOT_THAT_KITCHEN.finditer(raw)]
    raw = _NOT_THAT_KITCHEN.sub(" food ", raw)
    t = normalise(raw)
    t = re.sub(r"^(?:wait|hold on) (?=(?:is|are|how|what|does|do|can|which|why|where|will)\b)", "", t)  # a question, not a no
    out = Intent(address=address)

    if re.search(r"\b(compare|vs|versus|difference between|better)\b", t):
        raw = re.sub(r"\b(and|vs\.?|versus|with)\b", "or", raw, flags=re.I)  # a choice between two, not an order for both
        t = normalise(raw)

    # ---- limits ----
    price = _first(
        t,
        r"(?:under|below|less than|within|max|upto|up to|around|budget(?: (?:of|is|hai|around|under))*|tak|se kam)\s*₹?\s*(\d{2,5})\b(?!\s*(?:min|mins|minutes|people|persons))",
        # "For 12" is a number of people, "for 200" is a price.
        r"\bfor\s*(?:₹\s*(?=\d{2})|(?=[5-9]\d\b|\d{3}))(\d{2,5})\b(?!\s*(?:min|mins|minutes|people|persons))",
        r"\b(\d{2,5})\s*(?:tak|se kam|ke andar|max|budget)\b",
        r"\b(\d{3,5}) (?:mein|me)\b",
        r"\bi (?:only )?have (?:only |just )?(?:₹ ?)?(\d{2,5})(?: only| rupees|$)",
        r"₹\s*(\d{2,5})\b",
        r"\b(\d{2,5})\s*₹(?!\s*\d)",
        r"\b(?:raise|increase|extend|bump)\b.*\bto (\d{2,5})$",
    )
    if price and int(price):
        out.max_total = int(price)
        out.signals += 1
    eta = _first(t, r"(?:in|within|under|by)\s*(\d{1,3})\s*(?:min|mins|minutes|minute)\b", r"\b(\d{1,3})\s*(?:min|mins|minutes)\b")
    if eta and int(eta):
        out.max_eta = int(eta)
        out.signals += 1
    elif re.search(r"\b(quick|fast|jaldi|asap|hurry)\b", t):
        out.max_eta = 35
        out.signals += 1

    if re.search(r"\bjain\b", t):
        out.diet = "jain"
    elif re.search(r"\beggetarian\b", t):
        out.diet = "eggetarian"
    elif re.search(r"\b(veg|vegetarian|veggie|shakahari)\b", t) and not re.search(r"\bnon[- ]?veg", t):
        out.diet = "veg"
    vegan = bool(re.search(r"\b(vegan|plant[- ]based)\b", t))
    if vegan and not out.diet:
        out.diet = "veg"
    out.signals += bool(out.diet)

    listed, out.other_allergies = split_allergies(named)
    exclude: list[str] = [*(["dairy", "egg"] if vegan else []), *listed]
    for m in re.finditer(r"(?:no|without|avoid|free of|bina)\s+([a-z_ ]+?)(?=$|,|\band\b|\bunder\b|\bplease\b|\bi\b|\bthat\b)", t):
        phrase = m[1].strip()
        # Paneer is a dish to skip as often as it is dairy, and `unwanted` has it.
        for words in (w for w in [*phrase.split(" "), phrase] if w != "paneer"):
            exclude += canonical_allergens(words)
    # "I can't have milk", "she doesn't eat nuts", "main dairy nahi khata"
    cant_eat = {w for m in _CANT_EAT.finditer(t) for w in (m[1] or m[2]).split() if w != "paneer" and canonical_allergens(w)}
    for w in [*sorted(cant_eat), *(m[1] for m in re.finditer(r"\b([a-z_]+)[- ]free\b", t))]:
        exclude += canonical_allergens(w)
    out.exclude = list(dict.fromkeys(exclude))
    out.signals += bool(out.exclude or out.other_allergies)

    # ---- taste ----
    if re.search(r"\bless spicy|too (?:spicy|hot|teekha)\b(?!.*\bnot\b)|not (so |too )?spicy|milder|make it mild|kam (teekha|spicy|mirch)\b", t):
        out.less_spicy = True
    elif re.search(r"\b(teekha nahi|bina mirch|no chilli)\b", t):
        out.spice = "mild"
    elif re.search(r"\b(?:can'?t|cannot|don'?t|doesn'?t|not|never|avoid)\b(?: \w+){0,4} (?:spicy|spice|teekha|chill?i)\b|\b(?:kids?|child|children|toddler|baby|bacche|baccha)\b", t):
        out.spice = "mild"
    elif re.search(r"\b(spicy|teekha|fiery|masaledar)\b", t) or re.search(r"\bhot\b", t) and not re.search(r"\b(soup\w*|warm|drink|tea|chai|coffee|cold|rain\w*|garam|piping|fresh)\b", t):
        out.spice = "hot"
    elif re.search(r"\b(mild|bland)\b", t):
        out.spice = "mild"
    if out.less_spicy and not re.search(r"\b(swap|replace|instead|change|make it)\b", t):
        out.spice = "mild"  # "something not spicy" is a wish of its own when nothing is being swapped
    out.signals += bool(out.spice)
    if re.search(r"\b(light|lighter|halka|healthy|(less|kam|not (so |too )?|no) (oil|oily|tel|heavy)|low cal(orie)?s?|plain food|something plain|easy on (the|my) stomach|(upset|bad) (stomach|tummy)|(stomach|tummy) (is )?(upset|bad|hurts)|sore throat|fever|(?:got|have|having|caught) (?:a |the )?(?:cold|flu)|diabet\w*|acidity|gastric|sugar free|gym|on a diet|lose weight)\b", t):
        out.light = True
        out.signals += 1
    out.meal = _first(t, r"\b(breakfast|lunch|dinner|snack)\b")
    if not out.meal:
        for pattern, meal in ((r"\bnashta\b", "breakfast"), (r"\braat ka khana\b", "dinner"), (r"\bdopahar\b", "lunch")):
            if re.search(pattern, t):
                out.meal = meal
                break
    if not out.meal and re.search(r"\b(filling|proper meal|full meal|starving|very hungry|super hungry)\b", t):
        out.meal = "dinner"  # a main course, at any time of day
    if not out.meal and _WITH_A_DRINK.search(t):
        out.meal = "snack"
    out.signals += bool(out.meal)

    # ---- what they want ----
    out.food, out.unwanted, rest = asked_for(raw)
    out.unwanted += [*not_from, *gone]
    # The eggs in "I can't have gluten or eggs" are no wish for eggs.
    out.food = " ".join(w for w in out.food.split() if w not in cant_eat)
    out.apart, out.corrects = apart, corrects
    if re.search(r"\bsavou?ry\b", t) and "sweet" not in out.food.split() and "sweet" not in out.unwanted:
        out.unwanted.append("sweet")
    out.cuisine = next((cuisine for pattern, cuisine in CUISINE_WORDS if pattern.search(rest)), None)
    out.signals += bool(out.cuisine)
    out.terms = [w for w in out.food.split() if w != "or"]
    out.signals += bool(out.terms) + bool(out.unwanted or out.apart)
    out.look = bool(LOOK.search(t))
    if m := re.search(r"^\s*((?:[A-Z][\w'&]*\s+)+\d{1,3})\s*[.?!]*$", raw) or re.search(r"^\W*(?:[Ii]s|[Dd]oes) ((?:[A-Z][\w'&]*\s+)+\d{1,3})\b", raw) or re.search(r"\b(?:from|at)\s+([A-Z][\w'&]*(?:\s+[A-Z0-9][\w'&]*)*)", raw) or _NUMBERED_PLACE.search(raw):
        out.restaurant = m[1]
        out.signals += 1
    out.surprise = bool(re.search(r"\b(surprise me|kuch bhi|just pick (?:one|something)|pick (?:one|something) for me|you (choose|decide|pick)|your choice|anything (is fine|works|will do)|whatever)\b|^anything$", t))
    out.signals += out.surprise
    # "Something warm for this cold" leaves the dish open, but says enough to choose one by.
    out.signals += bool(re.search(r"\b(weather|mausam|rain|rainy|raining|baarish|barish|heat|garmi|sardi)\b|\bthis cold\b", t))
    out.weather = bool(re.search(r"\b(weather|mausam)\b|^is it raining\b", t))
    out.recommend = bool(re.search(r"\b(recommend|suggest|best|anything good|chef'?s|popular|trending|famous|top rated|must try|what'?s good|what (should|can|do) i (eat|order|have|get)|kya (khau|khaun|khaye|khaun)\w*|what do people|what do you have|what'?s (?:there|available)|kya special|kuch (?:\w+ )?(?:garam|naya|accha|achha|special|mast|badhiya)|(something|anything) (?:\w+ ){0,3}(new|warm|cosy|cozy|comforting|filling|special)|comfort food|(?:good|accha|achha|badhiya) (restaurant|place))\b", t))
    out.other = wants_other(t)
    out.prefer = "price" if re.search(r"\b(cheap (?!one\b)\w+|(?:something|anything) (?:\w+ ){0,3}cheap|cheapest|lowest price|least expensive|sabse sasta)\b", t) else "speed" if re.search(r"\b(fastest|quickest|soonest|earliest|faster|quicker|closer|nearer|nearest|too far)\b", t) else None
    out.signals += out.recommend + bool(out.prefer)

    # ---- quantity ----
    if m := _GROUP.search(t):
        out.people = as_number(m[1] or m[2])
        if re.search(rf"\b{_COUNT} (?:are )?non[- ]?veg", t) and re.search(rf"\b{_COUNT} (?:are )?(?:pure )?veg", t):
            # "2 veg and 3 non veg": neither is a wish for the whole order.
            out.food, out.terms, out.diet = "", [], None
    if not out.people and _COUPLE.search(t):
        out.people = 2
    quantity = out.people or as_number(_first(
        t,
        r"\bmake it (\d+|\w+)\b",
        r"\bfor (\d+|two|three|four|five|six|ten|do|teen|char)\b(?!\s*(?:min|₹))",
        r"\b(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)\s+(?:x\s+)?(?=[a-z])",
        # Hindi numbers only count right before a dish word ("do biryani"), since "do" is also English.
        rf"\b(ek|do|teen|char|chaar|paanch|das)\s+(?=(?:{'|'.join(map(re.escape, out.terms)) or '(?!)'})\b)",
    ))
    countable = "|".join(map(re.escape, [*out.terms, "plates?", "pieces?", "portions?", "people", "persons"])).replace(r"\?", "?")
    many = _first(t, r"\bmake it (\d{2,6})\b", rf"\b(\d{{2,6}}) (?:x )?(?:\w+ )?(?:{countable})\b", r"\b(?:add|order|get|want|send) (\d{2,6}) [a-z]")
    if many and int(many) > MAX_QUANTITY and int(many) not in (out.max_total, out.max_eta) and not re.search(rf"\b{many} (?:rupees|₹|min|ml|g|gms?|grams?|kg|k?cal|calories?|(?:\w+ )?(?:max|tak|se kam|budget|ke andar)\b)", t):
        out.too_many = int(many)
    if quantity and 1 <= quantity <= MAX_QUANTITY and quantity not in (out.max_total, out.max_eta):
        out.quantity = quantity

    amount = plain_quantity(raw) or as_number(_first(t, _NEW_AMOUNT.pattern, _NOT_BUT.pattern))
    out.same_place = bool(_SAME_PLACE.search(t))
    if not out.terms and (m := _EACH.search(t)):
        amount, out.each = as_number(m[1]), True
    if amount:
        out.quantity = amount

    out.adds = bool(re.search(r"^(add|also|and|plus|with|aur)\b|\b(also|as well|too|bhi)$|\badd\b.*\bto (it|that|my|the)\b", t))
    out.drops_limits = bool(re.search(
        r"\b(no|any|forget|ignore|drop|remove|without)\b (?:(?:the|my|that|a|about|price|time|₹|\d+)\s*)*\b(limit|budget|price)\b|\bbudget (doesn'?t matter|koi nahi)\b", t,
    ))

    if m := _SIZE.search(t):
        out.size = m[1] or m[2] or m[3]

    # ---- kind ----
    if out.drops_limits and out.signals == 0:
        out.kind = "limits"
    elif _NONE_OF_IT.search(t):
        out.kind = "remove"
    elif re.fullmatch(r"(?:(?:ok|and|please|actually) )*add another(?: (?:one|plate|piece|portion))?(?: of (?:it|that|this|those|them))?(?: please)?", t):
        out.kind, out.quantity, out.change, out.other = "quantity", None, 1, False
    elif m := _ONE_MORE.search(t):
        out.kind, out.quantity = "quantity", None
        out.change = as_number(m[1]) * (1 if m[2] in ("more", "aur") else -1)
    elif amount:
        out.kind = "quantity"
    elif out.terms and (m := _ONLY_SO_MANY.search(t)):
        out.kind, out.quantity = "quantity", as_number(m[1])
    elif _KEEP.search(t) and not (out.max_total or out.max_eta or out.spice or out.light or out.diet or out.exclude or out.unwanted or out.quantity):
        out.kind = "preview"
    elif re.match(r"(?:(?:ok|accha|acha) )?(?:rehne|chhod|chod) (?:do|de)\b", t):
        out.kind = "decline"  # "rehne do dosa": leave it, and "do" is no two
    elif _PARDON.search(t):
        out.kind = "pardon"
    elif CONFIRM.search(t):
        out.kind = "confirm"
        out.with_edit = bool(re.search(r"\b(but|cheaper|less|instead|make it|change)\b", t))
    elif _MORE_LIKE_IT.search(t) or out.other and all(w in _AROUND_OTHER for w in re.sub(r"\b(?:for|under|below|within) (?:₹ ?)?\d+", " ", t).split()):
        out.kind = "more"
    elif _NO_MORE.search(t) and out.signals == 0 and "else" in t.split():
        out.kind = "thanks"  # "nothing else, thanks"
    elif DECLINE.search(t) and out.signals == 0 and not re.search(r"\b(too (expensive|costly|much)|mehng[ai])\b", t):
        out.kind = "decline"
    elif re.search(r"^double (?:it|that|this|the order)\b|^make it\b(?! (?:\w+ )?(?:spicy|spice|mild|milder|hot|hotter|cheap|cheaper|less|regular|large|combo|special|small|medium|bigger|smaller|fast|faster|quick|veg|jain|crispy|crisp|teekha))|^(only|just) (\d+|\w+)$", t) or out.quantity and not out.terms and not out.cuisine and _OF_THOSE.search(t):
        out.kind = "quantity"
    elif re.search(r"\b(swap|replace|instead of|change the|change it|i meant)\b", t):
        out.kind = "swap"
    elif re.search(r"\b(cheaper|sasta|less expensive|lower price)\b", t) and out.signals <= 1:
        out.kind = "cheaper"
    elif re.search(r"\btoo (expensive|costly|pricey)|\b(expensive|costly|mehng[ai]) (hai|h)\b|^(bahut |bohot )?mehng[ai]\b|^(?:that'?s |it'?s )?too much(?: less| money)?$", t) and not out.terms:
        out.kind = "cheaper"
    elif _UNDO.search(t):
        out.kind = "undo"
    elif _UNSURE.search(t):
        out.kind = "unsure"
    elif found := next((kind for pattern, kind in KINDS if re.search(pattern, t)), None):
        out.kind = found
    elif re.search(r"^(hi+|hello+|hey+a?|are you there|anyone there|namaste|yo|hola|good (?:morning|afternoon|evening))\b", t) and out.signals == 0:
        out.kind = "greeting"
    elif re.search(r"^(thanks|thank you|thankyou|thx|ty|shukriya|dhanyavaad|great|perfect|awesome|nice|cool|good|bye|bye bye|good ?night|done|fine|alright|that'?s (?:all|it|enough)|bas|enough)\b", t) and out.signals == 0:
        out.kind = "thanks"
    elif re.search(r"^(help|what can you do|how do (?:i|you) (?:order|use)|how does (?:it|this) work)", t):
        out.kind = "help"

    # ---- named dishes, one per phrase ----
    if m := _OUT_AND_IN.match(t):  # "remove dabeli, add vada pav"
        out.kind = "swap"
        raw = f"{m[1]} , {m[2]}"
    phrases, after_comma = [], set()
    for piece in (normalise(p) for p in re.split(r"[,;\n+]", raw)):
        after_comma.add(len(phrases))
        for part in (p.strip() for p in re.split(r"\s*(?:\bwith\b|\band\b|\bplus\b|\baur\b)\s*", piece)):
            counted = re.split(r"(?<=[a-z]) (?=\d{1,2} [a-z])", part)  # "2 idli 1 vada"
            if len(counted) == 1:
                counted = re.split(r"(?<=[a-z]) (?=(?:ek|do|teen|char|one|two|three|four) [a-z])", part)  # "ek dosa ek idli"
            phrases += counted if len(counted) > 1 and all(match_dish_name(c) or usual_name(c) for c in counted) else [part] if part else []
    for i, phrase in enumerate(phrases):
        name = match_dish_name(phrase) or (usual_name(phrase) if (len(phrases) > 1 or out.kind == "swap") and "extra" not in phrase else None)
        amount = as_number(_first(phrase, r"^(\d+|one|ek|a|an|two|do|three|teen|four|char|chaar|five|paanch|six|ten|das)\s+"))
        if name and not amount and (m := re.search(rf"\b({_COUNT}) (?:\w+ )??{re.escape(name.split()[0])}", phrase)):
            amount = as_number(m[1])  # "can I get 3 masala dosas"
        if name and not amount and not re.search(r"\b(?:from|at) (?!here|there)[a-z][^,]* \d+$", phrase) and (m := re.search(r"[a-z] (\d{1,2}|teen|char|chaar|paanch)$", phrase)):
            amount = as_number(m[1])  # "aloo paratha 2"
        content = [w for w in phrase.split(" ") if w not in FILLER and w not in NUMBER_WORDS and not w.isdecimal() and not w.startswith("₹")]
        limits = r"(^(?:suggest|recommend|show|find|tell|what)\b|under|below|within|min|spicy|mild|veg|jain|no |without|allerg|free|budget|tak|jaldi|quick|fast|pay|upi|cash|card|cod|deliver)"
        if name:
            out.items.append(NamedItem(name=name, words=phrase, quantity=amount))
        elif i > 0 and i not in after_comma and 0 < len(content) <= 3 and not re.search(limits, phrase):
            # After "with" or "and", leftover words are a dish we don't have ("two naan").
            out.items.append(NamedItem(words=" ".join(content), quantity=amount))
    if " or " in f" {out.food} " and len(out.items) == 1 and out.kind == "order":
        out.items = []  # "compare masala dosa and idli" is about both
    if out.kind in ("remove", "swap", "quantity") and not _NOT_BUT.search(t) and not any(i.name for i in out.items) and (m := _PLACE.search(t.split(" for ")[0])):  # "swap the dosa for the second one" names no line of the cart
        out.place = int(m[2]) - 1 if m[2] else PLACES.get(m[1], -1)
    elif out.kind == "remove" and not out.items and phrases and not _NONE_OF_IT.search(t):
        content = [w for w in t.split(" ") if w not in FILLER and w not in NUMBER_WORDS and not w.isdecimal()]
        if content:
            out.items.append(NamedItem(words=" ".join(content)))
    if out.items and (first := out.items[0]).name:
        if m := re.search(r"\b(regular|large|combo|special)\b", t):
            out.size = m[1]  # "a large pav bhaji"
        # "kadai paneer with two naan": the two belongs to the naan, not the paneer.
        out.quantity = first.quantity or (None if len(phrases) > 1 else out.quantity)
        out.signals += 1
    elif out.items and out.kind == "order" and len(phrases) > 1:
        # "One paneer tikka and two garlic naan": neither is on a menu here, and still the two isn't about the paneer.
        main = as_number(_first(phrases[0], r"^(?:(?:i want|order|get|get me|give me|please) )?(\d+|one|ek|a|an|two|do|three|teen|four|char|chaar|five|paanch|six|ten|das)\s+"))
        out.quantity = main or (None if out.quantity == out.items[0].quantity else out.quantity)

    if out.kind == "order" and len(out.items) > 1 and (m := _EACH.search(t)):
        amount = as_number(m[1])  # "jeera rice and dal, 2 each"
        out.items = [i.model_copy(update={"quantity": amount}) if i.name else i for i in out.items]
        out.quantity = amount
    if out.kind == "cancel" and out.terms and not re.search(r"\b(order|orders|booking|delivery)\b", t):
        out.kind = "remove"  # "cancel the dosa" is about one dish
    if out.kind == "quantity" and out.terms and not out.quantity and not out.items and (m := re.match(r"make (?:it|that) (.+)", t)) and (name := usual_name(m[1])):
        out.kind, out.items = "swap", [NamedItem(name=name, words=m[1])]  # "make it vada"
    if out.kind == "order" and (t.endswith(" instead") or re.match(r"(?:actually |no |ok |please )*make (?:it|that) (?!\d)", t)) and out.items and out.items[0].name:
        out.kind = "swap"
    if out.quantity and out.kind == "order":
        out.signals += 1
    out.only_allergy = bool(named) and out.signals == 1 and out.kind == "order"
    if apart or gone:
        # "Something else apart from my favourites", or that same wish said again: not the dishes they have just seen.
        out.other = out.other or corrects
        if out.kind in ("more", "decline", "unsure"):
            out.kind, out.other = "order", True
    if _CHANGE_FAVOURITES.search(t):
        out.favourite = "change"
    elif _FAVOURITES.search(t) and out.kind in ("order", "usual", "more", "restaurants", "preview") or out.kind == "decline" and _NO_BUT.match(t) and _FAVOURITES.search(t):
        out.favourite = "place" if _FAVOURITE_PLACE.search(t) else "dish"
    if out.favourite:
        out.kind, out.restaurant = "order", None
        out.signals += 1
    out.hinglish = len(HINGLISH.findall(t)) >= 2
    return out
