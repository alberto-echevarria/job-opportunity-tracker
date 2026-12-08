import pytest

from jobtracker import filters as F


@pytest.mark.parametrize("title,keep,signal", [
    ("Network Engineer", True, "neutral"),
    ("Network Development Engineer", True, "neutral"),
    ("Network Engineer I - Network Performance", True, "junior"),
    ("Engineer I - Network Performance", True, "junior"),
    ("Network Engineer II (NE2) (Government)", True, "junior"),
    ("Network Engineer (NE I) (Government)", True, "junior"),
    ("Associate Network Engineer", True, "junior"),
    ("Network Engineer, University Grad", True, "junior"),
    ("Production Network Engineer", True, "neutral"),
    ("Senior Network Deployment Engineer", False, "senior"),
    ("Sr. Network Engineer", False, "senior"),
    ("Staff Network Engineer", False, "senior"),
    ("Network Engineer (NE III) (Government)", False, "senior"),
    ("Network Engineer 4", False, "senior"),
    ("Engineer 3 - Network Engineering", False, "senior"),
    ("Principal Network Architect", False, "neutral"),
    ("Network Sales Engineer", False, "neutral"),
    ("Data Center Technician - Network", False, "neutral"),
    ("Network Engineer Intern (Summer 2027)", False, "neutral"),
    ("Software Engineer, Frontend", False, "neutral"),
    ("Accountant", False, "neutral"),
])
def test_titles(title, keep, signal):
    v = F.classify_title(title)
    assert (v.keep, v.signal) == (keep, signal), v.reason


def test_extra_include_and_exclude():
    assert F.classify_title("Infrastructure Engineer, Data Center", [r"infrastructure engineer.*data center"]).keep
    assert not F.classify_title("Network Engineer (Government)", (), [r"\(government\)"]).keep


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


def test_decide_level():
    assert F.decide_level("neutral", 3, 3)[0] == "entry"
    assert F.decide_level("neutral", 5, 3)[0] == "excluded"
    assert F.decide_level("junior", 5, 3)[0] == "entry"
    assert F.decide_level("neutral", None, 3)[0] == "unclear"
    assert F.decide_level("junior", None, 3)[0] == "entry"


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
