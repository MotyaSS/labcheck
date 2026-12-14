from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..schema import NonBlank, StrictInput
from .worker import AnalyzerName


class NotFound(Exception):
    """Отсутствующий и чужой объекты выглядят одинаково."""


class Conflict(Exception):
    pass


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    role: Literal["student", "teacher"]
    subject: NonBlank
    assignments: tuple[NonBlank, ...] = ()

    @property
    def scope(self) -> str:
        return f"{self.role}/{self.subject}"

    def check(self, student_id: str, assignment_id: str) -> None:
        allowed = (
            self.subject == student_id
            if self.role == "student"
            else assignment_id in self.assignments
        )
        if not allowed:
            raise NotFound


class StartRequest(StrictInput):
    analyzer_id: AnalyzerName
    idempotency_key: NonBlank = Field(max_length=128)
    threshold: float = Field(default=0.30, gt=0, le=1)
    k: int = Field(default=5, ge=1, le=20)
