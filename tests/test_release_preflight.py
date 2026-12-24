"""Exercise the release selection policy without network or credentials."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from release_preflight import find_preflight, REQUIRED, WORKFLOW

REPO = "example/mod"
SHA = "a" * 40


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.run = dict(id=19, path=WORKFLOW, event="workflow_dispatch", head_branch="main",
                        head_repository=dict(full_name=REPO), head_sha=SHA,
                        status="completed", conclusion="success")
        self.artifacts = [dict(name=name, id=i, expired=False, size_in_bytes=10,
                               digest="sha256:" + "f" * 64, workflow_run=dict(id=19, head_sha=SHA))
                          for i, name in enumerate(sorted(REQUIRED), 1)]

    def lookup(self):
        def api(path):
            if path.startswith("actions/workflows/release.yml/runs?"):
                self.assertIn("head_sha=" + SHA, path)
                return dict(workflow_runs=[self.run])
            self.assertEqual(path, "actions/runs/19/artifacts?per_page=100")
            return dict(artifacts=self.artifacts)
        return find_preflight(api, REPO, SHA)

    def test_selects_only_release_files(self):
        self.artifacts.append(dict(name="windows-checks"))
        self.assertEqual(self.lookup(), (19, [1, 2, 3, 4, 5, 6]))

    def test_requires_trusted_success(self):
        for field, value in dict(path="other.yml", event="pull_request", head_branch="other",
                                 head_sha="b" * 40, head_repository=dict(full_name="fork/mod"),
                                 status="in_progress", conclusion="failure").items():
            with self.subTest(field=field):
                old = self.run[field]
                self.run[field] = value
                self.assertIsNone(self.lookup())
                self.run[field] = old

    def test_requires_complete_artifacts_from_one_run(self):
        for field, value in dict(expired=True, size_in_bytes=0, digest=None,
                                 workflow_run=dict(id=20, head_sha=SHA)).items():
            with self.subTest(field=field):
                original = self.artifacts[0]
                self.artifacts[0] = dict(original, **{field: value})
                self.assertIsNone(self.lookup())
                self.artifacts[0] = original
        self.artifacts.append(self.artifacts[0])
        self.assertIsNone(self.lookup())
        self.artifacts.pop()
        self.artifacts.pop()
        self.assertIsNone(self.lookup())


if __name__ == "__main__":
    unittest.main()
