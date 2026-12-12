# What stopped a real trial (2026-12-12)

The first quick run (`../quick-run/first/`): exit 0, cost and tokens recorded, both trials stopped
after 8 messages. One trial was then repeated outside the repository, closing the gaps as they
appeared (claude-sonnet-5-5, subscription):

| trial | closed before it | stopped at | cost |
|---|---|---|---|
| proto | permissions, origin | `h commit`: "Author identity unknown" | $1.60 |
| proto2 | + git identity | `h gate g0b`: IndexError, gate.py:91 | $1.13 |
| proto3 | + `area_always = ["."]` in place of `test_dirs = ["."]` | nothing: `in_review`, human completed, hidden tests 6/6 (reward 1) | $2.67 |

1. Permissions: `harness.toml` has no `[permissions]`, so `h render` allows only `h`; `git switch`
   is refused.
2. No `origin`: /ticket-load and /ticket-close fetch and push. A bare repository in the container
   closes it.
3. No git identity: the trial gave it only to its own commits (`git -c`), not to the agent's.
4. Harness defect, v1.0 and HEAD: `Path.glob(".")` raises IndexError on Python 3.12
   (`template/.harness/bin/commands/gates/gate.py`, `area_dirs`). `[gates] area_always` avoids it.

The prototype's allow list had no raw commit entry; the loop commits through `h commit`.
proto3's hidden tests were run by hand on the container's final `/app`, with no network.
