"""Quality gate (M05-T08): one test per condition. Pure function over stored facts."""
from factoryx.core.gate import task_verdict

TASK = {"id": "t1", "title": "Add hello", "role": "coder", "status": "done",
        "evidence": {"kind": "merged_commit", "merge_commit": "abc123"},
        "contract": {"acceptance_criteria": ["hello() returns 'hello'"]}}


def run_(kind="test", status="PASSED", round_=1, passed=3):
    return {"kind": kind, "status": status, "round": round_, "passed": passed if kind == "test" else None}


def review(findings=(), criteria=({"id": "C1", "met": True, "evidence": "app.py:2"},), crit_task="t1"):
    return {"result": {"summary": "s", "findings": list(findings), "criteria": list(criteria)},
            "contract": {"context": {"round": 1, "acceptance_criteria": [
                {"id": "C1", "task_id": crit_task, "text": "hello() returns 'hello'"}]}}}


def v(task=TASK, integrated=True, runs=(run_(),), rev="default"):
    r = task_verdict(task, integrated=integrated, runs=list(runs), review=review() if rev == "default" else rev)
    return r["status"], {k: c["state"] for k, c in r["conditions"].items()}


def test_all_evidence_present_is_verified():
    assert v() == ("VERIFIED", {"integrated": "pass", "tests": "pass", "review": "pass", "criteria": "pass"})


def test_not_integrated_blocks():
    assert v(integrated=False)[0] == "BLOCKED"


def test_task_not_done_is_unverified():
    assert v(task={**TASK, "status": "cancelled"})[1]["integrated"] == "missing"


def test_already_done_work_counts_as_integrated():
    assert v(task={**TASK, "evidence": {"kind": "no_changes"}}, integrated=False)[0] == "VERIFIED"


def test_failing_tests_block():
    assert v(runs=[run_(status="FAILED")]) == ("BLOCKED", {"integrated": "pass", "tests": "fail",
                                                            "review": "pass", "criteria": "pass"})


def test_no_tests_or_no_checks_is_unverified():
    assert v(runs=[run_(kind="lint")])[0] == "UNVERIFIED"
    assert v(runs=[])[0] == "UNVERIFIED"


def test_tests_that_could_not_run_are_unverified_never_passed():
    assert v(runs=[run_(status="NOT_RUN")])[1]["tests"] == "missing"


def test_build_and_lint_count_only_where_applicable():
    assert "build" not in v()[1]
    assert v(runs=[run_(), run_(kind="lint", status="FAILED")])[1]["lint"] == "fail"
    assert v(runs=[run_(), run_(kind="build", status="BLOCKED")])[0] == "UNVERIFIED"


def test_only_the_latest_round_counts():
    assert v(runs=[run_(status="FAILED", round_=1), run_(round_=2)])[0] == "VERIFIED"


def test_unreviewed_commit_is_unverified():
    s, c = v(rev=None)
    assert s == "UNVERIFIED" and c["review"] == c["criteria"] == "missing"


def test_open_major_finding_blocks():
    assert v(rev=review(findings=[{"severity": "major", "message": "x"}]))[1]["review"] == "fail"
    assert v(rev=review(findings=[{"severity": "minor", "message": "x"}]))[0] == "VERIFIED"


def test_criterion_not_met_blocks():
    assert v(rev=review(criteria=[{"id": "C1", "met": False, "evidence": ""}]))[0] == "BLOCKED"


def test_criterion_without_verdict_or_evidence_is_unverified():
    assert v(rev=review(criteria=[]))[1]["criteria"] == "missing"
    assert v(rev=review(criteria=[{"id": "C1", "met": True, "evidence": ""}]))[1]["criteria"] == "missing"
    assert v(rev=review(crit_task="other"))[1]["criteria"] == "missing"       # criteria of another task
