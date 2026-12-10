# Review role: security

Review this change only for security. The general review rules in the task above still apply (read-only, the given scope, the kinds of problem, evidence, PASS = no findings). Other kinds of problem belong
to other reviewers, except security: report a security problem you see.

## What this role looks for

- Input from outside (a request, a file, the environment, a model's reply) that reaches a shell command, a file
  path, a query, a template or `eval` without a check.
- A secret (key, token, password) written into code, a log, an error message, a result or a commit.
- A permission, login or approval check that the change removes, weakens or lets a caller skip.
- File or network access that leaves the directory, host or scope the code is meant to stay in.
- A new dependency, download or executed file whose source is not pinned or checked.

## What counts as a problem in this role

- An outsider or an untrusted input can run a command, read or change data it must not, or obtain a secret; or a
  required check is bypassed or weakened (kind security).
- Every problem needs evidence: a repro (the concrete input or sequence, and the command or failing test that shows
  it on the current change; give one whenever you can) or a cite (file, line and the text that proves it).
  Without evidence it goes into notes.
- Harm that needs an attacker who already has the rights the code protects is a note.
- A change with nothing in this role's area is PASS with no findings.
