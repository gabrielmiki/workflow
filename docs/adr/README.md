# docs/adr/: decisions about this workbench

Architecture decisions about the harness's own code, as built in this repo. Not installed: the
template ships its own `template/docs/adr/` for the target project. `0000-harness.md` is that
shipped ADR, added when this repo installed the harness on itself (#93): it records why the
loop that changes this repo is shaped as it is.

ADRs are foundation files here too: write tools are denied on them while a ticket is armed, and
they change only through a reviewed PR.

Write one only when the decision is hard to reverse, surprising without context, and a real
trade-off. Format: `NNNN-short-title.md` with context, decision, alternatives, consequences.
A commit that carries one out says "see ADR-NNNN". `template/.harness/bin/README.md` describes
the modules as they are now; the ADRs say why they are that way.
