"""The reusable scrub-scan workflows a public repository calls (skills/42, config#2093).

A public repository cannot call a reusable workflow stored in a private one, so the scan gate and
the post-time body scan are hosted here until agent-guardrails exists. These tests pin what a
caller needs: both workflows declare `workflow_call`, they resolve their own tools from the
repository they live in, the scripts they stage exist, and this repository calls the scan itself.
"""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
SCAN_WORKFLOW = WORKFLOWS / "scrub-scan.yml"
BODY_WORKFLOW = WORKFLOWS / "scrub-body-scan.yml"
CALLER_WORKFLOW = WORKFLOWS / "scrub.yml"


def triggers(workflow: dict) -> dict:
    on = workflow.get("on", workflow.get(True)) or {}
    return on if isinstance(on, dict) else {name: None for name in ([on] if isinstance(on, str) else on)}


class ReusableScanWorkflowTests(unittest.TestCase):
    def test_the_scan_workflow_is_callable(self):
        self.assertIn("workflow_call", triggers(yaml.safe_load(SCAN_WORKFLOW.read_text())))

    def test_the_body_scan_workflow_is_callable(self):
        self.assertIn("workflow_call", triggers(yaml.safe_load(BODY_WORKFLOW.read_text())))

    def test_both_check_out_their_own_source_not_the_caller(self):
        # skills/45: github.workflow_ref names the CALLER on a workflow_call, so the tools
        # checkout fetched the caller repo and scripts/scrub-scan.sh was missing. The job
        # context's workflow_* properties name the workflow file that defines the job.
        for path in (SCAN_WORKFLOW, BODY_WORKFLOW):
            with self.subTest(workflow=path.name):
                text = path.read_text()
                self.assertIn("${{ job.workflow_repository }}", text)
                self.assertNotIn("github.workflow_ref", text)

    def test_both_pin_their_tools_checkout_to_the_workflow_commit(self):
        # A branch ref would fetch that branch's tip, not the commit that defined the job.
        for path in (SCAN_WORKFLOW, BODY_WORKFLOW):
            with self.subTest(workflow=path.name):
                self.assertIn("${{ job.workflow_sha }}", path.read_text())

    def test_both_fail_loudly_when_their_source_does_not_resolve(self):
        # An empty repository input silently checks out the caller, which is the failure
        # this workflow must never report as a scan result.
        for path in (SCAN_WORKFLOW, BODY_WORKFLOW):
            with self.subTest(workflow=path.name):
                text = path.read_text()
                self.assertIn("id: tools-source", text)
                self.assertIn("cannot resolve its own source", text)
                self.assertIn("exit 1", text)

    def test_each_stages_the_scripts_it_runs_from_this_repository(self):
        staged = {
            SCAN_WORKFLOW.name: ["scripts/scrub-scan.sh", "scripts/public-safe.gitleaks.toml"],
            BODY_WORKFLOW.name: [
                "scripts/scrub-scan.sh",
                "scripts/scrub-body-scan.sh",
                "scripts/public-safe.gitleaks.toml",
            ],
        }
        for path in (SCAN_WORKFLOW, BODY_WORKFLOW):
            text = path.read_text()
            for script in staged[path.name]:
                with self.subTest(workflow=path.name, script=script):
                    self.assertIn(script, text)

    def test_the_scripts_and_rules_they_stage_exist(self):
        for name in ("scrub-scan.sh", "scrub-body-scan.sh", "public-safe.gitleaks.toml"):
            with self.subTest(file=name):
                self.assertTrue((ROOT / "scripts" / name).is_file())

    def test_the_scan_script_takes_the_repo_and_config_flags_the_workflow_passes(self):
        text = (ROOT / "scripts" / "scrub-scan.sh").read_text()
        self.assertIn("--repo", text)
        self.assertIn("--config", text)
        self.assertIn("--head", text)

    def test_the_scan_script_reads_the_caller_config_before_the_shared_one(self):
        text = (ROOT / "scripts" / "scrub-scan.sh").read_text()
        self.assertIn('"$repo/.gitleaks.toml"', text)

    def test_the_body_scan_reads_the_event_payload_as_a_file(self):
        text = (ROOT / "scripts" / "scrub-body-scan.sh").read_text()
        self.assertIn("--event-path", text)
        self.assertNotRegex(text, r"eval\s|bash -c")

    def test_neither_workflow_hard_codes_a_private_repository(self):
        # The workflows resolve their source from the job context, so no private repo is baked in.
        # Example comments may name this public repo; private source repos must not appear.
        for path in (SCAN_WORKFLOW, BODY_WORKFLOW):
            text = path.read_text()
            self.assertNotRegex(text, r"deanjstone(-hl)?/(config|argus|homelab|private|wiki|frontend)\b", path.name)


class CallerTests(unittest.TestCase):
    def test_this_repository_calls_the_scan_workflow(self):
        self.assertTrue(CALLER_WORKFLOW.is_file())
        workflow = yaml.safe_load(CALLER_WORKFLOW.read_text())
        uses = [job.get("uses", "") for job in workflow.get("jobs", {}).values()]
        self.assertIn("./.github/workflows/scrub-scan.yml", uses)

    def test_the_caller_runs_on_pull_requests_and_pushes_to_main(self):
        on = triggers(yaml.safe_load(CALLER_WORKFLOW.read_text()))
        self.assertIn("pull_request", on)
        self.assertIn("push", on)

    def test_the_caller_grants_only_read_access(self):
        workflow = yaml.safe_load(CALLER_WORKFLOW.read_text())
        self.assertEqual(workflow.get("permissions"), {"contents": "read"})
        self.assertNotRegex(CALLER_WORKFLOW.read_text(), r"secrets\.(?!GITHUB_TOKEN)")


class ReadmeTests(unittest.TestCase):
    def test_the_readme_names_the_hosted_workflows_and_their_callers(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("scrub-scan.yml", readme)
        self.assertIn("scrub-body-scan.yml", readme)
        self.assertIn("agent-guardrails", readme)


if __name__ == "__main__":
    unittest.main()
