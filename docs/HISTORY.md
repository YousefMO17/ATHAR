# Dashboard summary and Exploration History (ATH-402)

Status: **Software verified**. The record of an autonomy run survives a restart of ATHAR Core and
exports as CSV and JSON. This is tested in `tests/test_history_export.py` and in the browser e2e.

## Persistent history

Everything lives in `<data>/history.sqlite` (see `backend/history.py`). Nothing is deleted
automatically.

| Table | One row per | Written |
|---|---|---|
| `missions` | waypoint mission | as the mission changes (ATH-303) |
| `sorties` | scout sortie | each sortie report (ATH-303) |
| `experiments` | archived experiment | when an experiment is replaced (ATH-303) |
| `explorations` | LOCAL autonomy run started from the dashboard | at the start, on every state change, every 15 s of simulated time, and at the end |

An exploration row holds:

- map, mode and link profile, and whether a scout sortie was allowed;
- state and reason, and the times;
- Jaafar's decisions and the rendezvous;
- coverage of Jaafar, Sfaroot and both (the engineer's evaluation against the simulator's ground
  truth, labelled so);
- free cells marked on walls;
- semantic entries, with possible persons, operator-confirmed victims and rejections;
- frame counts.

## Export

- `GET /api/history/<table>.json`: every field, oldest first.
- `GET /api/history/<table>.csv`: fixed columns (`CSV_COLUMNS` in `backend/history.py`). Lists are
  joined with "; ".

The History page has an Export CSV and an Export JSON button for each table.

## Dashboard

- **Overview:** an operation summary with one line each for the environment, LOCAL autonomy,
  combined coverage, possible persons (and operator confirmations), the scout sortie, and the link
  profile and media modes. Each line links to its page.
- **History:** the four tables, newest first, with export.

Every value comes from what ATHAR Core received. A missing value is shown as "unavailable" or "-",
never invented.

Only autonomy runs started through ATHAR Core (the Exploration page or `POST /api/autonomy/start`)
are recorded as explorations. A mission with an explore waypoint sent from Mission Control is kept
in `missions` only.
