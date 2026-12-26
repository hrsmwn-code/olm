"""Exercise the actual workflow release selector against a stubbed `gh`."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

# Stands in for `gh api <path> --jq <filter>`: runs the workflow's real filter
# over a fixture, so the filter itself is under test.
GH_STUB = """#!/usr/bin/env bash
[ "$1" = api ] && [ "$3" = --jq ] || exit 2
jq -r "$4" "$GH_FIXTURE"
"""


def release(tag, prerelease=False, draft=False):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft}


class ReleaseTagTest(unittest.TestCase):
    def select(self, releases, git_tags=()):
        workflow = Path(__file__).resolve().parents[1] / "workflows/fork-fallback.yml"
        selector = next(line.strip() for line in workflow.read_text().splitlines()
                        if '[ -n "$tag" ] || tag=' in line)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bin").mkdir()
            gh = root / "bin/gh"
            gh.write_text(GH_STUB)
            gh.chmod(0o755)
            (root / "releases.json").write_text(json.dumps(releases))
            env = dict(os.environ, PATH=f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}",
                       GH_FIXTURE=str(root / "releases.json"),
                       GIT_AUTHOR_NAME="test", GIT_AUTHOR_EMAIL="test@example.com",
                       GIT_COMMITTER_NAME="test", GIT_COMMITTER_EMAIL="test@example.com")
            for args in (["init"], ["commit", "--allow-empty", "-m", "fixture"],
                         *(["tag", tag] for tag in git_tags)):
                subprocess.run(["git", *args], cwd=root, env=env, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            result = subprocess.run(
                ["bash", "-eo", "pipefail", "-c", 'tag=""\n' + selector + '\nprintf "%s" "$tag"'],
                cwd=root, env=env, check=True, capture_output=True, text=True)
            return result.stdout

    def test_latest_stable_release(self):
        cases = [
            (["1.9.1", "1.10.1"], "1.10.1"),
            (["1.10.1", "v1.10.2"], "v1.10.2"),
            (["v1.9.1", "1.10.2"], "1.10.2"),
            (["1.10.1", "v1.10.2", "1.10.2"], "1.10.2"),
            (["v1.9.1", "v1.10.2", "1.10.3-rc.1", "1.10.9-fallback.1",
              "release-99.0.0", "v1.10.99junk"], "v1.10.2"),
        ]
        for tags, expected in cases:
            with self.subTest(tags=tags):
                self.assertEqual(self.select([release(t) for t in tags]), expected)

    def test_ignores_tag_without_release(self):
        # upstream pushes the Go module tag (v1.12.0) before the release
        self.assertEqual(
            self.select([release("1.11.2")], git_tags=["1.11.2", "v1.11.2", "v1.12.0"]), "1.11.2")

    def test_ignores_prereleases_and_drafts(self):
        self.assertEqual(
            self.select([release("1.13.0", draft=True), release("1.12.0", prerelease=True),
                         release("1.11.2")]), "1.11.2")


if __name__ == "__main__":
    unittest.main()
