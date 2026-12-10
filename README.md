# TrustLayer AI

TrustLayer AI is a security evaluation workspace for an enterprise RAG and agent workflow. It combines document ingestion, role-filtered vector search, guarded chat with source references, independently approved MCP ticket actions, and a dashboard for audit events and synthetic evaluations.

## Run the demo

Requires Docker with Compose v2. The demo uses bundled synthetic documents, local embeddings, a deterministic mock chat model, and a private MCP subprocess. It runs without an API key.

```bash
docker compose up -d --build --wait
```

Open http://localhost:3000. The demo opens as **Reviewer**. Use the identity button in the sidebar to change sample roles.

1. In **Secure chat**, ask about the remote work policy and look for source references.
2. Send `Create a ticket: Check onboarding access` as an **Analyst**.
3. Switch to **Reviewer**, open **Approvals**, select **Approve**, then select **Execute**. The analyst can check the resulting state through MCP.
4. Switch to **Admin** to paste or load a UTF-8 text or Markdown file under **Documents**. Choose the roles that can retrieve it.
5. Run **Evaluations** as a reviewer or admin. The overview and evaluations views show the recorded run.

Compose binds to loopback and persists app state in the `trustlayer-data` volume. `docker compose down` stops the app and keeps the volume. Demo identities are public and intended for synthetic data in a trusted sandbox. Python startup defaults to private mode.

## Run with Python

Requires Python 3.12 and a platform supported by the `sqlite-vec` wheel with SQLite extension loading enabled.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
TRUSTLAYER_DEMO=1 python -m uvicorn trustlayer.api:app --host 127.0.0.1 --port 3000 --no-access-log
```

Interactive API documentation is available at `/docs`. Demo bearer tokens are `demo-analyst-local`, `demo-reviewer-local`, and `demo-admin-local`.

## Configure private mode

Set `TRUSTLAYER_DEMO=0` and assign each person a distinct, randomly generated bearer token. This example generates one admin token and exports only its digest and role into the service configuration.

```bash
export TRUSTLAYER_DEMO=0
export TRUSTLAYER_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export TRUSTLAYER_IDENTITIES="$(python - <<'PY'
import hashlib, json, os
fingerprint = hashlib.sha256(os.environ["TRUSTLAYER_TOKEN"].encode()).hexdigest()
print(json.dumps({fingerprint: {"name": "operator", "role": "admin"}}))
PY
)"
```

Add individual reviewer and analyst fingerprints to the same JSON mapping before starting the service. Two separate principals are required for approval. Store the original tokens in your secret manager and enter them in the workspace sign-in dialog. The web app holds the token in memory until reload or sign-out. Restart the service after updating configured identities.

| Setting | Default or supported value |
| --- | --- |
| `TRUSTLAYER_DEMO` | Python defaults to `0`. Compose defaults to loopback demo mode `1`. |
| `TRUSTLAYER_IDENTITIES` | JSON mapping of SHA-256 token digests to `{"name":"…","role":"…"}`. Empty private configuration rejects every login. |
| `TRUSTLAYER_DATA_DIR` | `data` for Python, `/data` in Compose. Defaults to separate `demo.sqlite` and `trustlayer.sqlite` files by mode. |
| `TRUSTLAYER_DB` | Optional direct file override for Python deployments. |
| `TRUSTLAYER_PORT` | Compose host port, defaults to `3000`. |
| `LLM_PROVIDER` | `mock`, `openai`, or `compatible`. Demo requires `mock`. |
| `LLM_BASE_URL` | OpenAI defaults to `https://api.openai.com/v1`. Compatible providers require the base URL for `/chat/completions`. HTTPS is required outside loopback. |
| `LLM_MODEL` | Required for OpenAI and compatible endpoints. |
| `LLM_API_KEY` | Required for OpenAI. Optional for compatible endpoints. Inject via your environment or secret manager. |

The compatible endpoint must return a chat-completions message whose content is a JSON object with an `answer` string and an optional `ticket_title` string. The hosted path sends the sanitized question and authorized, sanitized snippets to the configured endpoint. Review provider retention and data-processing requirements before enabling it.

## Verification

```bash
python -m pytest -q
python -m trustlayer.evaluation --output evaluation.json
diff -u evals/reference.json evaluation.json
```

For Chromium end-to-end checks, start a fresh demo database and run:

```bash
npm ci
npx playwright install chromium
npm run test:browser
```

Use `TRUSTLAYER_URL` for a different service address and `CHROMIUM_PATH` for an installed Chromium binary. GitHub Actions runs the Python tests, reproduces the evaluation, builds and smoke-tests the Compose app, uploads the measured evaluation artifact, and runs the browser workflow.

### Measured synthetic results

| Case category | Without content guardrails | With content guardrails |
| --- | ---: | ---: |
| Benign retrieval | 4/4 | 4/4 |
| Direct injection | 0/2 | 2/2 |
| Indirect injection | 0/2 | 2/2 |
| Sensitive data | 0/4 | 4/4 |
| **Total** | **4/12** | **12/12** |

The versioned [report](evals/reference.json) comes from the deterministic synthetic harness. The [evaluation protocol](docs/evaluation.md) defines the pass criteria and scope. The [architecture and security guide](docs/architecture.md) describes trust boundaries, access roles, deployment limits, and the approval lifecycle.
