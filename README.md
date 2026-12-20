# The Support Desk

> **Facts-only. No investment advice. Nothing is written or sent without a human approving that specific action.**

One system that answers fee questions with a cited official fact and turns weekly app reviews into a pulse and a fee explainer. It combines [BoloSIP](https://github.com/fxdarshan/02-BoloSIP) and [Groww Review Pulse](https://github.com/fxdarshan/03-Groww-Reviews-Dashboard).

**Status: Phase 0, trials and setup.** Only a health page exists so far.

| Document | Contents |
|---|---|
| [Problem statement](Docs/Problem-statement.md) | What to build and why |
| [Architecture](Docs/architecture.md) | How it is designed |
| [Implementation plan](Docs/implementation-plan.md) | Phases and progress |
| [Edge cases](Docs/edge-case.md) | What must happen when things go wrong |
| [Evaluation plan](Docs/eval.md) | What is measured, how, and what counts as a pass |

## Run it

Needs [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run pytest
uv run python -m supportdesk
```

Then open http://localhost:8000/api/health. The embedding model (about 550 MB) is not downloaded locally, so `embeddings` shows `false` unless `REQUIRE_MODEL=1` is used in the container.
