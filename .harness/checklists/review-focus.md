# Review focus — invariants every reviewer must check

<!-- One line per invariant, each pointing to its ADR. Example:
- [R-01] Every query on tenant-owned data is scoped to the tenant. ADR-0004
-->
- [R-01] A module imports only from its own layer's next one down (Entry → Commands → Core). ADR-0005
- [R-02] Nothing from private/, and nothing naming the project the harness was distilled from. README
- [R-03] The guard never gets weaker silently: a change to Tier B, the scope rules or a hook says so in its PR.
