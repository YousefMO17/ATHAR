# ATHAR — working instructions

Two cooperating disaster-response ground robots: **Jaafar (R01)**, main robot and mission
authority, and **Sfaroot (R02)**, a detachable scout it carries. Research focus: semantic
communication. Graduation project, MTI University, Communications Engineering.

## Read first, and only what the task needs
1. `PROJECT_STATUS.md` — where we are. `TASKS.md` — what is next.
2. Then only the relevant document: `docs/ARCHITECTURE.md`, `docs/INTERFACES.md`,
   `docs/REQUIREMENTS.md`, `docs/DECISIONS.md`, `docs/TEST_PLAN.md`, `docs/HARDWARE_STATUS.md`.
3. `docs/PROJECT_MASTER.md` for scope. `docs/PROJECT_BRIEF_v3.md` is the frozen original
   (1000+ lines): look up one section, do not load it whole.

## Communication
- Talk to the owner in simple Egyptian Arabic with English technical terms.
- Code, docs, commits and diagrams are in English.

## Hard rules
- Status words: Confirmed, Proposed, Implemented but untested, Simulation verified, Software
  verified, Hardware verified, Blocked, Deferred. Never present simulated results as physical.
- Never invent hardware specs, measurements, accuracy, cost or novelty. Use `TBD` and a config value.
- Never report a test as passed unless it was executed. Report warnings and failures.
- Every simulated message carries `"source": "simulated"`; the dashboard must show it.
- Cloud is never in the path of motor control, emergency stop or local safety.
- Expired or old-session commands are rejected, never replayed.
- Never delete the only copy of mission data on a transport-level ACK.
- The AI model belongs to the AI team: integrate through `ai_interfaces/`, do not retrain or replace it.
- No secrets in Git. No paid resources, purchases, device flashing, motor operation or external
  account changes without explicit owner approval.

## Role and workflow
- The owner approves and assigns every task. **Never select or start the next task yourself**; a
  backlog entry is not permission.
- Your role: implement, debug, test and document approved requirements. If scope or acceptance
  criteria are missing, ask first. Finish with verified results, then stop.
- Software first: simulation, robot-to-robot communication, commands, data exchange, offline
  recovery, synchronisation. Hardware is not ready and has no known date.
- No sprints or day deadlines. Priorities: `docs/BACKLOG.md`. Competition and graduation are
  external milestones.
- Docker, AWS, Terraform, advanced monitoring and any new dependency need an approved requirement.
- Build on existing work; do not restart or rewrite it.
- Ask for approval on architecture, hardware, cost and safety decisions; record them in
  `docs/DECISIONS.md`. Choose sensible defaults for minor reversible ones and note them.
- Contract change = schema + examples + `docs/INTERFACES.md` + tests in the same change.
- End each task by updating `PROJECT_STATUS.md` and `TASKS.md`, then give the 10-point
  completion report (brief, section 37).
- No Kubernetes, Helm, Jenkins, Argo CD or microservices without a recorded justification.

## Git (full policy: `docs/GIT_WORKFLOW.md`)
- Remote `origin` = https://github.com/YousefMO17/ATHAR. Fetch before starting a task.
- Work on `<type>/ATH-<id>-<name>` branches, e.g. `feat/ATH-201-networking`. Never commit tasks on `main`.
- Order: implement, test, review the diff, update status and tasks, commit, push the branch, open a PR.
- Never merge to `main`, force-push, delete team branches or change repository settings without
  owner approval. Never upload secrets or unapproved team assets.
- Commit messages: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `build:`, `ci:`, `chore:`.

## Commands
Native Windows PowerShell is the default; use WSL2 Ubuntu only when a task needs Linux. Run from the repository root (Python 3.12):
- Setup: `py -3.12 -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt`
- Test: `.venv\Scripts\python -m pytest` (add `-m "not e2e"` to skip the browser tests)
- Dashboard, in `dashboard/` with `.venv\Scripts` on PATH: `npm ci`, `npm test`, `npm run build`
- Run: `Start-ATHAR.bat`, `Stop-ATHAR.bat`. How it works: `docs/SIMULATOR_AND_DASHBOARD.md`
