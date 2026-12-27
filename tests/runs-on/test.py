#!/usr/bin/env python3
"""Every workflow that a pull request calls runs where the caller says, and on GitHub's machine without a word.

    python3 tests/runs-on/test.py
"""
import pathlib
import unittest

import yaml

FILES = pathlib.Path(__file__).resolve().parents[2] / ".github/workflows"
CALLED = ("go-setup", "publish-report", "quality-coverage", "quality-go", "quality-secrets", "tested-once")


class RunsOn(unittest.TestCase):
    def test_the_caller_decides_and_github_is_the_default(self):
        for name in CALLED:
            with self.subTest(name):
                w = yaml.safe_load((FILES / f"{name}.yml").read_text())
                given = w[True]["workflow_call"]["inputs"]["runs_on"]  # YAML reads "on" as true
                self.assertEqual((given["type"], given["default"], given.get("required", False)), ("string", "ubuntu-latest", False))
                for job in w["jobs"].values():
                    self.assertEqual(job["runs-on"], "${{ startsWith(inputs.runs_on, '{') && fromJSON(inputs.runs_on) || inputs.runs_on || 'ubuntu-latest' }}")

    def test_this_public_repository_uses_only_githubs_machines(self):
        for file in FILES.glob("*.yml"):
            text = file.read_text()
            self.assertNotIn("self-hosted", text, file.name)
            self.assertNotIn("vars.", "\n".join(l for l in text.splitlines() if "runs-on:" in l), file.name)
        self.assertEqual({j["runs-on"] for j in yaml.safe_load((FILES / "test.yml").read_text())["jobs"].values()}, {"ubuntu-latest"})


if __name__ == "__main__":
    unittest.main()
