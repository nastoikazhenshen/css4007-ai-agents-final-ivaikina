# Semester Week 16 Progress Report

## Completed Work

Reviewed README and A-level requirements, preserved the Week 15 verified baseline, and prepared a feature-branch migration of the international collectors, local FastAPI service, full React UI, eight-tool bounded agent, document workbench, temporal reasoning, source-bound evidence verification and SQLite durability. Adapted the research code to a neutral educational identity and preserved the independently enforced Week 15 permission checks, recovery and limits. No private data or credential files are included in the migration. The first migration CI ran on commit `8a4a08d`. It passed 195 collector, 50 agent/tool, 25 Week 15 guardrail, 84 integration (1 skipped), 5 OpenAI adapter and 26 Indonesia regression cases. The archive ingest retained 67 records in 6 source runs with zero ingestion errors. The job then failed before the new UI and additional test steps because the acceptance script was invoked without the repository module path. This was corrected in commit `f351380`. The subsequent code commit `40ba53a` passed the full configured offline CI on 19 December: [run 50503462682](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50503462682). The application migration gate passed; independent live and expanded feature acceptance remain pending.

## Important Commits

- `8990683`: collector pagination, relevance and document extraction.
- `1239ddf`: source-bound lifecycle and document intelligence modules.
- `29ac505`: research tools, OCR, translation, temporal analysis.
- `df9907f`: local React interface and FastAPI service.
- `e140668`: advanced orchestration with earlier safety guards.
- `ead35d0`: academic regression suite adaptation.

## Current Functionality

The last verified main branch is `d557ed4`, with the successful Week 15 run [48369094652](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/48369094652). Week 16 migration features are on a review branch. The code commit `40ba53a` passed offline regression; the branch is not merged, and additional product requirements remain open. The migrated, offline-tested source engine supports eight official-source research tools (browser separately gated), local source ingestion, document analysis and reviewable model proposals. Historical fixtures are not evidence of current opportunities. The selected paper is recorded in `reports/paper-selection.md`; a source-grounded presentation outline is included in `docs/PAPER_PRESENTATION_NOTES.md`. Independent three-arm evaluation is not complete.

## Problems Encountered

Different schemas, strict output contracts and the newer execution loop require compatibility adjustments. The local environment cannot resolve GitHub for a clone. Existing cached presentations are Russian-only, and legacy binary Office formats and a separate document-level registry need additional implementation; the tender-with-documents filter has been moved before server pagination. At the initial migration stage, a paid live comparison had not been authorized. Later opt-in live graph demonstrations are documented below; the full three-arm comparison remains pending.

## Solutions

Use a separate feature branch and offline CI. Keep original source snapshots immutable; validate model proposals independently. Retain academic reports and previous tests. Do not import private operational reports or provider credentials. Compare only manually labeled, frozen cases for the planned ablation.

## What I Learned

A large migration requires contract and permission checks, rather than simply replacing files. Document extraction, temporal evidence, model proposals, and verified business routing are separate stages. A framework does not by itself prove autonomy or reliability.

## Next Week

Complete and verify English/Russian localization, document processing and graph orchestration, then record actual evaluation and test results. Finish the paper presentation and defense traces. Week 17 requires the final source, report, README, verified test results, final commit hash and working live demonstration. Do not declare completion until those gates pass.

## Measured evaluation (19 December 2026)

| Test group | Passed | Skipped |
| --- | ---: | ---: |
| Core application | 8 | 0 |
| International collectors | 195 | 0 |
| Agent and official research | 50 | 0 |
| OpenAI classroom adapter | 5 | 0 |
| Week 15 guardrails | 25 | 0 |
| Evidence / registry integration | 84 | 1 |
| Indonesia regression | 26 | 0 |
| Temporal reliability | 14 | 0 |
| New migrated Python regressions, including document-filter pagination | 159 | 1 |
| **Python pytest total** | **566** | **2** |
| React UI (Vitest) | 7 | 0 |

These are the reported group counts from the exact successful CI job. The starter Node test and unittest stages also succeeded and are not included in the pytest total. TypeScript and Vite built successfully. The 67-row archival replay (six source runs, zero ingest errors) passed Final Acceptance with SQLite integrity OK and no issues. Bucket counts: 19 history, 18 past-deadline review, 30 unknown deadline. No current actionable tender is claimed from this archive. The document listing now filters tender rows with documents before applying page offsets; a dedicated per-document registry is still needed.

The earlier failed run [50503189155](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50503189155) preserved the data successfully but stopped because the acceptance script's direct invocation could not resolve the contracts package. Invoking the module with the repository on the import path fixed the problem; subsequent runs [50503345791](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50503345791) and [50503462682](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50503462682) succeeded. These tests use offline fixtures or mock responses, not a new real paid or live collection. No results are available for the proposed three-configuration ablation. At that intermediate checkpoint, localization, legacy Office processing, real LangGraph execution and independent evaluation were outstanding; later progress is recorded below. AI coding assistance was used in migration, testing and documentation; the student must understand and defend the design.


## Additional Week 16 implementation, 19 December

After the initial migration, the actual LangGraph workflow and six graph regression cases were integrated. The EN/RU UI and revision-bound translations passed [CI 50506039425](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506039425): 590 passed, 2 skipped in a single full Python collection, 8 UI tests, build passed. This supersedes the earlier grouped test totals. The offline graph trace executed three mock native calls, retained history, and changed no canonical record. The extended format migration exposed one HTML regression; the HTML-specific parser correction is tracked in [CI 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288). The 13-case controlled temporal comparison measured 4/13 vs 13/13 correct date-or-abstention outcomes, 4 baseline false-history routes, and zero new false-Active decisions. No live three-arm results are available. See the final report for remaining limitations.

## Final code verification — 19 December 2026

[GitHub Actions run 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288) completed successfully at `43342f873c89d0f3a5697910aebb49a220750bee`: **597 passed, 2 skipped** in the full Python suite; **25/25 guardrail tests, 6/6 graph tests, 7/7 new document-format tests, 8/8 React tests**, production build and 67-record offline archival acceptance succeeded. Group tests are subsets, not additional to the full suite. No live paid experiment was executed. At that checkpoint the subsequent commits were documentation and validation configuration. Later local acceptance and fixes are described below.


## Local acceptance and live-model error analysis — 19 December 2026

The student supplied actual terminal output from macOS. The complete offline local acceptance on `489eb0024d54ff73879b3b25bf80b8201d39b318` passed: 597 pytest cases (2 skipped), 10 Node tests, 26 Indonesia unittest cases, 8 React tests, frontend build, report validation, 67 archived candidates and six source runs with zero ingestion errors and SQLite integrity OK. The offline graph demo executed three mock native-format calls. The unittest cases overlap the pytest suite and must not be added to the Python total.

Subsequent explicitly authorized local OpenAI + LangGraph demonstrations on an archived record produced the following student-reported terminal measurements:

| Attempt | Outcome | Native calls | Executed calls | Input tokens | Output tokens | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | repeated_tool_failure | 6 | 4 | 10448 | 254 | 10702 |
| 2 | invalid_final_json | 4 | 4 | 9207 | 357 | 9564 |
| 3 | completed | 4 | 4 | 7401 | 82 | 7483 |

The first trace showed two missing local document observations followed by blocked duplicate calls. The guard stopped the loop as designed. [Commit fdec5ab](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/fdec5abee1aafc31162e856033406b7fc166dc0c) advertises runtime-available tools and excludes completed argument-free actions for providers supporting finalization, while retaining dispatch guards. The second run executed all four requests but its final output was rejected; the raw model response was not inspected. [Commit 6bea41b](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/6bea41b92d8c6b246b99e41fcc0c9dbffd06371d) requires strict evidence selection even with no eligible candidates and permits one bounded schema correction. Both fixes have passing regression CI.

The third run reported completed, four native calls and four executed calls, unchanged central decision history, and all nine graph nodes: validate, scope, timeline, plan, research, verify, self_critique, refine_timeline, finish. The model identifier reported by the local provider was gpt-6-luna. Total tokens fell by 30.08% between the first and third runs; these three sequential attempts demonstrate debugging, not a controlled performance benchmark. Cumulative budget ledger: 16 reservations and 16 audited requests, zero unmatched reservations, USD 0.02288 reserved, estimated USD 0.003167585, USD 0.97712 remaining; actual invoice not verified. The terminal output is student-reported evidence rather than independently retrieved local files; the final local SHA and sanitized detailed trace should be retained for defense.

The latest functional code revision `6bea41b92d8c6b246b99e41fcc0c9dbffd06371d` passed [CI 50517148647](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50517148647): **603 pytest passed, 2 skipped; 28 guardrail tests, 6 graph tests, 8 React tests**, full build and archive acceptance. Groups are subsets, not additional Python tests. This supersedes earlier counts. The latest revision still needs the complete local regression rerun. No further paid run is necessary to demonstrate this success. The live exercise is a real LLM on an archival fixture with source networking disabled, not fresh tender discovery or a three-arm ablation. Full live market coverage, independent comparative evaluation and real legacy-format checks remain unverified.


## Week 16 submission checkpoint — 19 December 2026

The Week 16 evaluation deliverable is published as an interim report, not a final release. The implementation under evaluation is on [feature/week16-academic-migration](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/tree/feature/week16-academic-migration) ([draft PR #1](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/pull/1)). Main retains the earlier baseline plus this reporting checkpoint until the remaining acceptance gates are reviewed.

The one-click automatic collection change [2408b3d](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/2408b3d60b0be920a397e456dc750dec6d91c088) passed [CI 50518645590](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50518645590): **607 pytest passed, 2 skipped; 28 mandatory and related guardrail regression cases; 9 React tests; frontend production build passed**. Group counts overlap the full suite. The server-managed bounded profile selects all eight countries, 15 standard or 20 priority pages where supported, a 60-day lookback, supplemental and planning sources, and conservative daily SAM batches. The student supplied a screenshot showing a real local collection in progress at 0/27 tasks, starting with Indonesia. No final market coverage, tender counts, or current Active result are inferred from that screenshot. The stationary loading icon was identified as a UI issue; a CSS rotation animation and a regression test were prepared after this verified CI run, with reduced-motion support. The new animation is not yet visually accepted. Developer-facing hints are retained temporarily at the student's request.

Week 16 requirements: executed test suite, recorded evaluation, analyzed failures, implementation improvements and documentation are evidenced above. All four mandatory guardrail scenarios have passing regression evidence. The paper presentation outline is prepared in [PAPER_PRESENTATION_NOTES.md](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/blob/2408b3d60b0be920a397e456dc750dec6d91c088/docs/PAPER_PRESENTATION_NOTES.md); the actual slide deck and oral rehearsal remain pending. The [sanitized local live evaluation evidence](evidence/final_local_live_results.json) contains only student-reported counts and outcomes, no keys, raw tender contents or private operational paths. The live model result is archival, not an online source-coverage test.

## Week 16 closeout — 20 December 2026

The [final report](final-report.md) now records the merged application revision, full local regression, archive acceptance and both controlled comparisons. The [offline trace](evidence/final_offline_trace.json) shows the finished autonomous workflow. Fresh eight-country collection and production latency remain outside this acceptance. The paper presentation, unseen challenge and final submission belong to the 21–22 December Week 17 window.
