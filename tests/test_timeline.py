from src.timeline import scan_dates


def test_dates_keep_page_meaning_and_separate_ambiguity():
    timeline = scan_dates([
        {"page": 3, "text": "Pay within 5 days. Renew 2 May 2024. Amended 03/04/2022."},
        {"page": 8, "text": "Signed 2020-02-29. Extended May 2, 2024. Invalid 2022-02-29."},
    ])
    assert timeline["pages"] == 2
    events = timeline["events"]
    assert [(e["date"], e["page"]) for e in events] == [
        ("2020-02-29", 8), ("2024-05-02", 3), ("2024-05-02", 8), (None, 3)]
    assert events[-1]["excerpt"] == "Amended 03/04/2022."
