"""Shared data shapes: the strict five-field output schema, and one raw model reply.

The schema only guarantees the shape of the JSON. Whether the values are true
to the note is checked in app/guards.py, and field meanings are explained to
the model in the prompt (app/llm.py).
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

Language = Literal["en", "de"]  # of the flags: English for developers, German for doctors
MedicationStatus = Literal["active", "stopped", "prescribed", "uncertain"]


class StrictModel(BaseModel):
    """Rejects unknown fields and does not convert types (400 is not "400")."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Medication(StrictModel):
    name: str
    dose: str | None  # required, but null when the note gives no clear dose
    status: MedicationStatus


class ExtractionResult(StrictModel):
    symptoms: list[str]
    medications: list[Medication]
    allergies_or_warnings: list[str]
    follow_up_actions: list[str]
    uncertainty_flags: list[str]


@dataclass(frozen=True)
class ModelReply:
    """What one model call returns, before any checking."""

    content: str
    latency_ms: float = 0
    input_tokens: int = 0
    output_tokens: int = 0
