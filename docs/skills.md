# Skills: where they came from, what they were checked against, and how to undo them

A skill is a fixed list of tool calls written as YAML (`app/skills/loader.py`). HAYAT can learn one from a task it
completed (`/skill propose TASK_ID [NAME]`, or the apprenticeship, when the same goal has been reached the same way
more than once, `app/apprenticeship.py`).
A learned skill starts untrusted: it can be read, not run. Trust is the owner's decision.

Trust used to be one `trusted: true` line in the file. A file changed after promotion, damaged on disk, or dropped
into the skills folder with that line ran as if it had been reviewed, nothing said where a skill came from, and a
promotion could not be taken back. Now ([app/skills/provenance.py](../app/skills/provenance.py)):

## Provenance

Every trusted version is recorded in `data/skills/manifest.json` and its text is kept in
`data/skills/versions/<name>/<version>.yaml`. Each entry has the version's digest, whether it is trusted, when it was
recorded, the check it passed, and where it came from:

| Origin | Meaning |
| --- | --- |
| `promoted` | promoted from a candidate; for a learned skill, the task id, its goal and the actions it was made from |
| `owner_trusted` | `/skill trust NAME` on a skill already in the folder, after the check |
| `rollback` | the version restored, and the version it replaced |
| `demoted` | trust withdrawn |
| `adopted` | already trusted when the record began (once, the first time HAYAT starts with this code) |

The record is append-only. `/skill history NAME` shows it.

## Checked before trust

A skill is trusted only after a check by code other than what proposed it, against the tools as registered at that
moment: every step's tool must exist and must accept the step's arguments (inputs filled with the smallest values
their schema accepts). A step in the prohibited tier is refused. The highest risk tier among the steps is recorded.
The check says each step would be admitted; it does not say the skill does what its description claims. That is for
the owner who trusts it.

Trust does not widen anything: a trusted skill runs each step through the tool registry, so every step meets the same
permissions and approvals as any other call.

## Held when changed or damaged

Files are written whole or not at all (a temporary file, then a rename). When skills are loaded, a trusted skill in
the skills folder runs only if its text matches the version recorded last. Otherwise it is held, can be inspected
but not run, and the reason is listed with the skills:

- it changed since it was trusted;
- it was marked trusted outside promotion (there is no record of where it came from);
- its trust was withdrawn;
- the record itself is damaged (or deleted while versions remain): every trusted skill from the folder is held until
  the owner trusts one again with `/skill trust NAME`, which sets the damaged record aside and starts a new one.

A stored version whose text no longer matches its digest is never restored.

## Undo

- `/skill rollback NAME` puts back the version before the current one (checked again if it is trusted).
- `/skill demote NAME` withdraws trust; the skill stays, to read.

Both are new versions in the record, so nothing is erased.

## Limits

- This protects against damage and against changes made outside promotion. It is not a defence against someone who
  can write HAYAT's own files: they could change the code too.
- Built-in skills (`app/skills/builtin`) are part of the code and are reviewed with it, not recorded here.
- The check runs against the tools as they are when a skill is trusted. A tool changed later is checked again only
  when the skill is trusted, promoted or rolled back again.

Tests: [tests/test_skill_provenance.py](../tests/test_skill_provenance.py).
