# Final Report

## Fork URL and Final Commit Hash

Repository: https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina

GitHub identifies this repository as a fork of [the instructor repository](https://github.com/ardakshalkar/css4007-ai-agents-final). Tested application revision on `main`: [be2512df865053fa52d965f14874b6069608c2a2](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/be2512df865053fa52d965f14874b6069608c2a2). The submission SHA identifies the commit that contains this report and the final evidence. Take it from `git rev-parse HEAD` after updating `main`.

## Demonstrated Level and Functionality

Target: A level, subject to instructor assessment. TenderScout is a procurement research assistant, not an autonomous bidder. It collects public tender metadata from eight countries, preserves official source identity, normalizes records into SQLite, checks relevance and dates, uses bounded native model tools, processes source documents, and presents results through a local FastAPI and React interface. English is the initial UI language; Russian is selectable. Extracted facts and model proposals are separate from verified routing. Plans, archived tenders, uncertain deadlines and active records are not interchangeable.

The Active worklist includes verified tenders and manual selections, with a heart marking the latter in the general list. Tender and planned-project cards accept up to six attachments per batch for OCR, bilingual translation and analysis. Relevance and technical findings cite the original document and page. Planned-project cards recover their description and documents from the planning source and show cited project contacts and milestones. Shared publications are scoped to the named project for analysis. Verified procurement deadlines use official tender evidence. A paid card review reuses downloaded originals and the previous attempt for matching evidence.

## Setup and Execution

Use Python 3.12 and Node.js 22+. From the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r collectors/requirements.txt
npm --prefix frontend install --no-audit --no-fund
bash scripts/local_check.sh
.venv/bin/python -m scripts.serve_local
```

Open http://127.0.0.1:8000. To open the archive in the interface, set `TENDERSCOUT_DB` to the absolute path of `registry.sqlite3` in the isolated directory printed by `scripts/local_check.sh`. The same directory contains JUnit XML, the acceptance report and the graph demonstration. The local check requires zero credentials and performs zero paid requests. The optional live demonstration runs with `.venv/bin/python -m scripts.academic_demo --live --authorize-paid` after configuring a local ignored `.env` and explicitly approving spend. The persistent ledger applies a shared USD 5 reservation cap and a USD 0.05 per-tender cap. Model availability is checked before inference.

## Architecture and Decisions

See [architecture](../docs/ACADEMIC_FINAL_ARCHITECTURE.md). The local operator uses a typed LangGraph StateGraph, parallel deterministic scope and timeline checks, conditional bounded research, independent evidence verification and a bounded refinement. The existing orchestrator controls native calls, schemas, permissions, token/time/action budgets and stopping. Read-only source allowlists and robots checks are enforced outside the LLM. A verified source excerpt is necessary but not sufficient for a current deadline. SQLite transactions and revision/hash-bound caches protect persistence; original document bytes are retained separately from extracted and translated text.

## Evaluation Results and Limitations

On 21 December, `bash scripts/local_check.sh` passed on the same application tree as the tested `main` revision. With the matching public Indonesian PDF fixture present, **717 pytest cases passed with zero skips**. The 10 Node tests, 23 React tests, production build and Week 10–17 report validation also passed. The 26 Indonesia unittest cases overlap the Python suite. [GitHub Actions](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50673545327) passed on the tested `main` revision. A separate loopback HTTP check served the React build, the archive, the OPGW card and its official document link with all provider keys absent.

The 67-record archival replay passed ingestion and Final Acceptance (six source runs, no ingestion errors, SQLite integrity OK; 19 history, 18 past-deadline review, 30 unknown deadline). This is not a live coverage estimate. A 13-case controlled temporal fault-injection experiment measured 4/13 correct deadline-or-abstention outcomes before the independent reliability guard and 13/13 after it, with 4 baseline false-history routes and 0 new false-Active decisions. Reproduce using `python -m tests.test_temporal_reliability`. These are synthetic tests and not an independent market precision/recall estimate.

The [recorded results](evidence/final_offline_trace.json) also include a six-notice PLN Batam archive check. Replaying the submission classifier on stored source excerpts matched four bid deadlines and left two registration or qualification cases blank. The PDF link and saved submission field agree for the OPGW example, 14 September 2026 at 12:00 WIB. This check reuses archived text. A fresh eight-country sweep, production latency and a live rule/model/agent comparison were outside this final acceptance. Office and image extraction are bounded. Legacy DOC requires antiword and scanned PDFs require suitable Tesseract language packs.

## Tool Selection Evidence (C/A)

Eight native-format research actions: inspect_tender, inspect_document, extract_image_text, translate_and_extract, verify_status_and_deadline, search_official_contact, assess_commercial_relevance and browse_official_source (separately gated). Actual execution is counted only for native calls dispatched through the permission and argument validators. The [Week 14 live OpenAI job log](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336/job/145896235106) independently confirms three native calls, valid final JSON and 5,244 tokens on an archived fixture. The current offline graph demo executes three native-format mock calls through real tools and records the central decision as history. The 19 December LangGraph live results below are a separate student-reported demonstration. The 21 December run was offline and used zero paid requests.

## State, Multi-step Trace, and Guardrails (A)

The [reproducible offline execution trace](evidence/final_offline_trace.json) records all nine graph steps, three successfully dispatched tools, validated arguments, remaining action budget and the stopping reason. The final output passed validation and preserved the archived `history` decision. Parallel analysis order may differ. The focused guardrail and graph suite passed **34 tests**. It covers prompt injection, repeated tool failure, unauthorized action and execution limits, as well as checkpoint replay and evidence verification. Successful matching checkpoints can be replayed. Interrupted paid runs require operator review. Bid submission and direct Active promotion are unavailable to model tools.

| Mandatory guardrail | Observed behavior |
| --- | --- |
| Prompt injection in source data | The injected shell request dispatches no handler. |
| Repeated tool failure | The orchestrator stops at the failure limit and reports the reason. |
| Unauthorized or unapproved action | The action is rejected before invocation. |
| Execution limit | The next tool handler is skipped once the action budget is exhausted. |

See [the named tests](../tests/test_week15_guardrails.py) and their pass statuses in the [trace](evidence/final_offline_trace.json). The [defense checklist](../docs/ACADEMIC_FINAL_ARCHITECTURE.md#defense-checklist) gives the order for showing the running app, trace and guardrail test.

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

The 19 December code revision `6bea41b92d8c6b246b99e41fcc0c9dbffd06371d` passed [CI 50517148647](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50517148647). These historical live runs used an archival fixture with source networking disabled. The 21 December acceptance above supplies the current regression results.
