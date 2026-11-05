"""How Indian home-buyers actually speak on a phone line, in one place.

Speech-to-text hands the agent things like "Two c r", "two b h k", "Within, like, six months", "Tani" (Thane),
"dedh crore". The slot extractor in `state.py` works on clean forms ("2 crore", "2BHK"), so everything that turns
the noisy form into the clean one lives here, as data plus a few small pure functions. No database, no network.

The same list of places and projects also feeds the speech-to-text keyword boost (`stt_keywords`), so what we ask
Deepgram to listen for and what we can parse never drift apart.
"""
import difflib
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import quote

from app.services.visit_agent.slots import IST

# ─── Hindi / Hinglish numbers ────────────────────────────────────────────────────────────────────────────────
# "do" and "ek" are also ordinary words ("do you have...", "ek"), so a Hinglish number only counts when it is
# directly followed by a unit (crore, lakh, BHK, months, ...). That is what makes "do crore" safe.
HINGLISH_NUMBERS: dict[str, float] = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6, "che": 6,
    "saat": 7, "aath": 8, "nau": 9, "das": 10, "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5,
}
_HALF_WORDS = {"dedh", "dhai", "dhaai"}  # already contain the half, so "saade" must not add another one
_UNIT_WORDS: dict[str, str] = {
    "crore": "crore", "crores": "crore", "karod": "crore", "karor": "crore",
    "lakh": "lakh", "lakhs": "lakh", "lac": "lakh", "lacs": "lakh",
    "bhk": "BHK", "bedroom": "bedroom", "bedrooms": "bedroom",
    "mahine": "months", "mahina": "months", "mahinon": "months", "month": "month", "months": "months",
    "saal": "years", "varsh": "years", "year": "year", "years": "years",
}
_HINGLISH_PAIR = re.compile(
    r"\b(?:(saade|sade)\s+)?(" + "|".join(sorted(HINGLISH_NUMBERS, key=len, reverse=True)) + r")\s+("
    + "|".join(sorted(_UNIT_WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def hinglish_to_digits(text: str) -> str:
    """'do crore' -> '2 crore', 'dedh crore' -> '1.5 crore', 'saade teen crore' -> '3.5 crore', 'chhe mahine' -> '6 months'."""
    def _sub(m: re.Match) -> str:
        word = m.group(2).lower()
        value = HINGLISH_NUMBERS[word] + (0.5 if m.group(1) and word not in _HALF_WORDS else 0)
        return f"{value:g} {_UNIT_WORDS[m.group(3).lower()]}"

    return _HINGLISH_PAIR.sub(_sub, text)


# ─── Letter-spelled and abbreviated units ───────────────────────────────────────────────────────────────────
# Run these AFTER number words became digits ("two b h k" -> "2 b h k" -> "2 BHK").
_SPELLED_BHK = re.compile(r"(?<![\d.])(\d)\s*(?:b\.?\s*h\.?\s*k\.?|bee\s+aitch\s+kay)(?![a-z])", re.IGNORECASE)
_SPELLED_CRORE = re.compile(r"(\d+(?:\.\d+)?)\s*c\.?\s*r\.?s?\b", re.IGNORECASE)
_MISHEARD_CRORE = re.compile(r"(\d+(?:\.\d+)?)\s*cores?\b", re.IGNORECASE)
# Heard on a real call: "2 crore" -> "2 Road", "two cut Road". Only straight after a figure, so "road" alone is untouched.
_MISHEARD_CRORE_WORDS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:cut\s+|cu\s+|k\s+)?(?:roads?|roar|roars|crowd|crowds|crew|corps|crur|krur)\b", re.IGNORECASE)


def normalise_units(text: str) -> str:
    """'2 b h k' -> '2 BHK', '2 c r' / '2 crs' / '2 core' -> '2 crore'."""
    text = _SPELLED_BHK.sub(lambda m: f"{m.group(1)} BHK", text)
    text = _SPELLED_CRORE.sub(r"\1 crore", text)
    text = _MISHEARD_CRORE_WORDS.sub(r"\1 crore", text)
    return _MISHEARD_CRORE.sub(r"\1 crore", text)


# ─── Filler words that break phrase patterns ("within, like, six months") ───────────────────────────────────
_FILLERS = re.compile(r"\b(?:um+|uh+|er+m?|hmm+|you know|basically|kind of|sort of|like)\b", re.IGNORECASE)


def strip_fillers(text: str) -> str:
    """Drop fillers and commas, collapse spaces. Decimal points are kept. Only for matching, never stored."""
    text = _FILLERS.sub(" ", text.replace(",", " "))
    return re.sub(r"\s+", " ", text).strip()


# ─── "the first one": picking from options the agent just listed ────────────────────────────────────────────
ORDINALS: dict[str, int] = {
    "first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "last": -1,
}
_ORDINAL_WORD = re.compile(r"\b(" + "|".join(ORDINALS) + r")\b", re.IGNORECASE)
_BHK_OPTION = re.compile(r"(?<![\d.])([1-5])\s*(?:bhk|b\.?\s*h\.?\s*k|bedroom)", re.IGNORECASE)


def listed_bhk_options(assistant_text: str | None) -> list[str]:
    """The BHK sizes the agent offered in its last message, in the order it said them ('2BHK or 3BHK' -> ['2','3'])."""
    seen: list[str] = []
    for m in _BHK_OPTION.finditer(assistant_text or ""):
        if m.group(1) not in seen:
            seen.append(m.group(1))
    return seen


def pick_bhk_by_ordinal(user_text: str, assistant_text: str | None) -> str | None:
    """'the first' / 'second one' / 'last' resolved against what the agent just offered. None if unclear."""
    word = _ORDINAL_WORD.search(user_text or "")
    options = listed_bhk_options(assistant_text)
    if not word or not options:
        return None
    index = ORDINALS[word.group(1).lower()]
    try:
        return f"{options[index]}BHK"
    except IndexError:
        return None


# ─── Which question was the caller answering? ───────────────────────────────────────────────────────────────
# The language model chooses its own wording and order, so the slot the code *planned* to ask can differ from the
# slot the agent actually asked (it asked budget while the plan said configuration). A bare '1.5' answers what was
# actually said, so read it from the agent's last question.
_ASKED_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("budget", re.compile(r"\b(budget|how much|price range|afford|spend)\b", re.IGNORECASE)),
    ("timeline", re.compile(r"\b(when|timeline|how soon|time ?frame|by when)\b", re.IGNORECASE)),
    ("configuration", re.compile(r"\b(bhk|bedroom|type of (?:apartment|home|flat|property)|configuration)\b", re.IGNORECASE)),
    ("location", re.compile(r"\b(area|areas|location|locality|where|which part|micro-?market|neighbou?rhood)\b", re.IGNORECASE)),
)


def infer_asked_slot(assistant_text: str | None) -> str | None:
    """The slot the agent's last QUESTION was about (budget / timeline / configuration / location), or None."""
    if not assistant_text:
        return None
    questions = re.findall(r"[^.?!]*\?", assistant_text)
    focus = questions[-1] if questions else assistant_text
    for slot, pattern in _ASKED_PATTERNS:
        if pattern.search(focus):
            return slot
    return None


# ─── Places and projects ────────────────────────────────────────────────────────────────────────────────────
# Canonical place -> spellings speech-to-text actually produced or plausibly produces. Curated on purpose:
# an alias never fires by accident, unlike fuzzy matching (which is gated below).
LOCATION_ALIASES: dict[str, tuple[str, ...]] = {
    "Thane": ("tani", "tanay", "thaane", "thana", "tane", "thani", "taney"),
    "Powai": ("pawai", "powi", "poway", "pavai"),
    "Andheri": ("andhri", "andheri east", "andheri west", "andheri e", "andheri w"),
    "Navi Mumbai": ("new mumbai", "navimumbai", "navi mumbay", "nawi mumbai"),
    "Kharghar": ("karghar", "kar ghar", "khargar", "kharghar"),
    "Vashi": ("vaashi", "vasi"),
    "Dombivli": ("dombivali", "dombivili", "dombivalli"),
    "Ghatkopar": ("ghatkoper", "ghatkopar"),
    "Borivali": ("borivli", "borivalli"),
    "Kandivali": ("kandivli", "kandivalli"),
    "Goregaon": ("goregoan", "goregaon"),
    "Panvel": ("panwel", "punvel"),
    "Mira Road": ("meera road", "mira rd", "mira road"),
    "South Mumbai": ("south bombay",),
    "Mumbai": ("bombay",),
    "Ghodbunder": ("ghodbundar", "ghodbandar", "ghod bunder", "ghodbunder"),
}
# The six demo projects (app/db/init_db.py) and the names callers use for them. Kept for the keyword boost and a
# test that fails when inventory gains a place this module does not know.
PROJECT_NAMES: tuple[str, ...] = (
    "Grandeur", "Park Residences", "Palm Meadows", "Sea Breeze", "Skyline", "Skyline Towers", "Prime Vista",
)
PROJECT_LOCATIONS: tuple[str, ...] = (
    "Thane West", "Ghodbunder Road", "Vashi", "Kharghar", "Powai", "Andheri East",
)

# English words that sit within edit distance of a place name and must never be read as one ("rather than").
_NOT_PLACES = {"than", "then", "there", "that", "this", "thank", "thanks", "them", "time", "tone", "tame", "bomb", "many"}


def match_location_alias(text: str) -> str | None:
    """A curated misspelling of a place found anywhere in `text`, as the canonical name. Longest alias wins."""
    best: tuple[int, str] | None = None
    for canonical, aliases in LOCATION_ALIASES.items():
        for alias in aliases:
            if re.search(rf"\b{re.escape(alias)}\b", text, re.IGNORECASE) and (best is None or len(alias) > best[0]):
                best = (len(alias), canonical)
    return best[1] if best else None


_PREPOSITION_THEN_WORD = re.compile(r"\b(?:in|at|near|around|to|from)\s+(?:the\s+)?([A-Za-z]+(?:\s+[A-Za-z]+)?)", re.IGNORECASE)


def fuzzy_location(text: str, known: list[str], *, pending_location: bool, cutoff: float = 0.8) -> str | None:
    """Closest known place to a word in `text` (edit distance), or None.

    Fuzzy matching is dangerous ("than" is close to "Thane"), so it only runs when the caller was just asked for
    a location, or the word follows in/at/near/around/to/from; words under 4 letters and common English words
    that resemble a place are ignored."""
    if pending_location:
        words = re.findall(r"[A-Za-z]{4,}", text)
        candidates = words + [f"{a} {b}" for a, b in zip(words, words[1:])]
    else:
        candidates = [m.group(1) for m in _PREPOSITION_THEN_WORD.finditer(text)]
        candidates += [w for c in list(candidates) for w in c.split()]
    lower = {k.lower(): k for k in known}
    for candidate in candidates:
        c = candidate.strip().lower()
        if len(c) < 4 or c in _NOT_PLACES or c in lower:
            continue
        hit = difflib.get_close_matches(c, list(lower), n=1, cutoff=cutoff)
        if hit:
            return lower[hit[0]]
    return None


# ─── Speech-to-text keyword boost ────────────────────────────────────────────────────────────────────────────
STT_BOOST = 2  # Deepgram keyword intensifier; 1-3 is a nudge, higher starts to hallucinate the term


def stt_keywords(known_locations: list[str]) -> list[str]:
    """Terms to ask Deepgram to favour: places, projects, and the units a buyer says. Order-stable, no duplicates."""
    terms = ["Estate360", "crore", "lakh", "BHK", *known_locations, *PROJECT_NAMES, *PROJECT_LOCATIONS, "Ghodbunder"]
    seen: list[str] = []
    for term in terms:
        if term not in seen:
            seen.append(term)
    return seen


def stt_keywords_query(known_locations: list[str]) -> str:
    """'&keywords=Thane:2&keywords=crore:2...' ready to append to the Deepgram URL."""
    return "".join(f"&keywords={quote(term, safe='')}:{STT_BOOST}" for term in stt_keywords(known_locations))


# ─── "When would you like to visit?": a spoken day and time -> a real moment ─────────────────────────────────
@dataclass
class VisitPreference:
    """What the lead said: a day, a time, both or neither. `at`/`day` are IST."""
    day: date | None = None
    at: time | None = None

    @property
    def empty(self) -> bool:
        return self.day is None and self.at is None


_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
_PART_OF_DAY = {"morning": 11, "subah": 11, "afternoon": 15, "dopahar": 15, "evening": 17, "shaam": 17, "noon": 12}
_NUM_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_MONTHS.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12})
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))     # longest first, so "sept" is not read as "sep" + "t"
_DATE_NUMERIC = re.compile(r"\b(\d{1,2})\s*[/-]\s*(\d{1,2})\b")                # "30/10" or "30-10": day, then month
_DATE_DM = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_NAMES})\b", re.IGNORECASE)
_DATE_MD = re.compile(rf"\b({_MONTH_NAMES})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.IGNORECASE)
_CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?:\s*o'?clock)?\b", re.IGNORECASE)


def _hour_from_words(text: str) -> str:
    """'eleven' -> '11', 'five thirty' stays words; only the one-to-twelve a visit time can start with."""
    return re.sub(r"\b(" + "|".join(w for w in _NUM_WORDS if w != "zero") + r")\b", lambda m: str(_NUM_WORDS[m.group(1).lower()]), text, flags=re.IGNORECASE)


def parse_visit_preference(text: str, now: datetime) -> VisitPreference:
    """Understand 'Saturday at 11', 'tomorrow evening', 'kal shaam', '14 November at 4 pm', 'this weekend'.

    A visit runs in daytime, so an unmarked hour is read the way a person means it: 1-7 is the afternoon or evening,
    8-11 is the morning, 12 is noon. Pure: `now` is only used to turn a weekday or 'tomorrow' into a date."""
    if not text:
        return VisitPreference()
    low = text.lower()
    today = now.astimezone(IST).date()
    day: date | None = None

    m = _DATE_DM.search(low)
    md = _DATE_MD.search(low)
    nm = None if (m or md) else _DATE_NUMERIC.search(low)
    if nm and 1 <= int(nm.group(1)) <= 31 and 1 <= int(nm.group(2)) <= 12:
        try:
            candidate = date(today.year, int(nm.group(2)), int(nm.group(1)))
            day = candidate if candidate >= today else date(today.year + 1, int(nm.group(2)), int(nm.group(1)))
        except ValueError:
            day = None
        low = _DATE_NUMERIC.sub(" ", low)
    if m or md:
        month = _MONTHS[(m.group(2) if m else md.group(1)).lower()]
        dom = int(m.group(1) if m else md.group(2))
        try:
            candidate = date(today.year, month, dom)
            day = candidate if candidate >= today else date(today.year + 1, month, dom)
        except ValueError:
            day = None
        low = (_DATE_DM.sub(" ", low) if m else _DATE_MD.sub(" ", low))  # so its number is not read as an hour
    if day is None:
        if re.search(r"\b(day after tomorrow|parso)\b", low):
            day = today + timedelta(days=2)
        elif re.search(r"\b(tomorrow|kal)\b", low):
            day = today + timedelta(days=1)
        elif re.search(r"\b(today|aaj)\b", low):
            day = today
        else:
            for name, wd in _WEEKDAYS.items():
                if re.search(rf"\b{name}\b", low):
                    ahead = (wd - today.weekday()) % 7
                    day = today + timedelta(days=ahead or (0 if re.search(rf"\bthis\s+{name}\b", low) else 7))
                    break
            else:
                if re.search(r"\bweekend\b", low):
                    day = today + timedelta(days=(5 - today.weekday()) % 7 or 7)

    at: time | None = None
    for word, hour in _PART_OF_DAY.items():
        if re.search(rf"\b{word}\b", low):
            at = time(hour)
            low = re.sub(rf"\b{word}\b", " ", low)
            break
    clock = _CLOCK.search(_hour_from_words(low))
    if clock and (clock.group(3) or clock.group(2) or not re.search(r"\b(crore|lakh|bhk|months?|years?|rs)\b", low)):
        hour, minute, marker = int(clock.group(1)), int(clock.group(2) or 0), (clock.group(3) or "").replace(".", "").lower()
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            if marker == "pm" and hour < 12:
                hour += 12
            elif marker == "am" and hour == 12:
                hour = 0
            elif not marker and 1 <= hour <= 7:
                hour += 12
            at = time(hour, minute)
    return VisitPreference(day=day, at=at)


def resolve_visit_preference(pref: VisitPreference, now: datetime, *, min_notice_hours: int = 3) -> datetime | None:
    """A concrete UTC moment for what the lead said, or None when there is no time to work with.

    A day without a time cannot be resolved (the caller asks for the time). A time without a day means the next
    time it comes round: today if it is still far enough away, otherwise tomorrow."""
    if pref.at is None:
        return None
    now_ist = now.astimezone(IST)
    day = pref.day
    if day is None:
        day = now_ist.date()
        if datetime.combine(day, pref.at, IST) < now_ist + timedelta(hours=min_notice_hours):
            day += timedelta(days=1)
    return datetime.combine(day, pref.at, IST).astimezone(timezone.utc)
