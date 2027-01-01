"""Plain-Python checks of an answer against the source note.

Principle: better to say "unknown" than to invent. A value that cannot be
traced to the note is never presented as a fact.

- ground() only reports problems, so the model can try again.
- clean() is the only function that changes values, and it logs every change.

app/flags.py turns the log into flags for the reader. Allergies are not checked yet.
"""

import re
import unicodedata
from dataclasses import dataclass

from app.schema import ExtractionResult, Medication

# Number and unit, e.g. "12.5mg" or "400 mg". "5/12.5mg" and "5mg/ml" do not match.
STRENGTH = re.compile(r"\s*(\d+(?:[.,]\d+)?)\s*(mg|mcg|[µμ]g|g|ml|ie)(?![\w/])", re.I)
SCHEDULE = re.compile(r"\s*(\d-\d-\d(?:-\d)?|b\.\s?bed\.|einmalgabe)(?!\w)", re.I)
# Directly after the name: "...", "?", or a number followed by "?".
DOUBT = re.compile(r"\s*(?:\.{2,}|(?:\d+(?:[.,]\d+)?\s*[a-zµμ]*)?\s*\(?\?)")
CLAUSE_END = re.compile(r"[,;]|\.(?:\s|$)")
STOP_WORDS = ("abgesetzt",)

WORD = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+")
ENDINGS = ("en", "er", "es", "em", "e", "n", "s")
NEGATIONS = {"kein", "ohne"}  # compared after stem(), so "keine" and "keinen" count too
TIME_WORDS = {"seit", "tage", "woch", "monat", "jahr", "stund", "heut", "gester"}

RETRY_MESSAGES = {
    "name_not_in_note": "this name is not written in the note. Copy the name exactly as written.",
    "dose_not_in_note": "this dose is not written directly after the name in the note. Copy it exactly or use null.",
    "dose_missing": "dose is null, but the note states a dose directly after the name.",
    "status_contradicts_note": "the note says this medication was stopped. Check the status.",
    "symptom_not_in_note": "not every word of this symptom is written in the note. Copy it from the note or remove it.",
    "symptom_denied": "the note says the patient does not have this. Remove it.",
    "follow_up_not_in_note": "not every word and number of this action is written in the note. Copy it exactly.",
}


@dataclass(frozen=True)
class Change:
    """One entry of the guard log."""

    rule: str
    field: str
    before: str | None
    after: str | None
    name: str = ""  # medication name, if the medication itself was kept


def normalize(text: str) -> str:
    """Lower-case and treat ö/oe/o, ä/ae/a and ü/ue/u as the same letter."""
    text = unicodedata.normalize("NFKC", text).lower().replace("ß", "ss")
    for umlaut, digraph, letter in (("ä", "ae", "a"), ("ö", "oe", "o"), ("ü", "ue", "u")):
        text = text.replace(umlaut, letter).replace(digraph, letter)
    return " ".join(text.split())


def text_after_name(name: str, note: str) -> list[str]:
    """For every whole-word mention of the name, return the note text that follows it."""
    key = normalize(name).rstrip(" .?")
    if not key:
        return []
    note = normalize(note)
    mentions = re.finditer(rf"(?<![\w-]){re.escape(key)}(?![\w-])", note)
    return [note[mention.end() :] for mention in mentions]


def read_strength(text: str) -> str | None:
    """Return the strength at the start of the text in one spelling: "12,5 MG" -> "12.5mg"."""
    match = STRENGTH.match(normalize(text))
    return match[1].replace(",", ".") + match[2] if match else None


def medication_problems(med: Medication, note: str) -> list[str]:
    """Names of the rules this medication breaks. Keys match RETRY_MESSAGES."""
    mentions = text_after_name(med.name, note)
    if not mentions:
        return ["name_not_in_note"]
    if any(DOUBT.match(after) for after in mentions):
        settled = med.dose is None and med.status == "uncertain"
        return [] if settled else ["doubtful_in_note"]

    problems = []
    stated = {read_strength(after) for after in mentions} - {None}
    has_dose = bool(med.dose and med.dose.strip())
    if has_dose and read_strength(med.dose) not in stated:
        problems.append("dose_not_in_note")
    if not has_dose and stated:
        problems.append("dose_missing")

    stopped = any(word in CLAUSE_END.split(after)[0] for after in mentions for word in STOP_WORDS)
    if stopped and med.status not in ("stopped", "uncertain"):
        problems.append("status_contradicts_note")
    return problems


def drop_unproven_schedule(med: Medication, note: str) -> str:
    """Keep "5mg 1-0-0" only if the note says exactly that; otherwise return "5mg"."""
    strength = STRENGTH.match(med.dose)
    schedule = normalize(med.dose[strength.end() :]).replace(" ", "")
    for after in text_after_name(med.name, note):
        if read_strength(after) == read_strength(med.dose):
            found = SCHEDULE.match(after, STRENGTH.match(after).end())
            if found and found[1].replace(" ", "") == schedule:
                return med.dose
    return strength[0].strip()


def stem(word: str) -> str:
    """Cut a common German ending, so "trockenen" and "trockener" are the same word."""
    for ending in ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def words(text: str) -> list[str]:
    """Comparable words and numbers: "38,5" equals "38.5", and "14.05.2027" stays one number."""
    return [stem(word).replace(",", ".") for word in WORD.findall(normalize(text))]


def all_words_in_note(text: str, note: str) -> bool:
    return set(words(text)) <= set(words(note))


def split_at_negation(text_words: list[str]) -> tuple[list[str], list[str]]:
    """Words before and after the first "kein" or "ohne"."""
    for index, word in enumerate(text_words):
        if word in NEGATIONS:
            return text_words[:index], text_words[index + 1 :]
    return text_words, []


def symptom_problem(symptom: str, note: str) -> str | None:
    """Name of the rule this symptom breaks, or None."""
    if not all_words_in_note(symptom, note):
        return "symptom_not_in_note"

    # "kein" and "ohne" apply until the next comma or full stop. One denied mention is enough.
    denied = {
        word
        for clause in CLAUSE_END.split(normalize(note))
        for word in split_at_negation(words(clause))[1]
    }
    claimed, _ = split_at_negation(words(symptom))  # "Husten ohne Auswurf" claims only "Husten"
    main_words = {word for word in claimed if len(word) >= 4} - TIME_WORDS
    if not claimed or main_words & denied:
        return "symptom_denied"
    return None


def follow_up_problem(action: str, note: str) -> str | None:
    """Invented dates, weekdays, numbers and actions all contain a word the note does not have."""
    return None if all_words_in_note(action, note) else "follow_up_not_in_note"


def flag_problem(flag: str, note: str) -> str | None:
    """Flags are free text, but must not bring in a number the note does not have."""
    numbers = {word for word in words(flag) if word[0].isdigit()}
    return None if numbers <= set(words(note)) else "flag_not_in_note"


# Lists of plain text: field name -> the check for one item.
TEXT_CHECKS = {
    "symptoms": symptom_problem,
    "follow_up_actions": follow_up_problem,
    "uncertainty_flags": flag_problem,
}


def ground(answer: ExtractionResult, note: str) -> list[str]:
    """Report problems the model should fix. An empty list means no retry is needed."""
    errors = [
        f"medications[{index}] ({med.name!r}, {med.dose!r}, {med.status}): {RETRY_MESSAGES[problem]}"
        for index, med in enumerate(answer.medications)
        for problem in medication_problems(med, note)
        if problem in RETRY_MESSAGES  # the other rules are settled by clean(), not by a retry
    ]
    for field, find_problem in TEXT_CHECKS.items():
        for index, item in enumerate(getattr(answer, field)):
            problem = find_problem(item, note) if item.strip() else None
            if problem in RETRY_MESSAGES:
                errors.append(f"{field}[{index}] ({item!r}): {RETRY_MESSAGES[problem]}")
    return errors


def clean(answer: ExtractionResult, note: str) -> tuple[ExtractionResult, list[Change]]:
    """Replace everything that is still unproven with "unknown", and log it."""
    log: list[Change] = []
    medications = []
    for med in answer.medications:
        problems = medication_problems(med, note)
        if "name_not_in_note" in problems:
            log.append(Change("name_not_in_note", "medication", med.name, None))
            continue

        dose, status = med.dose, med.status
        if "doubtful_in_note" in problems:
            dose, status = None, "uncertain"
        elif "dose_not_in_note" in problems or not (dose and dose.strip()):
            dose = None
        else:
            dose = drop_unproven_schedule(med, note)
        if "status_contradicts_note" in problems:
            status = "uncertain"

        if dose != med.dose or "dose_missing" in problems:
            rule = next((p for p in problems if p != "status_contradicts_note"), "tidied")
            log.append(Change(rule, "dose", med.dose, dose, med.name))
        if status != med.status:
            log.append(Change(problems[-1], "status", med.status, status, med.name))
        medications.append(Medication(name=med.name, dose=dose, status=status))

    kept: dict[str, list[str]] = {field: [] for field in TEXT_CHECKS}
    for field, find_problem in TEXT_CHECKS.items():
        for item in getattr(answer, field):
            problem = find_problem(item, note) if item.strip() else "tidied"
            if problem:
                log.append(Change(problem, field, item, None))
            else:
                kept[field].append(item)
    return answer.model_copy(update={"medications": medications, **kept}), log
