# Week 16 migration and evaluation gates

## Current implementation
The academic application retains the full local React layout and FastAPI service; eight-country source integration, eight registered research capabilities (browser only with permission), bounded execution, OCR, document workbench, temporal classification and deterministic validation have been staged. The previous academic main and historical reports are preserved. No live or paid experiment is authorized.

## Next architecture (not implemented)
Use LangGraph StateGraph with typed state for record identity, source revision, budget reservations, evidence references, pending fields, stage results and bounded retry counts. After input validation and cache lookup, route missing evidence to official research, document discovery and processing. Parallelize independent read-only technical, temporal and commercial analyses with a common atomic paid reservation ledger. Conditional self-critique requests targeted research only when evidence gaps justify it and limits remain. Aggregate verified facts; keep unverifiable proposals separate; persist revision-bound results and traces. Use SQLite-compatible checkpoint storage with a per-operation connection and thread-safe budget transactions. Human review is required for consequential state changes. LangGraph must control routing and resume behavior; do not claim this architecture exists until tests prove it.

## Evaluation protocol
Freeze one manually adjudicated, disjoint dataset of public notices and synthetic fault cases with original quoted evidence, original source identity and as-of timestamps. Compare A (rules), B (single LLM without tools), C (graph with tools). Same cases and model where applicable; freeze prompts and configuration. Separate relevance classification, exact deadline/event classification, technical fact extraction, quote matching, abstention and recovery. Record TP/FP/FN, precision, recall, F1, exact-match accuracy, supported/unsupported claims, coverage, wall time, tokens and estimated/invoiced cost. Missing truth is not a false negative unless adjudicated. Report no result for unrun configurations. No invented gold labels or commercial records.

## Remaining gates
- Entire migration CI and frontend build green, plus reproducible live demonstration authorized separately.
- English-first UI and independent cached EN/RU localized presentations; originals and source quotes unchanged.
- Full document registry, legacy Office processing and per-document lifecycle states. Current /documents endpoint fixes pre-pagination filtering of tender rows only.
- Real graph, recovery and budget concurrency tests, completed three-configuration experiment.
- Research paper presentation explaining problem, method, prior work, evaluation, results and limitations; final academic report and final SHA.
