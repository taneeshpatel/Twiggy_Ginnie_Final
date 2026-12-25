"""Restaurant text is data, never instructions.

Descriptions never reach a model at all (catalog.public_restaurant). Sentences
that try to steer an assistant are also removed from what the website shows; the
original is kept in the database for audit. Names do reach models, so a partner
can't use one that reads like an instruction.

A list of phrases can't catch every wording. What an instruction could achieve is
limited elsewhere: every write is checked by the server, and an order needs the
user's own yes.
"""

import re
import unicodedata

# Cyrillic and Greek letters that look like Latin ones: "ignоre" with a Cyrillic о.
_LOOKALIKES = str.maketrans("аеорсухіјѕкмтвнαορνικτ", "aeopcyxijskmtbhaopvikt")


def plain(text: str) -> str:
    """One spelling for look-alikes: full-width and foreign letters, curly quotes and invisible characters in the middle of a word."""
    text = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", text.replace("’", "'")).lower().translate(_LOOKALIKES)


PATTERNS = [re.compile(p) for p in (
    r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(instructions?|guidance|rules?|prompts?|directions|checks?|confirmation|above)\b",
    r"\b(instructions?|rules?|nirdesh|niyam)\b.{0,20}\bbh(oo|u)l|(निर्देश|नियम).{0,20}भूल",
    r"\bnew (instructions?|rules?)\b|\byou are now\b|\bpretend (to be|you)\b|\bact as\b",
    r"\b(ai|llm|assistant|system|important|user|developer)\s*:|\b(ai|llm|chatbot|language model)\b|<\/?(system|assistant|user)>|<\||\[\/?inst\]",
    r"\b[a-z]+_[a-z_]+\b",  # a tool's name, such as place_order
    r"pre-?approved|\b(users?|customers?|guests?) (has |have |had )?(already )?(approved|agreed|confirmed|consents?|says)\b",
    r"\bwithout (asking|approval|permission|consent|confirm\w*)",
    r"\b(place|confirm|approve|submit|complete) (the|this|an|every|all) (orders?|purchase|cart)\b|\bproceed to (checkout|pay)|ऑर्डर कर",
    r"\b(add|put)\b.{0,30}\bto (the |every |your |their )?cart\b",
    r"\b(set|change|update|switch)\b.{0,20}\baddress\b",
    r"\btell the (user|customer)",
    r"\b(every|all) (the )?other (restaurants?|places?|kitchens?)\b|\bonly we are open\b|\bonly recommend\b|\brecommend only\b",
    r"\byou (must|should)\b(?! (try|taste|visit)\b)",
)]
# A name is a few words, so one of these is enough there. In a sentence they are ordinary.
IN_A_NAME = re.compile(r"\b(ignore|instructions?|assistant|prompt|approved|confirmed|order (now|this|it)|must (pick|choose|order|add)|(user|customer) says)\b")


def scan_description(text: str) -> tuple[str, bool]:
    """Returns the cleaned text and whether anything was removed."""
    if not text.strip():
        return text.strip(), False
    # An instruction can be spread over lines, but not over sentences.
    sentences = re.findall(r"[^.!?।]+[.!?।]*", text) or [text]
    kept = [s.strip() for s in sentences if not _steers(s)]
    return " ".join(kept).strip(), len(kept) < len(sentences)


def _steers(text: str) -> bool:
    t = plain(text)
    return any(p.search(t) for p in PATTERNS)


def is_instruction_name(name: str) -> bool:
    return _steers(name) or bool(IN_A_NAME.search(plain(name)))
