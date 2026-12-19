# Semester Week 16 Progress Report

## Completed Work

Reviewed README and A-level requirements, preserved the Week 15 verified baseline, and prepared a feature-branch migration of the international collectors, local FastAPI service, full React UI, eight-tool bounded agent, document workbench, temporal reasoning, source-bound evidence verification and SQLite durability. Adapted the research code to a neutral educational identity and preserved the independently enforced Week 15 permission checks, recovery and limits. No private data or credential files are included in the migration. The first migration CI ran on commit `8a4a08d`. It passed 195 collector, 50 agent/tool, 25 Week 15 guardrail, 84 integration (1 skipped), 5 OpenAI adapter and 26 Indonesia regression cases. The archive ingest retained 67 records in 6 source runs with zero ingestion errors. The job then failed before the new UI and additional test steps because the acceptance script was invoked without the repository module path. This was corrected in commit `f351380`. Final acceptance remains pending.

## Important Commits

- `8990683`: collector pagination, relevance and document extraction.
- `1239ddf`: source-bound lifecycle and document intelligence modules.
- `29ac505`: research tools, OCR, translation, temporal analysis.
- `df9907f`: local React interface and FastAPI service.
- `e140668`: advanced orchestration with earlier safety guards.
- `ead35d0`: academic regression suite adaptation.

## Current Functionality

The last verified main branch is `d557ed4`, with the successful Week 15 run [48369094652](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/48369094652). Week 16 migration features are on a review branch and must pass offline regression checks before merge. The source engine is intended to support eight official-source research tools (browser separately gated), local source ingestion, document analysis and reviewable model proposals. Historical fixtures are not evidence of current opportunities. The selected paper is recorded in `reports/paper-selection.md`; presentation preparation and independent evaluation remain to be verified.

## Problems Encountered

Different schemas, strict output contracts and the newer execution loop require compatibility adjustments. The local environment cannot resolve GitHub for a clone. Existing cached presentations are Russian-only, and legacy binary Office formats and a separate document-level registry need additional implementation; the tender-with-documents filter has been moved before server pagination. A paid live comparison is not authorized.

## Solutions

Use a separate feature branch and offline CI. Keep original source snapshots immutable; validate model proposals independently. Retain academic reports and previous tests. Do not import private operational reports or provider credentials. Compare only manually labeled, frozen cases for the planned ablation.

## What I Learned

A large migration requires contract and permission checks, rather than simply replacing files. Document extraction, temporal evidence, model proposals, and verified business routing are separate stages. A framework does not by itself prove autonomy or reliability.

## Next Week

Complete and verify English/Russian localization, document processing and graph orchestration, then record actual evaluation and test results. Finish the paper presentation and defense traces. Week 17 requires the final source, report, README, verified test results, final commit hash and working live demonstration. Do not declare completion until those gates pass.
