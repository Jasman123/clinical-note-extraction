# Log of prompts and model performance

Reference for choosing the prompt and settings, and for estimating cost. The full prompt texts and all model answers are in `experiments/runs.jsonl`.

```bash
uv run python experiment.py              # both modes, once
uv run python experiment.py --repeat 2   # repeat to see how stable the answers are
```

When the prompt in `app/llm.py` changes: raise `PROMPT_VERSION`, run the command above, then add the reason under "Prompt changes".

## Setup

- **Model:** Qwen3 1.7B, Q4_K_M, context of 8,192 tokens, on llama.cpp
- **Connection:** SSH tunnel to another machine on the local network
- **Settings:** temperature 0, JSON schema, limit of 1,000 tokens (v1) or 2,000 tokens (v2 and later)
- **Thinking:** both modes are supported with the same model, through `--thinking on` or `off` (default `off`)

| Mode | Suited for | Consequence |
|---|---|---|
| `off` | routine extraction and many notes | fast and mostly stable |
| `on` | tasks that need more reasoning | 5 to 10 times slower, 6 to 11 times the output tokens, answers can change |

## Results

<!-- runs:start -->
| Prompt | Thinking | Dose | Status | Key content | Model flags | Wrong content | Calls | Seconds/note | Slowest | Tokens in+out | Haiku 5.5 | GPT-5 mini | Sonnet 5.6 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 `f2f6bbdf` | off | 6/6 | 5/6 | 6/10 | 2/10 | 4 | 5 | 1.3 | 1.5 | 421+104 | $0.09 | $0.31 | $1.88 |
| v1 `f2f6bbdf` | on | 6/6 | 6/6 | 7/10 | 3/10 | 2 | 5 | 8.8 | 12.3 | 417+708 | $0.40 | $1.52 | $7.92 |
| v2 `cf44b40f` | off | 5/6 | 5/6 | 5/10 | 4/10 | 2 | 5 | 1.5 | 2.2 | 466+112 | $0.10 | $0.34 | $2.05 |
| v2 `cf44b40f` | off | 5/6 | 5/6 | 5/10 | 4/10 | 2 | 5 | 1.5 | 2.2 | 466+112 | $0.10 | $0.34 | $2.05 |
| v2 `cf44b40f` | on | 5/6 | 5/6 | 5/10 | 4/10 | 1 | 5 | 9.8 | 18.1 | 462+778 | $0.44 | $1.67 | $8.71 |
| v2 `cf44b40f` | on | 4/6 | 4/6 | 7/10 | 4/10 | 2 | 7 | 16.2 | 25.2 | 727+1290 | $0.72 | $2.76 | $14.35 |
| v3 `eeaf8850` | off | 6/6 | 5/6 | 5/10 | 4/10 | 0 | 5 | 1.6 | 2.2 | 468+115 | $0.10 | $0.35 | $2.09 |
| v3 `eeaf8850` | on | 4/6 | 4/6 | 6/10 | 3/10 | 3 | 6 | 8.7 | 12.2 | 597+668 | $0.39 | $1.49 | $7.88 |
<!-- runs:end -->

**How to read this**

- Quality is measured on the **first answer of the model**, before the guards correct it.
- **Dose, Status:** out of the 6 medications in the answer key. A missed medication or an inexact name (such as `Metf... 1000?`) counts as wrong.
- **Key content, Model flags:** required keywords that were found, out of 10 each.
- **Wrong content:** medications, symptoms, or warnings that should not be there. Lower is better.
- **Calls:** 5 means no retries.
- **Cost:** USD per 1,000 notes, if the same number of tokens were used on that cloud model. The local model has no API cost. Prices are from the OpenRouter list of 1 January 2027. Other models may use a different number of tokens. According to the same list, thinking cannot be switched off for GPT-5 mini and Sonnet 5.6, so the real cost is probably higher than the "off" rows. For Haiku 5.5 it can be switched off.

## Prompt changes

### v1
- First prompt.
- **Problem:** the example `V.a.` in the prompt was copied as a warning into notes that do not contain it. Diagnoses ended up in symptoms.

### v2: worse than v1
- **Changed:** removed the `V.a.` example; excluded diagnoses and test results from symptoms; planned treatment goes into follow-ups; side effects go into warnings; token limit raised to 2,000.
- **Result:** HCT disappeared from the medication list in every run, because the model moved it to the follow-ups.

### v3
- **Changed:** every medication must be listed, even if it was only discussed; shorter rules for warnings and follow-ups.
- **Result without thinking:** all medications and doses are correct, diagnoses no longer end up in symptoms, and "Umstellung" is listed. HCT is still `active`, and some follow-ups are missed.
- **Result with thinking:** HCT is still missing, and the wrong phrase `vor 2 Wochen besprochen` appears.

## Other experiments

**Asking again about the status (v3, without thinking, 1 January 2027).** The model was asked to check again and was free to decide.

| Question | HCT | Other medications | Extra time |
|---|---|---|---|
| check the status of all medications again | still `active` | Ibuprofen changed to `prescribed` (wrong) | 7.7 seconds for 4 notes |
| is HCT taken or only discussed? | still `active` | unchanged | 2.4 seconds |

Conclusion: not used. The next step is to try a larger model.

## Notes

- The prompt was tuned on the same 5 notes that are used for testing. Results on new notes may differ.
- Thinking mode gives different answers in each run, even at temperature 0. Without thinking, the two v2 runs gave the same answers.
- The guards let two errors through: HCT `active`, and `vor 2 Wochen besprochen`, because all of its words are in the note.
