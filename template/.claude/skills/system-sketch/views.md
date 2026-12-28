# Views

What each view holds, how to draw it in Mermaid, what to ask, and when it is done.
Every view is a Mermaid `flowchart LR`, so the review board can turn it into an editable whiteboard.
IDs are shared across views: a person or system keeps the ID the context view gave it.

## Context (01-context)

Shows the system as one box, the people around it, and the outside systems and files it exchanges data with.

Draw:
- `S["<system>"]`, inside `subgraph <id>["<where it runs>"]` only when a vision item is about location.
- People who use it: `A1(["A1 <role>"])`.
- People who matter but never use it: `X1(["X1 <role>"])`, joined by a dotted arrow.
- Outside systems: `E1[("E1 <name>")]`; files and data sets: `E2[/"E2 <name>"/]`.
- Every arrow carries a label saying what crosses and in which direction (`read only`, `download only`).

Ask about:
- who uses the system directly, and who only receives its results;
- what each outside system gives or receives, and what must never cross (from the vision's P, NG and C);
- what happens when each outside system is unavailable.

Done when every vision user is an A or an X, every outside system named in the vision or the answers is an E, every arrow is labelled, and every E has an "if unavailable" line in its role.

## Use cases (02-use-cases)

Shows what each person does with the system, in the style of *Documenting Software Architectures* Figures 8.2 and 8.3: a UML use case diagram as an overview, and a textual description per use case, where most of the effort goes.
One use case per goal a person reaches through the system; all interactions are between actors and the system, none inside it.

Draw: no Mermaid. Fill the board's `usecaseDiagram` (format in [`assets/usecase.js`](assets/usecase.js)), which draws a grey system boundary, oval use cases, stick-figure actors and a key:
- primary actors (who start a use case) on the left, secondary actors (who take part) on the right, with the context view's IDs; files are never actors, other systems can be;
- `links` for associations, `relations` for «include» and «extend», `generalizations` between actors.

Write one description per use case, as a card with these lines: Description (one sentence), Primary actors, Secondary actors, Flow of events (prose: how it starts, what happens, how it ends), Exceptional flow of events (each failure and what the actor sees), Postconditions (when they matter), Traces (vision items, context IDs).

Ask about:
- goals each actor has that no use case covers;
- use cases to split (two goals) or merge (one goal, two names);
- what can go wrong in each, and what the actor sees then.

Done when every A has at least one use case, every vision success item (S) is served by at least one use case, and every use case has a description.
On approval, write the diagram to `02-use-cases.svg` with `node -e` and `renderUseCaseSvg` (see `usecase.js`), and link it from the view file.

## Runtime (03-runtime)

Shows the 3-7 main parts of the running system and the data that moves between them.
Parts are named by responsibility ("Rule engine"), never by technology ("Python module"); technology choices go to Open for the PRD.

Draw:
- Parts: `R1["R1 <responsibility>"]`; data stores: `R4[("R4 <what it holds>")]`.
- The outside systems and actors from the context view at the edges, with the same IDs.
- Every arrow carries a label naming the data that moves.

Each element's role names the use cases it serves and any sensitive data it holds.

Ask about:
- responsibilities to split or merge;
- where sensitive data sits, and which parts may see it;
- what must keep working when an outside system is down.

Done when every use case is handled by at least one part, every E from the context view connects to a part, and every part has between one and three responsibilities.

## Deployment (04-deployment)

Only when a vision item is about location, devices, network, offline use, or where data may live.
Shows where each runtime part runs.

Draw:
- Nodes as nested subgraphs: `subgraph N1["N1 <machine or place>"]`.
- The runtime parts inside the node they run on, with the same R IDs.
- Labelled arrows for what crosses between nodes, and over which kind of link.

Ask about:
- where each part runs, and whether that holds offline;
- which data crosses a node boundary, against the vision's constraints.

Done when every R sits in exactly one node, and every arrow that crosses a node is labelled.

## Quality (05-quality)

No diagram: leave the board's Mermaid slot empty.
One card per quality scenario, with these lines: Source (who or what), Stimulus (what happens), Environment (normal, peak, offline...), Response (what the system does), Measure (a number with a unit), Traces (vision S or C, and the R or UC it touches).

Draft scenarios from the vision's success items and constraints, and from the runtime view's sensitive data and outside systems.
A measure the vision already states is used as it is.
Any other measure needs evidence before it is asked: research what is viable (see Research in SKILL.md), then ask it with 2-4 candidate values, each with what it makes easier and what it makes harder, and a recommendation that cites the findings.

Ask about:
- the measure of each scenario;
- quality concerns no scenario covers (speed, availability, privacy, accessibility, recovery).

Done when every vision success item and every measurable constraint has a scenario, and every scenario has a measure.
