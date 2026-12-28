---
name: project-vision
description: Build or revise a project or feature VISION.md by grilling the author, researching what their answers depend on, and stress-testing the draft with hypotheticals.
disable-model-invocation: true
---

# /project-vision

Produce a VISION.md the author approves: the first document of a product or feature, written for the agents that later derive the PRD and tickets from it.
A downstream agent must be able to accept or resist a concrete change from VISION.md alone, citing its IDs (P2, NG1, C3).

The author owns every decision.
Facts about the world are your job: look them up rather than asking.
Facts only the author knows (their setup, their users, their client's situation) are asked, with no recommended answer.

## Work content

Treat the run as **work** when the scope is `feature`, or the author says the product is for work.
For work:

- Research briefs, web queries, and fetched URLs carry no client, case, ticket, or firm-internal names (tools, sites, channels, systems). Describe users by role and industry. Public vendor products (SharePoint, Jira, Snowflake) may be named.
- A research subagent cannot leak what its brief never contained, so scrub the brief itself.
- Files written into the work repo may hold the ticket ID in `ticket:` and names the repo already uses. The slug, stage files, GLOSSARY.md, and VISION text still describe users by role.

## Glossary

The vision's words become the project's vocabulary: the sketch, the PRD, the tickets, and the code reuse them, one term per concept.
In step 1, load the `mattpocock-skills:domain-modeling` skill with the Skill tool and apply it to every round until approval, with these changes:

- Its challenges become G questions in your next round, like every other question, each with a recommended term: a word the author uses two ways, a word that conflicts with `GLOSSARY.md`, a vague word that could name two things.
- Write a term to `GLOSSARY.md` as soon as an answer settles what it means (the users, the things they work with, the outcomes they want), in that skill's format.
- Offer no ADRs: VISION.md holds the decisions, and ADRs start at the architecture step, after the PRD.

## Steps

### 1. Read what exists

Read the repo: README, docs, CLAUDE.md or AGENTS.md, `GLOSSARY.md`, any VISION.md or `docs/feature_vision/` files, and prior stages in `docs/research/vision/`.
If the author gave a ticket ID and a tracker connector (for example Jira) is available, read the ticket through it; otherwise ask the author to paste it.
For a feature in a repo with history, skim recent merged PRs or `git log` for what the team builds and refuses.

Done when you know which vision files exist and can summarise, per template section, what is already known.

### 2. Scope

Ask one round in the step 3 question format, numbered from G1 like every other round:

- **Scope**: `product` (a new project) or `feature` (a task inside an existing project).
- **Target**: product writes `VISION.md` at the repo root; feature writes `docs/feature_vision/<slug>.md`, with a kebab-case slug you propose from the feature's name.
- **Parent**: for a feature, the product's VISION.md, or none.
- **Mode**, when the target already exists: **revise** (recommended), replace, or stop. Revise follows [`revise.md`](revise.md) from here on.

Then stop and wait for the author's answers.

For a feature with a parent, list every parent line (purpose, P, NG, C) the feature strains, and the open questions in other `docs/feature_vision/` files that touch the same lines. Open step 3 with that list.

Done when scope, target path, parent, and mode are fixed by the author.

### 3. Grill

Interview the author as a **design tree**.
The roots are the sections of [`assets/vision-template.md`](assets/vision-template.md); every answer branches into the decisions that hang off it.

Work in **rounds**. The **frontier** is every decision whose prerequisites are settled.
Open round 1 with the step 1 summary.
Purpose and users come first; principles, non-goals, constraints, and success follow once they are settled.
For a feature with parent strains, the parent-conflict questions come before purpose and users, because how each conflict resolves can change what the feature is; ask purpose and users in the same round, or end the round by saying they come next.
The decision rule is never asked: you derive it from the principles and non-goals, and the stress-test checks it.

Ask the frontier, numbered with G, each with your recommended answer, worded so "yes" accepts it.
A round holds at most 6 questions, reopened ones included: count them before sending, and move the rest to the next round.
A reopened decision keeps its G number, marked `(reopened)`; new questions continue from the highest G used.

```
❓ **G1** - **<title>**: <question, with options when there are any>

➡️ <recommended answer>
```

Questions about facts only the author knows carry no ➡️ line.

Then stop and wait for the author's answers.

- A bare "yes" accepts every recommendation in the round; questions without one stay open and are re-asked.
- An answer settles only what it states; re-ask the rest as concrete proposals.
- An "I don't know" becomes an open question (Q) unless research can settle it.
- An answer that asserts a checkable fact about the world (what an API offers, what a study proved) settles the decision provisionally and marks the fact **pending research**.

When a frontier question hinges on a fact about the world (competitors, prior art, market, a standard, a paper), mark it **pending research**.
When the author's answers leave anything pending research, your next message is the stage proposal alone (step 4); the next grilling round follows once the author has answered it, so research lands before the questions that depend on it.

**Parent conflicts.** When the author wants something a parent line forbids, or reads a parent line in a new way, name the line and offer:

- reshape the feature to fit the parent;
- record an open question resolved in `parent vision revision`: the draft then describes the feature as it fits the parent today, and the wanted version lives only in that open question;
- stop and revise the parent first.

Parent lines outrank feature lines.

Recompute the frontier after each round.

Done when every root is decided or recorded as an open question, and no branch is silently assumed.

### 4. Research (repeat with step 3)

When facts are pending research, propose a stage as a message of its own, with no grilling questions in it: the questions, the decision each one feeds, and the brief each subagent will receive.
Then stop and wait for the author's agreement.

Run each stage through subagents, one per question, so their reading stays out of your context. Each brief carries:

- the question as an open question ("what export formats does the Strava API offer?", not "check that Strava exports GPX"), and the decision it feeds; the author's belief stays out of the brief, so the subagent has nothing to confirm;
- **primary sources** only (official docs, the original author, standards, papers, first-party data);
- the return format: a 2-5 sentence answer, then each claim with its source URL and publication date, and claims without a primary source labelled unverified;
- for work, only what the Work content rules allow.

Write the stage to `docs/research/vision/stage_<n>.md`, where `<n>` is one more than the highest stage number found on disk or cited in any vision's `research:` list (1 when none exist). Use [`assets/research-stage-template.md`](assets/research-stage-template.md).

Then report what the findings change: name every earlier answer they contradict or weaken, reopen those branches, and return to step 3.

Done when no fact is pending research, or the author declines another stage (the remaining questions become open questions).

### 5. Draft

Fill [`assets/vision-template.md`](assets/vision-template.md), including `date` and `research:` (only the stages run for this vision), and write it to the target path with `status: draft`.
Every line traces to an author answer, an existing document, or a research finding; end research-backed lines with the citation, for example `(stage_2 R1)`.
In a feature vision, always cite parent items with the prefix: `parent P2`.
Tell the author the path so they can keep it open beside the conversation.

Done when every section is filled, every domain word the vision uses is in `GLOSSARY.md` with the same meaning, each principle has an opposite a reasonable team could choose, and the body has about 30-80 non-blank lines for a product or 15-50 for a feature (frontmatter excluded).

### 6. Stress-test

Write **hypotheticals**: concrete change proposals that sit on the draft's **fault lines**, 8-12 for a product and 4-8 for a feature. Stop early when no real fault lines remain. Draw them from:

- tempting features the author will plausibly be asked for;
- principle collisions (simplicity vs capability, speed vs safety, focus vs reach);
- slippery slopes, where one reasonable step normalises the next;
- scope expansions (new users, platforms, integrations);
- open questions the draft leaves unresolved;
- for a feature, the parent lines it strains.

Replace any hypothetical whose answer you can predict with confidence.
Present 3-4 per round:

```
❓ **H1** - **<title>**: <the proposal, 2-4 sentences>

Tests: "<the line it tests, quoted from the draft>"
For: <the strongest case for accepting>
Against: <the strongest case for resisting>

➡️ <recommended verdict: In vision / Off mission / Conditional / Leave open>
```

Then stop and wait for the author's verdicts.
After they answer, fold the rule behind each verdict into the draft (the feature it discussed belongs to the PRD), and reply with one changelog line per verdict: `H3 conditional -> C2 now says ...`.
A verdict the draft already covers needs no edit: `H2 confirmed, P1 already covers it`.
A "Leave open" verdict becomes an open question.
A verdict can reopen a branch (step 3) or raise a research question (step 4).

Done when every hypothetical has the author's verdict, and each one could be decided from the vision file alone.

### 7. Approve

Show the final draft, name the open questions that block building and the terms added to `GLOSSARY.md` this session, and ask the author to approve.
On approval, change only `status` to `approved` and `date` to today.
Silence or a change request is not approval.
Leave committing to the author.

Done when the author has said yes and the file on disk matches what they approved.

## Writing rules

- One sentence per line; declarative, present tense; plain hyphens.
- IDs renumber freely until the first approval. After it:
  - rewording that keeps an item's meaning keeps its ID;
  - a change that reverses what an item permits or refuses retires the old ID and adds a new one;
  - a removed or retired ID leaves a gap, and new items take the number above the highest ever used.
- VISION.md holds decisions; evidence lives in the stage files.
- Features, roadmaps, dates, architecture, and setup steps belong to the PRD and later documents.
- Hypotheticals, verdict labels, and the Q&A transcript stay in the conversation; their reasoning reaches VISION.md as prose.
