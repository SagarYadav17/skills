import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import openpyxl

SCRIPT = Path(__file__).parents[1] / "scripts/pms_sync.py"
sys.path.insert(0, str(SCRIPT.parent))
import pms_sync  # noqa: E402

ANN = {"name": "Ann Lee", "email": "ann@example.com"}
BOB = {"name": "Bob Ray", "email": "bob@example.com"}


class SyncTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.repo = self.dir / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.config = self.dir / "config.json"
        self.config.write_text(json.dumps({
            "default_assignee": BOB, "legacy_statuses": {"Testing Pending": "Testing"},
            "authors": {"annlee": ANN, "bob": BOB},
        }))

    def git(self, *args, **env):
        done = subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True, text=True,
                              env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", **env})
        return done.stdout.strip()

    def commit(self, subject, date, author="annlee"):
        stamp = f"{date}T12:00:00"
        self.git("commit", "-q", "--allow-empty", "-m", subject, GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL="x@y.z",
                 GIT_COMMITTER_NAME=author, GIT_COMMITTER_EMAIL="x@y.z", GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)
        return self.git("rev-parse", "--short", "HEAD")

    def export(self, *rows):
        base = {"Assignee": "Ann Lee", "Assignee Email": "ann@example.com", "Status": "Done",
                "Type": "Story", "Priority": "Medium", "Project": "Shop", "Epic": "Core"}
        path = self.dir / "export.xlsx"
        pms_sync.write_sheet(path, [{**dict.fromkeys(pms_sync.HEADERS, ""), **base, **r} for r in rows])
        return path

    def run_script(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *map(str, args)], capture_output=True, text=True,
                              env={**os.environ, "PMS_TICKET_SYNC_CONFIG": str(self.config)})

    def build(self, export, plan, name="out.xlsx"):
        path = self.dir / "plan.json"
        path.write_text(json.dumps(plan))
        out = self.dir / name
        done = self.run_script("build", "--export", export, "--repo", self.repo, "--plan", path, "--out", out)
        return done, (pms_sync.read_sheet(out) if out.exists() else None)

    def ticket(self, title, *commits, **extra):
        return {"title": title, "description": "Do it.", "type": "Story", "epic": "Core", "commits": commits, **extra}

    def test_dates_author_and_status_come_from_commits(self):
        a = self.commit("one", "2026-01-02")
        b = self.commit("two", "2026-01-05", "bob")
        c = self.commit("three", "2026-01-09")
        self.git("checkout", "-q", "-b", "wip")
        d = self.commit("four", "2026-01-10", "bob")
        done, rows = self.build(self.export({"Backlog_ID": "S-1", "Title": "Old one"}),
                                {"tickets": [self.ticket("Merged work", b, a, c), self.ticket("Open work", d)]})
        self.assertEqual(done.returncode, 0, done.stderr)
        merged, open_ = rows
        self.assertEqual((merged["Start Date"], merged["End Date"], merged["Status"], merged["Assignee"]),
                         ("2026-01-02", "2026-01-09", "Done", "Ann Lee"))
        self.assertEqual((open_["End Date"], open_["Status"], open_["Assignee"]), ("", "In Progress", "Bob Ray"))
        self.assertEqual(merged["Backlog_ID"], "")

    def test_second_run_finds_nothing_new(self):
        a = self.commit("one", "2026-01-02")
        first = self.export({"Backlog_ID": "S-1", "Title": "Old one"})
        _, rows = self.build(first, {"tickets": [self.ticket("Work", a)]})
        again = self.export({"Backlog_ID": "S-1", "Title": "Old one"}, {**rows[0], "Backlog_ID": "S-2"})
        done, out = self.build(again, {}, "again.xlsx")
        self.assertIn("Nothing to import", done.stdout)
        self.assertIsNone(out)
        done, _ = self.build(again, {"tickets": [self.ticket("Work", a)]}, "dup.xlsx")
        self.assertIn("already has the ticket S-2", done.stderr)

    def test_each_commit_needs_a_ticket_or_a_reason(self):
        a = self.commit("one", "2026-01-02")
        self.commit("lost work", "2026-01-03")
        done, rows = self.build(self.export({"Backlog_ID": "S-1", "Title": "Old one"}),
                                {"tickets": [self.ticket("Work", a)]})
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("lost work", done.stderr)
        self.assertIsNone(rows)

    def test_update_row_holds_only_required_and_changed_cells(self):
        export = self.export(
            {"Backlog_ID": "S-1", "Title": "Pay: card, cash", "Description": "Text", "Estimated": "4"},
            {"Backlog_ID": "S-2", "Title": "Copy cart", "Status": "Testing Pending"},
            {"Backlog_ID": "S-3", "Title": "Search", "Status": "In Progress", "Start Date": "2026-01-01"},
            {"Backlog_ID": "S-4", "Title": "Same"})
        self.commit("one", "2026-01-02")
        done, rows = self.build(export, {"skip_branches": {}, "skip": {self.git("rev-parse", "HEAD"): "test"}, "updates": {
            "S-3": {"Status": "Done", "End Date": "2026-01-08", "reason": "merged"}}})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([r["Backlog_ID"] for r in rows], ["S-1", "S-2", "S-3"])
        self.assertEqual(rows[0]["Title"], "Pay - card / cash")
        self.assertEqual((rows[0]["Description"], rows[0]["Estimated"], rows[0]["Epic"]), ("", "", ""))
        self.assertEqual(rows[1]["Status"], "Testing")
        self.assertEqual((rows[2]["Status"], rows[2]["Start Date"], rows[2]["End Date"]), ("Done", "", "2026-01-08"))

    def test_existing_values_are_protected(self):
        self.commit("one", "2026-01-02")
        export = self.export({"Backlog_ID": "S-1", "Title": "Old one", "Start Date": "2026-01-01"},
                             {"Backlog_ID": "S-2", "Title": "In test", "Status": "Testing"})
        done, _ = self.build(export, {"updates": {
            "S-1": {"Start Date": "2025-01-01", "Title": "New", "reason": "x"},
            "S-2": {"Status": "Done", "reason": "x"}}})
        for message in ("Start Date is already", "Title of an existing ticket", "status Testing cannot change"):
            self.assertIn(message, done.stderr)

    def test_new_epic_needs_three_tickets_and_starts_with_a_dated_row(self):
        commits = [self.commit(str(n), f"2026-02-0{n}") for n in range(1, 4)]
        export = self.export({"Backlog_ID": "S-1", "Title": "Old one"})
        items = [self.ticket(f"Seo part {n}", c, epic="SEO") for n, c in enumerate(commits)]
        done, _ = self.build(export, {"tickets": items[:2], "skip": {commits[2]: "test"}})
        self.assertIn("New epic 'seo' has 2 tickets", done.stderr)
        early = {"title": "Early work", "description": "Do it.", "type": "Task", "epic": "SEO",
                 "changelog": "v1.0", "date": "2026-01-01"}
        done, rows = self.build(export, {"tickets": [early, *items]})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(rows[0]["Title"], "Seo part 0")
        self.assertEqual((rows[1]["Title"], rows[1]["Assignee"]), ("Early work", "Bob Ray"))

    def test_formula_text_stays_text(self):
        a = self.commit("one", "2026-01-02")
        self.build(self.export({"Backlog_ID": "S-1", "Title": "Old one"}),
                   {"tickets": [self.ticket("Work", a, description="=1+1")]})
        cell = openpyxl.load_workbook(self.dir / "out.xlsx").active["C2"]
        self.assertEqual(cell.data_type, "s")

    def test_rules_match_the_pms_import(self):
        row = {"row": 2, **dict.fromkeys(pms_sync.HEADERS, ""), "Title": "Good title", "Assignee": "A",
               "Status": "done", "Type": "Bug", "Priority": "low"}
        check = lambda **kw: pms_sync.check_rows([{**row, **kw}], pms_sync.STATUSES)
        self.assertEqual(check(), [])
        for bad in ({"Title": "a:b c"}, {"Title": "12345"}, {"Title": "ab"}, {"Status": "Testing Pending"},
                    {"Assignee": ""}, {"Type": "Epic"}, {"Start Date": "1/2/2026"},
                    {"Start Date": "02/01/2026", "End Date": "2026-01-01"}):
            self.assertEqual(len(check(**bad)), 1, bad)

    def test_scan_and_init(self):
        self.commit("one", "2026-01-02")
        self.commit("two", "2026-01-03", "stranger")
        export = self.export({"Backlog_ID": "S-1", "Title": "Broad work", "Status": "In Progress"})
        out = self.run_script("scan", "--export", export, "--repo", self.repo).stdout
        self.assertIn("2 commits without a ticket", out)
        self.assertIn("Authors not in the config: stranger", out)
        self.assertIn("S-1 | In Progress | ? to ? | Broad work | no commit reference", out)
        proposal = json.loads(self.run_script("init", "--export", export, "--repo", self.repo).stdout)
        self.assertEqual(proposal["authors"], {"annlee": ANN, "stranger": None})


if __name__ == "__main__":
    unittest.main()
