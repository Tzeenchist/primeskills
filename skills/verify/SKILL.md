---
name: verify
description: Use before claiming tests pass or work is done, and before any commit or PR
budget: 690
role: write
refs:
  - path: ref/harness.md
    when: tests touch a database, an external service, or spawn processes
  - path: ref/mutator.md
    when: a mutation tool is installed for step 7
---

# Verify

## Trigger
Before any claim of done, fixed, working or passing, before committing or
pushing, and before handing work to another agent.

## Invariants
- A PASS requires exit zero and the tool's own success signal (G4).
- Never edit a test, fixture, or threshold to turn a build green. If a test
  looks wrong, say so and stop. Changing a test because the requirement changed
  is different work, not an exception to this: name the requirement, change the
  test deliberately, and never in the same step as making it pass.
- The cycle closes only when the new test passes and the suite covering the
  change passes, gaps named.
- A change to the tested state voids the proof.

## Procedure
1. Before executing someone else's change, resolve the review through `vet`.
   Respect blocking findings. Without a current verdict for that diff, use a
   sandbox or obtain the user's trust → **verify:** the trust boundary is named
2. Resolve the target the run will act on — database, schema, directory — and
   print it → **verify:** it is the isolated one, not the working store (G8)
3. Decide coverage. Require the full suite for named risks or a
   repository/release gate → **verify:** the commands cover the claim
4. Read `primeskills-run check verify`. Reuse a current PASS covering the claim
   under the required conditions, with no known later FAIL. Run only checks
   still missing proof. For fresh runs, run affected checks first if needed.
   If the journal is unreadable, stop and report the error
   → **verify:** cite the matching record or the new run
5. Read the exit code and success signal → **verify:** both show PASS, any
   reported counts match, and the tested inputs stayed unchanged
6. For a bug fix, pair the run with the red evidence `build` recorded
   → **verify:** the recorded failure and this pass describe the same test.
   With no record, prove it in a throwaway worktree — never by reverting the
   live tree, which can eat work that is not yours
7. When a change adds a condition, reuse recorded mutation evidence for this
   change or mutate it once in a throwaway worktree
   with the uncommitted change, never the live tree — swap `and`/`or`, shift a
   boundary (`>`→`>=`) or drop a negation — and run affected tests against the
   step-2 target. Any new test: would it still pass if every function it
   reaches returned nothing and changed nothing? Then it checks nothing the
   code's user sees → **verify:** an assertion fails; a green mutant names the
   missing test or why it is equivalent; a build or import error kills
   nothing; no new test passes against empty functions
8. Account for all required coverage → **verify:** cite each run and any gaps
9. Kill spawned processes, remove temp artifacts → **verify:** none left behind

## Stop conditions
- Tempted to adjust the test instead of the code: stop. That impulse is the
  finding.
- No recorded red run and no worktree to prove one: the regression is unproven.
  Say that rather than calling the fix verified.
- Three runs, three failures, same error: restore a required snapshot; otherwise
  state the tree's condition, then report and ask (G12).

## Output
`PASS` or `FAIL`, command, conditions, exit code, counts, and failing test names.
For a fresh PASS, `primeskills-run note verify "<command>: <coverage>, <conditions>, <signal>, exit 0"`.
For a failed check on unchanged inputs, record `primeskills-run note verify-fail "<command>: <reason>"`.
For reused evidence, cite the original record.

## References
`ref/harness.md` for isolation, seeds, and teardown when the run touches shared
state. `ref/mutator.md` before letting a tool do step 7.
