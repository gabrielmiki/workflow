# Views

What each architecture item holds, how to draw it in Mermaid, what to ask, and when it is done.
Behavior items use [`assets/behavior-template.md`](assets/behavior-template.md); views use [`assets/view-template.md`](assets/view-template.md); module files use [`assets/module-template.md`](assets/module-template.md).
IDs from earlier documents keep their meaning: a sketch actor (A1), outside system (E1), runtime part (R1) or node (N1) is cited by that id.

Every diagram has a key that says what its boxes, lines and arrows mean, and whether it shows every element in its scope; an omission is marked with `...` and explained in the key.
Each element's duties are written in its responsibility, never left to its name.

## Sequences (behavior/SEQ-NN-<slug>.md)

One file per driver use case, or per risky interaction, holding its sequences from global to granular.

Draw a Mermaid `sequenceDiagram` per level:
- system level: `actor A1`, the system as `participant S`, outside systems as `participant E1`; the normal flow, then each exceptional flow of the use case in an `alt` or `opt` block;
- grey box: the same flow with the sketch's runtime parts (R) as participants, later the C&C components (CMP) once they exist;
- granular: one failure, retry, timeout or ordering case per diagram, named in its title.

Every message is labelled with what it carries, in glossary terms; a reply arrow is drawn whenever the sender waits for it.

Ask about:
- who starts each flow and what ends it;
- what each participant must know to send its message, and what it must never see (from the PRD's data and compliance sections);
- what the user sees when each outside system fails, times out, or answers twice.

Done when every exceptional flow of the use case is drawn, every message is labelled, and every participant is an A, E, R or CMP id.

## State machines (behavior/ST-NN-<slug>.md)

One file per entity with a lifecycle, or per part whose legal actions depend on its state.

Draw a Mermaid `stateDiagram-v2`:
- states named in glossary terms, with `[*]` for the start and every end;
- transitions labelled `event [guard] / effect`, with the event named as in the sequences;
- a note on every state that holds sensitive data or waits on an outside system.

List, under the diagram, each event and the SEQ messages that trigger it.

Ask about:
- events that are legal in a state the diagram forbids, and the reverse;
- what happens to an entity stuck in a waiting state (timeouts, manual release);
- which transitions must leave a record (audit, history).

Done when every event appears in at least one sequence, every sequence message that changes the entity is an event here, and every state can reach an end or is marked as final.

## Prototypes (prototypes.md)

One `## PT-NN <title>` section per prototype, written by [`prototype.md`](prototype.md): the question, the SEQ and ST ids it tests, the FR ids it serves, the verdict, the walkthroughs as Given/When/Then lines, what changed in which file, and where the prototype file is kept.

## C&C view (views/cc.md)

Shows the running system's components, the connectors between them, and the outside systems at the edge.
Components refine the sketch's runtime parts: each one cites the R it comes from, and an R split in two keeps its id in both rows.

Draw a Mermaid `flowchart LR`:
- components: `CMP1["CMP1 <responsibility>"]`; data stores: `CMP4[("CMP4 <what it holds>")]`;
- connectors as labelled edges: `CMP1 -- "CON1 <protocol or call style>: <what crosses>" --> CMP2`;
- outside systems and actors at the edges with their sketch ids.

The element catalog gives each component its responsibility (one to three), the data it owns and its sensitivity, and its state machines; each connector its style (call, event, file, stream), direction, delivery guarantee, and the failure the caller sees.
The behavior of the whole points to the SEQ files.

Ask about:
- which components run in the same process, and which talk over a network;
- each connector's style and guarantee, with trade-offs;
- where sensitive data crosses a connector.

Done when every SEQ participant is a component or an outside system, every SEQ message travels on a connector, and every component has a responsibility.

## Module view (views/modules.md and modules/MOD-NN-<slug>.md)

Shows how the code is divided into modules, which module uses which, and the data model.
Module names and interfaces follow `codebase-design`: deep modules with small interfaces, a seam only where something varies across it.

Draw, in `views/modules.md`:
- a Mermaid `flowchart TB` of modules `MOD1["MOD1 <responsibility>"]`, with an arrow for each **uses** relation;
- under it, the uses table (`Module | May use | Must not use`): this is the dependency map the architecture reviewer checks diffs against;
- a Mermaid `erDiagram` of the data model when the PRD stores data, with the module that owns each entity.

Write one `modules/MOD-NN-<slug>.md` per module: responsibility, owned data, the components it implements, its interfaces (`IF-NN`: operation, inputs, outputs, errors, and whether it is the test surface, an adapter to an outside system, or internal), the interfaces it requires, its dependency category (in-process, local stand-in, owned remote, true external), its Tests block (test surface and seams), its ST ids, its code and test paths, its ADRs, and the requirements it serves.
Every module has a test surface (see SKILL.md step 5), a screen module included: its test surface is the function that turns state into what the user sees.
Its seams are the interfaces where a test swaps in a fake adapter, only for an owned remote or true external dependency; an in-process or local stand-in module has "none".

Ask about:
- modules that fail the deletion test (a pass-through) or hold two unrelated responsibilities;
- which interface each acceptance test will drive (the test surface), and where its seams are (the only places tests may swap in a fake adapter);
- uses that point the wrong way, or cycles.

Done when every component maps to at least one module, every module has a test surface and its seams listed (or "none"), every outside system has an adapter interface behind a seam, and the uses table has no cycle.

## Allocation view (views/allocation.md)

Shows where the software lives: on which nodes it runs, in which folders its code sits, and which harness area builds it.

Draw:
- deployment: a Mermaid `flowchart LR` with nodes as subgraphs (`subgraph N1["N1 <machine or place>"]`, sketch ids kept), components inside the node they run on, and labelled links between nodes;
- implementation: a table `Module | Code path glob | Test path glob`, one row per module, no two globs overlapping;
- work assignment: a table `Area | Modules | Loop (tdd or verify-only)`, matching `[areas.*]` in `.harness/config.toml` or proposing new ones;
- the run and probe: how the system starts locally and what a probe reads to observe each prototype's "observes" lines, as proposed `[runtime]` lines.

Ask about:
- where each component runs, against the vision's constraints on location and data;
- the folder layout, against the code tree that already exists;
- how an agent can observe the running system without reading its internals.

Done when every component sits in one node, every module has one code glob and one area, and the probe can observe at least one outcome per driver use case.

## Mapping (mapping.md)

No diagram and no board of its own: the cross-check board reviews it.
Two tables:
- `Component | Modules | Node`;
- `Requirement | Elements | ADRs | SEQ or PT`, one row per FR, NFR, UC and QS, with "architect's choice" for a module that serves no requirement directly.

Done when every requirement has a row with at least one element.
