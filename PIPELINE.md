# Pipeline design

Companion to [PLANNING.md](PLANNING.md). **Status: working document.** The open decisions are the unticked ones in section 8.

How to use it: read it step by step, then tick the decisions `D1`-`D18` in section 8 or edit them directly.

## 1. Complete flow

One function in `app/pipeline.py`, run once per note. This is a summary of the code:

```python
MAX_CALLS = 3

for _ in range(MAX_CALLS):
    reply = ask(note, previous, errors)        # the only step that uses AI
    answer, errors = validate(reply.content)   # is the shape of the JSON right?
    if answer:
        errors = ground(answer, note)          # does the content match the note? only reports
    # score = number of problems; the answer with the lowest score is kept as best
    if not errors or reply.content == previous:
        break                                  # done, or the model only repeats itself
    previous = reply.content

result, log = clean(best, note) if best else fallback()
result, flags_added = add_flags(result, note, log, language)
```

- **Budget:** 3 model calls per note (1 first try + 2 retries), shared by `validate` and `ground`.
- **Best answer:** every answer that passes `validate` gets a score, the number of its problems. The lowest score wins; on a tie, the earlier one. A good answer is not lost because a later try is worse or broken.
- **Early stop:** if the model repeats exactly the same answer.

## 2. Data produced

The pipeline function returns two things:

- **`result`:** JSON as the exercise asks, exactly 5 fields.
- **Metadata for the evaluation:**

| Content | Description |
|---|---|
| `scores` | number of problems per try; `None` means the shape of the JSON was wrong |
| `latency_ms`, tokens | sum over all tries |
| `first_answer` | raw text of the first reply, before any retry or cleaning |
| `guard_log` | values that were changed or removed, with the reason |
| `flags_added` | flags added by code, separate from the flags of the model |
| `used_fallback` | yes or no |

## 3. Step 1: `extract`

**Goal:** ask the model to propose an answer.

**In:** the note, the previous answer, and its `errors`. **Out:** raw answer, latency, tokens.

**How it works**

1. Build the messages: rules (system) and note (user). The note is delimited and treated as data, not as instructions.
2. On a retry, add the previous answer and the list of `errors`.
3. Call the model through `ChatOpenAI` with temperature 0, a token limit, a time limit, and structured output (see below).
4. Keep the answer, latency, and tokens. The answer is not judged here.

**Structured output with LangChain**

```python
llm.with_structured_output(
    ExtractionResult.model_json_schema(),   # the schema from Pydantic, not the class
    method="json_schema",
    strict=True,
    include_raw=True,
)
```

What is sent is the JSON schema from Pydantic, not the class `ExtractionResult` itself. This was tested with a fake server: when the class is passed, a wrong answer immediately becomes an exception, and the raw answer and its token counts are lost. Both are needed for the retry and the evaluation. Pydantic validation still happens in the `validate` step.

**Rules in the prompt**

- Copy words from the note. Do not translate, complete abbreviations, or calculate dates.
- `dose` is the strength of the medication, such as `5mg`. If a schedule is written directly after it, copy it too, such as `5mg 1-0-0`. Use `null` if the strength is missing or unclear.
- Meaning of the status:

| Status | Meaning |
|---|---|
| `active` | currently taken |
| `stopped` | no longer taken |
| `prescribed` | newly prescribed |
| `uncertain` | only discussed, or unclear |

- Denied symptoms ("kein ...") and diagnoses do not go into `symptoms`.
- An allergy is not a medication that is taken.

**If it fails**

| Event | Action |
|---|---|
| Server down, timeout, or key refused | `ModelUnavailable` with a clear message, without the API key. Does not go to `fallback` |
| Answer cut off by the token limit | LangChain raises `LengthFinishReasonError`; it is caught and counted as an invalid answer, then retried |

**Replay mode:** answers are read from `data/replay_thinking_off.json` or `data/replay_thinking_on.json`. The key is built from all messages that are sent (prompt, note, previous answer, and error messages). If the prompt changes, the recording no longer matches and must be made again. Changing `flag` does not break the recording. Changing `validate` or `ground` can break it if the error messages of a retry change.

**What you can control:** prompt, model, temperature, token limit, time limit.

## 4. Step 2: `validate`

**Goal:** make sure the shape of the answer is right. Whether the content is true is not checked yet.

**In:** the raw answer. **Out:** `answer` or `errors`.

**Checked with Pydantic**

1. The answer can be read as JSON.
2. All five fields are there, without extra fields.
3. The types are exact, without automatic conversion (the number `400` is not the string `"400mg"`).
4. `status` is one of the 4 options.

Empty strings and the format of a dose are not rejected here. `guards.py` handles them (D13, D14), so that one wrong value does not discard the whole answer.

**Examples**

| Model answer | Result | Message for the retry |
|---|---|---|
| `"status": "aktiv"` | rejected | status must be active, stopped, prescribed, or uncertain |
| `"dose": 400` | rejected | dose must be a string or null |
| no `uncertainty_flags` | rejected | the field uncertainty_flags is required |
| `Metformin`, `"1000mg"`, `active` | **passes** | the shape is right; `ground` catches the content |

**What you can control:** the schema and the number of retries.

## 5. Step 3: `ground`

**Goal:** make sure the content of the answer really comes from the note.

**In:** the answer and the note. **Out:** `errors` (retry if there are any). `ground` only reports. After the loop, `clean` changes values and produces the `result` and the `guard_log`.

**How it works**

1. Bring the note and the answer into the same spelling: lower case, `ä/ae`, `ö/oe`, `ü/ue`, spaces (`400 mg` = `400mg`).
2. Skip things whose answer is already certain (table A). They do not cause a retry and are settled by `clean`.
3. Check the rest (table B). If there is a problem and calls are left, send the `errors` and retry.
4. After the loop, `clean` applies table A and the final actions of table B.
5. Validate the result with Pydantic again.

**A. Fixed by `clean`, without a retry**

| Condition | Action |
|---|---|
| Medication name followed by `...`, or dose followed by `?` | dose `null`, status `uncertain`, + flag |
| Exactly the same medication listed twice | merged; the version with the schedule is kept (planned, not written yet) |
| Dose is an empty string | treated as `null`, then checked like any `null`; recorded in `guard_log` |
| Empty item in a list | removed; recorded in `guard_log` |
| Schedule in `dose` is unknown or does not match the note | cut off, only the strength stays; recorded in `guard_log` |

**B. Retry first**

| Problem | Final action when no calls are left |
|---|---|
| Medication name is empty, or is not a whole word in the note | medication removed + flag |
| Strength does not appear directly after the medication name, or has no unit | dose `null` + flag |
| Dose is `null`, although the note states it clearly | stays `null` + flag |
| Same medication with a different status | merged, status `uncertain`, + flag (planned, D6) |
| A word of a symptom is not in the note | symptom removed + flag |
| Symptom is denied ("kein ...") | symptom removed + flag |
| A word, number, or date in a follow-up is not in the note | item removed + flag |
| A word in an allergy or warning is not in the note | **still shown** + flag (planned, D8) |

**Content of `dose`: strength required, schedule as a bonus**

A schedule is accepted if its form is known (`1-0-0`, `b. Bed.`, `Einmalgabe`) and it is written directly after the strength of that medication in the note.

| Answer for Ramipril | Action | Evaluation |
|---|---|---|
| `5mg 1-0-0` | accepted | pass + bonus |
| `5mg` | accepted | pass, no bonus |
| `5mg 1-0-1` | cut to `5mg`, no retry | pass, no bonus |
| `10mg 1-0-0` | retry, then `null` + flag | no pass if it ends as `null` |

A flag does not repeat the removed value, so that an invented dose or date does not show up in the result again. The original value is only in `guard_log`. Flags written by the model that contain a number that is not in the note are removed too.

**Results of testing the rules on the real notes** (temporary script, simulated model answers)

| Note | Proposal | Result |
|---|---|---|
| 01 | Ibuprofen `400 mg` | passes |
| 01 | Ibuprofen `600mg` | rejected, the note says 400mg |
| 01 | symptom `trockener Reizhusten` | passes, although the note says "trockenen" |
| 01 | symptom `Fieber` | rejected, denied |
| 02 | HCT `5mg` (swapped with Ramipril) | rejected, the note says 12.5mg |
| 04 | medication `Penicillin` | rejected, only appears as "Penicillinallergie" |
| 04 | symptom `Dysurie` | rejected, not in the note |
| 05 | `Metformin` `1000mg` | rejected, the name is not in the note |
| 05 | `Metf...` `1000` | dose `null`, status `uncertain` |

**Gaps found by this test**

- **"Fieber" appears twice in note 01:** "kein Fieber" and "bei Fieber > 38.5 C". A symptom is therefore rejected if *any* of its mentions is denied. The risk: "gestern kein Fieber, heute Fieber" is rejected too, but it still gets a flag.
- **A word that is in the note does not always have the right role.** `Nitrit` or `KM-CT` as a medication, and `Hypertonie` as a symptom, still pass. The prompt guards against this and the evaluation measures it.
- **The status is only checked for stopped medications (C4).** The sentence `Abgesetzt: Amlodipin 5mg` is not detected yet, because the code only reads the text after the medication name. Other status errors are measured by the evaluation.
- **Other dose formats end up as `null`,** such as `(400mg)`, `Tabl. 400mg`, `5/12.5mg`, or `20 Tropfen`. This is safe, but the correct dose is lost.

**What you can control:** the list of units, the list of schedule forms, the rules in tables A and B, and the exception for allergies.

## 6. Step 4: `flag`

**Goal:** make sure that anything unclear is always visible, even if the model does not mention it.

**In:** the `result` and the note. **Out:** the `result` with complete `uncertainty_flags`.

**How it works**

1. Look for markers in the note and add their flags.
2. Make sure every medication that is `uncertain` or has a `null` dose has a flag.
3. If the medication list is empty, add a flag that this does not mean the patient takes none.
4. Remove flags that are exactly the same.

This step only adds and tidies flags. Other fields are not touched.

| Marker | Meaning of the flag | Appears in note |
|---|---|---|
| `V.a.` | only suspected | 04 |
| `nicht gesichert` | not confirmed | 04 |
| `unleserlich`, `unvollständig` | the note is illegible or incomplete | 05 |
| `verifiziert` | the note itself asks for verification | 05 |
| `?` | the author doubts the value | 05 |
| date without a year (`14.05.`) | the year is missing | 05 |
| `liegt noch nicht vor` | the document is not available yet | 03 |
| `kommenden` + day | relative date, and the date of the note is unknown | 03 |
| `besprochen` | only discussed, not necessarily prescribed | 02 |
| `selbst abgesetzt` | stopped by the patient | 02 |

Note 01 does not trigger any marker. This is useful to check that the system does not flag everything.

**Limit:** this list was written from the same 5 notes that are used in the evaluation. New notes may use other terms.

**What you can control:** the list of markers and the wording of the flags.

## 7. Step 5: `fallback`

**Goal:** still give a valid and honest result when every try fails.

**In:** no candidate after 3 tries. **Out:** an empty `result` and `used_fallback`.

1. Fill the other four lists with `[]`.
2. Fill `uncertainty_flags` with "automatic extraction failed, read the original note".
3. Continue with `flag`, so that the markers from the note still appear.

The evaluation counts a fallback as a failure, not as a success.

**What you can control:** the wording of the flag.

## 8. Decisions

Tick to agree, or edit directly.

- [x] **D1. Budget:** at most 3 calls per note, shared by `validate` and `ground`.
- [x] **D2. Best answer:** chosen by score, the lowest number of problems. Weakness: a model that deletes the wrong medication gets a score of 0, so completeness must be checked by the evaluation.
- [ ] **D3. Server down:** the script stops with a clear error, not with `fallback`.
- [x] **D4. Content of `dose`:** the strength is required (`5mg`), a schedule may be included (`5mg 1-0-0`) and only counts as a bonus. An invented schedule is cut off. As a consequence, the format of `dose` is not always uniform.
- [x] **D5. Doubtful dose or name:** directly `null` and `uncertain`, without a retry.
- [ ] **D6. Same medication with a different status:** retry, then merge as `uncertain`.
- [x] **D7. Denied symptom:** rejected if any of its mentions is denied.
- [ ] **D8. Allergy that does not match:** still shown, with a flag. The risk is that an allergy invented by the model is shown too.
- [x] **D9. Wrong status:** if the note says `abgesetzt` in the clause of that medication but the status is not `stopped`, retry, then `uncertain` (C4). Other status errors are not corrected by code, only measured by the evaluation.
- [x] **D10. Removed values:** only recorded in `guard_log`, not written in a flag.
- [x] **D11. Flag markers:** use the 10 markers in section 6 as a safety net. Flags from the model are kept, and flags added by code are recorded separately, so that the model's own ability stays visible.
- [x] **D12. Language:** the extracted content is in German, as in the note. Flags from code are available in English (default, for developers) and German (for doctors).
- [x] **D13. Format of the dose:** checked in `guards.py`, not with a pattern in the schema. The schema only sees the shape, so `HCT 5mg` or an invented `1000mg` would pass. A pattern in the schema could also reject a whole answer because of one dose.
- [x] **D14. Empty strings:** the schema accepts them; `guards.py` tidies and records them. Retry only if the information is in the note or the medication name is empty. The final result never contains an empty string.
- [x] **D15. Meaning of fields and status:** written only in the prompt (`llm.py`), because not every server passes schema descriptions on to the model.
- [x] **D16. Repeated answer:** if the model repeats exactly the same answer, the loop stops.
- [x] **D17. Thinking:** one model with two modes, selected with `--thinking on` or `off` depending on the task. The default is `off`. Measurements are in [PROMPT_LOG.md](PROMPT_LOG.md).
- [x] **D18. HCT `active` in note 02:** the status from the model is kept, without a rule for the word `besprochen`, so that the model decides and its limit stays visible. The flag `'HCT 12.5mg besprochen'` still appears. The evaluation marks it as wrong. The `abgesetzt` rule (C4) stays, because a stopped medication that is shown as active is more dangerous.

## 9. Priorities for `guards.py`

**C1-C7 are written and tested.** C1-C6 are in `app/guards.py`, C7 is in `app/flags.py`.

Principle: **better to say "unknown" than to invent.** A value that cannot be traced to the note is not shown as a fact.

- **Critical:** wrong information that looks certain. Done first.
- **Medium:** information that is incomplete or contradictory (D6, D8, missed doses, diagnoses in symptoms).
- **Light:** tidiness (schedule, empty strings, exact duplicates).

| | Critical problem | Action if the model is still wrong after the retries | Status |
|---|---|---|---|
| C1 | invented medication name | medication removed + flag | decided |
| C2 | invented or swapped dose | dose `null` + flag | decided |
| C3 | doubtful text treated as certain | `null` + `uncertain`, directly without a retry (D5) | decided |
| C4 | stopped medication shown as still taken | status `uncertain` + flag (D9) | decided |
| C5 | denied or invented symptom | symptom removed + flag (D7) | decided |
| C6 | invented date, number, or action in a follow-up | item removed + flag | decided |
| C7 | uncertainty is not mentioned | code adds the flag the model did not mention (D10-D12) | decided |

**Symptom rules (C5) in plain words**

1. **The ending of a word may differ, the word may not.** `trockenen Reizhusten` in the note matches `trockener Reizhusten`, but not `Husten`.
2. **Denied once, not shown.** `Gestern kein Fieber, heute Fieber`: `Fieber` is removed and flagged, although the patient has a fever today.
3. **"kein" and "ohne" apply until the next comma or full stop.** `Keine Atemnot oder Brustschmerzen, aber Herzrasen`: the first two are removed, `Herzrasen` is accepted.

Limits: `Fieber verneint` still passes, because the negation comes after the symptom. `Kein Fieber aber Husten` without a comma also removes `Husten`.

**Follow-up rule (C6):** every word and number must be in the note. `am Mittwoch` and `Blutabnahme` are caught too, not only dates. Limits: a correct sentence in other words (`Kontrolltermin`) is removed as well, and doses swapped inside a sentence (`Ramipril 12.5mg + HCT 5mg`) still pass.

**Flag rule (C7):** code only adds flags for quotes the model has not mentioned. For these 5 notes, code alone is enough to pass every flag check, so the evaluation must report flags from the model and flags from code separately. Otherwise the flag score would not show what the model can do. The German sentences have not been checked by a native speaker.

**Next development: a dictionary of medication names.** It would recognize medications in the note, so that missed medications and words that are not medications (such as `Nitrit`) can be detected. It would not be used to complete cut-off names: `Metf...` still does not become `Metformin`.
