import pytest

from jobtracker import filters as F
from jobtracker import settings


S = dict(settings.DEFAULTS)


@pytest.mark.parametrize("title,keep,signal", [
    ("Network Engineer", True, "neutral"),
    ("Network Development Engineer", True, "neutral"),
    ("Network Engineer I - Network Performance", True, "entry"),
    ("Engineer I - Network Performance", True, "entry"),
    ("Network Engineer II (NE2) (Government)", True, "junior"),
    ("Network Engineer (NE I) (Government)", True, "entry"),
    ("Associate Network Engineer", True, "entry"),
    ("Junior Network Engineer", True, "junior"),
    ("Network Engineer, University Grad", True, "entry"),
    ("Production Network Engineer", True, "neutral"),
    ("Senior Network Deployment Engineer", True, "senior"),
    ("Sr. Network Engineer", True, "senior"),
    ("Network Engineer (NE III) (Government)", True, "senior"),
    ("Network Engineer 4", True, "senior"),
    ("Engineer 3 - Network Engineering", True, "senior"),
    ("Network Engineer Intern (Summer 2027)", True, "intern"),
    ("Comcast Network Engineer Co-op", True, "intern"),
    ("Network Sales Engineer", False, "neutral"),
    ("Data Center Technician - Network", False, "neutral"),
    ("Software Engineer, Frontend", False, "neutral"),
    ("Accountant", False, "neutral"),
])
def test_titles(title, keep, signal):
    v = F.classify_title(title, S)
    assert (v.keep, v.signal) == (keep, signal), v.reason


def test_custom_keywords():
    s = {**S, "title_keywords": ["cloud"], "title_exclude": ["support"]}
    assert F.classify_title("Cloud Infrastructure Engineer", s).keep
    assert not F.classify_title("Network Engineer", s).keep
    assert not F.classify_title("Cloud Support Engineer", s).keep
    assert F.classify_title("Infrastructure Engineer, Data Center", S).keep  # force-include default


@pytest.mark.parametrize("signal,years,expected", [
    ("neutral", 0, "entry"), ("neutral", 1, "entry"), ("neutral", 2, "junior"), ("neutral", 3, "junior"),
    ("neutral", 5, "mid"), ("neutral", 8, "senior"), ("neutral", None, "unclear"),
    ("entry", None, "entry"), ("junior", None, "junior"), ("junior", 5, "junior"), ("entry", 3, "entry"),
    ("intern", None, "intern"), ("senior", 1, "senior"),
])
def test_band(signal, years, expected):
    assert F.band(signal, years, S) == expected


@pytest.mark.parametrize("text,years", [
    ("Basic Qualifications\n- 3+ years of networking experience\n- Python", 3),
    ("Minimum qualifications:\nBachelor's degree or equivalent practical experience.\n"
     "2 years of experience with network protocols.\nPreferred qualifications:\n5 years of experience", 2),
    ("What we need to see:\nBS or equivalent experience.\n8+ years of experience in network deployment.", 8),
    ("Requirements: two (2) years of experience in routing and switching", 2),
    ("You have 1-3 years experience with BGP and OSPF", 1),
    ("Experience: 5 years minimum in data center networking", 5),
    ("We have been around for 25 years. Strong networking skills.", None),
    ("401k match after 1 year of service", None),
])
def test_years(text, years):
    assert F.parse_required_years(text)[0] == years


@pytest.mark.parametrize("loc,region", [
    ("Seattle, Washington, USA", "us"),
    ("US, CA, Santa Clara", "us"),
    ("Dallas, TX", "us"),
    ("Hawthorne, CA", "us"),
    ("Bangalore, India", "non_us"),
    ("Toronto, ON, CA", "non_us"),
    ("Taipei, Taiwan; Santa Clara, CA", "us"),
    ("Remote", "unknown"),
    ("", "unknown"),
])
def test_location(loc, region):
    assert F.location_region(loc) == region


@pytest.mark.parametrize("loc,dfw", [
    ("Dallas, Texas", True), ("Plano, TX", True), ("Irving, TX; Remote", True),
    ("Allen, TX", True), ("Arlington, VA", False), ("Austin, TX", False),
])
def test_dfw(loc, dfw):
    assert F.is_dfw(loc) is dfw


@pytest.mark.parametrize("loc,states", [
    ("US, CA, Santa Clara", ["CA"]), ("Seattle, Washington, USA", ["WA"]), ("Plano, TX; Remote", ["TX"]),
    ("Toronto, ON, CA", []), ("Taipei, Taiwan; Santa Clara, CA", ["CA"]), ("Washington, D.C.", ["DC"]),
    ("New York, NY; Austin, TX", ["NY", "TX"]), ("Dallas, TX 75201", ["TX"]), ("Hawthorne", ["CA"]),
    ("Bangalore, India", []), ("3 Locations", []),
])
def test_extract_states(loc, states):
    assert F.extract_states(loc) == states


def test_google_style_cleanup():
    assert F.clean_title("Learn more about Network Engineer, Edge") == "Network Engineer, Edge"
    card = ("Network Engineer, Data Center corporate_fare Google placeMountain View, CA, USA; "
            "Sunnyvale, CA, USA bar_chart Mid")
    assert F.clean_location(card.replace("Google", " "), "Network Engineer, Data Center") == \
        "Mountain View, CA, USA; Sunnyvale, CA, USA"


def test_browser_title_picking():
    from jobtracker.sources.browser import _pick_title
    # Oracle: empty overlay link, title in a "title" element of the card
    assert _pick_title({"text": "", "aria": "", "heading": "Network Engineer 2 - OCI",
                        "card": "Network Engineer 2 - OCI\nAustin, TX"}) == "Network Engineer 2 - OCI"
    # Meta: the link wraps the card; its first line is the title
    assert _pick_title({"text": "Network Engineer, Production\nMenlo Park, CA", "aria": "", "heading": "",
                        "card": ""}) == "Network Engineer, Production"
    # Google: icon text in the link, real title in aria-label and heading
    assert _pick_title({"text": "arrow_forward", "aria": "Learn more about Network Engineer, Edge",
                        "heading": "Network Engineer, Edge", "card": ""}) == "Network Engineer, Edge"
