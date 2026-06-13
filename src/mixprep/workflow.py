"""Small resumable workflow runner for MixPrep orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from time import perf_counter
from typing import Any, Callable, Mapping, MutableMapping, Sequence


WorkflowContext = MutableMapping[str, Any]
WorkflowRunFunction = Callable[[WorkflowContext], Mapping[str, Any] | None]


@dataclass(frozen=True)
class WorkflowStep:
    """One ordered workflow operation."""

    name: str
    run: WorkflowRunFunction
    can_skip: bool = False


@dataclass(frozen=True)
class WorkflowStepResult:
    """Timing and status for one workflow step."""

    name: str
    status: str
    duration_seconds: float
    summary: Mapping[str, Any]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "duration_seconds": self.duration_seconds,
            "summary": dict(self.summary),
            "error": self.error,
        }


@dataclass(frozen=True)
class WorkflowResult:
    """Result for a full workflow run."""

    name: str
    status: str
    started_at: str
    finished_at: str
    duration_seconds: float
    steps: tuple[WorkflowStepResult, ...]
    context: Mapping[str, Any]

    def report_dict(self) -> dict[str, Any]:
        return {
            "workflow": self.name,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_seconds": self.duration_seconds,
            "steps": [step.to_dict() for step in self.steps],
            "summary": summarize_operations(self.steps),
        }


def run_workflow(
    steps: Sequence[WorkflowStep],
    *,
    name: str = "mixprep",
    context: WorkflowContext | None = None,
    completed_steps: Sequence[str] = (),
) -> WorkflowResult:
    """Run ordered workflow steps, stopping at the first failure.

    `completed_steps` provides resumability: a step whose name is listed there is
    marked skipped when its `can_skip` flag allows it.
    """
    state: WorkflowContext = context if context is not None else {}
    completed = set(completed_steps)
    started_at = _now()
    start = perf_counter()
    results: list[WorkflowStepResult] = []
    status = "completed"

    for step in steps:
        if step.can_skip and step.name in completed:
            results.append(
                WorkflowStepResult(
                    name=step.name,
                    status="skipped",
                    duration_seconds=0.0,
                    summary={"reason": "already completed"},
                )
            )
            continue

        step_start = perf_counter()
        try:
            summary = step.run(state) or {}
        except Exception as exc:
            results.append(
                WorkflowStepResult(
                    name=step.name,
                    status="failed",
                    duration_seconds=perf_counter() - step_start,
                    summary={},
                    error=str(exc),
                )
            )
            status = "failed"
            break
        results.append(
            WorkflowStepResult(
                name=step.name,
                status="completed",
                duration_seconds=perf_counter() - step_start,
                summary=dict(summary),
            )
        )

    return WorkflowResult(
        name=name,
        status=status,
        started_at=started_at,
        finished_at=_now(),
        duration_seconds=perf_counter() - start,
        steps=tuple(results),
        context=dict(state),
    )


def summarize_operations(steps: Sequence[WorkflowStepResult]) -> dict[str, int]:
    """Count workflow operations by status."""
    summary = {"completed": 0, "skipped": 0, "failed": 0, "pending": 0}
    for step in steps:
        if step.status in summary:
            summary[step.status] += 1
    return summary


def generate_workflow_report(result: WorkflowResult) -> dict[str, Any]:
    """Return a serializable workflow report dictionary."""
    return result.report_dict()


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
