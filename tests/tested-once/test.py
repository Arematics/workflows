#!/usr/bin/env python3
"""Runs the script inside tested-once.yml against recorded answers of GitHub.

    python3 tests/tested-once/test.py

The script is taken out of the workflow file, so what is tested is what runs.
Every case starts from answers.json, a merge whose content was tested, and
changes one thing. One test takes the checks out of the script one by one and
expects the case that each of them is for to go wrong.
"""
import copy
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

import yaml

HERE = pathlib.Path(__file__).resolve().parent
WORKFLOW = HERE.parents[1] / ".github/workflows/tested-once.yml"
RECORDED = json.loads((HERE / "answers.json").read_text())

REPO = "repos/example/service/"
BEFORE, HEAD, MERGE = "1" * 40, "2" * 40, "3" * 40
TREE, OTHER = "a" * 40, "f" * 40
COMMIT = f"{REPO}git/commits/{MERGE}"
NEW_FILES = f"{REPO}git/trees/{TREE}"
OLD_FILES = f"{REPO}git/trees/{BEFORE}"
RUNS = f"{REPO}actions/runs?head_sha={HEAD}&event=pull_request&per_page=100"
JOBS = f"{REPO}actions/runs/70/jobs?per_page=100"
PROOF = f"{REPO}actions/runs/70/artifacts?name=tested-tree-{TREE}"
ALL = (COMMIT, NEW_FILES, OLD_FILES, RUNS, JOBS, PROOF)


def steps():
    return {s.get("id"): s for s in yaml.safe_load(WORKFLOW.read_text())["jobs"]["look"]["steps"]}


def run(script, answers, **env):
    """Runs a step as GitHub does (shell: bash) and gives its outputs and its summary."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        (tmp / "answers.json").write_text(json.dumps(answers))
        (tmp / "step.sh").write_text(script)
        for name in ("output", "summary"):
            (tmp / name).touch()
        done = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(tmp / "step.sh")],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": f"{HERE}:{os.environ['PATH']}",
                "ANSWERS": str(tmp / "answers.json"),
                "GITHUB_OUTPUT": str(tmp / "output"),
                "GITHUB_STEP_SUMMARY": str(tmp / "summary"),
                "GITHUB_SERVER_URL": "https://github.com",
                "GITHUB_REPOSITORY": "example/service",
                "GITHUB_WORKFLOW_REF": "example/service/.github/workflows/ci.yml@refs/heads/master",
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_SHA": MERGE,
                "BEFORE": BEFORE,
                "MAY_BE_SKIPPED": "",
                "WAIT": "0",
                **env,
            },
        )
        lines = (tmp / "output").read_text().splitlines()
        return done, dict(line.split("=", 1) for line in lines), (tmp / "summary").read_text()


def ci_run(answers):
    return answers[RUNS]["workflow_runs"][1]


def another_run(answers, **changed):
    """A second run of the same workflow for the same commit, newer than run 70."""
    answers[RUNS]["workflow_runs"].append({**ci_run(answers), "id": 72, **changed})


def only_another_workflow_passed(answers):
    """Run 71 passed and tested the same content, but it is of extension.yml."""
    ci_run(answers).update(conclusion="failure")
    for path in (JOBS, PROOF):
        answers[path.replace("/70/", "/71/")] = answers[path]


def of_run(**changed):
    return lambda a: ci_run(a).update(changed)


def of_commit(**changed):
    return lambda a: a[COMMIT].update(changed)


def job(**changed):
    return lambda a: a[JOBS]["jobs"][1].update(changed)


def one_more_job(name, conclusion):
    """GitHub names a skipped job that calls a workflow "report", and "report / publish" if it ran."""

    def change(answers):
        answers[JOBS]["jobs"].append({"name": name, "status": "completed", "conclusion": conclusion})
        answers[JOBS]["total_count"] += 1

    return change


def both(*changes):
    return lambda a: [change(a) for change in changes]


def gone(path):
    return lambda a: a.pop(path)


def garbled(path):
    return lambda a: a.update({path: "<html>maintenance</html>"})


def empty(path):
    return lambda a: a.update({path: ""})


# What is different, how, what the environment says, and the reason that has to be given.
EVERYTHING_RUNS = [
    # The content is not the tested one.
    ("the base moved after the test", lambda a: a[PROOF].update(total_count=0, artifacts=[]), {}, "not known to have tested"),
    ("the artifact has another name", lambda a: a[PROOF]["artifacts"][0].update(name=f"tested-tree-{OTHER}"), {}, "not known to have tested"),
    ("the proof has expired", lambda a: a[PROOF]["artifacts"][0].update(expired=True), {}, "not known to have tested"),
    # The run is no full green one.
    ("the run failed", of_run(conclusion="failure"), {}, "ended with failure"),
    ("the run was cancelled", of_run(conclusion="cancelled"), {}, "ended with cancelled"),
    ("the run is still going on", of_run(status="in_progress", conclusion=None), {}, "ended with nothing yet"),
    ("the failed jobs were started again", of_run(run_attempt=2), {}, "more than one attempt"),
    ("a job of the run was skipped", job(conclusion="skipped"), {}, "not every job"),
    ("a job of the run failed all the same", job(conclusion="failure"), {}, "not every job"),
    ("a job of the run has not ended", job(conclusion=None), {}, "not every job"),
    # What may be skipped is only that, only skipped, and only if master says so.
    ("a job was skipped that nobody named", one_more_job("report", "skipped"), {}, "not every job"),
    ("another job was skipped than the named one", one_more_job("coverage", "skipped"), {"MAY_BE_SKIPPED": "report"}, "not every job"),
    ("another job was skipped beside the named one", both(one_more_job("report", "skipped"), job(conclusion="skipped")), {"MAY_BE_SKIPPED": "report"}, "not every job"),
    ("the named job failed", one_more_job("report", "failure"), {"MAY_BE_SKIPPED": "report"}, "not every job"),
    ("the named job was cancelled", one_more_job("report", "cancelled"), {"MAY_BE_SKIPPED": "report"}, "not every job"),
    ("the named job has not ended", one_more_job("report", None), {"MAY_BE_SKIPPED": "report"}, "not every job"),
    ("the name is mistyped", one_more_job("report", "skipped"), {"MAY_BE_SKIPPED": "reprot"}, "not every job"),
    ("the name is only the beginning", one_more_job("report", "skipped"), {"MAY_BE_SKIPPED": "rep"}, "not every job"),
    ("the name is a pattern", one_more_job("report", "skipped"), {"MAY_BE_SKIPPED": ".*"}, "not every job"),
    ("the name is written otherwise", one_more_job("report", "skipped"), {"MAY_BE_SKIPPED": "Report"}, "not every job"),
    (
        "the pull request itself named the job",
        both(one_more_job("test-all", "skipped"), lambda a: a[NEW_FILES]["tree"][0].update(sha=OTHER)),
        {"MAY_BE_SKIPPED": "test-all"},
        "workflow files",
    ),
    ("the run has more jobs than were listed", lambda a: a[JOBS].update(total_count=101), {}, "not every job"),
    ("the run has no jobs", lambda a: a[JOBS].update(total_count=0, jobs=[]), {}, "not every job"),
    ("a newer run of the same commit failed", lambda a: another_run(a, conclusion="failure"), {}, "ended with failure"),
    # The run is not one of this workflow for a pull request of this repository.
    ("the run came from a fork", of_run(head_repository={"full_name": "somebody/service"}), {}, "fork"),
    ("the fork is gone", of_run(head_repository=None), {}, "fork"),
    ("the run was of another workflow file", of_run(path=".github/workflows/lint.yml"), {}, "no pull request run"),
    ("only another workflow passed", only_another_workflow_passed, {}, "ended with failure"),
    ("the run was for a push", of_run(event="push"), {}, "no pull request run"),
    ("the run was for another commit", of_run(head_sha=OTHER), {}, "no pull request run"),
    ("there was no run", lambda a: a[RUNS].update(total_count=0, workflow_runs=[]), {}, "no pull request run"),
    # The workflow files are others than before.
    ("a workflow file was changed", lambda a: a[NEW_FILES]["tree"][0].update(sha=OTHER), {}, "workflow files"),
    ("there were no workflow files before", lambda a: a[OLD_FILES]["tree"].pop(0), {}, "workflow files"),
    ("no workflow files are listed", lambda a: (a[OLD_FILES]["tree"].pop(0), a[NEW_FILES]["tree"].pop(0)), {}, "workflow files"),
    # The push is not the merge of one pull request.
    ("a commit was pushed by hand", of_commit(parents=[{"sha": BEFORE}]), {}, "not the merge"),
    ("the pull request was squashed", of_commit(parents=[{"sha": BEFORE}]), {}, "not the merge"),
    ("three branches were merged", of_commit(parents=[{"sha": BEFORE}, {"sha": HEAD}, {"sha": OTHER}]), {}, "not the merge"),
    ("several commits were pushed", lambda a: a.update({f"{REPO}git/trees/{OTHER}": a[OLD_FILES]}), {"BEFORE": OTHER}, "not the merge"),
    ("the branch is new", lambda a: None, {"BEFORE": "0" * 40}, "not the merge"),
    ("somebody merged by hand", of_commit(committer={"name": "Somebody", "email": "somebody@example.com"}), {}, "not made by GitHub"),
    ("somebody signed as GitHub", of_commit(verification={"verified": False, "reason": "unsigned"}), {}, "not made by GitHub"),
    # It was started otherwise.
    ("it is a pull request", lambda a: None, {"GITHUB_EVENT_NAME": "pull_request"}, "started by pull_request"),
    ("it was started by hand", lambda a: None, {"GITHUB_EVENT_NAME": "workflow_dispatch"}, "started by workflow_dispatch"),
    ("somebody asks for it again", lambda a: None, {"GITHUB_RUN_ATTEMPT": "2"}, "started again"),
    # GitHub does not say it.
    *(("GitHub refuses " + p, gone(p), {}, "did not answer") for p in ALL),
    *(("GitHub garbles " + p, garbled(p), {}, "did not answer") for p in ALL),
    *(("GitHub says nothing to " + p, empty(p), {}, "did not answer") for p in ALL),
    ("the commit has no tree", of_commit(tree={}), {}, "no content"),
]

# Every check of the script, what would be there if somebody lost it, and the case
# that then says "tested" and must not.
CHECKS = [
    ('[ "$GITHUB_EVENT_NAME" = push ]', "true", "it was started by hand"),
    ('[ "$GITHUB_RUN_ATTEMPT" = 1 ]', "true", "somebody asks for it again"),
    ("(.parents | length) == 2 and ", "", "three branches were merged"),
    (".parents[0].sha == $before", "true", "several commits were pushed"),
    ('.committer.email == "noreply@github.com" and ', "", "somebody merged by hand"),
    (".verification.verified == true", "true", "somebody signed as GitHub"),
    ('[ -n "$files" ] && ', "", "no workflow files are listed"),
    ('[ "$files" = "$(workflow_files)" ]', "true", "a workflow file was changed"),
    (".path == $path and ", "", "only another workflow passed"),
    ('.event == "pull_request" and ', "", "the run was for a push"),
    (".head_sha == $head", "true", "the run was for another commit"),
    ("max_by(.id)", "min_by(.id)", "a newer run of the same commit failed"),
    (".head_repository.full_name == $repo", "true", "the run came from a fork"),
    ('[ "$end" = success ]', "true", "the run was cancelled"),
    (".run_attempt == 1", "true", "the failed jobs were started again"),
    ("(.jobs | length) > 0 and ", "", "the run has no jobs"),
    (".total_count == (.jobs | length) and ", "", "the run has more jobs than were listed"),
    ('.conclusion == "skipped" and ', "", "the named job failed"),
    ("IN(.name; $may[])", "true", "another job was skipped than the named one"),
    (".name == $name and ", "", "the artifact has another name"),
    (".expired == false", "true", "the proof has expired"),
]


def answers_with(change):
    answers = copy.deepcopy(RECORDED)
    change(answers)
    return answers


class TestedOnce(unittest.TestCase):
    def setUp(self):
        self.script = steps()["look"]["run"]

    def test_the_content_is_not_tested_again(self):
        done, out, summary = run(self.script, RECORDED)
        self.assertEqual((done.returncode, out), (0, {"tested": "true", "run_id": "70"}), done.stderr)
        # Who looks at the skipped jobs reads why, and where the tests are.
        self.assertIn("https://github.com/example/service/actions/runs/70", summary)
        self.assertIn(TREE, summary)

    def test_an_older_failed_run_does_no_harm(self):
        answers = answers_with(lambda a: another_run(a, id=69, conclusion="failure"))
        self.assertEqual(run(self.script, answers)[1], {"tested": "true", "run_id": "70"})

    def test_a_job_that_may_be_skipped(self):
        for name, change, may in (
            ("it was skipped", one_more_job("report", "skipped"), "report"),
            ("it ran all the same", one_more_job("report / publish", "success"), "report"),
            ("there is no such job", lambda a: None, "report"),
            ("several, one with a comma", both(one_more_job("report", "skipped"), one_more_job("Lint, Format & Test", "skipped")), "Lint, Format & Test\n  report  \n\n"),
        ):
            with self.subTest(name):
                done, out, _ = run(self.script, answers_with(change), MAY_BE_SKIPPED=may)
                self.assertEqual((done.returncode, out), (0, {"tested": "true", "run_id": "70"}), done.stderr)

    def test_what_was_skipped_is_said(self):
        answers = answers_with(one_more_job("report", "skipped"))
        self.assertIn("Skipped there, as this workflow allows: report.", run(self.script, answers, MAY_BE_SKIPPED="report")[2])
        self.assertNotIn("Skipped there", run(self.script, RECORDED, MAY_BE_SKIPPED="report")[2])

    def test_no_job_may_be_skipped_unless_the_caller_says_so(self):
        # YAML reads the key "on" as true.
        given = yaml.safe_load(WORKFLOW.read_text())[True]["workflow_call"]["inputs"]["may_be_skipped"]
        self.assertEqual((given["type"], given["default"]), ("string", ""))
        self.assertEqual(steps()["look"]["env"]["MAY_BE_SKIPPED"], "${{ inputs.may_be_skipped }}")

    def test_everything_runs(self):
        for name, change, env, why in EVERYTHING_RUNS:
            with self.subTest(name):
                done, out, summary = run(self.script, answers_with(change), **env)
                self.assertEqual((done.returncode, out), (0, {"tested": "false"}), done.stderr)
                self.assertIn(why, summary)

    def test_each_check_is_needed(self):
        cases = {name: (change, env) for name, change, env, _ in EVERYTHING_RUNS}
        for check, without, case in CHECKS:
            with self.subTest(check):
                self.assertEqual(self.script.count(check), 1)
                change, env = cases[case]
                _, out, _ = run(self.script.replace(check, without), answers_with(change), **env)
                self.assertEqual(out["tested"], "true", f"without the check, {case!r} still says no")

    def test_a_pull_request_says_what_it_tests(self):
        script = steps()["tree"]["run"]
        done, out, _ = run(script, RECORDED, GITHUB_EVENT_NAME="pull_request")
        self.assertEqual((done.returncode, out), (0, {"tree": TREE}), done.stderr)
        for name, change in (("refused", gone(COMMIT)), ("garbled", garbled(COMMIT)), ("no tree", of_commit(tree={}))):
            with self.subTest(name):
                done, out, _ = run(script, answers_with(change), GITHUB_EVENT_NAME="pull_request")
                self.assertNotEqual(done.returncode, 0)
                self.assertEqual(out, {})

    def test_no_step_can_hold_up_the_tests(self):
        for step in steps().values():
            self.assertIs(step["continue-on-error"], True)


if __name__ == "__main__":
    unittest.main()
