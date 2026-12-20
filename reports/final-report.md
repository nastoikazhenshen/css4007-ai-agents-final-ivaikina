# Final Report

## Fork URL and Final Commit Hash

Repository: https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina

Submission integration: [PR #1](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/pull/1) and [PR #2](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/pull/2). The tested release is identified by the merge commit and the checkout hash printed by `scripts/local_check.sh`.
Earlier functional code revision: `43342f873c89d0f3a5697910aebb49a220750bee` ([commit](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/43342f873c89d0f3a5697910aebb49a220750bee)).
Record the exact final checkout with `git rev-parse HEAD` at submission.

## Demonstrated Level and Functionality

Target: A level, subject to instructor assessment. TenderScout is a procurement research assistant, not an autonomous bidder. It collects public tender metadata from eight countries, preserves official source identity, normalizes records into SQLite, checks relevance and dates, uses bounded native model tools, processes source documents, and presents results through a local FastAPI and React interface. English is the initial UI language; Russian is selectable. Extracted facts and model proposals are separate from verified routing. Plans, archived tenders, uncertain deadlines and active records are not interchangeable.

The Active worklist includes verified tenders and manual selections, with a heart marking the latter in the general list. An uploaded file is linked to one tender and available to OCR, bilingual translation and technical analysis. Verified status and deadline evidence continue to come from official sources. The paid card workflow generates its summary once from the available research and reuses downloaded originals.

## Setup and Execution

Use Python 3.12 and Node.js 22+. From the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r collectors/requirements.txt
npm --prefix frontend install --no-audit --no-fund
bash scripts/local_check.sh
.venv/bin/python -m scripts.serve_local
```

Open http://127.0.0.1:8000. The local check writes its isolated database, JUnit XML, acceptance report and graph demonstration to a new directory in ignored `var/`. No API key is needed and no paid inference runs. A separate live demonstration is available with `.venv/bin/python -m scripts.academic_demo --live --authorize-paid` only after inspecting the shared persistent $1 reservation ledger, configuring a local ignored .env and explicitly approving the spend. Model availability is checked before inference. Do not recreate the ledger to extend the cap.

## Architecture and Decisions

See [architecture](../docs/ACADEMIC_FINAL_ARCHITECTURE.md). The local operator uses a typed LangGraph StateGraph, parallel deterministic scope and timeline checks, conditional bounded research, independent evidence verification and a bounded refinement. The existing orchestrator controls native calls, schemas, permissions, token/time/action budgets and stopping. Read-only source allowlists and robots checks are enforced outside the LLM. A verified source excerpt is necessary but not sufficient for a current deadline. SQLite transactions and revision/hash-bound caches protect persistence; original document bytes are retained separately from extracted and translated text.

## Evaluation Results and Limitations

The 20 December release acceptance passed `bash scripts/local_check.sh`: 658 Python tests, 2 skips for unavailable original PDF fixtures, 10 Node tests, 17 React tests, the frontend build, report validation and the 67-record SQLite replay. The isolated LangGraph demo completed with 3 native tool calls and preserved the archived classification. The UI and HTTP regressions cover the shortlist and Active worklist, direct document upload, public attachment recovery, OCR preparation, bilingual translation using test responses, and independent official deadline verification. A fresh online sweep of all eight countries and production model latency remain unmeasured.

Confirmed baseline after LangGraph and bilingual migration: [CI 50506039425](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506039425) at `cac2deb`, **590 passed, 2 skipped** in the full Python suite; **8 React tests passed**, production build passed. The latest document-format correction is tracked in [CI 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288); consult its final status and run the local check for submission evidence.

The 67-record archival replay passed ingestion and Final Acceptance (six source runs, no ingestion errors, SQLite integrity OK; 19 history, 18 past-deadline review, 30 unknown deadline). This is not a live coverage estimate. A 13-case controlled temporal fault-injection experiment measured 4/13 correct deadline-or-abstention outcomes before the independent reliability guard and 13/13 after it, with 4 baseline false-history routes and 0 new false-Active decisions. Reproduce using `python -m tests.test_temporal_reliability`. These are synthetic tests and not an independent market precision/recall estimate.

The full three-arm live rule/model/agent comparison has not been performed. No unsupported precision, recall, F1, token-cost or latency results are claimed. The archived fixture run is not fresh source verification. Office and image extraction are bounded; legacy DOC requires an installed antiword binary, OCR requires suitable Tesseract languages, and scanned/unsupported content can be incomplete. A dedicated full document lifecycle registry and a complete historical privacy audit remain outside this verified candidate. No paid API request was made during the original CI-only preparation; the later student-authorized local trials are recorded below.

## Tool Selection Evidence (C/A)

Eight native-format research actions: inspect_tender, inspect_document, extract_image_text, translate_and_extract, verify_status_and_deadline, search_official_contact, assess_commercial_relevance and browse_official_source (separately gated). Actual execution is counted only for native calls dispatched through the permission and argument validators. The earlier [Week 14 live OpenAI demonstration](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336) recorded three native calls and 5,244 tokens on an archived fixture; this is not proof of the new graph with a live model. The current offline graph demo executes three native-format mock calls through real tools and records the central decision as history.

## State, Multi-step Trace, and Guardrails (A)

The offline demonstration saves a graph trace: validate, scope and timeline, plan, research, verify, self_critique, refine_timeline, finish. Parallel analysis order may differ. The 25 Week 15 regression tests cover the four mandatory challenges (prompt injection, repeated tool failure, unauthorized action and execution limits) plus related validation, recovery and tracing. Six graph tests cover conditional execution, cache replay, invalid inputs, action limits, concurrent budget reservations and plan separation. Completed matching checkpoints are replayable without another provider call; interrupted paid runs require review rather than blind re-execution. Native tool execution is not equivalent to an external write, and no tool can promote Active or submit a bid.

## Research Paper and Presentation (A)

Musa Shams, LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic Retrieval-Augmented Generation (arXiv preprint, 29 July 2026): https://arxiv.org/abs/2607.27353. See [selection](paper-selection.md) and [5–7 minute defense outline](../docs/PAPER_PRESENTATION_NOTES.md). The controlled fault-injection evaluation is inspired by the paper, not a reproduction of its results. The oral presentation and unseen defense remain student responsibilities.

### Paired document retrieval experiment

The tender card keeps the existing passage selection and uses SQLite FTS5 to rank short excerpts for five fields that the original selection may have missed. The fields are procurement contact, bid submission date, technical specification, quantity and budget. It adds at most five excerpts of up to 420 characters each to the existing analysis request. Findings link to the original document and page. If the model is unavailable, the card can display original excerpts. Official deadline and contact verification still run independently.

Run `python -m scripts.evaluate_document_rag` from the repository root. A retrieval hit requires the labelled original excerpt, document digest and page to match. Both arms use the same extracted text and labelled excerpts.

| Synthetic fixture | Pages | Existing selection | Augmented selection | Evidence characters before / after |
| --- | ---: | ---: | ---: | ---: |
| Peruvian bases, Spanish | 105 | 0/5 | 5/5 | 3192 / 3410 |
| Brazilian procurement, Portuguese | 65 | 0/5 | 5/5 | 3192 / 3376 |
| Short English control | 1 | 5/5 | 5/5 | 183 / 183 |
| Total | 171 | 5/15 | 15/15 | 6567 / 6969 |

Following LayerRAG-Bench, the evaluation checks the failure layers separately. The scope check rejects evidence bound to another tender. The output validator recovers a known change in field names. A fabricated quote and a number absent from the quote are rejected under both strict and repair settings. The two long fixtures deliberately place the requested facts after repeated procurement language. These measurements describe controlled retrieval, scope and output validation. They do not estimate live-model accuracy, OCR quality, production recall, latency or API cost.

## AI Assistance Disclosure

ChatGPT assisted with implementation, integration, code review, regression tests, troubleshooting, documentation and preparation of the paper outline. The student must run the project locally, verify the evidence, explain the architecture and limitations, and demonstrate independent understanding. The original public research paper is cited separately from AI assistance and project measurements.

## Final code verification — 19 December 2026

[GitHub Actions run 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288) completed successfully at `43342f873c89d0f3a5697910aebb49a220750bee`: **597 passed, 2 skipped** in the full Python suite; **25/25 guardrail tests, 6/6 graph tests, 7/7 new document-format tests, 8/8 React tests**, production build and 67-record offline archival acceptance succeeded. Group tests are subsets, not additional to the full suite. No live paid experiment was executed. The subsequent commits are documentation and validation configuration; local acceptance on the exact submission SHA is still required.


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
