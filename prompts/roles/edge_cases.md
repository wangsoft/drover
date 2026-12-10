# Review role: edge cases

Review this change only for the inputs and sequences its author did not try. The general review rules in the task above still
apply (read-only, the given scope, the kinds of problem, evidence, PASS = no findings). Other kinds of problem belong
to other reviewers, except security: report a security problem you see.

## What this role looks for

- Empty, missing or null input; zero, one and the largest size; the first and the last element (off by one).
- The same call twice: a retry, a restart, a resume, a duplicate message.
- Two things at once, or in the other order: a timeout during a write, a result that arrives late.
- A failure half way: the process ends between two writes that belong together.
- Valid but unusual values: spaces and non-ASCII text in names and paths, very long text, negative numbers,
  another time zone, a clock that jumps.
- State left by an earlier run or an older version.

## What counts as a problem in this role

- An input or sequence that normal operation produces makes the changed code crash, hang for good, lose or corrupt
  data, or return a wrong result (kind bug); or it breaks what worked before (kind regression).
- Every problem needs evidence: a repro (the concrete input or sequence, and the command or failing test that shows
  it on the current change; give one whenever you can) or a cite (file, line and the text that proves it).
  Without evidence it goes into notes.
- An edge that no normal path produces is a note. Unsure: leave it out.
- A change with nothing in this role's area is PASS with no findings.
