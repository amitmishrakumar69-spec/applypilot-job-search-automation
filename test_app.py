import tempfile, os, unittest
from unittest.mock import patch

sandbox = tempfile.TemporaryDirectory()
os.environ["AJ_HOME"] = sandbox.name
import dashboard as app, inbox3, jobs


class TestApp(unittest.TestCase):
    def setUp(self):
        jobs.prefs.unlink(missing_ok=True)
        for table in ["jobs", "inbox3_seen", "inbox3_events"]:
            jobs.db.execute("delete from " + table)
        jobs.db.commit()

    def test_preference(self):
        self.assertTrue(jobs.accept("QA Team Lead", "Remote"))
        app.handle(
            "settings",
            dict(
                titles="product designer",
                locations="Remote, London",
                skills="figma, css",
            ),
        )
        self.assertTrue(jobs.accept("Senior Product Designer", "London"))
        self.assertFalse(jobs.accept("Senior Product Designer", "Berlin"))
        self.assertEqual(jobs.rank("Designer", "Figma expert")[0], 50)

    def test_duplicate(self):
        url = "https://example.org/job/1"
        app.handle("add", dict(company="Example", title="QA", url=url))
        i = jobs.db.execute("select id from jobs").fetchone()[0]
        app.handle("applied", dict(id=i))
        self.assertIn(
            "Already tracked", app.handle("add", dict(url=url + "?utm_source=news"))
        )
        self.assertNotIn(url, app.page("new"))

    def test_email(self):
        raw = b"Subject: Jobs\n\nhttps://www.linkedin.com/jobs/view/123456789"
        self.assertEqual(inbox3.ingest(raw), (1, 0))
        self.assertEqual(inbox3.ingest(raw), (0, 0))
        self.assertFalse(inbox3.direct("https://fake.example/jobs/123"))

    def test_html(self):
        jobs.add("Demo", "<b>Test</b>", "https://example.org/job/42")
        self.assertIn("&lt;b&gt;Test&lt;/b&gt;", app.page("new"))
        self.assertEqual(len(app.portals), 8)

    def test_unsafe_link(self):
        with self.assertRaises(ValueError):
            jobs.key("javascript:alert(1)")

    def test_failed_board_keeps_rows(self):
        jobs.add("Example", "QA", "https://example.org/job/2", src="greenhouse example")
        jobs.db.commit()
        with patch.object(
            jobs, "board", return_value=("greenhouse example", "Timeout", [])
        ):
            jobs.scan()
        self.assertEqual(
            jobs.db.execute("select status from jobs").fetchone()[0], "new"
        )

    def test_backup(self):
        self.assertIn("Verified", app.ctl.backup())
