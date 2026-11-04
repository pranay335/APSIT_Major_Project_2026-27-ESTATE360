"""Property call — pure helpers, no I/O.

What the voice agent says when it rings a lead about their matched properties, and how it understands the
answers (which option, which time, yes/no). Everything here is deterministic: prices come from the unit
records, and the lead's pick is read by rules — never by a language model — so a misheard word can only
ever lead to "sorry, which one?", not to the wrong flat or a wrong number.
"""
import re
from dataclasses import dataclass
from datetime import datetime

from app.services.visit_agent.slots import IST, label

_ORDINAL_WORDS = {"one": 0, "1": 0, "two": 1, "2": 1, "three": 2, "3": 2, "four": 3, "4": 3, "five": 4, "5": 4}
_NUMBER_WORD = {0: "one", 1: "two", 2: "three", 3: "four", 4: "five"}
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@dataclass(frozen=True)
class Offer:
    unit_id: str
    project: str
    location: str
    configuration: str
    price: float
    unit_number: str = ""
    carpet_area: float | None = None


def spoken_price(price: float) -> str:
    """85,00,000 -> '85 lakh'; 1,20,00,000 -> '1.2 crore'. Spoken, so no digits groups or symbols."""
    if price >= 1e7:
        v = round(price / 1e7, 2)
        return f"{v:g} crore"
    if price >= 1e5:
        v = round(price / 1e5, 1)
        return f"{v:g} lakh"
    return f"{price:,.0f} rupees"


def describe(offer: Offer) -> str:
    where = f"{offer.project} in {offer.location}" if offer.location else offer.project
    area = f", about {offer.carpet_area:g} square feet" if offer.carpet_area else ""
    return f"a {offer.configuration} at {where}{area}, priced around {spoken_price(offer.price)}"


def disclosure_text(first_name: str | None) -> str:
    """The mandatory opening: that it is an AI and that the call is recorded — fixed words, as on every call."""
    hello = f"Hello {first_name}!" if first_name else "Hello!"
    return (
        f"{hello} I'm NEXUS, an AI assistant from Estate360. "
        "This conversation is being recorded for quality and training purposes. "
        "I'm calling about the homes we shortlisted for you."
    )


def options_text(offers: list[Offer]) -> str:
    """The question the call exists for: which of the emailed homes does the lead want to go ahead with?"""
    if len(offers) == 1:
        return f"One home looks like a strong fit: {describe(offers[0])}. Would you like to go ahead with it?"
    parts = [f"Option {_NUMBER_WORD[i]} is {describe(o)}." for i, o in enumerate(offers)]
    return f"I have {len(offers)} options for you. " + " ".join(parts) + " Which one would you like to go ahead with?"


def confirm_text(offer: Offer) -> str:
    """Read the pick back before saving it, so one misheard word does not choose the wrong home."""
    return f"Just to confirm, you would like {describe(offer)}. Shall I go ahead with that one?"


def already_chosen_text(offer: Offer) -> str:
    """The lead already tapped a home in the email; the call only confirms it."""
    return f"I can see you chose {describe(offer)} from the email. Shall I confirm that one for you?"


def selected_text(offer: Offer) -> str:
    return (
        f"Wonderful, I've noted {offer.project}. You'll get your quotation by email shortly, "
        "and then we'll help you pick a time to visit. Thank you, and have a great day!"
    )


def ask_visit_when_text(offer: Offer) -> str:
    """Right after the home is confirmed: when would they like to come and see it?"""
    return f"Great choice, {offer.project}. When would you like to visit it? Please tell me a day and a time."


def ask_visit_time_text(day_label: str) -> str:
    return f"{day_label}, lovely. What time suits you: morning, afternoon or evening?"


def visit_confirm_text(slot_label: str) -> str:
    return f"{slot_label}. Shall I note that for your visit?"


def visit_unavailable_text(slot_label: str) -> str:
    return f"That time isn't free. The nearest I have is {slot_label}. Does that work for you?"


def visit_retry_text() -> str:
    return "No problem. Which day and time would suit you instead?"


def visit_not_understood_text() -> str:
    return "Sorry, I didn't catch that. Which day and time suits you? For example, Saturday at eleven in the morning."


def done_with_visit_text(offer: Offer, slot_label: str) -> str:
    return (
        f"Wonderful. I've noted {offer.project} and a visit on {slot_label}. You'll get an email about your home now, then your "
        "quotation, and we'll confirm the visit once the quotation is out. Thank you, and have a great day!"
    )


def done_without_visit_text(offer: Offer) -> str:
    return (
        f"Wonderful, I've noted {offer.project}. You'll get an email about your home now and then your quotation, and we'll "
        "send you visit times to choose from. Thank you, and have a great day!"
    )


_NO_PREFERENCE = re.compile(r"\b(any ?time|whenever|you decide|you choose|up to you|no preference|anything works|any day|flexible)\b")


def no_preference(text: str) -> bool:
    """'Any time', 'you decide': they have no preferred visit time, so they are sent times to choose from."""
    return bool(_NO_PREFERENCE.search(_norm(text)))


def opening_text(offers: list[Offer], selected_index: int | None = None) -> str:
    if selected_index is not None and 0 <= selected_index < len(offers):
        return already_chosen_text(offers[selected_index])
    return options_text(offers)


def slots_text(slots: list[datetime]) -> str:
    labels = [label(s) for s in slots]
    if len(labels) == 1:
        return f"I can offer {labels[0]}. Does that suit you?"
    return "I can offer " + ", ".join(labels[:-1]) + f", or {labels[-1]}. Which one suits you?"


# ---- understanding the lead ------------------------------------------------------------------------

def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).strip()


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


_FIRST_LAST = re.compile(r"\b(first|1st|second|2nd|third|3rd|fourth|4th|last)\b")
_OPTION_N = re.compile(r"\b(?:option|number|no|choice|one number)\s*(one|two|three|four|five|1|2|3|4|5)\b")
_BARE_N = re.compile(r"^(?:the\s+|that\s+|go\s+with\s+(?:the\s+)?|i\s+(?:take|choose|want|prefer)\s+(?:the\s+)?)?(one|two|three|four|five|1|2|3|4|5)(?:\s+(?:one|please|option))?$")


def parse_choice(text: str, offers: list[Offer]) -> int | None:
    """Which offered property did they pick? Index into `offers`, or None when it isn't clear."""
    t = _norm(text)
    if not t or not offers:
        return None
    m = _FIRST_LAST.search(t)
    if m:
        w = m.group(1)
        idx = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3}.get(w, len(offers) - 1)
        return idx if idx < len(offers) else None
    m = _OPTION_N.search(t) or _BARE_N.match(t)
    if m:
        idx = _ORDINAL_WORDS[m.group(1)]
        return idx if idx < len(offers) else None
    comp = _compact(t)
    # unit number said out loud ("A one oh one", "A-101")
    hits = [i for i, o in enumerate(offers) if o.unit_number and _compact(o.unit_number) in comp]
    if len(hits) == 1:
        return hits[0]
    # project or configuration, only if it points at exactly one offer
    by_project = [i for i, o in enumerate(offers) if _compact(o.project) and _compact(o.project) in comp]
    if len(by_project) == 1:
        return by_project[0]
    cfg = re.search(r"\b([1-5]\s?bhk|villa|studio)\b", t)
    if cfg:
        want = _compact(cfg.group(1))
        by_cfg = [i for i, o in enumerate(offers) if _compact(o.configuration) == want]
        if len(by_cfg) == 1:
            return by_cfg[0]
    return None


_HOUR = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a m|p m)?\b")


def parse_slot_choice(text: str, slots: list[datetime]) -> int | None:
    """Which offered time did they pick? Index into `slots`, or None when it isn't clear."""
    t = _norm(text)
    if not t or not slots:
        return None
    if re.search(r"\b(earliest|soonest|any|whichever|anything)\b", t):
        return 0
    m = _FIRST_LAST.search(t) or _OPTION_N.search(t)
    if m:
        g = m.group(1)
        idx = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": len(slots) - 1}.get(g, _ORDINAL_WORDS.get(g))
        return idx if idx is not None and idx < len(slots) else None
    bare = _BARE_N.match(t)
    if bare:
        idx = _ORDINAL_WORDS[bare.group(1)]
        return idx if idx < len(slots) else None

    local = [s.astimezone(IST) for s in slots]
    day = next((d for d in _DAYS if d in t or d[:3] in t.split()), None)
    candidates = list(range(len(slots)))
    if day:
        candidates = [i for i in candidates if _DAYS[local[i].weekday()] == day]
    hour = _HOUR.search(t)
    if hour:
        h = int(hour.group(1))
        mer = (hour.group(3) or "").replace(" ", "")
        if mer == "pm" and h < 12:
            h += 12
        elif mer == "am" and h == 12:
            h = 0
        elif not mer and h < 8:
            h += 12  # "at 4" means 4 pm for site visits
        narrowed = [i for i in candidates if local[i].hour == h]
        if narrowed:
            candidates = narrowed
        elif day is None:
            return None
    elif not day:
        if re.search(r"\bmorning\b", t):
            candidates = [i for i in candidates if local[i].hour < 12]
        elif re.search(r"\b(afternoon|evening)\b", t):
            candidates = [i for i in candidates if local[i].hour >= 12]
        else:
            return None
    return candidates[0] if len(candidates) == 1 else None


_YES = re.compile(r"\b(yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|please do|go ahead|book it|proceed|absolutely|fine|sounds good|perfect|do it|that works)\b")
_NO = re.compile(r"\b(no|nope|nah|cancel|don t|dont|not now|wait|change|different|another)\b")


def is_yes(text: str) -> bool:
    t = _norm(text)
    return bool(_YES.search(t)) and not _NO.search(t)


def is_no(text: str) -> bool:
    return bool(_NO.search(_norm(text)))


_STOP = re.compile(r"\b(stop calling|don t call|dont call|do not call|remove my number|take me off|unsubscribe|never call)\b")
_HUMAN = re.compile(r"\b(human|real person|representative|agent|executive|manager|someone else|talk to a person|speak to a person|operator)\b")
_NOT_INTERESTED = re.compile(r"\b(not interested|no interest|don t want|dont want|not looking|no thanks|no thank you|already bought|already booked)\b")
_BUSY = re.compile(r"\b(busy|call (?:me )?(?:back )?later|not a good time|in a meeting|driving|some other time|not now)\b")
_REPEAT = re.compile(r"\b(repeat|again|say that|come again|pardon|sorry what|didn t catch|didnt catch|what was that)\b")
_NONE_FIT = re.compile(r"\b(none of these|none of them|none work|doesn t work|doesnt work|can t make|cant make|neither)\b")


def wants_stop(text: str) -> bool:
    return bool(_STOP.search(_norm(text)))


def wants_human(text: str) -> bool:
    return bool(_HUMAN.search(_norm(text)))


def not_interested(text: str) -> bool:
    return bool(_NOT_INTERESTED.search(_norm(text)))


def is_busy(text: str) -> bool:
    return bool(_BUSY.search(_norm(text)))


def wants_repeat(text: str) -> bool:
    return bool(_REPEAT.search(_norm(text)))


def none_fit(text: str) -> bool:
    return bool(_NONE_FIT.search(_norm(text)))
