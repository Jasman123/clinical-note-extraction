# Clinical Note Extraction

Extracts strict, validated JSON from short German clinical notes: symptoms, medications, allergies or
warnings, follow-up actions, and uncertainty flags. The model proposes an answer, and plain Python code
checks it against the original note.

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

Run the evaluation and the tests, also without a model:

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
a `FAIL`. Text is matched by keywords, not by meaning, and the answer key has not been reviewed by a clinician.

## Run with a live model

Any OpenAI-compatible server that supports JSON schema output should work. It has been tested with llama.cpp.

```bash
cp .env.example .env    # then set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL
uv run python -m app.main
```

| Option | Effect |
|---|---|
| `--replay` | use the recorded answers, no model needed |
| `--record` | ask the model and overwrite the recorded answers |
| `--thinking on` | let the model reason first: slower, more tokens (default: `off`) |
| `--language de` | write the uncertainty flags in German (default: `en`); needs a live model, because only English was recorded |

Changing the prompt or a note makes the recordings outdated. Run `--record` again afterwards.
