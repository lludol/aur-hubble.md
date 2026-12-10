"""Regression checks for transient AUR outages in the update workflow."""

from pathlib import Path
import re
import unittest


WORKFLOW = Path(__file__).parents[1] / ".github" / "workflows" / "aur.yml"


def step_body(workflow: str, name: str) -> str:
    match = re.search(
        rf"^\s*- name: {re.escape(name)}\n(?P<body>.*?)(?=^\s*- name:|\Z)",
        workflow,
        flags=re.MULTILINE | re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"Workflow step not found: {name}")
    return match.group(0)


class AURAvailabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = WORKFLOW.read_text()

    def test_aur_maintenance_is_reported_without_failing_the_update(self) -> None:
        """A temporary AUR outage must be retried later, not fail the daily update."""
        for package in ("hubble.md", "hubble.md-bin"):
            with self.subTest(package=package):
                step = step_body(self.workflow, f"Push to AUR ({package})")
                clone = re.escape(
                    f"if ! git clone --depth 1 ssh://aur@aur.archlinux.org/{package}.git"
                )
                self.assertRegex(
                    step,
                    rf"{clone}.*?then\s+echo \"::warning::AUR is unavailable; will retry on the next run\.\"\s+exit 0\s+fi",
                )


class PackageUpdateRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = WORKFLOW.read_text()

    def test_package_updates_retry_after_transient_failure(self) -> None:
        """A transient GitHub download error in the action must be retried once."""
        for label, step_id in (
            ("hubble.md (source)", "src_update"),
            ("hubble.md-bin (binary)", "bin_update"),
        ):
            with self.subTest(package=label):
                first = step_body(self.workflow, f"Update {label}")
                self.assertIn(f"id: {step_id}", first)
                self.assertIn("continue-on-error: true", first)
                retry = step_body(self.workflow, f"Retry update {label}")
                self.assertIn(f"if: steps.{step_id}.outcome == 'failure'", retry)
                self.assertIn("uses: heyhusen/archlinux-package-action@", retry)
                self.assertNotIn("continue-on-error", retry)


class PkgrelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = WORKFLOW.read_text()

    def test_pkgrel_is_kept_for_unchanged_upstream_version(self) -> None:
        """A hand-bumped pkgrel must survive the daily run, or the fix is republished as <ver>-1."""
        self.assertNotRegex(self.workflow, r"pkgrel: 1\b")
        rel = step_body(self.workflow, "Compute pkgrel")
        self.assertIn('if [ "$cur_ver" = "$VER" ]; then rel="$cur_rel"; else rel=1; fi', rel)
        for label, key in (
            ("hubble.md (source)", "hubble_md"),
            ("hubble.md-bin (binary)", "hubble_md_bin"),
        ):
            for prefix in ("Update", "Retry update"):
                with self.subTest(step=f"{prefix} {label}"):
                    step = step_body(self.workflow, f"{prefix} {label}")
                    self.assertIn(f"pkgrel: ${{{{ steps.rel.outputs.{key} }}}}", step)


if __name__ == "__main__":
    unittest.main()
