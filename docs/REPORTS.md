# Mission reports (ATH-403)

Status: **Software verified** (`tests/test_reports.py`). The Arabic PDF was checked visually; see
`docs/screenshots/ath-403/report-sample-ar.pdf` and `report-sample-en.pdf`, both from one
simulated run.

## Getting a report

On the History page, every exploration row has links for PDF, Arabic PDF, HTML, Arabic HTML, JSON
and CSV. The API equivalent:

```
GET /api/reports/<exploration_id>.<json|csv|html|pdf>?lang=<en|ar>
```

## Content

The report is built only from the saved exploration record (ATH-402), plus the discovered-map image
saved once when the run ended. It contains:

- the run: map, mode, state, reason, times, simulated time, link profile, scout sortie, rendezvous;
- coverage of Jaafar alone, Sfaroot alone and both, labelled as the engineer's evaluation against
  the simulator's ground truth, plus free cells marked on a wall;
- the discovered map (both robots);
- Jaafar's decisions with times and reasons;
- semantic entries, possible persons, and victims confirmed or rejected by an operator. A verdict
  given after the run ended is saved into the record too.
- limits: known poses (not SLAM), assumed sensor and link values, synthetic perception, and that a
  possible person is not a confirmed victim.

## Rules

- **Deterministic.** The same record gives the same JSON, CSV and HTML, byte for byte: sorted keys,
  no generation time, recorded order. A PDF may differ in the renderer's metadata only.
- **Partial reports.** Any state other than COMPLETED gives a report that says "Partial report" on
  its first line, with the state and the reason. Nothing missing is filled in: it is written as
  "unavailable".
- **Arabic.** `dir="rtl"`, and labels and statuses are translated. Identifiers, numbers and
  coordinates sit in `<bdi>`, so they keep their order inside Arabic text. Decision reasons stay in
  English, as the robot logged them, and the Arabic report says so.
- **CSV** starts with a UTF-8 byte order mark, so spreadsheet programs read it correctly.
- **PDF** is rendered by Google Chrome through Playwright (D-59). Without them the PDF link
  answers 503 with the reason, and the other formats still work.
