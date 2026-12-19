# Semester Week 17 Progress Report

Prepared ahead of the final reporting window on 19 December 2026. The dates of actual commits and CI runs are not backdated.

## Completed Work

Prepared the academic submission candidate with a real LangGraph workflow, checkpoint tests, explicit paid approval, shared atomic budget, EN/RU UI and independent document translation caches. Added immutable multi-format document processing and corrected an HTML parser regression. Prepared final report, architecture, setup and one-command local acceptance.

## Important Commits

- [12b4a2a](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/12b4a2ac8def25584931e8ceb27a3bfe236c32c4): typed graph, checkpointing and shared budget.
- [003ab6a](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/003ab6aa27ab5d361cf303be483e4744e0467082): paid consent, plan separation and full test gate.
- [cac2deb](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/cac2debbad8fdfdd9138d4569e3eda83388bc3ed): independent bilingual document and card caches.
- [43342f8](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/43342f873c89d0f3a5697910aebb49a220750bee): correction to safe HTML extraction after format migration.

## Current Functionality

The last confirmed full run [50506039425](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506039425) passed 590 Python tests with 2 skips, 8 React tests, and the production build. The latest code verification is [50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288). The offline demonstration executes three native-format mock calls within real LangGraph orchestration and preserves the historical decision. The archival 67-record acceptance and all four mandatory guardrail scenarios pass. See final report for exact evidence boundaries.

## Problems Encountered

An HTML test exposed the use of a parser that did not retain HTML element methods. Real API availability, paid comparative evaluation and full local legacy-format validation remain unverified for the current revision. Earlier reports and historical activity must not be rewritten as future Week 17 work.

## Solutions

Use the HTML-specific no-network parser, retain the failing regression test, and rerun CI. Keep all paid tests opt-in and the local check isolated from credentials. Report observed results separately from pending work.

## What I Learned

Autonomy means a bounded decision and verification loop, not unrestricted authority. A durable checkpoint must preserve input identity and cannot blindly repeat paid calls. A passing mock demonstration tests architecture, not live market accuracy.

## Next Week

Complete the student's local terminal acceptance, explicitly authorized live demonstration if needed, review the exact submission SHA and defend the system and paper. No claim is made that these future tasks were completed on 19 December.

## Final code verification — 19 December 2026

[GitHub Actions run 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288) completed successfully at `43342f873c89d0f3a5697910aebb49a220750bee`: **597 passed, 2 skipped** in the full Python suite; **25/25 guardrail tests, 6/6 graph tests, 7/7 new document-format tests, 8/8 React tests**, production build and 67-record offline archival acceptance succeeded. Group tests are subsets, not additional to the full suite. No live paid experiment was executed. The subsequent commits are documentation and validation configuration; local acceptance on the exact submission SHA is still required.
