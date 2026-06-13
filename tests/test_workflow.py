from __future__ import annotations

import pytest

from mixprep.workflow import WorkflowStep, generate_workflow_report, run_workflow


def test_workflow_runs_steps_and_collects_summary() -> None:
    calls: list[str] = []

    def first(context):
        context["value"] = 1
        calls.append("first")
        return {"created": 1}

    def second(context):
        calls.append("second")
        return {"value": context["value"]}

    result = run_workflow([WorkflowStep("first", first), WorkflowStep("second", second)], name="test")
    report = generate_workflow_report(result)

    assert calls == ["first", "second"]
    assert result.status == "completed"
    assert report["workflow"] == "test"
    assert report["summary"]["completed"] == 2
    assert report["steps"][0]["summary"] == {"created": 1}


def test_workflow_stops_on_error() -> None:
    calls: list[str] = []

    def fail(context):
        calls.append("fail")
        raise RuntimeError("bad step")

    def after(context):
        calls.append("after")
        return {}

    result = run_workflow([WorkflowStep("fail", fail), WorkflowStep("after", after)])

    assert calls == ["fail"]
    assert result.status == "failed"
    assert result.steps[0].status == "failed"
    assert result.steps[0].error == "bad step"


def test_workflow_skips_completed_resumable_steps() -> None:
    def should_not_run(context):
        raise AssertionError("completed step should be skipped")

    result = run_workflow(
        [WorkflowStep("import", should_not_run, can_skip=True)],
        completed_steps=["import"],
    )

    assert result.status == "completed"
    assert result.steps[0].status == "skipped"

