# Week 14: OpenAI API live agent demonstration

The live Week 14 workflow uses OpenAI Platform's Chat Completions API, **not** OpenRouter or the ChatGPT web/app session.

- Client: `agent/openai_client.py`
- Runner: `scripts/openai_agent_smoke.py`
- Workflow: `.github/workflows/week14-real-agent.yml`
- Allowed demo model: `gpt-4.1-mini`
- Required GitHub Actions secret: `OPENAI_API_KEY`

## Credentials and billing

An active ChatGPT subscription or a ChatGPT-connected key is **not** automatically available to GitHub Actions. The user must independently configure a valid, billable **OpenAI Platform API** key in the educational GitHub repository at **Settings → Secrets and variables → Actions → New repository secret**, with the exact name `OPENAI_API_KEY`.

Never paste real keys in README, source code, discussions, issue comments, logs, or chat messages. OpenAI API calls may incur charges and require a configured API billing account; the code does not pretend this paid API has free-model pricing. The demo is bounded to at most 6 completions, 6 actions, 6,500 tokens as reported, and 120 seconds of agent execution. These software budgets do not provide an absolute monetary ceiling: in the OpenAI Chat Completions response the request cost is generally unknown to this application, and total billed API usage should be monitored in the OpenAI Platform dashboard.

## Steps

1. Add the `OPENAI_API_KEY` **GitHub repository Actions secret**.
2. Open **Actions → Week 14 real OpenAI API agent demonstration → Run workflow** and select `main`.
3. Inspect the workflow result and the downloadable `week14-openai-agent-evidence` artifact.

Successful completion requires actual native model-selected tool calls, Python tool execution, a model continuation with structured JSON, and preservation of the original pending/history decision. An offline mock is **not** accepted as a substitute.

The demo begins from an archived **public-source** fixture; it is not a claim of an active tender. Official external network research is disabled for this smoke test. The raw key, private reasoning and whole model conversations are never included in the saved report.

## Run locally (optional)

```bash
python -m pip install -r collectors/requirements.txt
python -m pytest -q tests/test_openai_api.py
export OPENAI_API_KEY="YOUR_KEY_IN_LOCAL_ENV_ONLY"
python scripts/openai_agent_smoke.py --model gpt-4.1-mini --output var/week14/openai_agent_demo.json
```

The environment-variable line above is an illustration only; prefer a local secret manager or secure shell injection. Do not commit a real key.
