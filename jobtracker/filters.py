"""Title, location and experience-level classification.

Design choice: the filter leans inclusive. A posting with no stated experience
requirement is kept as "unclear" rather than dropped, and when a posting lists
several year figures the *lowest* one in the required-qualifications section
decides the level. Missing a reachable role costs more than reviewing one extra.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# ---------------------------------------------------------------- titles

ENGINEER_WORDS = re.compile(
    r"\b(engineer|engineering|developer|sre|reliability|administrator|specialist)\b",
    re.I,
)
INTERN = re.compile(r"\b(intern|internship|co-?op|summer \d{4})\b", re.I)
SENIOR = [
    re.compile(
        r"\b(senior|sr\.?|staff|principal|lead|leader|manager|mgr|director|head|vp|"
        r"vice president|architect|distinguished|fellow|chief|expert)\b",
        re.I,
    ),
    re.compile(r"\b(iii|iv|vi?)\b", re.I),
    re.compile(r"\b(engineer|engineering|ne|nd)\s*[-,]?\s*[3-9]\b", re.I),
    re.compile(r"\bl[5-9]\b|\blevel\s*[5-9]\b", re.I),
]
ENTRY_TITLE = [
    re.compile(
        r"\b(associate|entry[- ]level|early[- ]career|new grad\w*|graduate|university grad|"
        r"college|apprentice|rotational|development program|tdp|residency)\b",
        re.I,
    ),
    re.compile(r"\b(engineer|engineering|ne|nd)\s*[-,]?\s*(i|1)\b", re.I),
    re.compile(r"\bi\s*[-,(]", re.I),
]
JUNIOR_TITLE = [
    re.compile(r"\b(junior|jr\.?)\b", re.I),
    re.compile(r"\b(engineer|engineering|ne|nd)\s*[-,]?\s*(ii|2)\b", re.I),
    re.compile(r"\bii\s*[-,(]", re.I),
]


def _phrase_re(words) -> re.Pattern | None:
    words = [w.strip() for w in words if w and w.strip()]
    if not words:
        return None
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")s?\b", re.I)


class TitleRules:
    """Compiled title rules from search settings (cached per settings dict)."""

    def __init__(self, s: dict):
        self.keywords = _phrase_re(s.get("title_keywords") or ["network"])
        self.exclude = _phrase_re(s.get("title_exclude") or [])
        self.force = _phrase_re(s.get("title_force_include") or [])


_RULES_CACHE: dict[int, TitleRules] = {}


def rules_for(s: dict) -> TitleRules:
    key = hash(repr(sorted((k, repr(v)) for k, v in s.items() if k.startswith("title_"))))
    if key not in _RULES_CACHE:
        _RULES_CACHE.clear()
        _RULES_CACHE[key] = TitleRules(s)
    return _RULES_CACHE[key]


@dataclass
class TitleVerdict:
    keep: bool     # relevant to the search at all
    signal: str    # intern | entry | junior | senior | neutral
    reason: str = ""


def classify_title(title: str, s: dict | None = None, company: str | None = None) -> TitleVerdict:
    """Relevance + seniority signal from the title alone.

    For companies listed in `ignore_title_numbers`, numbered levels (I, II, III, 2, 3…)
    are ignored because they don't line up with the usual meaning (JPMorgan Chase's
    "III" asks for ~3 years); the posting's stated years decide instead."""
    from .settings import DEFAULTS

    s = s or DEFAULTS
    r = rules_for(s)
    plain = bool(company and company in (s.get("ignore_title_numbers") or []))
    t = " ".join(title.split())
    if r.exclude and r.exclude.search(t):
        return TitleVerdict(False, "neutral", "excluded role type")
    forced = bool(r.force and r.force.search(t))
    if not forced:
        if not (r.keywords and r.keywords.search(t)):
            return TitleVerdict(False, "neutral", "no title keyword")
        if not ENGINEER_WORDS.search(t):
            return TitleVerdict(False, "neutral", "not an engineering role")
    if INTERN.search(t):
        return TitleVerdict(True, "intern", "internship title")
    words_only = slice(0, 1) if plain else slice(None)  # first pattern = words, rest = numbers
    if any(p.search(t) for p in SENIOR[words_only]):
        return TitleVerdict(True, "senior", "senior title")
    if any(p.search(t) for p in ENTRY_TITLE[words_only]):
        return TitleVerdict(True, "entry", "entry-level title")
    if any(p.search(t) for p in JUNIOR_TITLE[words_only]):
        return TitleVerdict(True, "junior", "junior title")
    return TitleVerdict(True, "neutral", "")


def title_needs_details(signal: str) -> bool:
    """Intern and senior levels are decided by the title; others need the posting text."""
    return signal in ("entry", "junior", "neutral")


_ORDER = ["intern", "entry", "junior", "mid", "senior"]


def band(signal: str, years: int | None, s: dict) -> str:
    """Seniority level: intern | entry | junior | mid | senior | unclear."""
    if signal in ("intern", "senior"):
        return signal
    by_years = None
    if years is not None:
        if years <= s["entry_max_years"]:
            by_years = "entry"
        elif years <= s["junior_max_years"]:
            by_years = "junior"
        elif years <= s["mid_max_years"]:
            by_years = "mid"
        else:
            by_years = "senior"
    by_title = signal if signal in ("entry", "junior") else None
    if by_years and by_title:  # lean inclusive: the lower of the two
        return min(by_years, by_title, key=_ORDER.index)
    return by_years or by_title or "unclear"


# ---------------------------------------------------------------- experience

_WORDNUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
YEARS_RE = re.compile(
    r"(?<![\d.$])(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
    r"(?:\s*\(\d{1,2}\))?"
    r"\s*(?:\+|plus|or more)?"
    r"(?:\s*(?:-|–|—|to)\s*(?:\d{1,2}))?"
    r"\s*\+?\s*(?:years?|yrs?)\b",
    re.I,
)
REQ_START = re.compile(
    r"(minimum qualifications|basic qualifications|required qualifications|requirements|"
    r"what we need to see|what you('ll)? need|what you will need|you have|qualifications|"
    r"who you are|what you bring|must have)",
    re.I,
)
REQ_END = re.compile(
    r"(preferred qualifications|preferred|nice to have|ways to stand out|bonus points|"
    r"desired|pluses|it would be great if)",
    re.I,
)


def _required_section(text: str) -> str:
    m = REQ_START.search(text)
    if not m:
        return text
    rest = text[m.end():]
    e = REQ_END.search(rest)
    return rest[: e.start()] if e else rest


def parse_required_years(text: str) -> tuple[int | None, str]:
    """Return (lowest years figure tied to 'experience', evidence snippet)."""
    if not text:
        return None, ""
    best: tuple[int, str] | None = None
    for region in (_required_section(text), text):
        for m in YEARS_RE.finditer(region):
            window_after = region[m.end(): m.end() + 90].lower()
            window_before = region[max(0, m.start() - 60): m.start()].lower()
            if "experience" not in window_after and "experience" not in window_before:
                continue
            if re.search(r"(age|old|warranty|vesting|tenure|anniversary)", window_after[:20]):
                continue
            raw = m.group(1).lower()
            n = _WORDNUM.get(raw) if not raw.isdigit() else int(raw)
            if n is None or n > 20:
                continue
            snippet = " ".join(region[max(0, m.start() - 40): m.end() + 60].split())
            if best is None or n < best[0]:
                best = (n, snippet)
        if best is not None:
            break
    return (best[0], best[1]) if best else (None, "")


# ---------------------------------------------------------------- location

_STATES = (
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC"
).split()
_STATE_NAMES = [
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas",
    "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan", "minnesota",
    "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
]
_US_CITIES = [
    "santa clara", "sunnyvale", "mountain view", "menlo park", "palo alto", "san jose",
    "seattle", "redmond", "bellevue", "austin", "hawthorne", "cupertino", "san francisco",
    "ashburn", "herndon", "reston", "atlanta", "chicago", "denver", "boston", "new york",
    "fremont", "starbase", "mcgregor", "redmond", "durham", "raleigh", "phoenix", "portland",
]
US_RE = re.compile(
    r"\b(united states|u\.s\.a?\.?|usa|us[- ]remote|remote[ ,-]+us|north america|amer)\b|"
    + r"\b(" + "|".join(_STATE_NAMES + _US_CITIES) + r")\b",
    re.I,
)
US_CASED = re.compile(r"\b(US|USA)\b|,\s*(" + "|".join(_STATES) + r")\b|\b(" + "|".join(_STATES) + r")\s*,")
NON_US_RE = re.compile(
    r"\b(india|bangalore|bengaluru|hyderabad|pune|canada|toronto|vancouver|united kingdom|uk|"
    r"london|ireland|dublin|germany|berlin|munich|israel|tel aviv|yokneam|singapore|japan|tokyo|"
    r"china|shanghai|beijing|shenzhen|taiwan|taipei|mexico|guadalajara|brazil|poland|warsaw|"
    r"netherlands|amsterdam|france|paris|spain|madrid|sweden|stockholm|finland|espoo|norway|"
    r"australia|sydney|korea|seoul|philippines|costa rica|romania|hungary|budapest|czech|"
    r"switzerland|zurich|uae|dubai|vietnam|malaysia|armenia|yerevan|serbia|belgrade|italy|"
    r"denmark|portugal|lisbon|south africa|argentina|chile|colombia|egypt|turkey)\b",
    re.I,
)


def location_region(text: str) -> str:
    """'us' | 'non_us' | 'unknown'."""
    if not text:
        return "unknown"
    if US_RE.search(text):
        return "us"
    if NON_US_RE.search(text):
        return "non_us"
    if US_CASED.search(text):  # ", CA" style codes last: "Toronto, ON, CA" is caught above
        return "us"
    return "unknown"


DFW_RE = re.compile(
    r"\b(dallas|plano|irving|richardson|frisco|fort worth|ft\.? worth|mckinney|addison|"
    r"carrollton|lewisville|denton|grapevine|southlake|coppell|garland|las colinas|dfw|"
    r"allen,\s*tx|allen,\s*texas|arlington,\s*tx|arlington,\s*texas|westlake,\s*tx)\b",
    re.I,
)
REMOTE_RE = re.compile(r"\b(remote|work from home|virtual)\b", re.I)
CLEARANCE_RE = re.compile(
    r"\b(security clearance|ts/sci|top secret|secret clearance|active clearance|clearance required|"
    r"polygraph)\b",
    re.I,
)


def is_dfw(text: str) -> bool:
    return bool(DFW_RE.search(text or ""))


def is_remote(text: str) -> bool:
    return bool(REMOTE_RE.search(text or ""))


def needs_clearance(text: str) -> bool:
    return bool(CLEARANCE_RE.search(text or ""))
