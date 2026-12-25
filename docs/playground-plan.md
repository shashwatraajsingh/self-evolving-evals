# Playground implementation plan

## Goal
Visitors should be able to reproduce a real failure, turn its evidence into a reviewed regression fixture, compare two agent versions on the same frozen dataset, and see whether the release gate blocks or permits each version. No account, secret, or paid API.

## Plan review
A clickable animation of the recorded five-step race would be easy but not sufficient: the existing Azure replay already does that, and the user could never change inputs or prove that a result was computed. A general LLM sandbox would be harder to reproduce, would require a model credential or paid backend, and would not demonstrate the repository's contract. Reject both.

Selected: a two-experiment browser lab running the repository's actual Python functions via pinned Pyodide, not precomputed output. The refund lab lets a user change policy window, elapsed days and receipt status, reproduce the baseline failure, submit a policy-derived expected result for review, freeze a versioned dataset and execute baseline/candidate against exactly the same cases. The gate uses the original `verdict` with critical failures for reviewed regressions. The original public seven cases are always preserved; an approved new case is a public regression, not an unseen holdout. A second lab runs a stale-worker schedule against the original Conversation and a deliberately faulty variant. The visitor selects assertion timing and can reorder arrivals or inject a duplicate, observing actual state transitions.

## Acceptance
- The page loads from static hosting, explains synthetic-only scope, and shows a clear loading/error state.
- User-created inputs change the computed result; baseline and candidate are actually invoked.
- Review rejects incorrect labels; unreviewed cases cannot enter the frozen run.
- Snapshot hash changes after approval, original cases remain unchanged, and both agent versions use the same frozen hash.
- Original seven cases yield 5/7 FAIL and 7/7 PASS; adding a verified regression changes the evaluated case count. An incorrect result cannot pass simply because the aggregate is high.
- A stale-worker race can pass the final-only assertion while failing the immediate assertion; reordering events changes the result.
- Exportable JSON preserves inputs, trace, labels, version hashes, results and limitations; no credentials or application data leave the browser (the version-pinned runtime is fetched at build time and served same-origin).
- Locally run existing contract suite, negative controls, new Python unit tests and browser tests on desktop and mobile. If a browser or hosting gate fails, repair and re-run; don't merge an unverified build. Preserve existing replay/grounded pages.
- Merge only the verified additive files to main; then deploy to the existing Azure Static Web App if its authorized deployment path is available. Verify the deployed assets and actual browser run; explicitly report any blocked deployment.

## Implementation review
The original approach that fetched the runtime from a CDN in the browser was rejected after Chromium could not load it in the isolated test environment. Runtime preparation now verifies six pinned files by SHA-256 at build time and serves them same-origin. This removes a runtime external fetch and allows a narrow CSP. The mobile table was also revised from horizontal scrolling to labeled stacked rows so both agent outputs remain visible.

Verified locally: the original 13 contract tests passed and all 8 negative controls were caught; 4 new Python tests passed. Actual Chromium browser smoke passed at 1366px and 375px: the original 5/7 FAIL vs 7/7 PASS, rejection of an incorrect review, approved 8-case run (5/8 FAIL vs 8/8 PASS), JSON export with matching snapshot hashes, changed inputs, and late-result final/immediate versus no-duplicate checks. No page errors or failed requests during the smoke runs. The staged Azure layout was independently exercised at the same two widths. This verifies the local/staged build, not the live Azure deployment.
