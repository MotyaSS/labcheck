"""Входная схема версии 1 и перевод ошибок в формат приложения."""

import re
from datetime import datetime
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from .domain import AIDeclaration, Submission, SubmissionError

NonBlank = Annotated[str, StringConstraints(pattern=r"\S")]


class StrictInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    @field_validator("*")
    @classmethod
    def check_encoding(cls, value: object) -> object:
        # JSON допускает экранированные непарные суррогаты. В UTF-8 их не сохранить.
        if isinstance(value, str):
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise ValueError("Недопустимый символ Unicode") from exc
        return value


class DeclarationInput(StrictInput):
    used: bool
    tool: str | None
    purpose: str | None
    verified_by_student: bool

    @model_validator(mode="after")
    def check_details(self) -> Self:
        if self.used and not (
            self.tool and self.tool.strip() and self.purpose and self.purpose.strip()
        ):
            raise ValueError("Укажите инструмент ИИ и цель использования")
        return self


class SubmissionInput(StrictInput):
    schema_version: int
    submission_id: NonBlank
    student_id: NonBlank
    assignment_id: NonBlank
    submitted_at: str
    text: str
    code: str
    template_id: NonBlank | None
    ai_declaration: DeclarationInput

    @field_validator("schema_version")
    @classmethod
    def check_version(cls, value: int) -> int:
        if value != 1:
            raise ValueError("Поддерживается версия схемы 1")
        return value

    @field_validator("submitted_at")
    @classmethod
    def check_timestamp(cls, value: str) -> str:
        # fromisoformat нормализует +03:60 до +04:00. Проверяем смещение до разбора.
        pattern = r"\d{4}-?\d{2}-?\d{2}[Tt ]\d{2}:?\d{2}(?::?\d{2}(?:[.,]\d+)?)?(?:Z|[+-]\d{2}(?::?[0-5]\d)?)"
        if re.fullmatch(pattern, value, re.ASCII):
            try:
                if datetime.fromisoformat(value).utcoffset() is not None:
                    return value
            except ValueError:
                pass
        raise ValueError("Ожидается дата и время ISO 8601 с часовым поясом")

    @model_validator(mode="after")
    def check_content(self) -> Self:
        if not self.text.strip() and not self.code.strip():
            raise ValueError("Нужен непустой текст или код")
        return self

    def to_domain(self) -> Submission:
        return Submission(
            **self.model_dump(exclude={"ai_declaration"}),
            ai_declaration=AIDeclaration(**self.ai_declaration.model_dump()),
        )


def parse_submission(raw: object) -> Submission:
    try:
        return SubmissionInput.model_validate(raw).to_domain()
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        field = ".".join(map(str, error["loc"]))
        message = error["msg"].removeprefix("Value error, ")
        if not field:
            field = "text/code" if error["type"] == "value_error" else "$"
        code = "schema_error"
        if field == "schema_version" and error["type"] == "value_error":
            code = "unsupported_version"
        if error["type"] == "string_pattern_mismatch":
            message = "Строка не должна быть пустой"
        raise SubmissionError(code, field, message) from exc
