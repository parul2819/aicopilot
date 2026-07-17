---
description: Lint, commit, push, and (with confirmation) merge the current feature branch
---
Ship the current feature branch: `!git branch --show-current`.

Testing is handled separately by `/run-all-tests` — this command does
not run the test suite. Work through the steps below **in order**. Do
not skip ahead. If a step's outcome isn't explicitly covered by the
instructions below, STOP and report exactly what failed and why — never
silently skip a failed step and continue.

## 1. Formatting / lint check
Check whether a formatter/linter is actually configured for this project
before assuming one exists:

```
poetry show black 2>&1
poetry show ruff 2>&1
```

- If neither black nor ruff is a dependency, do NOT silently skip
  formatting/linting. Tell the user clearly: "No formatter/linter
  (black/ruff) found in this project." Ask if they want to install
  one now (recommend black + ruff as a good default pair) before
  proceeding.
  - If the user says yes, install it (`poetry add --group dev black
    ruff`), then run it as described below.
  - If the user says no / wants to skip for now, note in the final
    summary that formatting was skipped, and move on to step 2.

- If one is configured, run it (`poetry run black --check .` /
  `poetry run ruff check .`). If it reports fixable issues, apply the
  fix (`black .` / `ruff check --fix .`) and show what changed. If it
  reports issues it cannot auto-fix, STOP, show the issues, and do not
  proceed until they're resolved.

## 2. Generate a commit message
Run `git status` and `git diff` (staged + unstaged) to see everything
that changed on this branch since it diverged from `main`
(`git log main..HEAD --oneline` and `git diff main...HEAD` for the full
picture, not just the working tree). Draft a concise commit message
that explains *why*, not just *what*, following this repo's existing
commit style (`git log -5`). Stage the relevant files (never blind
`git add -A`) and commit. If there's nothing to commit (already clean),
say so and continue — that's not a failure.

## 3. Push the branch
```
git push -u origin <branch-name>
```
(use `-u` only if the branch has no upstream yet — check with
`git rev-parse --abbrev-ref --symbolic-full-name @{u}` first).

If the push fails for any reason (network, auth/permission, rejected
non-fast-forward, etc.), STOP, show the exact git error, and clearly
state that step 4 (PR creation) will not run. Do not retry silently and
do not force-push.

## 4. Create the pull request
First check whether a PR already exists for this branch:
```
gh pr view --json url,number,body 2>&1
```
- **If one exists**: don't create a duplicate. Tell the user a PR
  already exists (with its URL/number). Only update its description if
  the spec-derived summary (see below) has materially changed; otherwise
  leave it as-is.
- **If none exists**: create one with `gh pr create`, targeting `main`.

For the PR description, look for a spec file matching this feature under
`specs/` (e.g. `specs/<feature-name>.md`, where `<feature-name>` is the
branch name with any `feature/` prefix stripped). If found, pull the
`## Goal` and `## Success Criteria` sections verbatim into the PR body
under their own headings. If no matching spec file exists, say so in the
PR body instead of inventing one, and mention it to the user.

## 5. Check mergeability
```
gh pr view --json mergeable,mergeStateStatus
```
If it reports a conflict with `main`, STOP, tell the user plainly that
there's a merge conflict, and do not attempt to resolve it yourself —
that's the user's call. Do not proceed to step 6.

## 6. Ask before merging
If there's no conflict, STOP here regardless and explicitly ask the user
for permission to merge — something like: "The PR is ready and conflict-free.
Merge it into main now?" Do not merge automatically under any
circumstance.

- If the user gives a clear affirmative (e.g. "yes", "yes, merge") →
  proceed to step 7.
- If the user says anything else — declines, is ambiguous, doesn't
  answer clearly, or asks a question instead — do NOT merge. Leave the
  branch and PR open, and confirm back to the user that no merge
  happened.

## 7. Merge
Only after explicit confirmation from step 6:
```
gh pr merge --merge
```
(or whatever merge strategy this repo's other merged PRs used — check
`gh pr list --state merged --limit 5` if unsure). Report the result.

## 8. Offer to delete the local branch
After a successful merge, ask the user whether they want the local
feature branch deleted. Only run `git branch -d <branch-name>` (never
`-D`) if they say yes. If they decline or don't give a clear yes, leave
the branch as-is.
