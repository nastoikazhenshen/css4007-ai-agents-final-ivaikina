# Final Report

## Fork URL and Final Commit Hash

Repository: https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina

Submission candidate: [PR #1](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/pull/1), branch `feature/week16-academic-migration`.
Functional code revision: `43342f873c89d0f3a5697910aebb49a220750bee` ([commit](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/43342f873c89d0f3a5697910aebb49a220750bee)).
Record the exact final checked-out commit with `git rev-parse HEAD` at submission: the documentation commit necessarily follows the referenced code revision. The candidate is not merged pending local review. Prepared on 19 December 2026, ahead of the final reporting window.

## Demonstrated Level and Functionality

Target: A level, subject to instructor assessment. TenderScout is a procurement research assistant, not an autonomous bidder. It collects public tender metadata from eight countries, preserves official source identity, normalizes records into SQLite, checks relevance and dates, uses bounded native model tools, processes source documents, and presents results through a local FastAPI and React interface. English is the initial UI language; Russian is selectable. Extracted facts and model proposals are separate from verified routing. Plans, archived tenders, uncertain deadlines and active records are not interchangeable.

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

Confirmed baseline after LangGraph and bilingual migration: [CI 50506039425](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506039425) at `cac2deb`, **590 passed, 2 skipped** in the full Python suite; **8 React tests passed**, production build passed. The latest document-format correction is tracked in [CI 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288); consult its final status and run the local check for submission evidence.

The 67-record archival replay passed ingestion and Final Acceptance (six source runs, no ingestion errors, SQLite integrity OK; 19 history, 18 past-deadline review, 30 unknown deadline). This is not a live coverage estimate. A 13-case controlled temporal fault-injection experiment measured 4/13 correct deadline-or-abstention outcomes before the independent reliability guard and 13/13 after it, with 4 baseline false-history routes and 0 new false-Active decisions. Reproduce using `python -m tests.test_temporal_reliability`. These are synthetic tests and not an independent market precision/recall estimate.

The full three-arm live rule/model/agent comparison has not been performed. No unsupported precision, recall, F1, token-cost or latency results are claimed. The archived fixture run is not fresh source verification. Office and image extraction are bounded; legacy DOC requires an installed antiword binary, OCR requires suitable Tesseract languages, and scanned/unsupported content can be incomplete. A dedicated full document lifecycle registry and a complete historical privacy audit remain outside this verified candidate. No paid API request was made for this finalization.

## Tool Selection Evidence (C/A)

Eight native-format research actions: inspect_tender, inspect_document, extract_image_text, translate_and_extract, verify_status_and_deadline, search_official_contact, assess_commercial_relevance and browse_official_source (separately gated). Actual execution is counted only for native calls dispatched through the permission and argument validators. The earlier [Week 14 live OpenAI demonstration](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336) recorded three native calls and 5,244 tokens on an archived fixture; this is not proof of the new graph with a live model. The current offline graph demo executes three native-format mock calls through real tools and records the central decision as history.

## State, Multi-step Trace, and Guardrails (A)

The offline demonstration saves a graph trace: validate, scope and timeline, plan, research, verify, self_critique, refine_timeline, finish. Parallel analysis order may differ. The 25 Week 15 regression tests cover the four mandatory challenges (prompt injection, repeated tool failure, unauthorized action and execution limits) plus related validation, recovery and tracing. Six graph tests cover conditional execution, cache replay, invalid inputs, action limits, concurrent budget reservations and plan separation. Completed matching checkpoints are replayable without another provider call; interrupted paid runs require review rather than blind re-execution. Native tool execution is not equivalent to an external write, and no tool can promote Active or submit a bid.

## Research Paper and Presentation (A)

Musa Shams, LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic Retrieval-Augmented Generation (arXiv preprint, 29 July 2026): https://arxiv.org/abs/2607.27353. See [selection](paper-selection.md) and [5–7 minute defense outline](../docs/PAPER_PRESENTATION_NOTES.md). The controlled fault-injection evaluation is inspired by the paper, not a reproduction of its results. The oral presentation and unseen defense remain student responsibilities.

## AI Assistance Disclosure

ChatGPT assisted with implementation, integration, code review, regression tests, troubleshooting, documentation and preparation of the paper outline. The student must run the project locally, verify the evidence, explain the architecture and limitations, and demonstrate independent understanding. The original public research paper is cited separately from AI assistance and project measurements.

## Final code verification — 19 December 2026

[GitHub Actions run 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288) completed successfully at `43342f873c89d0f3a5697910aebb49a220750bee`: **597 passed, 2 skipped** in the full Python suite; **25/25 guardrail tests, 6/6 graph tests, 7/7 new document-format tests, 8/8 React tests**, production build and 67-record offline archival acceptance succeeded. Group tests are subsets, not additional to the full suite. No live paid experiment was executed. The subsequent commits are documentation and validation configuration; local acceptance on the exact submission SHA is still required.
