#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Sync a PMS user story export with git history.

  pms_sync.py init  --export FILE --repo DIR             print a proposed config
  pms_sync.py scan  --export FILE --repo DIR             list the work that has no ticket
  pms_sync.py build --export FILE --repo DIR --plan FILE --out FILE
                                                         write the import file and print the report
  pms_sync.py check FILE                                 check any file against the PMS rules

The export is the only record of earlier runs: a commit in a "Ref: commits" line has a ticket.
"""

import argparse
import collections
import datetime
import difflib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import openpyxl

CONFIG = Path(os.environ.get("PMS_TICKET_SYNC_CONFIG", Path.home() / ".config/pms-ticket-sync/config.json"))
HEADERS = [
    "Backlog_ID", "Title", "Description", "Epic", "Assignee", "Assignee Email", "Status",
    "Type", "Priority", "Estimated", "Start Date", "End Date", "Sprint", "Project",
]
TYPES = ("Story", "Bug", "Task")
PRIORITIES = ("Low", "Medium", "High", "Critical")
STATUSES = ["Backlog", "Yet To Start", "In Progress", "Testing", "Done", "Deployed"]
CLOSED = {"done", "deployed"}
MIN_NEW_EPIC = 3
TEXT_RULE = re.compile(r"[a-zA-Z0-9\s\-_().\/&]+", re.ASCII)
REF = re.compile(r"Ref:\s*commits?\s+([0-9a-f]{7,40}(?:[,\s]+[0-9a-f]{7,40})*)")
CHANGELOG_REF = re.compile(r"Ref:\s*changelog\s+([^\n<]+)|Ref:\s*(\S+ changelog [^\n<]+)")
# Text in BacklogController.php that the rules above copy. A missing line means that PMS changed.
PMS_SOURCE = "backend/Modules/Agile/app/Http/Controllers/Api/BacklogController.php"
PMS_LINES = [
    r"preg_match('/^[a-zA-Z0-9\s\-_().\/&]+$/', $title)",
    r"preg_match('/^[a-zA-Z0-9\s\-_().\/&]+$/', $name)",
    "strlen($title) >= 3", "strlen($title) <= 255",
    "['Story', 'Bug', 'Task']", "['Low', 'Medium', 'High', 'Critical']",
    "['Y-m-d', 'd/m/Y', 'd-m-Y']", "CLEAR_TOKEN = '-'", "Assignee is required.",
] + [f"=> '{header}'" for header in HEADERS]


def fail(problems):
    problems = [problems] if isinstance(problems, str) else problems
    sys.exit("\n".join(f"[ERROR] {p}" for p in problems))


# ---- config, sheet and git ------------------------------------------------

def load_config():
    if not CONFIG.is_file():
        fail(f"{CONFIG} does not exist. Run `init`, confirm the result with the user, then save it there.")
    config = json.loads(CONFIG.read_text())
    config.setdefault("statuses", STATUSES)
    config.setdefault("legacy_statuses", {})
    config.setdefault("authors", {})
    if not (config.get("default_assignee") or {}).get("email"):
        fail("The config needs default_assignee with name and email.")
    return config


def text(value):
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return "" if value is None else str(value).strip()


def read_sheet(path):
    rows = list(openpyxl.load_workbook(path).worksheets[0].values)
    header = [text(h) for h in rows[0]] if rows else []
    missing = [h for h in HEADERS if h not in header]
    if missing:
        fail(f"{path} has no column {', '.join(missing)}. Download a fresh PMS export.")
    result = []
    for number, values in enumerate(rows[1:], 2):
        row = {h: text(values[header.index(h)]) for h in HEADERS}
        if any(row.values()):
            result.append({"row": number, **row})
    return result


def git(repo, *args, check=True):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and done.returncode:
        fail(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip()


def default_branch(repo):
    for ref in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master",
                "refs/heads/main", "refs/heads/master"):
        if git(repo, "rev-parse", "--verify", "--quiet", ref, check=False):
            return ref
    return "HEAD"


def log(repo, *args):
    out = git(repo, "log", "--no-merges", "--date=short", "--format=%H%x1f%h%x1f%ad%x1f%an%x1f%ae%x1f%s", *args)
    keys = ("hash", "short", "date", "author", "email", "subject")
    return [dict(zip(keys, line.split("\x1f"))) for line in out.splitlines()]


def read_commits(repo, branch):
    """Commits by hash. Each one has `branch`: None when it is on the default branch."""
    commits = {c["hash"]: {**c, "branch": None} for c in reversed(log(repo, branch))}
    refs = git(repo, "for-each-ref", "--format=%(refname)", "refs/remotes/origin", "refs/heads").splitlines()
    for ref in refs:
        if ref.endswith("/HEAD"):
            continue
        # --cherry-pick drops commits that the default branch has under another hash.
        for commit in reversed(log(repo, "--cherry-pick", "--right-only", f"{branch}...{ref}")):
            commits.setdefault(commit["hash"], {**commit, "branch": re.sub(r"^refs/(remotes/origin|heads)/", "", ref)})
    return commits


def resolve(commits, short):
    found = [h for h in commits if h.startswith(short)]
    return found[0] if len(found) == 1 else None


def ticket_refs(row):
    return [h for group in REF.findall(row["Description"]) for h in re.split(r"[,\s]+", group) if h]


def load_state(args):
    rows = read_sheet(args.export)
    branch = args.branch or default_branch(args.repo)
    commits = read_commits(args.repo, branch)
    done, stale = {}, []
    for row in rows:
        for short in ticket_refs(row):
            full = resolve(commits, short)
            if full:
                done[full] = row["Backlog_ID"]
            else:
                stale.append(f"{row['Backlog_ID']}: {short}")
    todo = {h: c for h, c in commits.items() if h not in done}
    early = [h for h, c in todo.items() if args.since and c["date"] < args.since]
    for h in early:
        del todo[h]
    return rows, branch, commits, done, stale, todo, len(early)


# ---- PMS rules ------------------------------------------------------------

def text_ok(value):
    return bool(3 <= len(value.encode()) <= 255 and re.search("[a-zA-Z]", value) and TEXT_RULE.fullmatch(value))


def clean_title(title):
    title = re.sub(r"\s*,\s*", " / ", title).replace(": ", " - ")
    return re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s\-_().\/&]", " ", title)).strip()


def parse_date(value):
    if re.fullmatch(r"\d{4,6}(\.\d+)?", value) and float(value) > 1000:
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(value)))).isoformat()
    for style, shape in (("%Y-%m-%d", r"\d{4}-\d\d-\d\d"), ("%d/%m/%Y", r"\d\d/\d\d/\d{4}"), ("%d-%m-%Y", r"\d\d-\d\d-\d{4}")):
        if re.fullmatch(shape, value):
            try:
                return datetime.datetime.strptime(value, style).date().isoformat()
            except ValueError:
                return None
    return None


def check_rows(rows, statuses):
    problems, seen = [], set()
    allowed = {s.lower() for s in statuses}
    for row in rows:
        def add(message):
            problems.append(f"Row {row['row']} ({row['Backlog_ID'] or row['Title']}): {message}")
        key = row["Backlog_ID"]
        if key and key in seen:
            add("this Backlog_ID is in the file more than once")
        seen.add(key)
        if not text_ok(row["Title"]):
            add(f"title not allowed: {row['Title']!r}. Use 3 to 255 of: letters, digits, spaces, - _ ( ) . / &")
        if row["Epic"] not in ("", "-") and not text_ok(row["Epic"]):
            add(f"epic name not allowed: {row['Epic']!r}")
        if not (row["Assignee"] or row["Assignee Email"]):
            add("the assignee is empty")
        for field, options in (("Status", allowed), ("Type", {t.lower() for t in TYPES}),
                               ("Priority", {p.lower() for p in PRIORITIES})):
            if row[field].lower() not in options:
                add(f"{field} not allowed: {row[field]!r}")
        dates = {}
        for field in ("Start Date", "End Date"):
            if row[field] not in ("", "-"):
                dates[field] = parse_date(row[field])
                if not dates[field]:
                    add(f"{field} is not a date: {row[field]!r}")
        if dates.get("Start Date") and dates.get("End Date") and dates["End Date"] < dates["Start Date"]:
            add("the end date is before the start date")
    return problems


def rule_drift(config):
    if not config.get("pms_path"):
        return []
    source = Path(config["pms_path"]).expanduser() / PMS_SOURCE
    if not source.is_file():
        return [f"{source} does not exist. The PMS rules were not compared."]
    code = source.read_text()
    return [f"PMS import code has no `{line}` now. Read {source} and update PMS_LINES and the rules in this script."
            for line in PMS_LINES if line not in code]


# ---- commands -------------------------------------------------------------

def init(args):
    rows = read_sheet(args.export)
    people = {r["Assignee Email"].lower(): {"name": r["Assignee"], "email": r["Assignee Email"]}
              for r in rows if r["Assignee Email"]}
    plain = lambda s: re.sub("[^a-z]", "", s.lower())
    names = {plain(p["name"]): p for p in people.values()}
    authors = {}
    for commit in read_commits(args.repo, args.branch or default_branch(args.repo)).values():
        if commit["author"] not in authors:
            close = difflib.get_close_matches(plain(commit["author"]), names, 1, 0.8)
            authors[commit["author"]] = people.get(commit["email"].lower()) or (names[close[0]] if close else None)
    print(json.dumps({"default_assignee": None, "statuses": STATUSES, "legacy_statuses": {"Testing Pending": "Testing"},
                      "pms_path": None, "authors": authors}, indent=2, ensure_ascii=False))


def scan(args):
    config = load_config()
    rows, branch, commits, done, stale, todo, early = load_state(args)
    print(f"# Scan\n\n{len(rows)} tickets, {len(done)} commits with a ticket, {len(todo)} commits without a ticket.")
    print(f"Default branch: {branch}. Newest commit: {max((c['date'] for c in commits.values()), default='none')}.")
    if early:
        print(f"{early} commits before {args.since} are left out.")
    if not done:
        print("[WARN] No ticket has a commit reference. This is a first run, or the export is older than the last import.")
    for line in rule_drift(config):
        print(f"[WARN] {line}")
    if stale:
        print(f"[WARN] {len(stale)} referenced commits are not in the repository: {'; '.join(stale[:10])}")
    missing = sorted({c["author"] for c in todo.values()} - set(config["authors"]))
    if missing:
        print(f"[WARN] Authors not in the config: {', '.join(missing)}")

    epics = collections.Counter(r["Epic"] for r in rows if r["Epic"])
    print("\n## Epics\n\n" + ("\n".join(f"- {name} ({n})" for name, n in epics.items()) or "None."))

    print("\n## Tickets that are not closed\n")
    for row in rows:
        if row["Status"].lower() in CLOSED:
            continue
        refs = [resolve(commits, s) for s in ticket_refs(row)]
        if not refs:
            note = "no commit reference"
        elif all(h and commits[h]["branch"] is None for h in refs):
            note = f"all commits are merged, last one {max(commits[h]['date'] for h in refs)}"
        else:
            note = "has commits that are not merged"
        dates = f"{row['Start Date'] or '?'} to {row['End Date'] or '?'}"
        print(f"- {row['Backlog_ID']} | {row['Status']} | {dates} | {row['Title']} | {note}")

    blank = [r for r in rows if r["Status"].lower() in CLOSED and not (r["Start Date"] and r["End Date"])]
    print(f"\n## Closed tickets with a blank date ({len(blank)})\n")
    for row in blank:
        print(f"- {row['Backlog_ID']} | {row['Start Date'] or '?'} to {row['End Date'] or '?'} | {row['Title']}")

    print("\n## Cells that PMS rejects (`build` corrects titles, legacy statuses and empty assignees)\n")
    print("\n".join(f"- {p}" for p in check_rows(rows, config["statuses"])) or "None.")

    notes = [f"- {r['Backlog_ID']} | {(a or b).strip()} | {r['Title']}"
             for r in rows for a, b in CHANGELOG_REF.findall(r["Description"])]
    print("\n## Tickets from the changelog\n\n" + ("\n".join(notes) or "None."))

    print("\n## Commits without a ticket\n")
    groups = collections.defaultdict(list)
    for commit in todo.values():
        groups[commit["branch"]].append(commit)
    for name in sorted(groups, key=lambda n: (n is not None, n or "")):
        print(f"### {'Merged' if name is None else 'Not merged: ' + name}\n")
        for c in groups[name]:
            print(f"{c['short']} {c['date']} {c['author']}: {c['subject']}")
        print()


def assignee(config, commits, override, problems, title):
    counts = collections.Counter(c["author"] for c in commits)
    # Most commits wins. On a tie, max() keeps the author of the earliest commit.
    author = override or max(counts, key=counts.get)
    person = config["authors"].get(author)
    if not person:
        problems.append(f"{title}: author {author!r} is not in the config")
    return person or {"name": "", "email": ""}


def new_ticket(item, state, config, project, used, problems):
    rows, commits, done, todo = state
    title = text(item.get("title"))
    row = dict.fromkeys(HEADERS, "")
    row.update({"Title": title, "Epic": text(item.get("epic")), "Type": text(item.get("type")),
                "Priority": text(item.get("priority")) or "Medium", "Project": project})
    body = text(item.get("description"))
    if not body:
        problems.append(f"{title}: the description is empty")
    if item.get("commits"):
        picked = []
        for short in item["commits"]:
            full = resolve(commits, short)
            if not full:
                problems.append(f"{title}: commit {short} is not in the repository, or the hash is too short")
            elif full in done:
                problems.append(f"{title}: commit {short} already has the ticket {done[full]}")
            elif full in used:
                problems.append(f"{title}: commit {short} is also in {used[full]!r}")
            else:
                used[full] = title
                picked.append(commits[full])
        if not picked:
            return row
        picked.sort(key=lambda c: c["date"])
        person = assignee(config, picked, item.get("author"), problems, title)
        merged = all(c["branch"] is None for c in picked)
        row.update({"Status": "Done" if merged else "In Progress", "Start Date": picked[0]["date"],
                    "End Date": picked[-1]["date"] if merged else ""})
        body += f"\nRef: commits {', '.join(c['short'] for c in picked)}"
    elif item.get("changelog") and item.get("date"):
        person = config["default_assignee"]
        row.update({"Status": "Done", "End Date": text(item["date"])})
        body += f"\nRef: changelog {item['changelog']}"
    else:
        problems.append(f"{title}: give `commits`, or `changelog` and `date`")
        return row
    row.update({"Assignee": person["name"], "Assignee Email": person["email"], "Description": body})
    return row


def update_ticket(row, wanted, config, problems):
    """Return {field: new value}. Only blank dates and status progress may change."""
    key, changes = row["Backlog_ID"], {}
    order = [s.lower() for s in config["statuses"]]
    for field, value in wanted.items():
        if field == "reason":
            continue
        value = text(value)
        if field in ("Start Date", "End Date"):
            if row[field]:
                problems.append(f"{key}: {field} is already {row[field]}. Report it to the user, do not change it")
            else:
                changes[field] = value
        elif field == "Status":
            old, new = row["Status"].lower(), value.lower()
            if value not in ("In Progress", "Done"):
                problems.append(f"{key}: the status can change only to In Progress or Done")
            elif old == "testing" or old not in order or order.index(old) >= order.index(new):
                problems.append(f"{key}: status {row['Status']} cannot change to {value}")
            else:
                changes[field] = value
        else:
            problems.append(f"{key}: {field} of an existing ticket must stay as it is")
    if not text(wanted.get("reason")):
        problems.append(f"{key}: give a reason with the evidence")
    return changes


def corrections(row, config):
    changes = {}
    if not text_ok(row["Title"]):
        changes["Title"] = clean_title(row["Title"])
    legacy = {k.lower(): v for k, v in config["legacy_statuses"].items()}
    if row["Status"].lower() in legacy:
        changes["Status"] = legacy[row["Status"].lower()]
    if not (row["Assignee"] or row["Assignee Email"]):
        changes["Assignee"] = config["default_assignee"]["name"]
        changes["Assignee Email"] = config["default_assignee"]["email"]
    return changes


def order_new(rows, new_epics):
    rows = sorted(rows, key=lambda r: (r["Start Date"] or r["End Date"], r["End Date"] or "9"))
    # PMS gives a new epic the dates of its first row, so that row needs both dates.
    for epic in new_epics:
        members = [i for i, r in enumerate(rows) if r["Epic"].lower() == epic]
        full = next((i for i in members if rows[i]["Start Date"] and rows[i]["End Date"]), None)
        if full is not None and full != members[0]:
            rows.insert(members[0], rows.pop(full))
    return rows


def write_sheet(path, rows):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(HEADERS)
    for number, row in enumerate(rows, 2):
        for column, header in enumerate(HEADERS, 1):
            if row[header]:
                cell = sheet.cell(number, column, row[header])
                cell.data_type = "s"  # Text that starts with "=" must not become a formula.
    book.save(path)


def build(args):
    config = load_config()
    out = Path(args.out)
    if out.exists():
        fail(f"{out} exists. Give another name.")
    rows, _, commits, done, stale, todo, early = load_state(args)
    plan = json.loads(Path(args.plan).read_text())
    problems = [f"Unknown plan key: {k}" for k in plan if k not in ("tickets", "skip", "skip_branches", "updates")]
    projects = {r["Project"] for r in rows if r["Project"]}
    if len(projects) != 1:
        fail(f"The export must hold one project. It has: {', '.join(sorted(projects)) or 'none'}.")

    used = {}
    state = (rows, commits, done, todo)
    fresh = [new_ticket(i, state, config, *projects, used, problems) for i in plan.get("tickets", [])]

    skipped = {}
    for short, reason in plan.get("skip", {}).items():
        full = resolve(commits, short)
        if not full or not text(reason):
            problems.append(f"skip {short}: give a known commit and a reason")
        elif full in used:
            problems.append(f"skip {short}: the commit is also in {used[full]!r}")
        else:
            skipped[full] = reason
    branches = plan.get("skip_branches", {})
    for h, c in todo.items():
        if h not in used and c["branch"] and text(branches.get(c["branch"])):
            skipped[h] = branches[c["branch"]]
    problems += [f"Commit without a ticket or a skip reason: {c['short']} {c['author']}: {c['subject']}"
                 for h, c in todo.items() if h not in used and h not in skipped]

    by_id = {r["Backlog_ID"]: r for r in rows}
    wanted = plan.get("updates", {})
    problems += [f"{key}: this ticket is not in the export" for key in wanted if key not in by_id]
    changed, log_lines = [], []
    for key, row in by_id.items():
        changes = corrections(row, config)
        if key in wanted:
            changes.update(update_ticket(row, wanted[key], config, problems))
        if not changes:
            continue
        reason = text(wanted.get(key, {}).get("reason")) or "PMS rejects the old value"
        for field, value in changes.items():
            log_lines.append(f"- {key} | {field}: {row[field] or 'blank'} -> {value} | {reason}")
        # PMS keeps the current value of an empty cell. Send only required and changed cells,
        # so that the import does not undo edits made in PMS after the export.
        slim = dict.fromkeys(HEADERS, "")
        for field in ("Backlog_ID", "Title", "Assignee", "Assignee Email", "Status", "Type", "Priority", "Project"):
            slim[field] = row[field]
        slim.update(changes)
        start, end = (changes.get(f) or row[f] for f in ("Start Date", "End Date"))
        if parse_date(start) and parse_date(end) and parse_date(end) < parse_date(start):
            problems.append(f"{key}: the end date {end} is before the start date {start}")
        changed.append(slim)

    known = {r["Epic"].lower() for r in rows}
    sizes = collections.Counter(r["Epic"].lower() for r in fresh if r["Epic"])
    new_epics = [e for e in sizes if e not in known]
    problems += [f"New epic {e!r} has {sizes[e]} tickets. Use an existing epic, a blank epic, or at least {MIN_NEW_EPIC} tickets"
                 for e in new_epics if sizes[e] < MIN_NEW_EPIC]

    result = changed + order_new(fresh, new_epics)
    for number, row in enumerate(result, 2):
        row["row"] = number
    problems += check_rows(result, config["statuses"])
    if problems:
        fail(problems)
    if not result:
        print("Nothing to import: each commit has a ticket or a skip reason, and no ticket changes.")
        return
    write_sheet(out, result)

    count = lambda field: dict(collections.Counter(r[field] for r in fresh))
    print(f"# Report\n\nFile: {out}\n{len(fresh)} new tickets, {len(changed)} changed tickets.")
    if fresh:
        print(f"Types: {count('Type')}. Statuses: {count('Status')}. Assignees: {count('Assignee')}.")
    print("\n## Changed tickets\n\n" + ("\n".join(log_lines) or "None."))
    print("\n## New epics\n")
    for epic in new_epics:
        first = next(r for r in result if r["Epic"].lower() == epic)
        dates = f"{first['Start Date'] or '?'} to {first['End Date'] or '?'}"
        print(f"- {first['Epic']}: {sizes[epic]} tickets. PMS sets the epic dates to {dates} and the status to To Do.")
        if "?" in dates:
            print("  [WARN] No ticket has both dates. The import fails if the PMS project has no dates.")
    if not new_epics:
        print("None.")
    print("\n## Skipped commits\n\n" + ("\n".join(f"- {commits[h]['short']}: {r}" for h, r in skipped.items()) or "None."))
    print("\n## For the user to decide\n")
    touched = {r["Backlog_ID"] for r in changed}
    for row in rows:
        if row["Status"].lower() not in CLOSED and row["Backlog_ID"] not in touched:
            print(f"- {row['Backlog_ID']} stays {row['Status']}: {row['Title']}")
    left = sum(1 for r in rows if r["Status"].lower() in CLOSED
               and not all((r[f] or wanted.get(r["Backlog_ID"], {}).get(f)) for f in ("Start Date", "End Date")))
    print(f"- {left} closed tickets still have a blank date.")
    print(f"- {sum(1 for r in fresh if not r['Start Date'])} new tickets have no start date. All new tickets have a blank estimate.")
    print(f"- {sum(1 for i in plan.get('tickets', []) if i.get('changelog') and not i.get('commits'))} new tickets have the default assignee.")
    if early:
        print(f"- {early} commits before {args.since} are left out.")
    if stale:
        print(f"- {len(stale)} referenced commits are not in the repository.")
    old = {r["Title"].lower() for r in rows}
    for title in (r["Title"] for r in fresh if r["Title"].lower() in old):
        print(f"- The title {title!r} is also the title of an existing ticket.")
    if fresh:
        print("\nImport this file one time only. A second import makes all new tickets again.")


def check(args):
    config = load_config()
    problems = check_rows(read_sheet(args.file), config["statuses"])
    if problems:
        fail(problems)
    print("All rows pass the PMS rules.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, function in (("init", init), ("scan", scan), ("build", build)):
        sub = commands.add_parser(name)
        sub.set_defaults(run=function)
        sub.add_argument("--export", required=True, help="the .xlsx export from PMS")
        sub.add_argument("--repo", default=".", help="the git repository")
        sub.add_argument("--branch", help="the default branch, if the script finds the wrong one")
        if name != "init":
            sub.add_argument("--since", help="leave out commits before this date (YYYY-MM-DD)")
        if name == "build":
            sub.add_argument("--plan", required=True)
            sub.add_argument("--out", required=True)
    sub = commands.add_parser("check")
    sub.set_defaults(run=check)
    sub.add_argument("file")
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
