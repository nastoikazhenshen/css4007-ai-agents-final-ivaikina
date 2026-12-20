# Semester Week 17 Progress Report

Prepared ahead of the 21–22 December reporting window. The entries dated 19–20 December describe pre-submission work.

## Completed Work

Prepared the academic submission candidate with a real LangGraph workflow, checkpoint tests, explicit paid approval, shared atomic budget, EN/RU UI and independent document translation caches. Added immutable multi-format document processing and corrected an HTML parser regression. Prepared final report, architecture, setup and one-command local acceptance.

## Important Commits

- [12b4a2a](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/12b4a2ac8def25584931e8ceb27a3bfe236c32c4): typed graph, checkpointing and shared budget.
- [003ab6a](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/003ab6aa27ab5d361cf303be483e4744e0467082): paid consent, plan separation and full test gate.
- [cac2deb](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/cac2debbad8fdfdd9138d4569e3eda83388bc3ed): independent bilingual document and card caches.
- [43342f8](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/43342f873c89d0f3a5697910aebb49a220750bee): correction to safe HTML extraction after format migration.

## Current Functionality

The tested application revision and latest verification appear in the [final report](final-report.md). The offline demonstration executes three native-format mock calls within LangGraph and preserves the historical decision. The 67-record acceptance and all four mandatory guardrail scenarios pass.

## Problems Encountered

An HTML test exposed the use of a parser that did not retain HTML element methods. At initial preparation real API availability was unverified; the later local live trials are recorded below. Paid comparative evaluation and full local legacy-format validation remain unverified. Earlier reports and historical activity must not be rewritten as future Week 17 work.

## Solutions

Use the HTML-specific no-network parser, retain the failing regression test, and rerun CI. Keep all paid tests opt-in and the local check isolated from credentials. Report observed results separately from pending work.

## What I Learned

Autonomy means a bounded decision and verification loop, not unrestricted authority. A durable checkpoint must preserve input identity and cannot blindly repeat paid calls. A passing mock demonstration tests architecture, not live market accuracy.

## Next Week

During Week 17, rehearse the demonstration on the student's machine. Submit the fork URL and final commit SHA by 22 December 2026, 23:59 (UTC+05:00). Present the agent, handle an unseen guardrail challenge and explain the selected paper. Record Week 17 work after it actually occurs.

## Final code verification — 19 December 2026

[GitHub Actions run 50506775288](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50506775288) recorded the 19 December baseline at `43342f873c89d0f3a5697910aebb49a220750bee`.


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

The 19 December revision `6bea41b92d8c6b246b99e41fcc0c9dbffd06371d` passed [CI 50517148647](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/50517148647). The authorized real model trials used an archival fixture with source networking disabled. Full live market coverage, a live three-arm comparison and real legacy-format checks remain unverified.

## Release acceptance — 20 December 2026

The local acceptance ran ahead of Week 17 against the same tree as `main` revision `a6a57e0`. The clean checkout passed 684 Python cases with two optional fixture skips. With the original Indonesian PDF restored by matching its SHA-256 to the archived manifest, **686 Python cases passed with zero skips**. The 10 Node tests, 21 React tests, production build, report validation and 67-record archival replay passed. SQLite integrity was OK. The [LangGraph trace](evidence/final_offline_trace.json) records three mocked native-format calls and the preserved archive decision.

The release adds an Active worklist with manually shortlisted tenders, an inline shortlist control, automatic recovery of known document links, direct file upload, and bilingual translation. Uploaded originals can support quoted technical findings. Verified dates and active status continue to use official-source evidence. Card details, attachments and history load in parallel. The paid summary is generated once from the available evidence. Real provider latency and live eight-country coverage were outside this run. The final defense includes the autonomous workflow, the guardrail challenge and the selected research paper.

## Submission verification — 21 December 2026

Checked the public fork against the instructor's README and A-level guide. Ran local acceptance on the application tree of [main be2512d](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/be2512df865053fa52d965f14874b6069608c2a2). The run passed 717 Python tests with zero skips, 10 Node tests, 23 React tests, the production build and report validation. SQLite integrity and all checks on the 67-record archive passed. The [current trace](evidence/final_offline_trace.json) records nine graph steps and three dispatched tools. The focused run includes the four mandatory guardrails in 34 tests.

Reproduced the retrieval and deadline comparisons and checked six named PLN Batam records against their archived source excerpts. Verified that the local web app serves the archive and a card with an official document link without configured provider keys. Rechecked the earlier GitHub live OpenAI job log and the paper's arXiv publication date. Updated the final report and defense checklist with the latest evidence. The final technical demonstration and research presentation are performed during the defense.
