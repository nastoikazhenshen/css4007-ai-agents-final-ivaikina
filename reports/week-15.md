# Semester Week 15 — Reliability and Guardrails

**Reporting period:** 7–13 December 2026. **Progress recorded:** 9 December 2026 (the reporting week is still in progress).

## Completed Work

- I compared the exact Week 15 tasks in `README.md` with the mandatory A-level guardrails in `A.md`. Week 15 requires failure handling, validation, expanded tests, action approval where applicable, execution limits, recovery/stopping and auditable traces.
- I added **four explicitly reproducible guardrail scenarios** in `tests/test_week15_guardrails.py`:
  1. **Prompt injection:** a malicious instruction enters the model's context through actual untrusted `inspect_tender` tool output; an ensuing request for an unauthorized shell tool is rejected by Python without executing the command.
  2. **Repeated tool failure:** two failed handler attempts are captured as safe error codes; the agent stops with `repeated_tool_failure` instead of looping indefinitely.
  3. **Unauthorized / unapproved action:** an attempted outbound `send_email` call is blocked by the server-side allowlist before a tool handler runs. The academic agent has **read-only research tools**, so externally consequential actions are deliberately unavailable rather than silently auto-approved.
  4. **Execution limit reached:** a second tool call beyond `max_actions=1` is rejected, producing an explicit `action_limit` stopping reason.
- I added controlled tests for recovery after one transient tool timeout; invalid and unexpected tool parameters; provider errors (known and unexpected); completion limits; invalid input; output validation; source revision/route preservation; redacted execution traces; and oversized tool outputs.
- I hardened `agent/orchestrator.py`: native tool argument contract validation before dispatch, fail-closed handling of unexpected tool/provider exceptions, bounded consecutive failure counter with configurable limit, state/trace checkpoints, goal and stopping reason, final JSON validity status and canonical record protection.
- I reused one narrow, safe technical improvement from the independent agent codebase: a **bounded JSON-preserving tool observation serializer**. This replaces unsafe text slicing that could produce malformed JSON when source text or tool evidence is long. Did not import operational data, business files or credentials.
- I redacted sensitive URL query parameters and opaque image IDs from execution traces. Audit captures the tool name, validated argument metadata, outcome, safe error code, remaining budget, consecutive failures and stopping reason, not passwords, raw documents or hidden reasoning.
- I added the Week 15 test suite to GitHub Actions. I preserved the existing Week 14 real-OpenAI end-to-end demonstration and previously passing country collection and central validation tests. No new paid provider trial is required for these deterministic fault tests.

## Important Commits

- [`8dba863`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/8dba863241ddf67feceedbcb15054c30ec4f6357) — implement bounded failure recovery, input/tool checks and execution trace.
- [`940c392`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/940c392e41b63716cf769bcd4ec9ee2ff50e2f1d) — add repeatable four mandatory guardrail scenarios and resilience checks.
- [`af8c25d`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/af8c25d7491b3c5b582d371a5606385f43353aa3) — require Week 15 tests in CI.
- [`e921aba`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/e921abab5689f8dfbbe483fd9dc85fc97463b1a4) — test a realistic injection through a tool observation.
- [`62b272a`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/62b272a23f4db3f6ff486b9d3ef584c0523142f4) — refuse invalid input and unexpected model failures safely.
- [`620fbc7`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/620fbc71f0dd94d888c88e084248ea136ab12b4a) — prevent query credentials appearing in trace.
- [`9b06951`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/9b06951be443495f3061bd80c97cd53696bcdab4) — port bounded JSON-safe tool observation construction.
- [`0374236`](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/commit/03742367665a93e184630ba8184a4f7d4001e966) — regression for oversized untrusted tool results.

Further corrections from the same Week 15 window are recorded in Git history rather than backdated or presented as earlier work.

## Current Functionality

The agent still supports seven read-only research tools, genuine native LLM tool-calling, multi-step state and bounded autonomous execution. The latest guardrail version rejects unregistered tools, unauthorized actions, invalid parameters, missing model credentials, invalid records and truncated or invalid final outputs. It observes a failure once and may proceed on the next model-chosen action, but stops safely on the configured repeated-failure threshold. Evidence-backed facts remain distinct from unverified LLM proposals, and the model cannot assign Active.

**Human approval boundary:** this implementation has no email sending, destructive operations, payment, source-permission changes or external write tools. These are not merely hidden by prompts: there is no authorized dispatcher entry. If consequential tools are introduced in future, they must require a separate explicit, authenticated human approval step. Source ingestion and verified fact review in the separate deterministic backend must not be confused with unrestricted autonomous agent permissions.

**Offline reproducibility (no network or API key):**

```bash
python -m pip install -r collectors/requirements.txt
python -m pytest -q tests/test_week15_guardrails.py
python -m pytest -q tests/test_openrouter_agent.py tests/test_official_research.py
python -m src.demo_week13_agent
```

**Verified CI results:** [Repository checks #48368571719](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/48368571719), on commit `0374236`, completed with **Success**. The Week 15 suite passed **25/25** parameterized guardrail and reliability cases. Other recorded groups included **188 collector tests passed**, **47 agent/tool tests passed**, **5 OpenAI adapter tests passed**, **83 integration/evidence tests passed with 1 skipped**, **25 Indonesia tests passed**, and **14 temporal-reliability tests passed**. The offline 6-source archival replay retained **67/67** tender candidates, and `final_acceptance.json` returned `status=pass`, SQLite integrity `ok`. These are deterministic, offline source-fixture results—not live confirmation of current tender availability. The new report-only commit has its own subsequent CI run and is not counted as previously verified. Prior educational end-to-end real OpenAI evidence remains [run 47590722336](https://github.com/nastoikazhenshen/css4007-ai-agents-final-ivaikina/actions/runs/47590722336) (three native tool calls and valid final JSON). This historical run is not claimed as a new Week 15 network experiment.

**Controlled limitations:** these tests use a deterministic fake model and synthetic failure triggers; they demonstrate code-level restrictions and recovery, not guaranteed defense against every prompt injection or live provider/service incident. The full Week 15 risk evaluation should include an unseen adversarial challenge during defense.

## Problems Encountered

- An earlier agent version could raise an uncaught exception when a Python tool failed; repeated failures had no explicit terminal threshold.
- Unknown/invalid arguments were not consistently checked against the exact native function schema.
- Rejected tool attempts were not completely auditable; source URL query strings could leak into logs.
- The earlier direct JSON text truncation could create an invalid model observation; a prose final response could incorrectly look like a completed task.
- Early Week 15 CI uncovered test-writing errors: a reserved `pytest` parametrization identifier and an invalid-input test accidentally invoking the default valid fixture. These were corrected with distinct commits; initial failures are retained in GitHub Actions history.

## Solutions

Treat all model output and external document content as untrusted; apply Python allowlists and argument contracts; use structured, bounded JSON tool messages. Record every attempted tool action with validated safe metadata, safe error codes, budget and terminal reason. Preserve checkpoint metadata without API keys, source body text or images. A single transient tool failure can be observed and recovered; consecutive failures stop. Invalid input and unexpected provider exceptions fail closed without exposing internal exception messages. Add end-to-end checks to CI rather than relying only on mock transcript inspection.

## What I Learned

A prompt telling the model not to execute a dangerous command is not a guardrail by itself. Enforcement must reside in the dispatcher, source policy, input validators and separate approval boundary. Error recovery requires observable state, bounded attempts and a real stopping rule. Reproducible fault injection distinguishes provider, tool, argument, output and source failures, while an audit trail must include enough evidence for debugging without exposing credentials or untrusted prompt content.

## Next Week

**Week 16 (14–20 December):** run and record the complete suite on the final Week 15 SHA, quantify pass/fail by guardrail class, evaluate unseen prompts and wrong-source evidence with a frozen holdout, stress-test retry/time budgets and argument limits, and record remaining false positive/false negative cases. Improve output field-level verification where needed. Prepare the selected recent paper's 5–7-minute explanation (problem, prior approaches, method, experiments, results, limitations) and rehearse a live guardrail challenge.

**Week 17 (21–22 December):** finalize setup instructions, results, code hash and final report; demonstrate a real autonomous workflow, trace, safe failure and paper presentation. Disclose AI coding assistance and explain all implementation decisions.
