# Project Status

**Updated:** 2026-12-14 · **Phase:** P0 complete, awaiting owner review · **P1 not started**

| Area | Status | Evidence |
|---|---|---|
| Message contracts v1.0 | Software verified for shape; content Proposed | 36 contract tests passed |
| Architecture, requirements, decisions, MVP, plan | Proposed | `docs/` |
| Git and GitHub workflow | Configured | `docs/GIT_WORKFLOW.md` |
| SCTNet-S on Colab | Confirmed (reported by the AI team) | Artifacts not in the repository |
| Simulator, networking, sync, lifecycle, dashboard | Not started | — |
| Firmware, ROS 2, SLAM, AWS | Not started | — |
| Hardware | Nothing selected or bought, as far as recorded | `docs/HARDWARE_STATUS.md` |

## Blocked, waiting for people
1. Competition name and rulebook (O-06).
2. Five hardware inputs: budget, mass, obstacle height, passage width, mission time (O-02).
3. AI-team sample outputs, class map and export format (O-05).
4. Names of the backend and dashboard owners (O-12).

## Handoff
- Start at `TASKS.md`. Approve or change decisions D-05 to D-15 before P1.
- Docker Desktop is installed but its engine was off, so Docker is untested. P2 needs it.
- `origin` is https://github.com/YousefMO17/ATHAR. The foundation commit is local; the first push
  to `main` waits for owner approval. Follow `docs/GIT_WORKFLOW.md`.
