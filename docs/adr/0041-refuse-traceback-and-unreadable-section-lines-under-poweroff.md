# ADR 0041: Refuse %traceback and Unreadable Section Lines Under Power-Off

## Status

Accepted. Extends the refusal rule of
[ADR 0039](0039-end-failed-kickstart-installs-in-poweroff-on-request.md). The rest of that
decision stands.

## Context

ADR 0039 refuses an operator Kickstart line whose first word is `%onerror`, `%include` or
`%ksappend` when `failure_poweroff` is set, so the fixed `%onerror` block is the only failure
hook. Two forms stayed accepted (issue #186):

- `%traceback`, which pykickstart (3.69) still registers as a script section like `%onerror`.
  An operator script there is a second hook beside the fixed one. The order in which Anaconda
  runs `%traceback` and `%onerror` scripts was not verified, and this decision does not rely on it.
- A line starting with `%` that `shlex` cannot tokenize, such as an unbalanced quote. ADR 0039
  accepted it as a syntax error before any hook runs, but the helper then reports no first word,
  so `%onerror "x` passes the build while the installer's parse of the whole file fails and
  nothing powers off.

## Decision

With `failure_poweroff` set, `load_manifest_bytes` also refuses an operator Kickstart that has:

- a line whose first word is `%traceback`, read exactly as ADR 0039 reads `%onerror` (quoted,
  escaped and commented spellings match; so does a match inside a script body or here-document);
- a line whose stripped text starts with `%` and cannot be tokenized.

Each error names the field and rule, never the file's text. `# %traceback`, `%tracebacks`,
`%traceback-x`, `%TraceBack`, `echo %traceback` and an unbalanced quote on a line that does not
start with `%` are not matches. Without the opt-in nothing changes. Kickstart sections other than
these are not refused.

## Consequences

- A here-document or script-body line that starts with `%` and has an unbalanced quote, such as
  `%it's`, is refused. ADR 0039 already accepts that refusing costs less than parsing shell.
- `%"onerror`, accepted as a near miss by ADR 0039, is now refused.

## Considered & rejected

- **Fall back to the unquoted first token of an unreadable line.** judgment: fit; the line is a
  syntax error to the installer whatever its first word, and a guess at one adds a rule that
  reads shell-like text the build does not parse.
