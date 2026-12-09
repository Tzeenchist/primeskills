---
name: build
description: Use when implementing a feature or fixing a bug, before writing implementation code
budget: 782
role: write
---

# Build

## Trigger
An approved plan with acceptance criteria, or a change small enough that the
planning gate does not apply (G2). Not for exploration — that is `brief`.

## Invariants
- Write the failing test first for executable behaviour. Documentation,
  declarative config and generated files take the cheapest deterministic proof
  instead — say which and why.
- A test after the code pins behaviour (lawful for inherited code), not what
  was asked.
- Red, green, refactor are three phases. Never blur them: no cleanup while
  making it pass, no new behaviour while refactoring.
- Every changed line traces to the request (P3).
- A task is done when its acceptance criteria are met *and* the standing bar is
  met. They are different questions and you need both.

## Procedure
1. Preflight: read the repository's own agent instructions, note the branch,
   what is already dirty and whose it is, and find the project's real commands
   → **verify:** you can name the test command and you have not claimed
   someone else's uncommitted work
2. Before executing someone else's change, resolve the review through `vet`.
   Respect blocking findings. Without a current verdict for that diff, use a
   sandbox or obtain the user's trust → **verify:** the trust boundary is named
3. Resolve what the suite will touch before running it — database, cache,
   directories — and print each one (G8) → **verify:** every named target is a
   test target you can point at, not a working or dev store
4. Run the narrowest relevant baseline once before touching anything; broaden
   only when the change, named risk, or repository gate requires it → **verify:**
   you know which relevant failures were already there
5. Restate the task as a verifiable goal → **verify:** it names a command or an
   observation that will settle it
6. Cut it into steps a single commit can carry → **verify:** each step has its
   own check, and no step needs a later one to be meaningful
7. Before a risky step — migration, bulk edit, refactor — take a snapshot that
   covers untracked files too, and a dump for data (G11). A bulk edit of more
   identical units than you can check by eye — about ten — goes through a
   script: do the first unit by hand, and the script's output on it must match
   yours; fewer go by hand → **verify:** you restored the snapshot somewhere
   disposable and saw your newest file come back; a script's output matched
   the hand-made unit
8. **Red.** Write the test that fails for the right reason → **verify:** run it,
   record the failure message verbatim — that record is the red half of the
   proof and `verify` will read it rather than re-deriving it
9. **Green.** Write the least code that passes. If the step fails, record it —
   `primeskills-run fail "<problem>"` — before trying again, so the breaker
   counts here too and not only inside `cycle` → **verify:** `verify` reports
   PASS, or the attempt is on the counter
10. **Refactor.** Clean only what you just wrote → **verify:** tests still PASS,
   and the diff contains no unrelated change
11. Every 2–3 steps, commit atomically **where the commit rung is open**:
   `primeskills-run may commit` first, and if it refuses, ask instead of
   committing. Stage intentional files only, never `git add -A` → **verify:**
   the rung was checked, and `git diff --staged` shows exactly what you meant
   to include (G14)
12. Repeat from 8 until the acceptance criteria are met → **verify:** re-read
   them line by line and mark each one

## Stop conditions
- The test will not go red for the right reason: the test is wrong, or the
  behaviour already exists. Find out which before writing code.
- The plan turns out to be wrong mid-way: stop and say so. Do not quietly
  build something else (P8).
- A step needs an abstraction "for later": that is the moment to cut, not to
  generalise (P2).
- Three failed attempts at the same step, counted on the shared counter (G12):
  stop building. Handing to `debug` is allowed and improvising is not — `debug`
  starts by reproducing and stating a hypothesis, which is the opposite of a
  fourth attempt. If `debug` also runs out, that is the breaker (G12) and the
  answer is the user, not a fifth idea.

## Output
The diff, the new tests, the recorded red run, the commits made, the attempt
count, and the acceptance criteria with each marked met or not.

## References
`verify` closes every step. `debug` takes over on a failure you cannot explain.
