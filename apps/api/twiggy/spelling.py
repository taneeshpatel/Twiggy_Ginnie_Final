"""Typing mistakes: "dessserrt" is dessert, "liek" is like and "favrite" is favourite.

Only words that Twiggy listens for are put right: food, and what people ask of Genie. Everything else stays as it was
typed, and so does every real word that merely looks like one of ours ("better" is no butter). Words that approve an
order are left out on purpose: a yes has to be a clear one.
"""

import re
from functools import lru_cache

# What people ask with. The names of food are added by food.py, which knows them.
ASKED_WITH = set(
    "suggest suggestion suggestions recommend recommendation recommendations something anything another different favourite favourites favorite favorites "
    "restaurant restaurants dinner lunch breakfast cheaper cheapest spicy spicier healthy light vegetarian vegan allergic allergy allergies without under below budget minutes "
    "rupees cancel remove delete track delivery quantity quickly would could should like want have some show please from light instead again usual hungry evening tonight weather "
    "available options popular delicious jain apart except besides excluding alawa".split()
)
# Real words, English and Hindi, that are one slip away from a word above or from a food.
REAL = set((
    "aana aane aata alembic alleges allergen anna anne attainable avoidable baja bans batter bead beads bean bello berger better bhai bhatura bitter blow bool "
    "booth both brad breaks bred breed breeds britons britton briyani browne budge buffer bugger bummer burgess burials burner burners bursts "
    "burton buster butler butte buyer buzzer cafe cancer carb carries cass chan chang chant chase chat cheater cheeky cheery cherry chess chest "
    "chevy chia child chill chills chilly china chini chip chloe choke choo choose chore chose clearest coal code cold cole coll collage come "
    "cone cook cooke cool cope core cote cove cram cries criss crunch cures curses curves defeats defects deleted deliver delivered delivers "
    "departs depp deserted deserve deserves desires detects deterrent differ differed difference differently differing digger dine dined diner "
    "diners diver divergent dodd dont dumping favoring fired fires form fred freed frees gaelic gosh gotta gray grille gripped health healthz "
    "hungary hyderabad jagger jammu joss kadi lass leon mach macho maia maid makhan mallet manchuria mater matt matter matty meet meethi "
    "meta meter meth mich mile miles miley mill miller millers minn minute mithi moms mong moon muller muster mute muted needle needles needless "
    "noble nobles node nodes nozzle option paan paani paas pain pair panel panned pantry paper paranoia pass passer past pata pawn pawns payer "
    "pepe peter piper planner pleased pooh poor poplar quality quantify raja rama rapes recommended remote removed remover root ross rules "
    "rupee saban sack sacks sagan sake salaam salah salam salman salon saloon samba samoa satan sets sharma sheets skaters smacks smarter "
    "smoother smoothing smoothly sneaks soothing sophie sous speaks spicer spout stacks staffers stares started starts startups states steals "
    "streaks streep stress strut succession sugar sugars suggesting suggestive summary sweats sweeps swells tack tall tandoor tang thai vega "
    "vegetation venerable veritable wale wales warp watt wedge what"
).split())


def _squeeze(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", word)


def _slips(a: str, b: str, most: int) -> int:
    """How many letters are wrong, missing, too many or swapped with their neighbour. More than `most` is not counted out."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row = row, [i]
        for j, y in enumerate(b, 1):
            best = min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, before[j - 2] + 1)
            row.append(best)
        before = last
    return row[-1]


class Speller:
    def __init__(self, words: set[str]):
        self.words = {w for w in words if len(w) > 3 and w.isalpha()}
        self.right = lru_cache(8192)(self._right)

    def text(self, raw: str) -> str:
        """The text with its slips put right, and everything else, also commas and capitals, as it was."""
        return re.sub(r"(?<![\w'’])[A-Za-z]{4,}(?![\w'’])", lambda m: self.right(m[0].lower()) or m[0], raw)

    def _right(self, word: str) -> str | None:
        """What a mistyped word was meant to be, or nothing when it is fine or unknown."""
        if word in self.words or word in REAL or word.removesuffix("s") in self.words:
            return None
        plain, found = _squeeze(word), []
        for w in self.words:
            if w[0] != word[0]:
                continue
            aim = _squeeze(w)
            most = 2 if len(w) > 7 and len(plain) > 5 else 1
            slips = _slips(plain, aim, most)
            if slips > most:
                continue
            if slips and len(w) < 6 and not (len(plain) < len(aim) or sorted(plain) == sorted(aim)):
                continue  # in a short word another letter makes another word, a missing or a swapped one doesn't
            found.append((slips, abs(len(w) - len(word)), w))
        return min(found)[2] if found else None
