# The Support Desk

> **Facts-only. No investment advice. Nothing is written or sent without a human approving that specific action.**

One system that answers fee questions with a cited official fact and turns weekly app reviews into a pulse and a fee explainer. It combines [BoloSIP](https://github.com/fxdarshan/02-BoloSIP) and [Groww Review Pulse](https://github.com/fxdarshan/03-Groww-Reviews-Dashboard).

**Status: Phase 5, weekly loop.** One trigger turns a week of reviews into a pulse and a fee explainer that wait for approval. Nothing leaves the app without an approver signing in and approving that exact action. The guard, database, LLM gateway, fee and KYC facts, and the response loop exist: questions go through the Agentic RAG, Compliance and Voice of customer agents, the orchestrator and the reviewer, and come out as drafts with routing notes. There is no user interface yet, only the API.

| Document | Contents |
|---|---|
| [Problem statement](Docs/Problem-statement.md) | What to build and why. It meets both versions of the brief, [v1](Docs/Problem-statement-v1.txt) and [v2](Docs/Problem-statement.txt) |
| [Architecture](Docs/architecture.md) | How it is designed |
| [Implementation plan](Docs/implementation-plan.md) | Phases and progress |
| [Edge cases](Docs/edge-case.md) | What must happen when things go wrong |
| [Facts to check](Docs/fact-review.md) | Fee facts and fund changes that wait for a person |
| [Evaluation plan](Docs/eval.md) | What is measured, how, and what counts as a pass |

## Run it

Needs [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run pytest -n 4
uv run python -m evals.run guard
uv run python -m supportdesk.corpus.sources --no-write
uv run python -m supportdesk
```

Then open http://localhost:8000/api/health. The embedding model (about 550 MB) is not downloaded locally, so `embeddings` shows `false` unless `REQUIRE_MODEL=1` is used in the container.
