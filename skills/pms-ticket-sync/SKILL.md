---
name: pms-ticket-sync
description: Sync PMS (Kerol project management) tickets with git history and the changelog. Reads a PMS user story export (.xlsx) and writes an import file with new and updated tickets. Use when the user wants to update, add or backfill PMS tickets, stories or backlog from the work in a repository, or to fix rows that the PMS import rejected.
---

# PMS Ticket Sync

`scripts/pms_sync.py` does the fixed work: it finds commits without a ticket, takes dates, authors and status from commits, applies the PMS import rules, and writes the file. You do the judgement: group commits, write ticket text, and select the type, priority and epic. Run the script with `uv run --script <skill>/scripts/pms_sync.py`. `--help` shows the options.

**Evidence** is the rule for each value: a commit, a changelog entry, or the export. A value without evidence stays blank and goes in the report.

If the user only has rows that the import rejected, run `check FILE`, correct those rows, and stop when `check` passes.

## 1. Get the input

1. Get a PMS export of the full project, made after the last import and without filters. The export is the only record of earlier runs. An old or filtered export makes duplicate tickets. If you cannot tell, ask the user.
2. Run `git fetch` in the repository.
3. Find the changelog files of the project.

If `~/.config/pms-ticket-sync/config.json` does not exist, run `init --export FILE --repo DIR`. It proposes the map from git author to PMS user. Fill the `null` values with the user, ask for the default assignee and the path of a local PMS checkout (`pms_path`, optional), and save the file after the user confirms it. The file holds email addresses, so keep it out of every repository.

Done when: the config exists and `scan` runs without an error.

## 2. Scan

Run `scan --export FILE --repo DIR > <scratch>/scan.txt` and read all of it. Tell the user about each `[WARN]` line. If a warning says that the PMS rules changed, correct the script first.

The scan shows only subjects. Read the commit body (`git log --format="%h %s%n%b"`) for the detail. For a vague subject ("update", "UI changes"), read `git show --stat`, and the diff if necessary.

Done when: you can say what each listed commit did.

## 3. Write the plan

Write `plan.json` in a scratch folder:

```json
{
  "tickets": [
    {"title": "Voice search", "description": "Add voice search to the header.", "type": "Story",
     "priority": "Medium", "epic": "Search", "commits": ["a1b2c3d", "b2c3d4e"]},
    {"title": "Mobile - deep links", "description": "Open orders from links.", "type": "Story",
     "priority": "Medium", "epic": "", "changelog": "mobile v1.0.10", "date": "2026-06-03"}
  ],
  "skip": {"c3d4e5f": "comment format only"},
  "skip_branches": {"old-test": "abandoned experiment"},
  "updates": {"SHOP-607": {"Status": "Done", "End Date": "2026-12-15", "reason": "all its commits are merged"}}
}
```

**Tickets**

- Make one ticket for each feature or fix. Put the follow-up commits of that feature in the same ticket.
- `Story` is new behavior for a user. `Bug` corrects wrong behavior. `Task` is other work, such as a refactor, an upgrade or tooling.
- Use `High` for security, payment, data loss, sign-in and blocked users, and `Low` for cosmetic work. Use `Medium` for the rest.
- Write the title and the description in Simplified Technical English (`ste-output` skill). Say what changed for the user in one to three sentences. The script adds the `Ref:` line.
- The script sets the assignee to the author with the most commits. Set `"author": "<git author>"` when that person made only small changes.
- Use a `changelog` ticket only for work that has no commit in the history, for example before a squashed import. Compare it with the existing tickets and with "Tickets from the changelog" in the scan.

**Epics**

Use an existing epic when one fits. Make a new epic when at least three tickets share a theme that no epic covers. Leave the epic blank for the rest.

**Skips**

Skip a commit only when it is not work that a person would track. The reason goes in the report. The export does not record skips, so the scan shows them again on the next run.

**Updates to existing tickets**

- Fill a blank date only from a commit or a changelog date.
- Set `Done` or `In Progress` only when the evidence covers the full scope of the ticket. A broad ticket ("new updates required") has no such evidence. Leave it for the user.
- If a ticket is `In Progress` but its commits are merged, someone can have opened it again. Ask the user before you close it.
- Report a date that looks wrong. Do not change it.

Done when: each commit in the scan is in a ticket or has a skip reason.

## 4. Build

Run `build --export FILE --repo DIR --plan plan.json --out <export folder>/<export name>_import.xlsx`. The script writes nothing until all problems are corrected. Correct the plan, not the output file.

The file holds only new and changed tickets. In a changed row, an empty cell keeps the value that PMS has now.

Done when: `build` prints its report.

## 5. Report

Give the user the file and these facts from the report:

- the number of new and changed tickets, and each changed value with its reason,
- new epics, with the dates that PMS will give them, because the user must correct those dates in PMS,
- skipped commits,
- the list "For the user to decide",
- that `Done` means merged and is not proof of QA,
- that the user must import the file one time only, because a second import makes all new tickets again. A failed import saves nothing, so a retry after an error is safe.

The import in PMS is the user's step. If PMS rejects rows, compare its messages with the rules in the script, correct the script, and build again.
