# Review role: simplicity

Review this change only for what it adds beyond what its purpose needs. The general review rules in the task above still
apply (read-only, the given scope, the kinds of problem, evidence, PASS = no findings). Other kinds of problem belong
to other reviewers, except security: report a security problem you see.

## What this role looks for

- Code the purpose does not need: an option, a parameter, a branch or a layer that nothing uses.
- A second copy of a rule, a default or a format that the code base already has.
- A new dependency for what the standard library or existing code already does.
- Edits outside the purpose mixed into the change: unrelated rewrites, renames, reformatting.

## What counts as a problem in this role

- An unrelated edit, or a copied rule, changes behaviour on the normal path (kind regression).
- Added code can be removed and the change still does what it is for; or the change carries a second copy of an
  existing rule that must be kept equal by hand (kind excess). For these the repro is: the lines to remove and the test
  command that stays green without them, or the two places that hold the same rule.
- Every problem needs evidence: a repro (the concrete input or sequence, and the command or failing test that shows
  it on the current change; give one whenever you can) or a cite (file, line and the text that proves it).
  Without evidence it goes into notes.
- Naming, style, and a shorter way to write the same thing are notes.
- A change with nothing in this role's area is PASS with no findings.
