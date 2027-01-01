# Planning: Clinical Note Extraction

Exercise: [NoscAi AI Engineer exercise](https://github.com/noscai/hiring-challenges/tree/main/ai-engineer)

- **Timebox:** 60-90 minutes
- **Due:** within 72 hours (1 January 2027, 16:21 WIB)
- **Status:** working document

## 1. Goal

Turn 5 synthetic German clinical notes into strict JSON:

| Field | Content |
|---|---|
| `symptoms` | list of symptoms |
| `medications` | `name`, `dose` (may be `null`), `status`: `active`, `stopped`, `prescribed`, or `uncertain` |
| `allergies_or_warnings` | allergies and warnings |
| `follow_up_actions` | follow-up actions |
| `uncertainty_flags` | anything missing, unclear, or to be checked by a doctor |

Main rule: never invent doses, dates, or diagnoses.

## 2. Principle and flow

The model only proposes an answer. Plain code then checks it against the original note. This matters because a 1.7B model is small and can be wrong.

The flow is one plain `for` loop. This is the summary; the details of each step are in [PIPELINE.md](PIPELINE.md), which applies if the two differ.

```text
note -> extract -> validate -> ground -> flag -> JSON
           ^           |          |
           +---retry---+----------+     (at most 2 times, with the error messages)

schema still invalid after all retries -> fallback -> flag -> JSON
```

| Step | Task |
|---|---|
| `extract` | send the note and the prompt to the model; keep the raw answer, latency, and tokens |
| `validate` | check the answer with Pydantic |
| `ground` | check medication names and doses against the original text; once the retries are used up, remove the wrong value and flag it |
| `flag` | add flags for general markers: `V.a.`, `?`, `nicht gesichert`, `unleserlich`, `liegt noch nicht vor` |
| `fallback` | empty result with a "read the original note" flag |

Rules for the checks:

- A dose needs a unit, must appear directly after the name of its medication, and must not be followed by `?`. A number that is merely somewhere in the text is not enough (example: `1000` in note 05).
- Rules are general, not written for a specific note number.

### Stack

| Tool | Used for |
|---|---|
| Pydantic | strict schema and reading `.env` |
| LangChain (`langchain-openai`) | `ChatOpenAI` for OpenAI-compatible servers (llama.cpp, vLLM, OpenRouter) and structured JSON output |
| Plain Python | `for` loop, retry, and fallback |

LangChain is only used to call the model and to request JSON that follows the Pydantic schema. No LangGraph or FastAPI: the exercise allows a "script or service", and a loop is enough for 2 retries.

### Code structure

The writing order, the reasons, and how the files connect are in [CODE_PLAN.md](CODE_PLAN.md).

| File | Content |
|---|---|
| `app/schema.py` | Pydantic models |
| `app/llm.py` | configuration, prompt, `ChatOpenAI`, and replay mode |
| `app/guards.py` | checks against the original text (plain functions, no AI) |
| `app/flags.py` | automatic flags in English and German |
| `app/pipeline.py` | `for` loop, retry, and fallback |
| `app/main.py` | script: run all notes, print JSON |
| `evaluate.py` | score, latency, tokens, and cost |
| `tests/test_guards.py` | deliberately wrong answers must be caught |
| `tests/test_flags.py` | uncertainty always appears, flags from the model are not lost |
| `data/expected.json` | answer key |
| `data/replay_thinking_off.json`, `data/replay_thinking_on.json` | real model answers for each thinking mode |

## 3. Local model

- llama.cpp (`llama-server`); address, key, and model name are read from `.env`
- [ ] Server can be reached from this computer (solve this before the 90 minutes start)
- Qwen3-1.7B Q4_K_M, runs on an RTX 3050 6 GB
- Tested: chat, German (with some grammar mistakes), and JSON output with a schema
- Not tested yet: clinical notes

## 4. Stages

Target: 85 minutes. Stop for a review at the end of each stage.

- [ ] **Stage 1: Answer key (10 minutes).** Write the correct result for the 5 notes. AI drafts it, then it is checked by hand against the original notes.
  - Done when: the content is approved.
- [ ] **Stage 2: Schema and model (20 minutes).** Pydantic, prompt, `ChatOpenAI`, and one call without retry.
  - Done when: 1 note produces valid JSON.
- [ ] **Stage 3: Safeguards (20 minutes).** The functions `ground`, `flag`, and `fallback`, plus the retry loop.
  - Done when: deliberately wrong answers are caught.
- [ ] **Stage 4: Evaluation (20 minutes).** Score, latency, tokens, and estimated cost per note.
  - Done when: a report for the 5 notes is printed.
- [ ] **Stage 5: README (15 minutes).** 2-command setup and a 5-6 line Decision Log.
  - Done when: it runs from a fresh clone.
- [ ] **After that:** record a 3-5 minute Loom, give the reviewer access to the repo, submit.

## 5. Pitfalls per note

| Note | What must be right |
|---|---|
| 01 | "kein Fieber" is not a symptom. Ibuprofen 400mg is taken when needed ("b. Bed."). |
| 02 | Amlodipin is `stopped`, by the patient. HCT 12.5mg was only discussed ("besprochen"). Ramipril is listed only once. |
| 03 | The medication list is empty, but "no new medication" does not mean that the patient takes none. The hospital letter is not available yet. "Next Tuesday" is not turned into a date. |
| 04 | The penicillin allergy is only suspected ("V.a."). Penicillin is not in the medication list. Fosfomycin 3g is `prescribed`. |
| 05 | "Metf... 1000?": dose `null`, status `uncertain`. Metformin is only a guess. 14.05 has no year. |

## 6. Evaluation checks

1. The schema is valid
2. Every dose and number is in the original text
3. Every medication name is in the original text
4. The medication status matches the answer key
5. "kein Fieber" does not become a symptom
6. Notes 03, 04, and 05 have the right flags
7. Penicillin is not in the medication list
8. Important content is found (example: Ramipril in note 02), so an empty result cannot pass
9. The number of retries and fallbacks is recorded per note

**Bonus, not part of the pass score:** the dosing schedule is copied into `dose` (notes 01, 02, and 04). The dose check only compares the strength.

### Limits of the answer key

I am an AI engineer, not a clinician. I can make sure that the answer key is faithful to the text of the notes and that the evaluation is designed correctly, but I cannot confirm that it is clinically correct.

**What I am responsible for**

- Every medication, dose, number, and date in `data/expected.json` can be traced to the text of the note.
- Labels follow what is written, not a medical interpretation. Anything unclear is marked `uncertain` or flagged, not guessed.
- The answer key is tested with deliberately wrong answers. Those answers must be caught.
- Debatable labels are listed in section 7, with the reasons.

**Limits**

1. **Not reviewed by a clinician.** Some labels need clinical judgment, such as the status of HCT and the place of Knöchelödem in note 02. For real use, a doctor must approve the answer key.
2. **Drafted by AI.** A misreading by the AI can end up in the key, so every label is checked by hand against the original note.
3. **The evaluation matches words, not meaning.** A flag that mentions `HCT` with a wrong conclusion still passes, so the flags are also read by hand.
4. **Only 5 notes, and the rules were written from the same notes.** A high score does not prove that the system works on new notes.
5. **Spelling variants.** Note 02 says `Knochelodem`, not `Knöchelödem`. Matching must treat `ö`, `oe`, and `o` as equal (also `ä` and `ü`), so that correct answers are not marked wrong.

## 7. Decisions

Tick to agree, or edit directly.

- [x] **Stack:** Pydantic, LangChain (`ChatOpenAI` and structured output), and a `for` loop with at most 2 retries. No LangGraph or FastAPI.
- [x] **Content of `dose`:** the strength is required; a schedule such as `1-0-0` may be included and only counts as a bonus. See D4 in PIPELINE.
- [ ] **Model:** start with 1.7B. Move to Qwen3-4B (2.4 GB download) only if the evaluation score is poor, then compare both in the Decision Log.
- [ ] **Reviewer without a GPU:** keep the real model answers in the repo as a *replay* mode, so it runs without llama.cpp.
- [ ] **Cost:** the API cost is $0. Token counts are still recorded, with an estimate based on a reference price that can be changed.
- [x] **HCT in note 02:** `uncertain`, because it was only discussed.
- [x] **Diagnoses (Hypertonie, Zystitis):** the schema has no field for them, so they are not forced into symptoms. The reason goes into the Decision Log.
- [x] **Language:** the extracted content stays in German, as in the original note. Flags are in English (default) or in German for doctors.
- [x] **Knöchelödem in note 02:** goes into `allergies_or_warnings`, because it is the reason Amlodipin was stopped, not a current symptom.
- [x] **Sturz in note 03:** an event, not a symptom. It goes into the flag about the missing hospital letter.
- [ ] **Exanthem 2018 in note 04:** part of the allergy warning. `symptoms` is empty.
- [ ] **Medication name in note 05:** stays `Metf...`. "Possibly Metformin" only appears in a flag.
- [ ] **Pause vor KM-CT in note 05:** goes into `follow_up_actions`, plus a verification flag.
- [x] **Ibuprofen in note 01:** `active`, because it is taken when needed ("b. Bed."). "Bisher" can also mean "until now", so the alternative is `uncertain`.
- [ ] **Umstellung in note 02:** goes into `follow_up_actions` with the word "besprochen", so it is clear that it was only discussed.
- [ ] **Verification of dose and appointment in note 05:** goes into `follow_up_actions`, because the note asks for it explicitly.

## 8. Future improvements

1. **A larger model for the HCT case.** In note 02, the 1.7B model answers `active` for HCT, although it was only discussed (`besprochen`).
   - **Already tried:** three prompt versions, and asking again without forcing an answer. Without thinking, HCT never became `uncertain`. Asking again about all medications even changed Ibuprofen, which was already correct.
   - **Assumption:** a larger model, such as Qwen3-4B, understands the context better. This has not been tested.
   - **How to prove it:** change `LLM_MODEL`, run `uv run python experiment.py`, and compare the Status column in `PROMPT_LOG.md`. It is a success if the status reaches 6/6 without lowering the other columns.
2. **A dictionary of medication names** to find missed medications, such as `Metf...` in thinking mode.
