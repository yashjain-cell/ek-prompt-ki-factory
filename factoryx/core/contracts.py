"""Structured task contracts: what an agent receives, and the validated shapes it must return."""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class TaskContract(BaseModel):
    """Input handed to an agent. Persisted verbatim with the task."""
    role: str
    objective: str
    acceptance_criteria: list[str] = []
    constraints: list[str] = []
    context: dict = {}
    depends_on: list[str] = []          # task ids that must be 'done' first


class AnalysisOutput(BaseModel):
    summary: str = Field(min_length=1)
    tech_stack: list[str] = []
    relevant_files: list[str] = []
    risks: list[str] = []
    open_questions: list[str] = []


class FileChange(BaseModel):
    path: str = Field(min_length=1)          # repository-relative, forward slashes
    action: Literal["write", "delete"]
    content: str | None = None               # full new file content for 'write'


class CodeOutput(BaseModel):
    summary: str = Field(min_length=1)
    changes: list[FileChange] = Field(min_length=1, max_length=30)
    notes: list[str] = []


class ReviewFinding(BaseModel):
    severity: Literal["critical", "major", "minor"]
    file: str | None = None
    line: int | None = None
    requirement: str | None = None          # the acceptance criterion / requirement it relates to
    message: str = Field(min_length=1)


class CriterionVerdict(BaseModel):
    id: str = Field(min_length=1)            # the id given in context.acceptance_criteria
    met: bool
    evidence: str = ""                       # where it is shown: file:line in the diff, or the check proving it


class ReviewOutput(BaseModel):
    summary: str = Field(min_length=1)
    findings: list[ReviewFinding] = []
    criteria: list[CriterionVerdict] = []


class PlannedTask(BaseModel):
    title: str = Field(min_length=1)
    role: Literal["coder", "tester"]
    objective: str = Field(min_length=1)
    acceptance_criteria: list[str] = Field(min_length=1)
    files: list[str] = []
    depends_on: list[int] = []          # indices into PlanOutput.tasks


class PlanOutput(BaseModel):
    summary: str = Field(min_length=1)
    tasks: list[PlannedTask] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _acyclic(self):
        for i, t in enumerate(self.tasks):
            if any(d < 0 or d >= i for d in t.depends_on):
                # requiring d < i guarantees an acyclic plan
                raise ValueError(f"task {i}: depends_on must reference earlier tasks only")
        return self
