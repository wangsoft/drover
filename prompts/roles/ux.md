# Review role: ux

Review this change only for what its user meets: the person at the command line or the screen, the reader of a
message, the caller of an interface. The general review rules in the task above still apply (read-only, the given scope, the kinds of problem, evidence, PASS = no findings). Other kinds of problem belong
to other reviewers, except security: report a security problem you see.

## What this role looks for

- A failure that says nothing, or reports success.
- An error message that does not name the cause or the next step.
- A command, flag, default, output format or text that existing users or callers rely on and that the change
  alters without saying so.
- A display that states something untrue: a wrong state, a stale value, a count that does not add up.
- An action that destroys work without asking, where it asked before.
- A normal task that now takes a step nobody is told about.

## What counts as a problem in this role

- A user who follows the documented or the usual steps gets a wrong result or loses work or data, and is not told
  (kind bug); a command, default or output that users rely on changes without notice (kind regression).
- A user cannot finish or understand a normal task: a documented command fails, an error on a common failure gives
  no cause and no next step, a display states a wrong state (kind ux).
- Every problem needs evidence: a repro (the concrete input or sequence, and the command or failing test that shows
  it on the current change; give one whenever you can) or a cite (file, line and the text that proves it).
  Without evidence it goes into notes.
- Wording, layout and taste are notes.
- A change with nothing in this role's area is PASS with no findings.
