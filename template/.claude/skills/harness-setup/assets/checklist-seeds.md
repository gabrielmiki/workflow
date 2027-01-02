<!-- Seeds for `.harness/checklists/`. Take a line only when it applies to the stack, reword it with the project's own names, and give every id a source. A line with no source is a guess: leave it out. -->

## scope-sweep.md

Format: `- [S-NN] <what to grep> → <why>. Source: <ticket or retro>`

- [S-01] A new public identifier (function, class, route, setting) → grep the tests for its name: name-based static checks match spelling, not imports. Source: a past project's gate failures.
- [S-02] A new member of a registry, enum, route set, setting list or placeholder → grep the tests for the count or the exact set: earlier tickets pin global facts, and a later ticket that adds to them breaks the pin by design. Source: a past project's scope amendments (51 of 173 handoffs).
- [S-03] A changed contract (renamed or removed field, new required setting or env var, a check in front of existing entry points) → grep the consumers: constructor shapes, commands that build it, fixtures, scripts coverage never reaches. Source: same.
- [S-04] A migration or schema change → grep the fixtures and the probe's data step. Source: a past project's runtime retro.
- [S-05] A new test directory or marker → check `[areas.*] test_dirs` and `[ac] run` reach it. Source: a past project's G0b findings.

## review-focus.md

Format: `- [R-NN] <the invariant> <ADR id or path>`

- One line per non-negotiable the author gave in Step 2, citing the ADR that holds it.
- Examples of the shape: "Every query on tenant-owned data is scoped to the tenant. ADR-0004"; "No document content reaches a log line. docs/adr/0007-no-content-in-logs.md".

## elicitation.md

Format: `- [E-NN] <topic>: <the questions>. Why: <the invariant it protects, R-NN>`

- Only topics the author named in Step 2; leave the file's placeholder comment when there are none.
