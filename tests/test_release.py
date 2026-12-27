import os
import re
import shutil
import subprocess
import textwrap
import unittest
from pathlib import Path

from caption_forge import __version__

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
VERSION = re.search(
    r'^version = "(.+)"$', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M
).group(1)


def tag_check_script():
    """The shell script of the workflow step that compares the tag with the version."""
    match = re.search(r"name: Check the tag matches.*\n +run: \|\n((?: {10}.*\n)+)", WORKFLOW)
    return textwrap.dedent(match.group(1))


class ReleaseTests(unittest.TestCase):
    def test_package_version_matches_pyproject(self):
        self.assertEqual(__version__, VERSION)

    def test_runs_only_on_version_tags(self):
        triggers = WORKFLOW.split("\non:\n")[1].split("\npermissions:")[0]
        self.assertEqual(triggers.strip(), 'push:\n    tags: ["v*"]')

    def test_publishes_with_trusted_publishing(self):
        build, publish = WORKFLOW.split("\n  publish:\n")
        self.assertIn("needs: build", publish)
        self.assertIn("name: pypi", publish)
        self.assertIn("id-token: write", publish)
        self.assertIn("pypa/gh-action-pypi-publish@", publish)
        self.assertNotIn("id-token", build)
        self.assertNotIn("password", WORKFLOW)
        self.assertNotIn("secrets.", WORKFLOW)

    def test_ci_checks_the_same_build(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for command in ("python -m build", "twine check --strict dist/*"):
            self.assertIn(f"- run: {command}\n", WORKFLOW)
            self.assertIn(f"- run: {command}\n", ci)

    @unittest.skipUnless(shutil.which("bash") and os.name == "posix", "needs a POSIX shell")
    def test_tag_must_match_version(self):
        def run(tag):
            return subprocess.run(
                ["bash", "-e", "-c", tag_check_script()],
                cwd=ROOT,
                env={**os.environ, "GITHUB_REF_NAME": tag},
                capture_output=True,
            ).returncode

        self.assertEqual(run(f"v{VERSION}"), 0)
        self.assertNotEqual(run(f"v{VERSION}.post1"), 0)


if __name__ == "__main__":
    unittest.main()
