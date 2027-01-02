# Revise mode

Read when the author chooses **revise** in Phase 0.
The existing PRD is the approved baseline; Phases 1-3 of SKILL.md apply with these changes.

## Scope the revision

Ask which requirements, sections, or new inputs (a revised vision, a changed sketch view, a new finding) the revision covers, in the Phase 1 question format, and wait for the answer.
When the vision or the sketch changed since the PRD's `date`, list every requirement whose Source cites a changed line.
The revision covers the named items, the cited ones the author agrees to reopen, and every requirement whose Source cites an ID the revision retires.

Done when the author has confirmed the set of items under revision.

## Interview and research

Interview only the items under revision; research works as in SKILL.md.

## Draft

Edit only the items under revision; every other line stays byte-identical.
Follow the ID rules in SKILL.md's Writing rules: a removed requirement leaves a gap, and a new one takes the number above the highest used.
Set `status: draft` only when you write the first edit.
Keep the existing `research:` entry and append new findings to `docs/prd/research.md`.

Done when every item under revision is settled, every UC and QS is still covered or recorded as open, and the diff touches nothing else.

## Approve

As Phase 3: on approval, set `status: approved` and `date` to today, and name the changed requirement IDs so `ticket-generator` can find the tickets that trace to them.
If the author abandons the run after the first edit, tell them the file is now a draft and offer to restore the approved text.
