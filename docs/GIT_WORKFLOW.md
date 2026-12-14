# ATHAR — Git and GitHub Workflow

Set by the project owner on 2026-12-14 (decision D-16). Applies to every contributor and to every
Claude Code session.

Repository: <https://github.com/YousefMO17/ATHAR> · Remote: `origin` · Main branch: `main`

**The repository is public** (owner decision, 2026-12-14). Everything pushed, on any branch, is
visible to anyone and may be copied even if it is deleted later.

## Environment
Native Windows with PowerShell is the default. Use Ubuntu WSL2 only when a task needs Linux, such
as ROS 2 or Gazebo, and say so in the task.

## For every authorised task

A task is authorised only when the owner assigns it explicitly, with acceptance criteria (D-20).

1. **Fetch** before changing anything, and start from an up-to-date `main`.
2. **Branch:** `<type>/ATH-<id>-<short-name>`, for example `feat/ATH-201-networking`.
3. **Implement** only the assigned task.
4. **Test:** run the relevant tests. Do not push failing work as if it were finished.
5. **Review the diff**, including what is staged, for mistakes, secrets and unrelated changes.
6. **Update** `PROJECT_STATUS.md` and `TASKS.md` in the same branch.
7. **Commit** in meaningful steps.
8. **Push the task branch** after verification.
9. **Open a pull request** where appropriate: what changed, test evidence, limitations.
10. **Report verified results and stop.** Merging to `main`, and starting another task, each need
    owner approval.

```powershell
git fetch origin
git switch main
git pull --ff-only
git switch -c feat/ATH-201-networking
# implement, then:
.venv\Scripts\python -m pytest
git diff
git add <files>
git diff --staged
git commit
git push -u origin feat/ATH-201-networking
```

Only the first push of the P0 foundation goes directly to `main`, and only with owner approval.

## Commit messages
`<type>: <imperative summary>`, then a body when the reason is not obvious.
Types: `feat`, `fix`, `docs`, `test`, `refactor`, `build`, `ci`, `chore`.

## Never, without explicit owner approval
- Merge into `main`, or push to it directly.
- Force-push any shared branch, or rewrite pushed history.
- Delete a branch that contains team work.
- Change repository visibility, collaborators or security settings.
- Upload another team member's assets, such as datasets, weights or CAD.

## Never at all
- Commit secrets: passwords, tokens, private keys, certificates, `.env`, Terraform state.
- Put a token in a remote URL, a file or a chat message. Sign in with `gh auth login` in the browser.

If a secret is ever committed: **revoke it first**, then tell the owner. Deleting the file does
not remove it from history.

## Large files
Datasets, model weights, recordings and generated data stay outside Git. Ask before adding any
single file over 10 MB. Check the size of what is staged, because `.gitignore` is only a safety net.
