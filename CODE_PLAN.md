# Code plan

This document explains the code, the reasons behind it, and how the files connect. **Status: all steps are written and tested.**

- Schedule and content decisions: [PLANNING.md](PLANNING.md)
- Detailed rules of each step: [PIPELINE.md](PIPELINE.md)

The decisions are in section 6 (`K1`-`K5` and `E1`-`E3`).

## 1. Summary of the code files

The original plan had 8 files. `flags.py` and its tests were split from `guards.py`, so that sentences in two languages are not mixed with the checking rules.

| Order | File | Task in one sentence | Lines |
|---|---|---|---|
| 1 | `app/schema.py` | defines the valid shape of the JSON | 44 |
| 2 | `app/guards.py` | compares the answer with the original note | 225 |
| 3 | `tests/test_guards.py` | proves that wrong answers are caught | |
| 3a | `app/flags.py` | adds flags the model did not mention | 79 |
| 3b | `tests/test_flags.py` | proves that uncertainty always appears | |
| 4 | `app/pipeline.py` | runs the loop, retries, and fallback | 84 |
| 5 | `tests/test_pipeline.py` | proves that retry and fallback work | |
| 6 | `app/llm.py` | calls the model, or reads a recording | 159 |
| 6a | `tests/test_llm.py` | proves the connection, errors, and replay with a fake server | |
| 7 | `app/main.py` | runs all notes and prints JSON | 60 |
| 7a | `tests/test_main.py` | proves the JSON output and the error messages | |
| 8 | `evaluate.py` | reports score, latency, tokens, and cost | 232 |
| 8a | `tests/test_evaluate.py` | proves that wrong answers get a `FAIL` | |

The total is longer than the first estimate of 600 lines. `app/__init__.py` stays empty. `data/replay_thinking_*.json` is produced by the program, not written by hand.

## 2. How the files connect

An arrow means "uses":

```text
 main.py <---- evaluate.py ------> data/expected.json
    |              |
    +------+-------+
           v
      pipeline.py
       |       |
       v       v
   guards.py  llm.py -----------> AI model  or  data/replay_thinking_*.json
   flags.py
       |       |
       +---+---+
           v
       schema.py
```

`pipeline.py` also uses `schema.py` directly, for the `validate` step.

Three rules keep the code simple:

1. **Dependencies only point down.** `schema.py` knows no other file, so there are no circular imports.
2. **Only `llm.py` knows LangChain.** If the library or provider changes, the other files stay the same.
3. **`guards.py` knows nothing about AI.** It contains plain functions: the same input always gives the same result. That is why it can be tested without a server.

## 3. Main functions of each file

| File | Function or class | In | Out |
|---|---|---|---|
| `schema.py` | `Medication`, `ExtractionResult` | | Pydantic models |
| `guards.py` | `ground()` | answer, note | list of `errors` |
| | `clean()` | answer, note | clean answer, `guard_log` |
| `flags.py` | `add_flags()` | answer, note, `guard_log`, language | answer with complete flags, list of flags added by code |
| `llm.py` | `Settings` | `.env` | URL, key, model name |
| | `make_ask()` | mode, language, thinking | the `ask` function: note, previous answer, `errors` -> raw answer, latency, tokens |
| `pipeline.py` | `validate()` | raw answer | answer or `errors` |
| | `fallback()` | | empty result with a flag |
| | `extract_note()` | note, `ask` function | final result and metadata |

`extract_note()` receives the function that calls the model as a parameter:

```python
def extract_note(note, ask, language="en"):
    ...
```

In a normal run, `ask` is the real model. In the tests, `ask` is replaced by a fake function that returns prepared answers. Retry and fallback can therefore be tested without a model.

## 4. Example: the path of one note

Note 05: `Metf... 1000? Pause vor KM-CT am 14.05.` The model answers here are illustrations, not test results.

| No. | File | What happens |
|---|---|---|
| 1 | `main.py` | reads the note, calls `extract_note()` |
| 2 | `pipeline.py` | try 1, calls `ask()` |
| 3 | `llm.py` | sends the prompt, receives `Metformin`, `1000mg`, `active` |
| 4 | `pipeline.py` | `validate()` accepts it, because the shape of the JSON is right |
| 5 | `guards.py` | `ground()` rejects it: the medication name is not in the note |
| 6 | `pipeline.py` | try 2, sends that error message to the model |
| 7 | `llm.py` | receives `Metf...`, `1000`, `active` |
| 8 | `guards.py` | `ground()` does not ask for another retry, because `...` and `?` clearly mean doubt |
| 9 | `guards.py` | `clean()` changes the dose to `null` and the status to `uncertain` |
| 10 | `flags.py` | `add_flags()` adds flags: illegible, doubtful dose, missing year |
| 11 | `main.py` | prints the JSON |

The model is wrong twice, but the final result is still safe. That is the core of this design.

## 5. Writing steps

The order starts with the parts that depend on nothing. The first five steps do not need a model server, which was not reachable when this plan was written. That is why the order differs from stages 2 and 3 in PLANNING.

### Step 1: `app/schema.py`

- **Content:** two Pydantic models with the 5 fields of the exercise. Extra fields and automatic type conversion are rejected.
- **Reason:** every other file uses this shape. The same schema is also sent to the model, so it is written only once.
- **Done when:** a correct answer is accepted and the status `aktiv` is rejected.

### Step 2: `app/guards.py`

- **Content:** spelling normalization, checks of medication names, doses, symptoms, and numbers, then cleaning.
- **Reason:** this is the answer to the "never hallucinate" requirement. The prompt only asks the model to be honest; this code checks it.
- **Done when:** every example in the test table of PIPELINE section 5 gives the same result.
- **Note:** this is the most important file for the safety of the result.

### Step 3: `tests/test_guards.py`

- **Content:** deliberately wrong answers, such as `600mg`, `Metformin`, `Penicillin` as a medication, and `Fieber` as a symptom.
- **Reason:** proves that the guards really catch errors, and shows when a later change breaks them.
- **Done when:** all tests pass, and fail when the guards are switched off.

### Step 4: `app/pipeline.py`

- **Content:** a `for` loop with at most 3 tries, `validate()`, and `fallback()`.
- **Reason:** the whole flow is visible in one short function. The content rules stay in `guards.py`, so the loop is easy to read.
- **Done when:** it runs with a fake `ask`.

### Step 5: `tests/test_pipeline.py`

- **Content:** four scenarios:
  1. correct at once
  2. wrong once, then correct
  3. always broken, so it becomes a fallback
  4. try 2 is valid but try 3 is broken, so the answer of try 2 is used
- **Reason:** the exercise asks for retry and fallback. With a real model, these failures are hard to trigger on demand.
- **Done when:** all four pass.

### Step 6: `app/llm.py`

- **Content:** reading `.env`, the prompt, `ChatOpenAI` with structured output, measuring latency and tokens, and the record and replay modes.
- **Reason:** everything that touches the outside world is in one place. Replay lets a reviewer run the project without a GPU or an API key.
- **Done when:** 1 note produces valid JSON from the real model.
- **Needs the model server.**

### Step 7: `app/main.py`

- **Content:** reads the 5 notes, runs the pipeline, prints JSON. If the server is down, it stops with a clear message.
- **Reason:** this is what the video shows. It is thin on purpose, without extraction logic.
- **Done when:** five JSON results are printed.

### Step 8: `evaluate.py`

- **Content:** the checks from PLANNING section 6, then a table with score, latency, tokens, cost, retries, and fallback per note. Dosing schedules are reported separately as a bonus.
- **Reason:** `guards.py` corrects the answer, while `evaluate.py` judges the result against the key. Only the evaluation can find a wrong medication status.
- **Important rule:** it does not use `ground()` to judge. If a rule is wrong, an evaluation that uses the same rule would not find it.
- **Done when:** the report for the 5 notes is printed, and deliberately wrong answers fail.

After that: the README with a 2-command setup.

## 6. Decisions about the code

Tick to agree, or edit directly.

- [x] **K1. `ground()` only reports, `clean()` changes.** In the first design, `ground` also fixed some values. Separating them gives each function one task and records all changes in one place. The final result is the same.
- [x] **K2. Add `tests/test_pipeline.py`.** The cost is about 50 more lines. Alternative: show retry and fallback only by hand.
- [x] **K3. `ask` as a parameter.** Alternative: use `monkeypatch` in the tests, which is harder to explain.
- [x] **K4. Start without the model.** Alternative: if the server is already running, write `llm.py` right after `schema.py`, to learn the quality of the 1.7B model earlier.
- [x] **K5. Full scope.** If time is short, `guards.py` can start with medication names, doses, and denied symptoms. Rules for duplicate medications and numbers in follow-ups come later.

### Decisions for `evaluate.py`

Approved on 1 January 2027, as suggested.

- [x] **E1. What is judged:** only the final result, or the raw model answer and the final result. Suggestion: both, to show what is right because of the model and what was fixed by the guards. `pipeline.py` has to keep the raw answer of the first try.
- [x] **E2. How it is judged:** pass/fail, or three values. Suggestion: `PASS` (correct), `UNKNOWN` (safe but incomplete, including medications that were missed or removed), `FAIL` (wrong). The target is 0 `FAIL`.
- [x] **E3. Reference price for tokens:** Claude Haiku 5.5 ($0.10 input, $0.50 output), GPT-5 mini ($0.25, $2.00), or Claude Sonnet 5.6 ($2.00, $10.00) per 1 million tokens, according to the OpenRouter list of 1 January 2027. Suggestion: Claude Haiku 5.5.

## 7. If you want to change something

| Change | File |
|---|---|
| Add a field, such as `frequency` | `schema.py`, prompt in `llm.py`, `expected.json`, record the replay again |
| Add a status option | `schema.py`, prompt in `llm.py`, record the replay again |
| Add a dose unit, such as `Tropfen` | `guards.py` |
| Add a form of schedule, such as `tgl.` | `guards.py` |
| Add a flag marker, such as `fraglich` | `flags.py` |
| Number of retries | `pipeline.py` |
| Wording of the prompt | `llm.py`, record the replay again |
| Provider or model | `.env`, record the replay again |
| Token prices | `experiment.py` (`PRICES`), used by `evaluate.py` |
| New evaluation check | `evaluate.py`, maybe `expected.json` |
