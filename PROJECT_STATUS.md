# Project Status

**Updated:** 2026-12-14 · **Foundation complete** · **No implementation task assigned**
Mode of work: software first, task by task, assigned by the owner (D-17 to D-20).

| Area | Status | Evidence |
|---|---|---|
| Message contracts v1.0 | Software verified for shape; content Proposed | 36 contract tests passed |
| Decisions D-05 to D-20 | Accepted (owner); D-15 partly superseded by D-19 | `docs/DECISIONS.md` |
| Architecture, requirements, MVP, backlog | Proposed | `docs/` |
| Git and GitHub workflow | Configured | `docs/GIT_WORKFLOW.md` |
| CI (GitHub Actions) | Software verified | Windows and Ubuntu: 36 passed (pull request 3); broken test turned it red (pull request 4, closed) |
| SCTNet-S on Colab | Confirmed (reported by the AI team) | Artifacts not in the repository |
| Simulator, networking, sync, lifecycle, dashboard | Not started | — |
| Firmware, ROS 2, SLAM | Not started | — |
| Docker, AWS, Terraform, monitoring tools | Optional, not planned | D-19 |
| Hardware | Not ready; availability date unknown | `docs/HARDWARE_STATUS.md` |

## Unresolved
Mapping architecture and location (O-01), hardware configuration (O-02, O-03, O-04, O-07, O-09),
AI-team outputs (O-05), competition rules (O-06), subsystem owners (O-12), development broker (O-14).

## Handoff
- Wait for the owner to assign a task with acceptance criteria. Do not pick one from the backlog.
- `origin` is https://github.com/YousefMO17/ATHAR, **public** by owner decision. Follow
  `docs/GIT_WORKFLOW.md`.
