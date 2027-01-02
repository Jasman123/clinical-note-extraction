# Clinical Note Extraction

Extracts strict, validated JSON from short German clinical notes: symptoms, medications, allergies or
warnings, follow-up actions, and uncertainty flags. The model proposes an answer, and plain Python code
checks it against the original note.

**Video walkthrough:** [Watch on Loom](https://www.loom.com/share/8c48b1b122f541a28f0de90a0338f32f) (5 minutes)

Built for the [NoscAi AI Engineer exercise](https://github.com/noscai/hiring-challenges/tree/main/ai-engineer).
All notes in `data/clinical_notes.json` are synthetic and come from that repository.

## Setup

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs Python 3.11+ if needed.

```bash
uv sync
uv run python -m app.main --replay
```

This needs no GPU, API key, or `.env`. `--replay` uses answers recorded from a real model (Qwen3 1.7B, Q4_K_M,
on llama.cpp); validation, checks, and flags run live on them. The JSON goes to stdout. Calls, latency, and
tokens per note go to stderr, and in replay mode they are the recorded values.

### Example

Input (`note_05`):

> Unleserliche Notiz / unvollstaendig: 'Metf... 1000? Pause vor KM-CT am 14.05.' — Dosierung und genauer Termin muessen mit der Praxis verifiziert werden.

Output:

```json
{
  "symptoms": [],
  "medications": [
    {
      "name": "Metf...",
      "dose": null,
      "status": "uncertain"
    }
  ],
  "allergies_or_warnings": [],
  "follow_up_actions": [
    "Dosierung und genauer Termin muessen mit der Praxis verifiziert werden."
  ],
  "uncertainty_flags": [
    "Metf... ist unvollständig.",
    "'Unleserliche': the note is illegible or incomplete",
    "'verifiziert': the note itself asks for verification",
    "'1000?': marked as doubtful in the note",
    "'14.05.': date without a year"
  ]
}
```

The cut-off name is not completed, and the doubtful dose is `null`. The model missed one follow-up here, the pause
before the CT; the evaluation below reports it.

### Evaluation and tests

Both also run without a model:

```bash
uv run python evaluate.py --replay
uv run pytest
```

## Evaluation

`evaluate.py` compares every note with the answer key in `data/expected.json`. It runs 8 checks per note: schema,
medication names, doses, medication status, invented numbers, unwanted content, missing content, and uncertainty
flags. Each check judges both the model's first answer and the final result, so the work of the code is visible.

- `PASS`: correct
- `UNKNOWN`: not proven wrong, but incomplete or in need of a human look
- `FAIL`: wrong, or a doubt in the note that is not flagged

The report also lists calls, latency, tokens, and estimated cost per note. The exit code is 1 if a final result has
a `FAIL`.

**Expected result with `--replay`:** 34 `PASS`, 5 `UNKNOWN`, 1 `FAIL`, so the command ends with exit code 1. The `FAIL`
is a known error of the 1.7B model: in `note_02` it reports HCT as `active`, although the change was only discussed.
The result does carry a flag that says so.

Text is matched by keywords, not by meaning, and the answer key has not been reviewed by a clinician.

## Run with a live model

Any OpenAI-compatible server that supports JSON schema output should work. It has been tested with llama.cpp.

```bash
cp .env.example .env    # then set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL
uv run python -m app.main
```

The options also work with `evaluate.py`.

| Option | Effect |
|---|---|
| `--replay` | use the recorded answers, no model needed |
| `--record` | ask the model and overwrite the recorded answers |
| `--thinking on` | let the model reason first: slower, more tokens (default: `off`) |
| `--language de` | write the uncertainty flags in German (default: `en`); needs a live model, because only English was recorded |

Changing the prompt or a note makes the recordings outdated. Run `--record` again afterwards.

## Decision Log

1. **Built first:** the strict schema, then the checks against the note, tested with deliberately wrong answers before any model was connected.
2. **Biggest tradeoff:** a small local model (Qwen3 1.7B) plus plain code checks. Notes stay local and take about 1.5 s each, but the model misses 5 of the 10 key content items.
3. **Left visible on purpose:** HCT in `note_02` comes back as `active`. I kept the `FAIL` instead of adding a rule for one word, because the rule would hide the limit of the model.
4. **Where AI helped:** Claude Code wrote most of the code and tests and drafted the answer key, while I made the design decisions one file at a time.
5. **Where AI fell short:** a prompt that read better (v2) lost HCT completely, and asking the model to check again broke a correct status. Only measuring every change showed this.
6. **With another day:** check allergies against the note, compare a larger model, and test on new notes with an answer key reviewed by a clinician.

## Project structure

| Path | Purpose |
|---|---|
| `app/schema.py` | strict Pydantic output schema |
| `app/llm.py` | settings, prompt, model call, record and replay |
| `app/guards.py` | checks an answer against the note and removes what is not supported (allergies are not checked yet) |
| `app/flags.py` | adds uncertainty flags the model did not mention |
| `app/pipeline.py` | the loop: ask, validate, check, retry at most twice, fallback |
| `app/main.py` | command line: all notes in, JSON out |
| `evaluate.py` | checks against the answer key, latency, tokens, cost |
| `experiment.py` | compares prompt versions, with thinking on and off |
| `data/` | notes, answer key, recorded model answers |

Working notes: [PLANNING.md](PLANNING.md) (goal and decisions), [PIPELINE.md](PIPELINE.md) (rules of each step),
[CODE_PLAN.md](CODE_PLAN.md) (files and writing order), and [PROMPT_LOG.md](PROMPT_LOG.md) (prompt versions and measurements).
