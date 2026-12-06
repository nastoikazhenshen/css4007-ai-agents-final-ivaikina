# Semester Week 14 Progress Report

> Reporting window: 30 November–6 December 2026. Recorded 6 December 2026.

## Completed Work

- Reviewed the existing bounded multi-step tender research agent: native-format model calls, tool observations, explicit execution state, conditional actions, action/document/token/time/cost limits, and checkpointed traces.
- Selected a qualifying recent preprint, *LayerRAG-Bench: A Cross-Layer Reliability Benchmark for Agentic Retrieval-Augmented Generation* (Musa Shams, 29 July 2026), and completed `reports/paper-selection.md`.
- Adapted the paper's layer-specific reliability methodology to a deterministic temporal evidence guard. It differentiates known response-contract changes from stale, conflicting, incomplete, unauthorized or wrong-tender evidence.
- Extended date classification to distinguish submission, registration, opening, clarifications and other non-submission events. The new guard requires exact tender identity, original source text, a timestamp, complete required-source coverage and explicit supersession before confirming a current deadline.
- Added 13 controlled fault scenarios and a separate schema/context test, plus a reproducible comparison with the existing classifier. The classroom test fixtures are artificial and contain no private procurement material.
- Updated the repository CI configuration to execute the experiment. Existing seven tools and the orchestration interface remain unchanged.

## Important Commits

- `ce8160cebf266733378c0bb0a3d5277fe8721395` — research paper selection.
- `b7f5579a1539189ed85050ebcc12eec71d42f28b` — date typing, temporal guard, controlled fault evaluation and CI entrypoints.

## Current Functionality

The bounded agent can select registered tools, validate arguments, execute them, use tool observations in later model turns and terminate with a recorded reason. The new temporal guard can independently evaluate a trusted structured evidence snapshot. A verified future deadline is eligible for subsequent business validation, not automatically Active. If the source or its amendment index is incomplete, it abstains.

Reproduce with:

```bash
python -m pip install -r collectors/requirements.txt
python -m src.demo_week13_agent
python -m pytest -q tests/test_temporal_reliability.py
python -m tests.test_temporal_reliability
```

The existing demonstration uses a mock model; it is not proof of live model tool selection. The new experiment is also deterministic, with controlled faults, not a market-wide commercial evaluation. At report creation, GitHub Actions results for the classroom commit had not yet been verified. A classroom end-to-end live demonstration remains to be recorded.

## Problems Encountered

A correctly quoted deadline can still be obsolete. A schema repair does not establish source completeness or tender identity. The original classifier can route a dated notice to History without resolving later amendments. A late clarification need not be a deadline extension.

## Solutions

Separate contract normalization from source, temporal and identity checks; accept only explicitly linked supersession; preserve provenance; abstain on conflicts, missing documents and stale evidence. Keep the original classifier as an experimental baseline and do not let the guard assign Active. The educational guard currently operates on trusted snapshots; integration with source-specific amendment capture and effective routing is a later reliability task.

## What I Learned

A source-grounded answer is not necessarily a current answer. Reliable agentic systems must distinguish format validity, source validity, freshness, identity, completeness and final business eligibility. An abstention can be the correct outcome when evidence is insufficient. A controlled benchmark is useful for isolating failures but does not establish external validity.

## Next Week

Record an actual end-to-end autonomous tool-calling run in the classroom repository. Integrate the temporal guard with source-specific amendment discovery and central routing, test missing and inaccessible sources, prompt injection, unauthorized actions, repeated failures and execution limits. Expand the independent real-case evaluation and prepare the research paper explanation. AI coding assistance was used for implementation, testing and report drafting; the implementation and experimental assumptions must be understood and explained at defense.

## OpenAI API demonstration option (added 6 December 2026)

A separate OpenAI Platform client and a secret-backed GitHub Actions demonstration were added as an alternative to the earlier OpenRouter-only flow. See [Week 14 OpenAI API instructions](../docs/WEEK14_OPENAI_API.md). The new workflow expects the GitHub Actions repository secret `OPENAI_API_KEY`, not `OPENROUTER_API_KEY`. The provider is the paid OpenAI API, with a strictly limited classroom run on an archived public tender fixture. Tool-call results are only considered live evidence once the GitHub Actions run is successful and its artifact is verified; code presence alone is not evidence of a successful call.

## Verified Week 14 live end-to-end evidence — 6 December 2026

The independent GitHub Actions run [Week 14 OpenAI API agent demonstration #6](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336) completed **successfully** against an **archived public procurement reference**, not a newly verified active market opportunity. It used the real `gpt-4.1-mini` API, produced three actual native tool executions, obtained a parseable final JSON answer, consumed 4,725 prompt tokens plus 519 completion tokens (5,244 total), and preserved the original central decision `history`. The workflow archived a sanitized execution report and checkpoint. This confirms the classroom **tool-call loop** (state, tools, conditional continuation and bounded stopping), not comprehensive national source coverage.

After that demonstration, the educational repository also incorporated evidence-bound AI fact review, official URL normalization, the updated SQLite unified registry, final acceptance checks and public-source regression fixtures. The original OpenAI adapter and the deterministic Week 14 temporal guard were retained. New regression tests and their CI results are tracked separately; new features should not be represented as present during the earlier successful API run.
