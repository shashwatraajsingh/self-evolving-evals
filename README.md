# Self-Evolving Evals: Local Reference Harness

An offline, standard-library Python harness for the experiments described in *Self-evolving evals without moving the goalposts*. All policy examples, tool responses and traces are synthetic. This is not Agnost AI code or a reproduction of its hosted service.

See the [low-level design](docs/low-level-design.md) for the runnable paths, state, and scoring rules.

## Interactive playground

[Try the live playground on Azure](https://victorious-sea-0e2a05300.6.azurestaticapps.net/evals/playground/). The hosted lab runs deterministic Python in your browser, with no API key.

The lab executes the repository's Python primitives in a browser worker, using a pinned Pyodide runtime. Change the synthetic inputs, review a regression case, freeze a dataset, compare the two variants and download the evidence. A second experiment executes the stale-worker mutation with selectable delivery ordering and assertion timing.

To run the playground locally:

```sh
python3 scripts/prepare_runtime.py
python3 -m http.server 8000
```

Open http://localhost:8000/playground/. The first command downloads and verifies the pinned runtime; subsequent browser execution is same-origin and uses no model or paid API. The original seven fixtures remain unchanged. Additional cases are synthetic public regressions, not a held-out benchmark.

For the existing Azure static portfolio, stage a copy without modifying the live site:

```sh
python3 scripts/build_azure.py /path/to/existing-portfolio /path/to/new-deployment
```

Deploy the prepared directory using the existing Static Web App's authorized deployment mechanism. The script preserves the original replay and grounded demo, adds the playground at `/evals/playground/`, and limits the WebAssembly CSP exception to the playground. See [the plan and acceptance criteria](docs/playground-plan.md).

## Reproduce

Run from the repository root with Python 3.12 (the original run used 3.12.16). No packages, API keys or network access are needed.

```sh
python3 verify_eval_contract.py
python3 verify_negative_controls.py
python3 verify_eval_contract.py --verdict baseline   # expected exit 3
python3 verify_eval_contract.py --verdict candidate  # expected exit 0
```

The contract suite checks 13 scenarios, including late results, reviewed labels, versioned snapshots, incomplete coverage, and release decisions. The negative-control runner injects eight deliberately broken behaviors into temporary copies and checks that the tests reject them.

## Results and limits

| Check | Result |
| --- | --- |
| Reference contract suite | 13 of 13 passed |
| Deliberately broken variants | 8 of 8 caught by the final suite |
| Frozen synthetic refund fixtures | Baseline 5 of 7; candidate 7 of 7 |

The first negative-control run caught 7 of 8. A duplicate result restored the right state before the test looked. Moving the assertion directly after the stale write caught the missing case.

See [baseline.json](baseline.json), [candidate.json](candidate.json), [negative-controls.json](negative-controls.json), and [test-run.txt](test-run.txt) for the original evidence. The README was prepared for publication; the two scripts and evidence files are unchanged from the local verification bundle.

The harness uses in-memory SQLite and a local CLI subprocess. Workers, review, tool effects, and integration calls are simplified models. These runs do not establish live-model quality, production reliability, judge accuracy, or vendor parity.
