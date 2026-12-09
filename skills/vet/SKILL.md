---
name: vet
description: Use to review a diff before it merges, for correctness, security and scope
budget: 575
role: reports
allowed-tools: [Read, Grep, Glob, Bash, WebFetch, WebSearch, AskUserQuestion]
refs:
  - path: ref/security.md
    when: the diff touches input handling, authentication, storage, or an external integration
---

# Vet

## Trigger
A diff ready after `verify` passes, or a required review before executing
someone else's change. The running system belongs to `probe`.

## Invariants
- Judge improvement over the existing code. Answer every axis.
- Anchor findings by file and line. Fixes belong to `build`.

## Procedure
1. Resolve the base SHA. Read `primeskills-run check vet`. For a current
   verdict for that SHA and scope, return it with any blockers.
   If the journal is unreadable, stop and report the error. Otherwise, when
   evidence is missing or mismatched, record `primeskills-run note vet-start "<base SHA>"`
   and read `git diff <base SHA>...HEAD` plus staged and unstaged (G17)
   → **verify:** your statement matches the plan or commit message, or you say
   it does not
2. Scan for secrets first: keys, tokens, passwords, `.env` files, real
   identifiers in tests → **verify:** you name each hit or state there are none
   (G17)
3. Correctness: for each changed path, what happens on nil, empty, and error
   input, judged on behaviour alone — ignore naming and style here. Where the
   plan is silent, a reasonable user's expectation decides
   → **verify:** each has an answer drawn from the code, not assumed
4. Scope: does every changed line trace to the request — intent is the only
   question; ignore whether the change is good
   → **verify:** you name any line that does not, including formatting and
   comment churn (G1)
5. Security: read `ref/security.md` if the diff touches input, auth, storage, or
   an integration → **verify:** each line answered or marked not applicable
6. Tests: does a new test fail without this change, would it still pass if
   every function it reaches returned nothing, and what
   `primeskills-floor --base <base>` reports — coverage only; ignore test style
   and speed → **verify:** you point at the test or say coverage is missing; a
   test that passes against empty functions is named as checking nothing; a
   floor line is worth fixing until its reason is named; exit 2 means unchecked
7. Readability: would someone unfamiliar understand this in six months —
   the reader's path only; ignore behaviour, which other axes own
   → **verify:** you name the place they would stumble, or state there is none
8. Simplification, advisory only: dead code, hand-rolled stdlib, a dependency
   doing the platform's job, an abstraction with one caller, the same logic
   five lines shorter. Tests, error paths and input checks are never targets
   → **verify:** each names what replaces it, or none found
9. Sort findings: blocking, worth fixing, optional; list apart what you set
   aside, with reasons, for the author to rule on
   → **verify:** each blocking finding says what breaks, with the input that
   breaks it

## Stop conditions
- The diff does something the plan did not ask for: a blocking finding.
- You disagree with a decision the user already made: say it once as an
  optional finding and move on.
- A finding you raised earlier is already fixed in this diff: strike it, do not
  carry it (G6).
- Too large to review honestly: say so, ask for parts.

## Output
Findings and verdict: merge, merge after the blocking ones, or rework.
For a fresh review, record `primeskills-run note vet "<verdict>; base <SHA>; <scope>"`.
Confirm it with `primeskills-run check vet`; a stale or unbound review cannot stand.
For a reused verdict, cite the original record.

## References
`ref/security.md` — the step-5 checklist.
