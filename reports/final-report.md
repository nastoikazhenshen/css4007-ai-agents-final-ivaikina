# Final Report

## Fork URL and Final Commit Hash

Repository: https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina

I used a fork of [the instructor repository](https://github.com/ardakshalkar/css4007-ai-agents-final). Tested application revision on `main`: [be2512df865053fa52d965f14874b6069608c2a2](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/be2512df865053fa52d965f14874b6069608c2a2). I will submit the fork URL and the current commit SHA from the [main branch history](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commits/main/). The SHA above identifies the tested application revision.

## Demonstrated Level and Functionality

I chose A level and built TenderScout to help research public procurement opportunities for power-line infrastructure. It collects public tender metadata from eight countries, preserves official source identity, normalizes records into SQLite, checks relevance and dates, uses bounded native model tools, processes source documents, and presents results through a local FastAPI and React interface. English is the initial UI language; Russian is selectable. Extracted facts and model proposals are separate from verified routing. Plans, archived tenders, uncertain deadlines and active records are not interchangeable.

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

I use two connected workflows. LangGraph manages the research task and decides when to investigate missing fields. Document RAG prepares evidence that can be used by the card analysis and passed into graph research when it runs. [Architecture overview](../docs/ACADEMIC_FINAL_ARCHITECTURE.md)

### LangGraph state and transitions

`run_research_graph()` calls `build_graph()` to assemble a typed `ResearchState`. The state carries initial scope and timeline findings, missing fields, tool results, verification outcomes, trace entries and a stopping reason. The SQLite checkpointer can replay a completed run with the same inputs. An interrupted run requires review before a new paid attempt. [Graph implementation](../agent/research_graph.py)

```mermaid
flowchart TD
    V["validate"] -->|Valid record| T["timeline"]
    V -->|Valid record| S["scope"]
    V -->|Invalid record| E["End"]
    T --> P["plan"]
    S --> P
    P -->|Agent available and gaps found| R["research"]
    P -->|Skip model research| C["verify"]
    R --> C
    C --> Q["self_critique"]
    Q -->|New evidence and missing or conflicting date| F["refine_timeline"]
    Q -->|No refinement needed| D["finish"]
    F --> D
    D --> E
```

1. **Initial checks.** `validate()` checks record identity. `timeline()` uses `deterministic()` on original evidence. In parallel, `scope()` calls `TenderTools.assess_commercial_relevance()`. Both branches join at `plan()`, which identifies missing scope, contacts and, for tenders, submission dates or official status.
2. **Tool selection and adaptation.** In `research()`, `agent.run()` receives the gaps as its goal. The model chooses native tools. Python validates permissions, arguments and budgets before dispatch, then returns each observation so the model can choose its next action.
3. **Verification and stopping.** `verify()` calls `review_proposals()` to compare proposed facts with the record and tool evidence. `critique()` can trigger a single deterministic `refine()` pass without another model call. `finish()` records the result and stopping reason. Official routing uses independent evidence checks.

### From a document to the card and research graph

| Step | Function path | Result |
| --- | --- | --- |
| Extract and bind | `prepare_documents()` or `prepare_upload()` → `prepare_document()` | I keep the original file, extract embedded text or use OCR when needed, and bind each document to its tender or planned project. |
| Retrieve relevant text | `process_tender_documents()` → `prepare_document_context()` → `retrieve_passages()` → `focus_passages()` | Python selects passages and adds targeted excerpts for contacts, deadlines, technical parameters, quantities and budget. Each excerpt retains its page and document identity. |
| Interpret and validate | `analyze_prepared_documents()` → `save_document_insights()` → `analyze()` → `validate_findings()` | If a provider is available, the LLM returns structured findings. Python checks each passage ID, original quote and numeric value. The card can also surface original excerpts without a model. |
| Present and reuse | `save_display_card()` and, when research is enabled, `run_research_graph(document_context=…)` | Related evidence updates the card and can inform tool-driven research. The translation stage refreshes the context in English and Russian. Contacts and dates from manual uploads remain leads until independently verified. |

[Card workflow](../scripts/local_operator.py) · [Passage retrieval and validation](../agent/document_intelligence.py) · [Targeted retrieval](../agent/document_retrieval.py)

## Evaluation Results and Limitations

For the 21 December acceptance, I used the results of `bash scripts/local_check.sh` on the same application tree as the tested `main` revision. With the matching public Indonesian PDF fixture present, **717 pytest cases passed with zero skips**. The 10 Node tests, 23 React tests, production build and Week 10–17 report validation also passed. The 26 Indonesia unittest cases overlap the Python suite. [GitHub Actions](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50673545327) passed on the tested `main` revision. A separate loopback HTTP check served the React build, the archive, the OPGW card and its official document link with all provider keys absent.

The 67-record archival replay passed ingestion and Final Acceptance (six source runs, no ingestion errors, SQLite integrity OK; 19 history, 18 past-deadline review, 30 unknown deadline). This is not a live coverage estimate. A 13-case controlled temporal fault-injection experiment measured 4/13 correct deadline-or-abstention outcomes before the independent reliability guard and 13/13 after it, with 4 baseline false-history routes and 0 new false-Active decisions. Reproduce using `python -m tests.test_temporal_reliability`. These are synthetic tests and not an independent market precision/recall estimate.

The [recorded results](evidence/final_offline_trace.json) also include a six-notice PLN Batam archive check. Replaying the submission classifier on stored source excerpts matched four bid deadlines and left two registration or qualification cases blank. The PDF link and saved submission field agree for the OPGW example, 14 September 2026 at 12:00 WIB. This check reuses archived text. A fresh eight-country sweep, production latency and a live rule/model/agent comparison were outside this final acceptance. Office and image extraction are bounded. Legacy DOC requires antiword and scanned PDFs require suitable Tesseract language packs.

## Tool Selection Evidence (C/A)

Eight native-format research actions: inspect_tender, inspect_document, extract_image_text, translate_and_extract, verify_status_and_deadline, search_official_contact, assess_commercial_relevance and browse_official_source (separately gated). Actual execution is counted only for native calls dispatched through the permission and argument validators. The [Week 14 live OpenAI job log](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336/job/145896235106) independently confirms three native calls, valid final JSON and 5,244 tokens on an archived fixture. The current offline graph demo executes three native-format mock calls through real tools and records the central decision as history. I recorded the separate 19 December live LangGraph results in my local terminal. The 21 December run was offline and used zero paid requests.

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

Musa Shams, LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic Retrieval-Augmented Generation (arXiv preprint, 29 July 2026): https://arxiv.org/abs/2607.27353. See [selection](paper-selection.md) and [5–7 minute defense outline](../docs/PAPER_PRESENTATION_NOTES.md). The controlled fault-injection evaluation is inspired by the paper, not a reproduction of its results. At the defense, I will explain the paper’s method, results and limitations, demonstrate the autonomous workflow and respond to the unseen guardrail challenge.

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

## Submission and Defense Checklist

I checked the report against the [shared submission requirements](../README.md#submission-requirements) and the [A-level criteria](../A.md#mandatory-requirements).

| Requirement | Evidence |
| --- | --- |
| Fork URL, submission revision, source, startup and weekly work | The fork and revision are above. See [README](../README.md), [application code](../agent/), [proposal](proposal.md) and the [Week 10–17 reports](./). |
| Test cases and measured results | See [test suite](../tests/), evaluation above and the [recorded acceptance](evidence/final_offline_trace.json). |
| Tool definitions, executions and model selection evidence | See [tool contract](../agent/tool_contract.py), the trace and the live job linked above. |
| Agent state, adaptive workflow and guardrails | See the transitions above and the [guardrail tests](../tests/test_week15_guardrails.py). |
| Working demo, technical defense and research presentation | I will open a card, show the complete offline tool trace and a blocked action, then present the paper and respond to the instructor’s challenge. [Defense checklist](../docs/ACADEMIC_FINAL_ARCHITECTURE.md#defense-checklist) · [Paper outline](../docs/PAPER_PRESENTATION_NOTES.md) |

## AI Assistance Disclosure

I used AI assistance for implementation, testing and presentation preparation.

## Local acceptance and live-model error analysis — 19 December 2026

I recorded the terminal output from my macOS run. The complete offline local acceptance on `489eb0024d54ff73879b3b25bf80b8201d39b318` passed: 597 pytest cases (2 skipped), 10 Node tests, 26 Indonesia unittest cases, 8 React tests, frontend build, report validation, 67 archived candidates and six source runs with zero ingestion errors and SQLite integrity OK. The offline graph demo executed three mock native-format calls. The unittest cases overlap the pytest suite and must not be added to the Python total.

I recorded the following terminal measurements from my explicitly authorized local OpenAI and LangGraph runs on an archived record.

| Attempt | Outcome | Native calls | Executed calls | Input tokens | Output tokens | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | repeated_tool_failure | 6 | 4 | 10448 | 254 | 10702 |
| 2 | invalid_final_json | 4 | 4 | 9207 | 357 | 9564 |
| 3 | completed | 4 | 4 | 7401 | 82 | 7483 |

The first trace showed two missing local document observations followed by blocked duplicate calls. The guard stopped the loop as designed. [Commit fdec5ab](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/fdec5abee1aafc31162e856033406b7fc166dc0c) advertises runtime-available tools and excludes completed argument-free actions for providers supporting finalization, while retaining dispatch guards. The second run executed all four requests but its final output was rejected; the raw model response was not inspected. [Commit 6bea41b](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/6bea41b92d8c6b246b99e41fcc0c9dbffd06371d) requires strict evidence selection even with no eligible candidates and permits one bounded schema correction. Both fixes have passing regression CI.

The third run reported completed, four native calls and four executed calls, unchanged central decision history, and all nine graph nodes: validate, scope, timeline, plan, research, verify, self_critique, refine_timeline, finish. The model identifier reported by the local provider was gpt-6-luna. Total tokens fell by 30.08% between the first and third runs; these three sequential attempts demonstrate debugging, not a controlled performance benchmark. Cumulative budget ledger: 16 reservations and 16 audited requests, zero unmatched reservations, USD 0.02288 reserved, estimated USD 0.003167585, USD 0.97712 remaining; actual invoice not verified. I recorded these measurements from my terminal. I will retain the local commit SHA and sanitized trace for the defense.

The 19 December code revision `6bea41b92d8c6b246b99e41fcc0c9dbffd06371d` passed [CI 50517148647](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50517148647). These historical live runs used an archival fixture with source networking disabled. The 21 December acceptance above supplies the current regression results.
