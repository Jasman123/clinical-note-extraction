"""The extraction loop: ask, validate, ground, retry at most twice, then clean and flag."""

from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import ValidationError

from app.flags import add_flags
from app.guards import Change, clean, ground
from app.schema import ExtractionResult, Language, ModelReply

MAX_CALLS = 3  # one first try and two retries, shared by validate() and ground()

# ask(note, previous answer, errors in it) -> the model's reply
Ask = Callable[[str, str | None, list[str]], ModelReply]


@dataclass
class Extraction:
    """The five-field result, plus what the evaluation needs to know about the run."""

    result: ExtractionResult
    scores: list[int | None]  # problems per call, 0 is best, None means invalid JSON or schema
    latency_ms: float
    input_tokens: int
    output_tokens: int
    first_answer: str  # raw text of the first reply, before any retry or cleaning
    guard_log: list[Change] = field(default_factory=list)
    flags_added: list[str] = field(default_factory=list)
    used_fallback: bool = False


def validate(raw: str) -> tuple[ExtractionResult | None, list[str]]:
    """Check the shape of the answer: a result, or the errors to send back."""
    try:
        return ExtractionResult.model_validate_json(raw), []
    except ValidationError as error:
        return None, [f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in error.errors()]


def fallback() -> tuple[ExtractionResult, list[Change]]:
    """An honest empty result. The log entry becomes a "read the original note" flag."""
    empty = ExtractionResult(
        symptoms=[], medications=[], allergies_or_warnings=[], follow_up_actions=[], uncertainty_flags=[]
    )
    return empty, [Change("extraction_failed", "all", None, None)]


def extract_note(note: str, ask: Ask, language: Language = "en") -> Extraction:
    """Extract one note. Errors raised by ask(), such as a server that is down, are not hidden."""
    replies: list[ModelReply] = []
    scores: list[int | None] = []
    best, best_score = None, None
    previous, errors = None, []

    for _ in range(MAX_CALLS):
        reply = ask(note, previous, errors)
        replies.append(reply)

        answer, errors = validate(reply.content)
        if answer:
            errors = ground(answer, note)
        score = len(errors) if answer else None
        scores.append(score)

        if answer and (best_score is None or score < best_score):
            best, best_score = answer, score
        if not errors or reply.content == previous:  # done, or the model only repeats itself
            break
        previous = reply.content

    result, log = clean(best, note) if best else fallback()
    result, flags_added = add_flags(result, note, log, language)
    return Extraction(
        result=result,
        scores=scores,
        latency_ms=sum(reply.latency_ms for reply in replies),
        input_tokens=sum(reply.input_tokens for reply in replies),
        output_tokens=sum(reply.output_tokens for reply in replies),
        first_answer=replies[0].content,
        guard_log=log,
        flags_added=flags_added,
        used_fallback=best is None,
    )
