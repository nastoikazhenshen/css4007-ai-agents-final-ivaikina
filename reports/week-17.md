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

An HTML test exposed the use of a parser that did not retain HTML element methods. At initial preparation real API availability was unverified; the later local live trials are recorded below. Paid comparative evaluation and full local legacy-format validation remain unverified. Earlier reports and historical activity must not be rewritten as future Week 17 work.

## Solutions

Use the HTML-specific no-network parser, retain the failing regression test, and rerun CI. Keep all paid tests opt-in and the local check isolated from credentials. Report observed results separately from pending work.

## What I Learned

Autonomy means a bounded decision and verification loop, not unrestricted authority. A durable checkpoint must preserve input identity and cannot blindly repeat paid calls. A passing mock demonstration tests architecture, not live market accuracy.

## Next Week

Complete the student's local terminal acceptance, explicitly authorized live demonstration if needed, review the exact submission SHA and defend the system and paper. No claim is made that these future tasks were completed on 19 December.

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

## Release acceptance — 20 December 2026

The local acceptance ran ahead of Week 17. All 658 Python tests executed successfully with 2 additional fixture skips. The 10 Node tests, 17 React tests, production build, report validation and 67-record archival replay passed. SQLite integrity was OK. The LangGraph demonstration completed with three mocked native calls and preserved the archived decision.

The release adds an Active worklist with manually shortlisted tenders, an inline shortlist control, automatic recovery of known document links, direct file upload, and bilingual translation. Uploaded originals can support quoted technical findings. Verified dates and active status continue to use official-source evidence. Card details, attachments and history load in parallel. The paid summary is generated once from the available evidence. Real provider latency and live eight-country coverage were outside this run. The final defense includes the autonomous workflow, the guardrail challenge and the selected research paper.
