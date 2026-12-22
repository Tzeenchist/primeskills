---
name: prose
description: Use to draft articles from facts or strip machine tells from text before publication
budget: 650
role: write
refs:
  - path: ref/tells.md
    when: running the mechanical pass, or the text is in Russian
  - path: ref/keep.md
    when: before cutting anything, and whenever a count sits over a threshold
---

# Prose

## Trigger
Draft public text from a brief or edit an existing article, email, README,
landing page or pull request description. Exclude chats, commit messages
and code comments.

## Invariants
- Stop and explain if authorship is being attested, including applications,
  coursework and reviews judged as someone's own. Never disguise authorship.
- Frequencies are editorial heuristics. Never certify a text as human.
- Edit locally. Preserve the author's voice, argument, uncertainty and rhythm.
  Draft from scratch only when asked. Never invent experience, a quotation,
  a measurement, or an anecdote to sound personal.
- One instance is never a frequency problem. Keep the strongest example
  even in a run of repeats.
- Use keyboard punctuation by default, print typography on request.
  Formatting is independent of language-specific frequency rules.
- What you cannot check by reading, do not claim. The mechanical pass finds
  patterns; whether the text sounds like a person is a judgement, and you say
  which of the two produced each edit.

## Procedure
1. Read the entire source. Choose edit for an existing text, draft for
   supplied facts and a request to write. Ask for any essential missing fact
   → **verify:** name the reader, purpose, source and mode
2. Read `ref/keep.md` and the matching language in `ref/tells.md`
   → **verify:** name the language, formatting mode and protected spans
3. In draft mode, lead with the event, decision or reader's next action.
   Use the chosen punctuation from the first line. Follow the supplied
   voice sample if present. End where the information ends. Keep this
   first draft for comparison → **verify:** trace every claim to the brief
4. Run `bin/prose.py` as described in `ref/tells.md`. Count contextual
   patterns separately by reading. Exclude quotations, titles, examples
   and code from both hits and word totals → **verify:** report counts
   and rates per thousand eligible words
5. Review repeats above their threshold, sparing what `ref/keep.md` protects
   → **verify:** each frequency cut has a count and a reason
6. Follow the meaning checks in `ref/tells.md` independently of frequency.
   Compare claims with evidence, introductions with conclusions, adjacent
   paragraphs with each other. Preserve functional repetition
   → **verify:** quote each suspect passage and state what its removal costs
7. Read aloud against the source. Compare names, numbers, dates,
   citations, conditions, certainty and causal links
   → **verify:** no unsupported additions or lost qualifications
8. Review the proposed `text`, then run the same command with `--check`
   on the final text including all editorial changes. Compare the original
   and final `before` counts. Each `after` covers formatting alone.
   Exit 1 means pending changes or unresolved symbols. Inspect them,
   preserve meaningful exceptions with `--keep`, and repeat. For exit 2
   correct the arguments or UTF-8 input. If unavailable, report the check
   as unverified → **verify:** exit 0, unchanged text,
   no pending symbols, and a reason for each exception

## Stop conditions
- The text is not yours and the author has not asked for edits: report the
  counts and hand them over.
- Cutting a pattern would change the meaning: stop, report, let the author
  choose. A tell that carries an argument is no longer only a tell.
- If an edit needs a complete rewrite, explain why and ask first.

## Output
Give the publishable text first. Keep the report separate, with counts
before and after, changes, and deliberate exceptions with reasons.

## References
`ref/tells.md` — the patterns, per language, with the counts that matter.
`ref/keep.md` — what a count must not be read as, and what to leave alone.
