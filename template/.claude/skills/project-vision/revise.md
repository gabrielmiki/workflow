# Revise mode

Read when the author chooses **revise** in step 2.
The existing vision file is the approved baseline; steps 3-7 of SKILL.md apply with these changes.

## Scope the revision

Ask which sections or IDs change, in the step 3 question format, and wait for the answer.
List the lines those changes strain elsewhere in the file (and in the parent, for a feature), the way step 2 lists parent strains.
The revision covers the named lines, the strained ones the author agrees to reopen, and every line that cites an ID the revision retires.

Done when the author has confirmed the set of lines under revision.

## Grill and research

Grill only the lines under revision.
Research stages work as in step 4.

## Draft

Edit only the lines under revision; every other line stays byte-identical, including older formatting.
Add a template field (`ticket:`, `owner:`) only when the author asks.
Follow the ID rules in SKILL.md's Writing rules: a reversed meaning retires the old ID.
Set `status: draft` only when you write the first edit.
Keep the existing `research:` list and append new stages.

Done when every line under revision is settled and the diff touches nothing else.

## Stress-test

Write 3-6 hypotheticals, aimed only at the changed lines and what they strain.

## Approve

As step 7: on approval, set `status: approved` and `date` to today.
If the author abandons the run after the first edit, tell them the file is now a draft and offer to restore the approved text.
