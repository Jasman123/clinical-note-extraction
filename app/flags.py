"""Automatic uncertainty flags: a safety net, not a replacement for the model.

Flags written by the model are always kept. Code only adds what the model did
not mention, and returns those additions separately so that the evaluation can
tell what the model found by itself.
"""

import re
from typing import Literal

from app.guards import Change, words
from app.schema import ExtractionResult

Language = Literal["en", "de"]  # English for developers, German for doctors

# Wording in the note that signals uncertainty: (pattern, English, German).
MARKERS = [
    (r"\bV\.\s?a\.\s*\w*", "suspected only, not confirmed", "nur Verdacht, nicht bestätigt"),
    (r"\bnicht gesichert", "not confirmed", "nicht bestätigt"),
    (r"\bunleserlich\w*|\bunvollst(?:ä|ae)ndig\w*", "the note is illegible or incomplete", "Notiz ist unleserlich oder unvollständig"),
    (r"\bverifiziert", "the note itself asks for verification", "die Notiz verlangt selbst eine Überprüfung"),
    (r"\S*\?", "marked as doubtful in the note", "in der Notiz als fraglich markiert"),
    (r"\b\d{1,2}\.\d{1,2}\.(?!\d)", "date without a year", "Datum ohne Jahr"),
    (r"\b(?:\w+ )?liegt noch nicht vor", "document not available yet", "Dokument fehlt noch"),
    (r"\b(?:kommenden|n(?:ä|ae)chsten) \w+tag\b", "relative date, and the note is undated", "relatives Datum, und die Notiz ist undatiert"),
    (r"(?:\S+ ){0,2}\bbesprochen", "only discussed, not documented as prescribed or done", "nur besprochen, nicht als verordnet oder erledigt dokumentiert"),
    (r"\bselbst abgesetzt", "stopped by the patient, needs doctor verification", "vom Patienten selbst abgesetzt, ärztlich zu prüfen"),
]

# What clean() changed. The removed value is never repeated here; it is only in the log.
CHANGES = {
    "extraction_failed": ("Automatic extraction failed: read the original note", "Automatische Extraktion fehlgeschlagen: bitte Originalnotiz lesen"),
    "name_not_in_note": ("A medication was removed: its name is not in the note", "Ein Medikament wurde entfernt: Der Name steht nicht in der Notiz"),
    "doubtful_in_note": ("{name}: unclear in the note, dose and status unknown", "{name}: in der Notiz unklar, Dosis und Status unbekannt"),
    "dose_not_in_note": ("{name}: dose removed, not supported by the note", "{name}: Dosis entfernt, nicht durch die Notiz belegt"),
    "dose_missing": ("{name}: the note states a dose that was not extracted", "{name}: Die Notiz nennt eine Dosis, die nicht erfasst wurde"),
    "status_contradicts_note": ("{name}: status unclear, the note mentions stopping it", "{name}: Status unklar, die Notiz erwähnt ein Absetzen"),
    "symptom_not_in_note": ("A symptom was removed: not supported by the note", "Ein Symptom wurde entfernt: nicht durch die Notiz belegt"),
    "symptom_denied": ("A symptom was removed: the note denies it at least once", "Ein Symptom wurde entfernt: In der Notiz mindestens einmal verneint"),
    "follow_up_not_in_note": ("A follow-up action was removed: not supported by the note", "Eine Folgemaßnahme wurde entfernt: nicht durch die Notiz belegt"),
    "flag_not_in_note": ("A remark was removed: it contained a number that is not in the note", "Ein Hinweis wurde entfernt: Er enthielt eine Zahl, die nicht in der Notiz steht"),
}
UNCLEAR_STATUS = ("{name}: status is unclear", "{name}: Status ist unklar")
NO_DOSE = ("{name}: no clear dose in the note", "{name}: keine eindeutige Dosis in der Notiz")
NO_MEDICATION = (
    "Medication list is empty; this does not mean the patient takes none",
    "Medikamentenliste ist leer; das heißt nicht, dass keine Medikamente eingenommen werden",
)


def add_flags(
    result: ExtractionResult, note: str, log: list[Change], language: Language = "en"
) -> tuple[ExtractionResult, list[str]]:
    """Return the result with complete flags, and the flags that code had to add."""
    pick = 0 if language == "en" else 1
    added = [CHANGES[change.rule][pick].format(name=change.name) for change in log if change.rule in CHANGES]

    def mentioned(text: str) -> bool:
        """True if one flag already contains all words of the text, in any order."""
        wanted = set(words(text))
        flags = result.uncertainty_flags + added
        return any(wanted <= set(words(flag)) if wanted else text in flag for flag in flags)

    for pattern, *meaning in MARKERS:
        quotes = dict.fromkeys(match.strip() for match in re.findall(pattern, note, re.I))
        missing = [f"'{quote}'" for quote in quotes if not mentioned(quote)]
        if missing:
            added.append(f"{', '.join(missing)}: {meaning[pick]}")

    for med in result.medications:
        if mentioned(med.name):
            continue
        if med.status == "uncertain":
            added.append(UNCLEAR_STATUS[pick].format(name=med.name))
        if med.dose is None:
            added.append(NO_DOSE[pick].format(name=med.name))
    if not result.medications:
        added.append(NO_MEDICATION[pick])

    added = [flag for flag in dict.fromkeys(added) if flag not in result.uncertainty_flags]
    flags = list(dict.fromkeys(result.uncertainty_flags)) + added
    return result.model_copy(update={"uncertainty_flags": flags}), added
