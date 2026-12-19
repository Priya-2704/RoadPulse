"""
RoadPulse - road logic (no AWS calls in this file, so it is easy to test)

1. extract(text)        -> what a driver said: road, status, condition, vehicle
2. compute_status(...)  -> combine recent reports into one road status
"""

import re
import time
from difflib import SequenceMatcher

# ---------------------------------------------------------------------------
# Roads covered by the demo. Aliases are the words people actually say,
# in Hindi (Devanagari, as Transcribe outputs it) and in Roman letters
# (for typed messages). Add more variants as you find them.
# ---------------------------------------------------------------------------
ROADS = {
    "chakrata-lokhandi": {
        "name": "Chakrata - Lokhandi road",
        "aliases": ["चकराता", "चकरोता", "लोखंडी", "लोखण्डी", "लोखन्डी",
                    "chakrata", "lokhandi"],
    },
    "dehradun-mussoorie": {
        "name": "Dehradun - Mussoorie road",
        "aliases": ["मसूरी", "मंसूरी", "मसुरी", "किमाड़ी", "किमाडी",
                    "mussoorie", "masoori", "mussorie", "kimadi"],
    },
    "mussoorie-dhanaulti": {
        "name": "Mussoorie - Dhanaulti road",
        "aliases": ["धनौल्टी", "धनोल्टी", "धनोल्टि", "धनौल्टि", "धनौलटी",
                    "dhanaulti", "dhanolti"],
    },
    "mussoorie-kempty": {
        "name": "Mussoorie - Kempty Fall road",
        "aliases": ["केम्प्टी", "केम्पटी", "कैम्पटी", "कैम्प्टी", "केंपटी",
                    "kempty", "kempti"],
    },
    # Roads added later. Some share a place name with a road above; the road
    # with the most matching names wins, and ties go to the road listed first.
    "dhanaulti-chamba": {
        "name": "Dhanaulti - Kanatal - Chamba road",
        "aliases": ["कानाताल", "कनाताल", "काणाताल", "चंबा", "चम्बा", "कद्दूखाल", "कद्दुखाल",
                    "सुरकंडा", "सुरकण्डा", "धनौल्टी", "धनोल्टी",
                    "kanatal", "chamba", "kaddukhal", "surkanda", "dhanaulti"],
    },
    "lokhandi-tyuni": {
        "name": "Lokhandi - Koti Kanasar - Tyuni road",
        "aliases": ["त्यूणी", "त्यूनी", "त्यूनि", "टियूनी", "त्युणी", "त्युनी", "कनासर", "कनासार",
                    "लोखंडी", "लोखण्डी",
                    "tyuni", "tiuni", "kanasar", "lokhandi"],
    },
    "barkot-jankichatti": {
        "name": "Barkot - Janki Chatti road (Yamunotri)",
        "aliases": ["बड़कोट", "बरकोट", "बडकोट", "जानकीचट्टी", "जानकी चट्टी", "जानकीचट्टि",
                    "हनुमानचट्टी", "हनुमान चट्टी", "स्यानाचट्टी", "स्याना चट्टी", "यमुनोत्री",
                    "barkot", "janki chatti", "jankichatti", "janakichatti", "hanuman chatti",
                    "syanachatti", "yamunotri"],
    },
}

# Words that mean the road is blocked
CLOSED_WORDS = ["बंद", "रोक", "रुका", "ब्लॉक", "मलबा", "बन्द",
                "band", "closed", "close", "block", "roka"]

# Words that mean the road is open
OPEN_WORDS = ["खुल", "साफ", "क्लियर", "चालू", "ओपन",
              "khul", "clear", "open", "saaf", "chalu"]

# Hazards: road may be open but needs care
HAZARD_WORDS = ["बर्फ", "स्नो", "पाला", "फिसल", "चेन", "चैन", "खराब", "फॉर बी फॉर",
                "फोर बाय फोर", "फॉर बाय फॉर", "4x4", "छोटी गाड़ी नहीं", "कोहरा", "धुंध",
                "barf", "snow", "pala", "slip", "chain", "kharab", "fog", "ice"]

CONDITIONS = {
    "snow":      ["बर्फ", "स्नो", "barf", "snow"],
    "ice":       ["पाला", "फिसल", "pala", "slip", "ice", "frost"],
    "landslide": ["मलबा", "लैंडस्लाइड", "पत्थर", "landslide", "malba"],
    "fog":       ["कोहरा", "धुंध", "fog", "kohra"],
    "traffic":   ["जाम", "ट्रैफिक", "jam", "traffic"],
    "clearing":  ["जेसीबी", "हटा", "jcb"],
}

VEHICLES = {
    "4x4 only":           ["फॉर बी फॉर", "फोर बाय फोर", "फॉर बाय फॉर", "फोर बी फोर",
                           "4x4", "4 by 4", "four by four"],
    "chains needed":      ["चेन", "चैन", "chain"],
    "no small vehicles":  ["छोटी गाड़ी नहीं", "छोटी गाड़ियां नहीं", "छोटी गाड़ियाँ नहीं",
                           "chhoti gaadi nahi"],
}

# Words that mark a question ("how is the road?")
QUESTION_WORDS = ["कैसा", "कैसी", "क्या", "सकते", "बताओ", "बताइए",
                  "kaisa", "kaisi", "kya", "sakte", "batao"]

WINDOW_MINUTES = 180          # only reports from the last 3 hours count
CONFLICT_RATIO = 0.7          # second-best score this close to best => conflict


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def normalise(text):
    """Lower-case, drop the nukta dot (so साफ़ == साफ), turn punctuation into spaces."""
    text = (text or "").lower().replace("\u093c", "")
    text = re.sub(r"[।॥,.!?;:\"'()\-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _norm_list(words):
    return [normalise(w) for w in words]


def find_any(text, words):
    """Return the earliest position where any word appears, or -1."""
    positions = [text.find(w) for w in _norm_list(words) if w and w in text]
    return min(positions) if positions else -1


def fuzzy_word_match(text, alias, threshold=0.85):
    """Catch small spelling differences in single-word aliases (e.g. धनोल्टी/धनौल्टी)."""
    if " " in alias or len(alias) < 4:
        return False
    for token in text.split():
        if SequenceMatcher(None, token, alias).ratio() >= threshold:
            return True
    return False


# ---------------------------------------------------------------------------
# 1. Extraction
# ---------------------------------------------------------------------------

def _place_hits(text, aliases):
    """Count how many different place names of a road appear in the text.
    Spelling variants of the same place count once (we count distinct positions)."""
    positions = set()
    for alias in _norm_list(aliases):
        start = text.find(alias)
        if alias and start != -1:
            positions.add(start)
    return len(positions)


def find_road(text):
    """
    Return the road the driver is talking about, or None.
      1. the road with the most matching place names wins
         ("Lokhandi se Tyuni" -> Lokhandi-Tyuni, not Chakrata-Lokhandi)
      2. if tied, the road mentioned earliest in the sentence
      3. if still tied, the road listed first in ROADS
      4. small spelling differences are caught by fuzzy matching, lowest priority
    """
    candidates = []
    for order, (road_id, road) in enumerate(ROADS.items()):
        hits = _place_hits(text, road["aliases"])
        if hits:
            candidates.append((-hits, find_any(text, road["aliases"]), order, road_id))
        elif any(fuzzy_word_match(text, a) for a in _norm_list(road["aliases"])):
            candidates.append((0, len(text), order, road_id))
    if not candidates:
        return None
    return min(candidates)[3]


def extract(raw_text):
    """
    Turn one transcript into a structured report.

    Returns a dict:
      kind:      "report" | "query" | "unclear"
      roadId:    road id or None
      status:    "open" | "caution" | "closed" | None
      condition: list of conditions (snow, ice, ...)
      vehicle:   list of vehicle notes
    """
    text = normalise(raw_text)

    road_id = find_road(text)
    has_closed = find_any(text, CLOSED_WORDS) != -1
    has_open = find_any(text, OPEN_WORDS) != -1
    has_hazard = find_any(text, HAZARD_WORDS) != -1
    is_question = "?" in (raw_text or "") or find_any(text, QUESTION_WORDS) != -1

    conditions = [c for c, words in CONDITIONS.items() if find_any(text, words) != -1]
    vehicles = [v for v, words in VEHICLES.items() if find_any(text, words) != -1]

    # Status priority: closed > hazard (caution) > open
    if has_closed:
        status = "closed"
    elif has_hazard:
        status = "caution"
    elif has_open:
        status = "open"
    else:
        status = None

    # A question with no condition words is a query ("Mussoorie road kaisa hai?")
    if is_question and status is None:
        kind = "query"
    elif status is None:
        kind = "unclear"
    else:
        kind = "report"

    return {
        "kind": kind,
        "roadId": road_id,
        "status": status,
        "condition": conditions,
        "vehicle": vehicles,
    }


# ---------------------------------------------------------------------------
# 2. Combining reports into a road status
# ---------------------------------------------------------------------------

def compute_status(reports, now=None, official=None):
    """
    reports: list of dicts with keys
             createdAtEpoch (int seconds), reporter (str), status, condition, vehicle
    official: optional dict {"status": ..., "untilEpoch": ...} set by an admin.

    Rules:
      - only reports from the last 3 hours count
      - newer reports count more (weight falls from 1.0 to 0 over 3 hours)
      - one vote per reporter (their latest report)
      - if the top two statuses are close -> "conflicting"
      - no recent reports -> "unknown" (never shown as safe)
      - an active official status always wins
    """
    now = now or int(time.time())

    if official and official.get("status") and official.get("untilEpoch", 0) > now:
        return {"status": official["status"], "source": "official",
                "reporters": 0, "lastReportEpoch": None,
                "condition": [], "vehicle": []}

    window = WINDOW_MINUTES * 60
    latest_by_reporter = {}
    for r in reports:
        age = now - int(r["createdAtEpoch"])
        if age < 0 or age > window or not r.get("status"):
            continue
        prev = latest_by_reporter.get(r["reporter"])
        if prev is None or int(r["createdAtEpoch"]) > int(prev["createdAtEpoch"]):
            latest_by_reporter[r["reporter"]] = r

    if not latest_by_reporter:
        return {"status": "unknown", "source": "drivers", "reporters": 0,
                "lastReportEpoch": None, "condition": [], "vehicle": []}

    scores = {}
    for r in latest_by_reporter.values():
        age = now - int(r["createdAtEpoch"])
        weight = max(0.05, 1 - age / window)
        scores[r["status"]] = scores.get(r["status"], 0) + weight

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_status, best_score = ranked[0]
    status = best_status
    if len(ranked) > 1 and ranked[1][1] >= CONFLICT_RATIO * best_score:
        status = "conflicting"

    newest = max(latest_by_reporter.values(), key=lambda r: int(r["createdAtEpoch"]))
    supporting = [r for r in latest_by_reporter.values() if r["status"] == best_status]
    latest_support = max(supporting, key=lambda r: int(r["createdAtEpoch"]))

    return {
        "status": status,
        "source": "drivers",
        "reporters": len(latest_by_reporter),
        "lastReportEpoch": int(newest["createdAtEpoch"]),
        "condition": list(latest_support.get("condition") or []),
        "vehicle": list(latest_support.get("vehicle") or []),
    }
