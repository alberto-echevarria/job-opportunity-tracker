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

NETWORK_WORDS = re.compile(
    r"\b(network|networking|networks|noc|infiniband|backbone|peering|"
    r"data ?center interconnect|wan|lan|sd-wan|routing|transport ip|ip transport)\b",
    re.I,
)
ENGINEER_WORDS = re.compile(
    r"\b(engineer|engineering|developer|sre|reliability|administrator|specialist)\b",
    re.I,
)
ROLE_EXCLUDE = re.compile(
    r"\b(sales|account (executive|manager)|recruit\w*|marketing|product manager|"
    r"program manager|project manager|technical program|tpm|technician|intern|internship|"
    r"co-?op|counsel|attorney|finance|accountant|hardware design|asic|silicon|"
    r"physical design|rf design|analog|mechanical|electrical engineer|"
    r"solutions? architect|customer success|support specialist|social network)\b",
    re.I,
)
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
JUNIOR = [
    re.compile(
        r"\b(junior|jr\.?|associate|entry[- ]level|early[- ]career|new grad\w*|"
        r"graduate|university grad|college|apprentice|rotational|"
        r"development program|tdp|residency)\b",
        re.I,
    ),
    re.compile(r"\b(engineer|engineering|ne|nd)\s*[-,]?\s*(i|ii|1|2)\b", re.I),
    re.compile(r"\b(i|ii)\s*[-,(]", re.I),
]


@dataclass
class TitleVerdict:
    keep: bool
    signal: str  # "junior" | "senior" | "neutral"
    reason: str = ""


def classify_title(title: str, extra_include=(), extra_exclude=()) -> TitleVerdict:
    t = " ".join(title.split())
    for pat in extra_exclude:
        if re.search(pat, t, re.I):
            return TitleVerdict(False, "neutral", f"excluded by pattern {pat!r}")
    forced = any(re.search(p, t, re.I) for p in extra_include)
    if not forced:
        if not NETWORK_WORDS.search(t):
            return TitleVerdict(False, "neutral", "not a network role")
        if not ENGINEER_WORDS.search(t):
            return TitleVerdict(False, "neutral", "not an engineering role")
    if ROLE_EXCLUDE.search(t):
        return TitleVerdict(False, "neutral", "excluded role type")
    if any(p.search(t) for p in SENIOR):
        return TitleVerdict(False, "senior", "senior title")
    if any(p.search(t) for p in JUNIOR):
        return TitleVerdict(True, "junior", "junior title")
    return TitleVerdict(True, "neutral", "")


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


def decide_level(signal: str, years: int | None, max_years: int) -> tuple[str, str]:
    """Return (level, reason). level: entry | unclear | excluded."""
    if years is not None:
        if years <= max_years:
            return "entry", f"asks {years}+ yrs"
        if signal == "junior":
            return "entry", f"junior title (but text mentions {years}+ yrs)"
        return "excluded", f"asks {years}+ yrs"
    if signal == "junior":
        return "entry", "junior title"
    return "unclear", "no experience figure found"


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
