"""
Tests for roadlogic.py using the 12 test sentences.
Run locally:  python test_roadlogic.py
"""

from roadlogic import extract, compute_status

CASES = [
    # (name, transcript, expected kind, expected road, expected status)
    ("test1", "चकराता रोड पर लोखंडी के आगे बहुत बर्फ है, छोटी गाड़ी नहीं जा रही, चैन लगानी पड़ेगी।",
     "report", "chakrata-lokhandi", "caution"),
    ("test2", "देहरादून से मसूरी वाला रोड एकदम साफ़ है, कोई दिक्कत नहीं, गाड़ियाँ आराम से जा रही हैं।",
     "report", "dehradun-mussoorie", "open"),
    ("test3", "धनौल्टी रोड बंद है, बर्फ की वजह से पुलिस ने गाड़ियाँ रोक दी हैं।",
     "report", "mussoorie-dhanaulti", "closed"),
    ("test4", "केम्प्टी फॉल के पास सड़क पर पाला जमा है, गाड़ी फिसल रही है, धीरे चलाना।",
     "report", "mussoorie-kempty", "caution"),
    ("test5", "ऊपर बर्फ गिर रही है, रोड बहुत खराब है।",
     "report", None, "caution"),
    ("test6", "भाई चकराता साइड मत जाना, फुल स्नो है, सिर्फ फॉर बी फॉर गाड़ी जा रही है।",
     "report", "chakrata-lokhandi", "caution"),
    ("test7", "धनौल्टी रोड अभी खुल गया है, गाड़ियाँ जाने लगी हैं।",
     "report", "mussoorie-dhanaulti", "open"),
    ("test8", "नहीं भाई, धनौल्टी रोड अभी भी बंद है, आगे जाम लगा हुआ है।",
     "report", "mussoorie-dhanaulti", "closed"),
    ("test9", "चकराता रोड पर जेसीबी आ गई है, बर्फ हटाई जा रही है, एक घंटा लगेगा।",
     "report", "chakrata-lokhandi", "caution"),
    ("test10", "चकराता रोड अब खुल गया है, सब गाड़ियाँ जा रही हैं, बस धीरे चलाना।",
     "report", "chakrata-lokhandi", "open"),
    ("test11", "मसूरी रोड अभी कैसा है?",
     "query", "dehradun-mussoorie", None),
    ("test12", "क्या आज चकराता जा सकते हैं?",
     "query", "chakrata-lokhandi", None),
    # extra: typed message in Roman letters, and a small spelling variation
    ("typed", "Dhanaulti road band hai", "report", "mussoorie-dhanaulti", "closed"),
    ("spelling", "धनोल्टी रोड खुल गया", "report", "mussoorie-dhanaulti", "open"),
    # new roads
    ("kanatal", "कानाताल के पास बहुत बर्फ है, गाड़ी फिसल रही है।",
     "report", "dhanaulti-chamba", "caution"),
    ("chamba", "धनौल्टी से चंबा वाला रोड बंद है।",
     "report", "dhanaulti-chamba", "closed"),
    ("tyuni", "लोखंडी से त्यूणी तक रोड बंद है, बर्फ बहुत है।",
     "report", "lokhandi-tyuni", "closed"),
    ("kanasar", "कोटी कनासर के पास बर्फ है, चेन लगानी पड़ेगी।",
     "report", "lokhandi-tyuni", "caution"),
    ("barkot", "बड़कोट से जानकीचट्टी रोड खुल गया है।",
     "report", "barkot-jankichatti", "open"),
    ("yamunotri", "यमुनोत्री वाला रोड कैसा है?",
     "query", "barkot-jankichatti", None),
    # old roads must still win where they should
    ("lokhandi-only", "लोखंडी के आगे बर्फ है।", "report", "chakrata-lokhandi", "caution"),
    ("dhanaulti-only", "धनौल्टी रोड बंद है।", "report", "mussoorie-dhanaulti", "closed"),
]


def test_extract():
    failures = 0
    for name, text, kind, road, status in CASES:
        got = extract(text)
        ok = got["kind"] == kind and got["roadId"] == road and got["status"] == status
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failures += 1
        print(f"{mark}  {name:9} -> kind={got['kind']}, road={got['roadId']}, "
              f"status={got['status']}, condition={got['condition']}, vehicle={got['vehicle']}")
    return failures


def test_compute_status():
    now = 1_800_000_000
    failures = 0

    def check(label, result, expected):
        nonlocal failures
        ok = result["status"] == expected
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {label:38} -> {result['status']} "
              f"(reporters={result['reporters']})")

    # no reports -> unknown, never "open"
    check("no reports", compute_status([], now), "unknown")

    # one fresh closed report
    r_closed = {"createdAtEpoch": now - 600, "reporter": "a", "status": "closed"}
    check("one closed report", compute_status([r_closed], now), "closed")

    # report older than 3 hours is ignored
    old = {"createdAtEpoch": now - 4 * 3600, "reporter": "a", "status": "closed"}
    check("only old report", compute_status([old], now), "unknown")

    # two drivers disagree at the same time -> conflicting
    r_open = {"createdAtEpoch": now - 600, "reporter": "b", "status": "open"}
    check("closed vs open, same time", compute_status([r_closed, r_open], now), "conflicting")

    # same driver sends 5 'open' reports -> still one vote
    spam = [{"createdAtEpoch": now - 60 * i, "reporter": "spammer", "status": "open"}
            for i in range(1, 6)]
    two_closed = [
        {"createdAtEpoch": now - 300, "reporter": "c", "status": "closed"},
        {"createdAtEpoch": now - 400, "reporter": "d", "status": "closed"},
    ]
    check("spammer vs two honest drivers", compute_status(spam + two_closed, now), "closed")

    # newer report outweighs an old one from another driver
    older_closed = {"createdAtEpoch": now - 170 * 60, "reporter": "e", "status": "closed"}
    newer_open = {"createdAtEpoch": now - 5 * 60, "reporter": "f", "status": "open"}
    check("new open beats 2h50m-old closed", compute_status([older_closed, newer_open], now), "open")

    # official status wins
    official = {"status": "closed", "untilEpoch": now + 3600}
    check("official closure overrides drivers",
          compute_status([newer_open], now, official=official), "closed")

    return failures


if __name__ == "__main__":
    print("== extract ==")
    f1 = test_extract()
    print("\n== compute_status ==")
    f2 = test_compute_status()
    total = f1 + f2
    print(f"\n{'ALL PASSED' if total == 0 else str(total) + ' FAILED'}")
