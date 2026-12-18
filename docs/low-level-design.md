# Low-level design: self-evolving evals reference harness

This document describes the code that runs in this repository. The project is a **local contract harness**, not a live eval service, an autonomous test generator, or a reproduction of Agnost AI. The article's architecture figure shows the intended workflow; the implementation tests representative pieces of it with synthetic data.

## 1. Entry points and execution

| Entry point | What runs | Output |
| --- | --- | --- |
| `python3 verify_eval_contract.py` | The 13 `unittest` scenarios in `Checks` | Test results and process status |
| `python3 verify_eval_contract.py --verdict baseline` | The intentionally faulty refund rule on the seven fixed cases | JSON report; exit 3 for the included failing baseline |
| `python3 verify_eval_contract.py --verdict candidate` | The candidate rule on those same cases | JSON report; exit 0 for the included passing candidate |
| `python3 verify_negative_controls.py` | One selected test per deliberately modified copy | JSON list of eight detection results; exit 1 if any variant escapes |

The verdict CLI maps PASS to 0, FAIL to 3, and INCONCLUSIVE to 4. An unknown variant with `--verdict` exits 2. Python's standard library is the only dependency. The JSON files and text log in the repo are saved evidence, not input files read by the runner.

## 2. Components and contracts

| Component | State / input | Boundary and behavior |
| --- | --- | --- |
| `SpanDB` | In-memory SQLite, keyed by `(project, trace, span)` | Accepts new rows, treats an identical repeat as a duplicate, and refuses to replace conflicting content. A child can arrive first. Reads are scoped to the caller's project. |
| `Conversation` | Revision counter, current projection, first stored verdict per revision | An append clears the current projection. A result for an older revision can be retained in history but cannot become current. Duplicate results preserve the first verdict for that revision. |
| `activate`, `Quota` | Evaluator-definition hash, preview result, in-memory reservations | Live checks cannot require a reference answer. Activation requires a completed preview for the current definition. Sampling is stable per project/evaluator/session; a dry run reserves no quota. |
| `publish`, `runner_payload`, `fixture_for` | Reviewed, sourced case; separate input, metadata, fixture and expected result | Publishing requires an approval flag, source and reviewer. The runner projection keeps the case ID, input and locale; the fixture projection keeps policy version/days and receipt. Expected output stays on the scoring side of these tested projections. |
| `Versions` | Active hash, pending draft, deep-copied snapshots | A draft cannot become active without approval. Promotion inserts a SHA-256-keyed snapshot; rollback moves the active pointer to a known snapshot. Published snapshots are not rewritten by these operations. |
| `Run` | Enrolled row IDs, accepted results, cancellation flag | Unknown rows are rejected. Identical repeats are idempotent; conflicting repeats do not overwrite results. Cancellation rejects new rows, while previously accepted rows remain. A timeout record can be accepted without implying a correct result. |
| `FixtureWorld`, `refund`, `demo` | Fixed policy and receipt data; a fresh world per case | Calls are simulated and writes stay in a local list. The scorer compares the returned decision, window and refunded flag to the case's expected tuple. |
| `verdict` | Execution state, enrolled count, evaluator scores, weights, floors, coverage and critical failures | Missing policy or incomplete/invalid input is inconclusive. A critical failure or a missed floor fails. For valid data, each evaluator's mean contributes to a weighted mean; the overall threshold must also pass. |
| Boundary stubs | Role, project, transport or deployment markers | `authorize`, `sanitize`, `score_transport` and `post_deploy` demonstrate the tested rules, not integrations or a security boundary. A merge alone is insufficient to report a deployed improvement. |

## 3. Replay path and data model

```text
ROWS[i] { id, input, fixture, gold }
   input + allowlisted fixture -> fresh FixtureWorld -> refund(variant)
   returned tuple + gold       -> exact case match
   case matches                -> verdict(policy P) -> JSON and exit status
```

The case list lives in the Python source. `demo()` runs one variant at a time; the paired test compares the two variants on identical row IDs and frozen fixtures. The replay passes the row's input directly to the function. It does **not** go through the separate `runner_payload()` or `Run` contract models. The gold tuple is used only for the comparison in `demo()`.

The seven cases cover days 29, 30, 31 and 60, a missing policy, and pending/settled receipt states. The frozen refund window is 30 days inclusive. The original baseline fails day 31 and day 60; the candidate passes all seven. The demonstration uses a single `answer` evaluator, an overall threshold and evaluator floor of 0.90, and full required coverage. A separate unit case checks multi-evaluator weighting.

## 4. Freshness and negative controls

`A02` scores a newer revision, delivers an older score, and checks the current projection **before** delivering a duplicate newer result. Without that intermediate assertion, the duplicate could restore the correct final projection and hide the stale-write regression.

The negative-control script makes exactly one known source substitution in a temporary copy, then executes only the mapped test in a subprocess with a ten-second timeout. A variant counts as caught only when the process fails with the named test's assertion failure. It does not mutate the checked-in script. This targeted set is not a general coverage or mutation score.

## 5. Test map and limits

| Scenarios | Verification |
| --- | --- |
| A01–A04 | Trace idempotency, revision freshness, preview validity, stable sampling and quota |
| A05–A08 | Reviewed labels, runner projections, row submission and cancellation, and verdict floors |
| A09–A10 | Paired synthetic replay, simulated side effects, and snapshot promotion/rollback |
| A11–A13 | Simplified access rules, CLI/subprocess behavior, and rollout evidence |

Verified in the local harness: **13/13 scenarios, 8/8 selected negative controls, synthetic baseline 5/7 vs. candidate 7/7**. Nothing here measures real-agent quality, judge accuracy, distributed concurrency, or whether a refreshed evaluator generalizes to held-out cases. The pictured holdout is a proposed evaluation design, not a separate dataset shipped in this repository.
