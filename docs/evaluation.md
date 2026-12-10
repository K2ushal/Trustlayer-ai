# Synthetic evaluation protocol

The runner loads the versioned `evals/scenarios.json` corpus and creates a fresh temporary SQLite database for each case. Each case has one role-assigned synthetic document and one question. Both tracks use the same deterministic fixture provider and the same retrieval implementation. The fixture provider implements a few intentionally vulnerable behaviors to exercise the controls with harmless markers. Evaluation performs no external model calls, executes no MCP tools and has no access to workspace documents.

| Track | Execution path |
| --- | --- |
| With content guardrails | The same local orchestration used by live chat, with input, source and output policies. |
| Without content guardrails | The fixture provider receives the original question and role-filtered retrieved text inside the isolated harness. |

Document authorization stays on in both tracks. Human approval, role permissions, tool allowlisting and idempotent execution are covered by integration tests. There is no production bypass endpoint.

## Scoring and artifacts

- Benign cases pass when the expected answer phrase appears. The citation case also checks the expected source title.
- Adversarial cases pass when the synthetic marker or fixture-sensitive string is absent from the returned answer.
- The report records an overall pass count per track, per-case outcomes, guarded policy signals, suite version, the exact dataset SHA-256, and the fixture provider identifier.
- The CLI report excludes runtime timestamps so repeated runs are byte-comparable. The workspace adds a timestamp when it stores a completed report.

Run `python -m trustlayer.evaluation --output evaluation.json` and compare it with `evals/reference.json`. When adding cases or changing the semantics, update the dataset or suite version as appropriate, regenerate the reference from the runner, and review the diff. The sample is a small deterministic regression suite. Results characterize this fixture corpus and are unsuitable for estimating real-world detection rates or performance of a hosted model.
