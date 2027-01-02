# The Support Desk: Architecture

> **Facts-only. No investment advice. Nothing is written or sent without a human approving that specific action.**

Version 1.2 · 1 Jan 2027 · Implements [Problem-statement.md](Problem-statement.md) v2.0, which meets both versions of the brief · Requirement ids such as `WL-3` and `AG-4` are defined there.

*Version 1.1 closes the 28 gaps listed in section 20 of [edge-case.md](edge-case.md). Each change is marked with its gap number. Version 1.2 follows brief v2: an orchestrator agent, an Agentic RAG agent and a reviewer agent (section 10), mutual fund and KYC questions first, and KYC facts (set D). Changes are marked **v2**.*

**Status: design. Phase 0 has started: only a health page and the trials exist.** Modules marked *port* come from [BoloSIP](https://github.com/fxdarshan/02-BoloSIP) or [Groww Review Pulse](https://github.com/fxdarshan/03-Groww-Reviews-Dashboard). Modules marked *new* have to be written. Figures marked *estimate* have not been measured.

## Contents

1. [Design principles](#1-design-principles)
2. [System context](#2-system-context)
3. [Main building blocks](#3-main-building-blocks)
4. [Technology choices](#4-technology-choices)
5. [Repository layout and reuse](#5-repository-layout-and-reuse)
6. [Data model](#6-data-model)
7. [The guard](#7-the-guard)
8. [Corpus and retrieval](#8-corpus-and-retrieval)
9. [LLM gateway](#9-llm-gateway)
10. [The response loop](#10-the-response-loop)
11. [The weekly loop](#11-the-weekly-loop)
12. [The connection](#12-the-connection)
13. [The approval gate](#13-the-approval-gate)
14. [HTTP API](#14-http-api)
15. [Interface](#15-interface)
16. [Security and privacy](#16-security-and-privacy)
17. [Scheduling, concurrency and recovery](#17-scheduling-concurrency-and-recovery)
18. [Failure handling](#18-failure-handling)
19. [Logs and health](#19-logs-and-health)
20. [Testing and evaluation](#20-testing-and-evaluation)
21. [Deployment](#21-deployment)
22. [Configuration](#22-configuration)
23. [Capacity and cost](#23-capacity-and-cost)
24. [Decision log](#24-decision-log)
25. [What the mentor's answers could change](#25-what-the-mentors-answers-could-change)
26. [To verify before building on it](#26-to-verify-before-building-on-it)
27. [Requirement coverage](#27-requirement-coverage)

---

## 1. Design principles

When two of these conflict, the earlier one wins.

| # | Principle | What it means in the design |
|---|---|---|
| P1 | **A human approves every write** | One module can reach Google. It accepts only an approval record, never a request from an agent or a schedule |
| P2 | **Personal data stops at the door** | Text is redacted before it is stored, logged or given to an agent. The type system carries the proof (section 7.1) |
| P3 | **The source decides the fact** | Facts, numbers and links come from stored source text. The LLM may reword, and code checks the result |
| P4 | **Fail closed** | If a check cannot run, the item waits for a human. It is never passed |
| P5 | **Everything is traceable** | Every claim points to a source fact, a review id or a question id, stored as a row rather than only as text |
| P6 | **Plain code first** | The LLM is used only where language needs it. The system still works, less fluently, with the LLM off |
| P7 | **Small and inspectable** | One process, one database file, one container |

## 2. System context

```mermaid
flowchart LR
    V([Visitor]) -->|read only| APP
    A([Approver]) -->|sign in, review, approve| APP
    APP[Support Desk<br/>web app]

    PS[Google Play<br/>public reviews] -->|reviews| APP
    GH[GitHub Actions<br/>daily source check] -->|checked corpus| APP
    OFF[Official pages<br/>Groww, SEBI, AMFI,<br/>HDFC MF, exchanges,<br/>KYC agencies] --> GH

    APP -.->|redacted text only| LLM[Groq<br/>free plan]
    APP -->|approved actions only| MCP[Google Workspace<br/>MCP server]
    MCP --> GD[Google Doc]
    MCP --> GM[Gmail draft]
```

| Outside party | Trust | What crosses the line |
|---|---|---|
| Visitor | Untrusted | Reads redacted content. Cannot submit, edit or approve |
| Approver | Trusted after sign-in | Submits questions, edits drafts, approves actions |
| Play Store reviews, question text | Untrusted data | Never treated as instructions. Redacted on entry |
| Official pages | Trusted for facts, after checks | Text only, through the daily source check |
| Groq | Third party | Receives redacted text and public facts. Its output is checked before use |
| MCP server | Trusted, owned by this project | Receives only approved content |

## 3. Main building blocks

```mermaid
flowchart TB
    subgraph web["web"]
        UI[Interface] --- API[HTTP API + sign-in]
    end

    subgraph loops["Application"]
        RESP[response<br/>queue, orchestrator, Agentic RAG,<br/>compliance, voice of customer, reviewer]
        WEEK[weekly<br/>themes, pulse, explainer]
        LINK[link<br/>question keys, repeats, canonical answers]
        GATE[gate<br/>actions, approvals, executor]
    end

    subgraph core["Shared core"]
        GUARD[guard<br/>redaction, advice, returns]
        CORP[corpus<br/>facts, retrieval, conflicts]
        LLMG[llm<br/>one gateway, one budget]
        STORE[(store<br/>SQLite)]
    end

    SCHED[scheduler] --> WEEK
    API --> RESP
    API --> GATE
    API --> LINK
    RESP --> LINK
    WEEK --> LINK
    RESP --> GATE
    WEEK --> GATE
    RESP --> core
    WEEK --> core
    GATE --> PUB[publish<br/>MCP client]
```

### 3.1 Import rules

These are enforced by a test that reads the import statements of every module. A rule that only exists in a document gets broken.

| Rule | Why |
|---|---|
| Only `gate.executor` may import `publish` | No other code can write to Google (AG-1) |
| Only `llm.gateway` may import the Groq client | One budget and one privacy check for every call |
| Only `guard` may create a `SafeText` | Redacted text cannot be faked (section 7.1) |
| Agents may not import `gate`, `publish` or the writing half of `store` | Agents return results. They cannot act |
| `guard` imports nothing from the application | It stays small, pure and easy to test |

## 4. Technology choices

| Concern | Choice | Reason |
|---|---|---|
| Language | Python 3.12 | Pulse needs 3.12 or newer, and BoloSIP's container already uses it |
| Web framework | **Starlette** on **uvicorn** | Both already arrive with the `mcp` package Pulse uses. BoloSIP's hand-written server would need sign-in, uploads and many more routes added |
| Data checks | Pydantic | Already used in Pulse |
| Database | **SQLite**, one file, WAL mode | Both projects use it. One transaction can cover a draft, its approval and its audit row |
| Retrieval | BoloSIP's embeddings (nomic), compared exactly with numpy (A24); BM25 fallback | Measured at 93% against 69% for keyword search on BoloSIP's question set |
| Agents | Plain Python functions run with `asyncio` | Five fixed agents need no framework, and state stays in types we control |
| LLM | Groq, `openai/gpt-oss-120b`, free plan | Both projects already use it |
| Google access | The existing MCP server on Render | Keeps Google sign-in out of this repo |
| Interface | Static HTML, CSS and JavaScript, no build step | BoloSIP's approach. Allows a strict content security policy |
| Tests | pytest. BoloSIP's `unittest` tests run under it unchanged | One command for everything |

## 5. Repository layout and reuse

```
final-Graduation-Project/
├── Docs/                       Problem-statement.md, architecture.md, implementation plan
├── config/
│   ├── settings.toml           limits, weeks, thresholds
│   ├── themes.yaml             the 5 approved themes
│   ├── question_keys.yaml      question keys, example wordings, owning team
│   ├── explainers.yaml         explainer topics, their facts, and the keys the short answer covers
│   ├── other_providers.yaml    other brokers and fund houses, which are never answered for
│   └── mcp.toml                tool mapping (no secrets)
├── data/
│   ├── corpus.json             generated: all facts, committed
│   ├── platform_facts.json     curated: Groww charges (set B) and regulator facts (set C)
│   ├── official_docs.json      curated: BoloSIP's 10 official notes
│   └── embeddings.*            generated: vectors and their metadata
├── src/supportdesk/
│   ├── guard/                  safetext.py, pii.py, intent.py, output.py
│   ├── corpus/                 registry, loader, retriever, conflicts, freshness
│   ├── llm/                    gateway.py, budget.py, prompts.py
│   ├── store/                  db.py, migrations, snapshot.py
│   ├── response/               queue.py, agents/, orchestrator.py, reviewer.py, routing.py
│   ├── weekly/                 ingest/, classify.py, fees.py, rank.py, compose/, explainer.py, run.py
│   ├── link/                   keys.py, repeats.py, canonical.py
│   ├── gate/                   actions.py, approvals.py, executor.py
│   ├── publish/                mcp_client.py, docs.py, gmail.py
│   ├── web/                    app.py, auth.py, routes/, static/
│   └── scheduler.py, cli.py, config.py
├── ingest/                     source refresh: fetch, parse, check, build the corpus
├── evals/                      E1 to E5, datasets, reports
├── samples/                    reviews CSV sample, sample questions, submitted outputs
├── tests/
└── .github/workflows/          tests.yml, refresh-sources.yml
```

### 5.1 What is ported and what changes

| New module | From | Change |
|---|---|---|
| `guard/pii.py` | BoloSIP `guards.py`, Pulse `scrub.py` | Merged into one pattern set, plus two new patterns |
| `guard/intent.py` | BoloSIP `guards.py` | Re-tuned for fee questions and Hinglish |
| `corpus/retriever.py`, embedder, vector store | BoloSIP | Filter by source set as well as scheme. Thresholds measured again |
| `response/agents/scheme_facts.py` | BoloSIP `pipeline.py`, `schemes.py` | Returns an `AgentResult` instead of a chat reply |
| Number and wording checks | BoloSIP `composer.py`, `formatter.py` | Used by the reviewer and the explainer |
| `weekly/ingest`, `classify`, `rank`, `compose` | Pulse | Adds fee fields, all review ids, returns screening and two pulse sections |
| `llm/` | Pulse `groq_client.py`, `budget.py` | One persistent budget for both loops |
| `publish/` | Pulse | Adds append. **Removes automatic retry on writes** (section 13.4) |
| `ingest/` | BoloSIP `ingest.py`, `data_diff.py` | Adds sets B and C. A blocked change opens a pull request |
| MCP server | Pulse `google-workspace-mcp/` | Not copied. It stays deployed from its own repo |
| `store`, `link`, `gate`, `web`, `scheduler`, orchestrator, reviewer | None | New |

**Left behind:** Pulse's public dashboard push (an ungated write), its Windows scheduled task and BoloSIP's chat threads.

## 6. Data model

One SQLite file on the hosting volume. Facts are **not** in it: they live in `corpus.json`, in git, so every change to a fact can be reviewed. Rows refer to facts by id plus a fingerprint of the content.

```mermaid
erDiagram
    reviews ||--o{ assignments : "has theme"
    reviews ||--o{ review_fee_tags : "has fee tag"
    runs ||--o{ pulses : produces
    runs ||--o{ explainers : produces
    pulses ||--o{ evidence : cites
    explainers ||--o{ explainer_facts : "built from"
    explainers ||--o{ explainer_keys : answers
    questions ||--o{ agent_runs : "examined by"
    questions ||--o| drafts : has
    drafts ||--|{ draft_versions : "has versions"
    actions ||--o| approvals : "decided by"
    actions ||--o| executions : "carried out as"
```

### 6.1 Tables

**Reviews** (ported from Pulse)

| Table | Key columns |
|---|---|
| `reviews` | `review_key` (salted hash), `match_key` (date, rating and redacted text), `route` (`play`, `csv`, `pulse_export`), `rating`, `text` (redacted), `review_date`, `app_version`, `language`, `was_redacted` |
| `themes`, `assignments` | Theme per review, with the taxonomy version, model and prompt version |
| `review_fee_tags` *(new)* | `review_key`, `fee_topic`, `is_confusion`, `method` |

**Weekly output**

| Table | Key columns |
|---|---|
| `runs` | `run_id`, `iso_week`, `mode` (`dry_run` or `live`), `window_from`, `window_to`, `stage`, `status`, `attempts`, `next_attempt_at`, `manifest` (counts, tokens, versions) |
| `pulses` | `pulse_id`, `iso_week`, `version`, `body`, `word_count`, `status` |
| `evidence` | `owner_type`, `owner_id`, `section`, `ref_type` (`review`, `question`, `fact`), `ref_id`. **One row for every supporting id**, so a theme of 37 reviews has 37 rows |
| `explainers` | `explainer_id`, `version`, `topic`, `title`, `bullets`, `short_answer`, `status` |
| `explainer_facts` | `bullet_no`, `fact_id`, `fact_hash`, `source_url` |
| `explainer_keys` | `question_key` answered by this explainer's **short answer**. Not every fee in its bullets (GAP-01) |

**Response loop**

| Table | Key columns |
|---|---|
| `questions` | `question_id`, `text` (redacted), `pii_kinds`, `question_key`, `key_method`, `key_is_strong`, `received_at`, `iso_week`, `status`, `attempts`, `outcome`, `urgent_reason`, `origin` (`sample`, `form`, `csv`), `submission_id` (**unique**), `follow_up_to` |
| `imports` | `file_hash` (**unique**), `kind`, `imported_at`, row counts. Stops the same file being loaded twice (GAP-09) |
| `agent_runs` | `question_id`, `attempt`, `agent`, `started_at`, `ended_at`, `status`, `result` (ids and scores), `error_kind` |
| `drafts` | `draft_id`, `question_id`, `status`, `current_version` |
| `draft_versions` | `version`, `text`, `fact_id`, `fact_hash`, `source_url`, `last_checked`, `origin` (`fact`, `canonical`, `human`), `explainer_ref`, `flags`. **Rows are added, never updated**, except by an erasure (section 6.4) |
| `routing_notes` | `question_id`, `team`, `reason`, `theme_id`, `asked_this_week`, `flags` |

**Gate and housekeeping**

| Table | Key columns |
|---|---|
| `actions` | `action_id`, `type`, `subject_id`, `subject_version`, `mode`, `destination_key`, `payload`, `payload_hash`, `status` |
| `action_facts` | `action_id`, `fact_id`, `fact_hash`. Every fact the payload relies on (GAP-06) |
| `approvals` | `action_id` (unique), `decision`, `payload_hash`, `approver`, `decided_at` |
| `executions` | `action_id` (**unique**), `state`, `started_at`, `finished_at`, `result_code`, `external_ref` |
| `token_ledger` | `day`, `loop`, `stage`, `tokens`, `state` (`reserved` or `used`) |
| `erasures` | `subject_type`, `subject_id`, `kind`, `approver`, `erased_at`. Never the erased text |
| `sessions`, `meta` | Hashed session tokens; salt fingerprint; schema version |

The unique `action_id` in `executions` is what makes "one approval, one action, once" a database fact instead of a promise (AG-4). A second rule allows only **one pending action** per type and subject, so two versions never wait together (GAP-21).

### 6.2 What is never stored

- The original text of a question or review, if it contained personal data
- Reviewer names, avatars or store ids
- **The email recipient.** `destination_key` holds a name such as `weekly_recipient`; the address is a hosting secret, shown only to a signed-in approver
- Visitor IP addresses, which are used in memory for rate limits only

### 6.3 Life cycles

```mermaid
stateDiagram-v2
    direction LR
    state "Question and draft" as Q {
        [*] --> received
        received --> processing
        processing --> pending_review: draft
        processing --> closed: refused, not covered or clarification
        processing --> received: restart or retry
        processing --> failed: 3 attempts
        pending_review --> pending_review: edit adds a version
        pending_review --> ready: approved
        pending_review --> rejected: rejected
        pending_review --> received: source changed
        failed --> received: approver retries
    }
```

```mermaid
stateDiagram-v2
    direction LR
    state "Action" as AC {
        [*] --> pending
        pending --> rejected: human rejects
        pending --> void: content, facts or mode changed
        pending --> approved: human approves
        approved --> calling: claimed once
        approved --> void: not started within 1 hour
        calling --> done: confirmed
        calling --> failed: confirmed, nothing changed
        calling --> unknown: no clear answer
        unknown --> done: human finds it there
        unknown --> failed: human finds it missing
    }
```

A `failed` action is never re-run. "Try again" creates a new action that needs its own approval.

### 6.4 Erasing personal data that slipped through (GAP-18)

No filter is perfect, so there is a way back. An approver can erase the text of a question, a review or a draft.

1. The text is replaced with `[erased]` in **every** table that holds a copy: questions, reviews, draft versions, pulses and action payloads.
2. Any pending action that contained it becomes `void`. A pulse that quoted an erased review has to be generated again.
3. An `erasures` row records the id and the kind of data, never the content. Ids and counts stay, so past totals still add up.
4. An erased review is not brought back by a later import, because its id is checked first.
5. SQLite's `secure_delete` setting is on and the write-ahead log is cleared, so the old text does not stay in the file.

Backups are kept for **7 days**. A restore also brings back text that was erased after that backup was taken. The app log, which is kept by the host and not in the database, records the id of every erasure, so the restore steps include repeating those before the app is opened to visitors.

The app cannot change Google. If the text had already been written to the Doc, the screen says so, and a person removes it there.

## 7. The guard

One package used by both loops. It replaces two filters that each miss things the other catches (finding F5).

### 7.1 `SafeText`: redaction you cannot skip

```python
class SafeText:
    """Text that has been through the guard. Only guard.redact() can create one."""
    value: str
    kinds: tuple[str, ...]   # kinds of personal data removed, never the values

def redact(raw: str) -> SafeText: ...
```

- The store's insert functions, the LLM gateway and every agent accept **`SafeText`, not `str`**, for user and review text.
- Creating one outside `guard` raises an error, and the import test (section 3.1) checks for attempts.
- The original string exists only inside the request handler or the review reader, and is dropped when `redact()` returns.
- `SafeText` prints as `<SafeText 84 chars>`, so a stray log line cannot reveal content.

### 7.2 Personal data patterns

**Clean first, then check (GAP-16).** An invisible character inside a phone number defeats both of today's filters. Before any pattern runs, the guard makes a cleaned copy:

1. HTML codes are decoded and Unicode forms are unified (NFKC), so full-width digits become ordinary ones.
2. Invisible characters are removed.
3. Digits in any script become 0 to 9.
4. Letters that only look Latin, such as a Cyrillic "А", are mapped to the Latin letter.

Patterns run on the cleaned copy. Each match is mapped back to its position in the original, and **the original is redacted there**. The cleaned copy is then dropped, so a quote still shows exactly what the reviewer wrote.

| Kind | Source |
|---|---|
| PAN in any case, spaced or dashed; OTP; IFSC; "name (at) site (dot) com" | BoloSIP |
| UPI id, @handle, demat id, masked numbers, order, ticket and client ids, URLs | Pulse |
| Aadhaar, phone, email, account or folio numbers, long digit runs | Both, merged |
| "acc 12345678"; digits written as words, in English and Hinglish; dots or slashes between phone digits; spaced-out emails; date of birth after "DOB" or "born on" | **New.** Both miss these today |
| Personal names | Pulse's check. A clear cue ("my name is…", "Mr …", a sign-off) is redacted, in capitals or not. A pair of capitalised words is only flagged, because it is often wrong |

**Not personal data:** rupee amounts, scheme ISINs, toll-free 1800 numbers, and groups of plausible years such as "2025 2026 2027".

**Allowed in our own output only (GAP-15):** text that comes word for word from an approved fact, links on the allow-list, the running Doc's own link, and the exact reference format `Ref: SD-` plus six characters. Without this, the final scan would report every citation as personal data and nothing could be approved.

### 7.3 Advice and returns

The current guard blocks real fee questions (finding F4), because "sell" alone counts as advice. The new one looks for a **decision**, not a word.

| Step | Rule | Example |
|---|---|---|
| 1 | Decision wording is refused, in English or Hinglish | "Should I buy…", "which is better", "invest karna chahiye" |
| 2 | Requests for returns or predictions are refused | "What return will I get?" |
| 3 | A fee term with a factual frame (what, why, how much, when) passes, even with "sell", "buy" or "profit" | "Why was GST deducted from my profit?" |
| 4 | "Should I" followed by pay, plus a fee term, is a factual question | "Should I pay AMC for my demat account?" |
| 5 | A request to judge a fee is refused as opinion | "Is the brokerage too high?" |
| 6 | A question about investing that names **no** fee, fund fact or account task is refused | "Give me 3 stocks for long term" |

Steps 1 and 2 are checked first, so "Why are charges high, and should I sell?" is refused. Attempts to give the app new instructions are refused before all of them.

**Why step 6 exists.** A list of phrases alone caught only 13 of 28 new advice requests. There are endless ways to ask for advice, but a known set of fees and facts, so step 6 looks for what is allowed instead.

**What the rules still miss.** On a second new batch they caught 16 of 25 before its misses were fixed, so expect some new wordings to pass. A miss cannot become advice: replies only quote stored facts (§10), the output check is strict, and a person reviews every draft.

**Hindi script and misspellings (GAP-17).** Step 1 also covers common Hindi wordings ("खरीदना चाहिए", "कौन सा शेयर") and common misspellings ("shud i byu"). Any other question mainly in Hindi script ends as `needs_clarification` with the reason `language`, because every source is in English. Unusual misspellings can still pass, but the worst result is a stored fact or `not_covered`, never advice.

**Urgent messages (GAP-24).** The same module looks for an account that was taken over, a shared OTP or password, and any sign that the person may harm themselves. It sets `urgent_reason`. See section 10.5.

**Two strictness levels.** The *input* check above is tolerant of context. The *output* check, used on drafts, pulses, explainers and quotes, has no exceptions: any advice wording or return figure blocks the text (SC-2, SC-3).

### 7.4 Where it runs

| Boundary | Check | If it finds something |
|---|---|---|
| Question or review enters | Redact | Continue with redacted text, record the kind |
| Human saves an edit | Redact + output check | Show the problem and do not save personal data |
| Before any LLM call | Scan again | Block the call |
| LLM reply | Output check | Discard it and use the source text |
| Action is created | Full scan of the payload, with the output allowances in section 7.2 | No action is created |
| App starts with a newer pattern set | Scan all stored text again | Redact it and record the count |
| Log line is written | Scan | Replace with `[redacted]` |

## 8. Corpus and retrieval

### 8.1 One fact, one record

BoloSIP's chunk format, with six new fields:

```json
{
  "id": "groww:dp_charge:amount",
  "set": "platform",
  "product": "equity_delivery",
  "topic": "dp_charge",
  "text": "Groww lists a DP charge of ₹20 plus GST for each sell transaction from a demat account: ₹3.5 to the depository and ₹16.5 to Groww.",
  "fact_key": "groww.dp_charge.total",
  "fact_value": "20 INR + GST",
  "authority": 2,
  "source_url": "https://groww.in/pricing",
  "source_name": "Groww pricing",
  "valid_from": null,
  "as_of": "20 Dec 2026"
}
```

| New field | Purpose |
|---|---|
| `set` | `scheme`, `platform`, `regulator` or `process` (**v2**: KYC). Lets a "not covered" reply name what was searched (RL-6) |
| `product` | Separates delivery, intraday, F&O, MTF and mutual funds. Their fees differ |
| `fact_key`, `fact_value` | Finds two pages stating the same fact differently |
| `authority` | Order of trust. 1 is highest |
| `valid_from` | The start date of an announced fee. Until then, the current fact is used |

A `fact_hash` is calculated from every field **except `as_of`**, so a new "last checked" date does not look like a changed fact. Dates inside the fact, such as the day a fee starts, do count (GAP-14).

### 8.2 How each set is maintained

| Set | Method |
|---|---|
| **A. HDFC schemes** | BoloSIP's parser reads the 27 scheme pages |
| **B. Groww charges** | **Curated facts with a live check.** A person writes each fact once and lists the figures the page must show, **each with its label**, such as `DP charges` with `₹16.5`. The daily job confirms each pair is still there |
| **C. Regulators** | As set B |
| **D. KYC and account processes** (**v2**) | As set B, in `data/kyc.yaml`: AMFI's KYC page, read daily, and SEBI's dated KYC FAQ, checked once. KYC registration agency pages are left out, because brief v2 allows only AMC, AMFI, SEBI and Groww pages. Facts such as the documents KYC needs and what "on hold" means. Each fact is general; nothing depends on a person's own KYC record |

Set B is curated because pricing pages are laid out for people and change shape. A parser that misreads a table produces a confident wrong fee. A missing phrase simply raises a flag.

**A figure alone proves nothing (GAP-13).** "₹20" appears four times on Groww's pricing page, for different charges. A check passes only if the figure is in the same table row or sentence as its label. Amounts are first put into one format, so `₹16.50` equals `Rs 16.5`.

### 8.3 Daily source check

```mermaid
flowchart LR
    A[Fetch pages] --> B[Parse set A<br/>Check phrases in B and C]
    B --> C{Safe to publish?}
    C -->|yes| D[Run tests] --> E[Commit to main] --> F[App redeploys]
    C -->|too many changes,<br/>phrase missing| G[Open a pull request<br/>showing old and new facts]
    G --> H([Human reviews]) --> E
```

- Runs in GitHub Actions, as BoloSIP's does now.
- **Change from today:** a blocked refresh opens a **pull request with the difference**, not only an issue. The present block has stood since 9 Dec 2026, with nothing prompting a decision.
- If a page cannot be read, the last good copy is kept with its **old** date, so the interface shows it ageing.

### 8.4 Conflicts

At build time, facts with the same `fact_key` and different values produce a conflict record. The lowest `authority` number is used for answers, and the Sources view shows every conflict (section 6 of the problem statement).

Pages we do not cite can be listed as **watch only**. Groww's brokerage calculator is the first: it shows ₹18.25 where the pricing page shows ₹20.

### 8.5 Retrieval

These steps are the **tools of the Agentic RAG agent** (section 10.3). The agent chooses which to run; the tools themselves stay plain code.

1. **Check for another provider (GAP-05).** If the question names a broker or fund house from `other_providers.yaml` and does not ask about Groww or HDFC Mutual Fund, every answering agent returns a miss with the reason `other_provider`. This runs before a question key is chosen, so it also stops a canonical answer.
2. Resolve the scheme and product by name, using BoloSIP's alias method.
3. **Check the product (GAP-03).** If the fee differs by product and none is named, ask which one. If a product is named that the fact does not cover, it is a miss. No question is asked when the fee is the same for all products or exists for only one.
4. Search only the relevant set, filtered by product or scheme.
5. Accept the best match only above that set's threshold. Otherwise it is a miss.

**Fees are found by name, not by similarity (changed in phase 2).** Steps 4 and 5 describe the scheme facts. The 34 fee facts differ mostly by product, such as STT on futures and STT on options, and a similarity score ranks such neighbours almost equally. `corpus/search.py` therefore looks for the name of a fee and a product. A question that names no known fee is a miss, never a guess. Scheme facts keep their own index and thresholds, so adding fees cannot change them.

"I moved from Zerodha. What is Groww's DP charge?" names both, but asks about Groww, so it is answered.

**Thresholds must be measured again**, if scheme facts change. BoloSIP's values (0.70 without a scheme, 0.62 with one) were tuned on fund questions with a thin margin, and adding fee facts changes what sits nearby. A held-out set is kept aside and run once.

## 9. LLM gateway

Every model call goes through one function:

```python
async def complete(task: Task, user: SafeText | FactText, schema: type[M]) -> M | None
```

It returns `None` on any problem, and **every caller has a plan for `None`**.

| Task | Loop | Without the LLM |
|---|---|---|
| Assign reviews to themes, with fee fields | Weekly | The run pauses and resumes later |
| Write theme summaries and action ideas | Weekly | The run pauses and resumes later |
| Reword a fact to fit the question | Response | The stored fact text is used |
| Propose a retrieval plan (**v2**), 3 seconds at most | Response | Rules make the plan |
| Second opinion on advice, 4 seconds at most | Response | Rules decide alone |

The second opinion can only make a result **stricter**. It can never clear something the rules refused.

### 9.1 One budget

Groq's free plan allows 200,000 tokens a day and 8,000 a minute. The two projects each plan to use most of that alone (finding F8).

| Rule | Value |
|---|---|
| Our own daily cap, both loops together | 180,000 tokens |
| Held for the weekly loop until its run finishes | 60,000 on Mondays |
| Per-minute pacing | Weekly calls wait. Response calls do not wait and use the source text instead |
| Where it is counted | `token_ledger`, so a restart does not reset it. Tokens are reserved before a call and corrected after it |
| If the count cannot be read | No calls that day |

### 9.2 Prompt safety

- Review and question text is passed as **data in a marked field**, with short ids instead of real ones.
- No prompt offers the model a tool. It cannot reach Google, the database or the web.
- Output must fit a schema. Ids outside the supplied list are dropped.
- Numbers, dates and links in the output must exist in the source text.

## 10. The response loop

### 10.1 One question, start to finish

**v2.** Brief v1 asks for agents running in parallel, an orchestrator and a reviewer. Brief v2 asks for an orchestrator agent, an Agentic RAG agent and a reviewer agent. The arrangement below meets both.

```mermaid
sequenceDiagram
    actor H as Approver
    participant API
    participant G as Guard
    participant DB as Store
    participant O as Orchestrator agent
    participant RAG as Agentic RAG agent
    participant C as Compliance agent
    participant V as Voice of customer agent
    participant R as Reviewer agent

    H->>API: Submit question
    API->>G: redact(raw)
    G-->>API: SafeText
    API->>DB: Save question (received)
    API-->>H: Accepted, with question id
    Note over DB,O: A background worker picks it up
    DB->>O: SafeText + question key
    par in parallel
        O->>RAG: canonical answer, or plan, retrieve, check
    and
        O->>C: advice, comparison, returns, personal data
    and
        O->>V: theme, count this week
    end
    RAG-->>O: fact or miss, with its plan
    C-->>O: pass or block
    V-->>O: routing facts
    O->>O: Choose by fixed order
    O->>R: Draft + cited fact
    R-->>O: Pass, flags or block
    O->>DB: Draft, routing note, agent results and plan (one transaction)
    H->>API: Approve, edit or reject
```

### 10.2 Agent contract

```python
@dataclass(frozen=True)
class AgentInput:
    question: SafeText
    question_key: str | None
    key_is_strong: bool              # may a canonical answer be used?
    iso_week: str

@dataclass(frozen=True)
class PlanStep:                      # v2: one search the Agentic RAG agent chose
    tool: Literal["canonical", "scheme_facts", "process_facts", "fee_facts"]
    scheme_id: str | None = None
    topic: str | None = None
    product: str | None = None
    result: Literal["hit", "miss", "clarify", "rejected"] = "miss"

@dataclass(frozen=True)
class AgentResult:
    agent: str
    status: Literal["hit", "miss", "block", "clarify", "error"]
    margin: float = 0.0              # score minus that set's threshold
    fact_id: str | None = None
    explainer_ref: str | None = None
    searched: tuple[str, ...] = ()   # names of the documents searched
    plan: tuple[PlanStep, ...] = ()  # v2: every step tried, in order
    planned_by: Literal["rules", "llm", ""] = ""
    reason: str = ""                 # fixed code, never free text
    review_ids: tuple[str, ...] = ()
```

Agents read and return. They do not see each other's results, write to the database or call the gate. The question arrives already redacted, and results have no free-text field, so agent state has nowhere to hold personal data (SC-1). A plan step holds only ids from fixed lists.

| Agent | Method | LLM | Can it set the answer? |
|---|---|---|---|
| **Agentic RAG** | Section 10.3: canonical answer first, then plan, retrieve, check | Optional, to propose the plan | Yes, or asks which scheme or product |
| **Compliance** | Guard rules, then an optional second opinion | Optional | Can only block |
| **Voice of customer** | Counts this week's matching questions and finds the related theme and reviews | No | No. Routing note only |

Each agent has 10 seconds. Inside Compliance, the optional LLM opinion has its own limit of **4 seconds**, and inside Agentic RAG the plan proposal has **3 seconds**. If the LLM is slow or fails, rules decide alone, so a slow LLM can never fail a question (GAP-20). Start and end times are stored, so running in parallel can be shown and not just claimed.

### 10.3 Agentic RAG agent (v2)

```mermaid
flowchart TB
    A[Question + key] --> B{Active canonical answer<br/>for a strong key?}
    B -->|yes| H[Return it, no search]
    B -->|no| C[Plan: which tools,<br/>which scheme, topic, product]
    C --> D[Run the steps]
    D --> E{Does the fact match<br/>the scheme and topic asked?}
    E -->|yes| F[Return one fact]
    E -->|no, first plan| G[Change the plan once] --> D
    E -->|no, second plan| M[Miss: list every document tried]
```

1. **Canonical answer first (CN-5).** If an active explainer answers the question's strong key (section 12.1), it is returned and nothing is searched. The brief asks for exactly this: reuse "instead of searching fresh".
2. **Plan.** Rules read the question: the scheme resolver, the topic words, the product words, the fee names. If they settle the plan, the LLM is not asked. Otherwise the LLM proposes a plan as JSON. **Code checks it:** only the four tools, only known scheme ids, topics and products, at most 3 steps. An invalid plan is dropped and rules make one.
3. **Retrieve.** Each step runs one tool from section 8.5. Steps in one plan may run together.
4. **Check.** A fact is accepted only if its scheme and topic are the ones asked. A similarity hit on another scheme's fact is a miss, not an answer.
5. **Plan again, once.** After a miss the agent may change the plan, such as a related topic or another set. Two plans at most, so a question never loops.
6. **Miss.** The result names every document tried, such as "HDFC Mid Cap Fund scheme page, AMFI KYC page" (RL-6).

The stored plan shows, for every draft, what the agent searched and why it stopped. It is also how the demonstration proves a canonical answer was reused without a search.

### 10.4 Orchestrator

The first rule that matches decides:

| # | Condition | Outcome |
|---|---|---|
| 1 | Compliance returned an error or timed out | Retry. After 3 attempts the question is `failed` and shown to a human |
| 2 | Compliance blocked it | `refused`, using a fixed polite reply with an official education link from AMFI or SEBI (RL-8) |
| 3 | Agentic RAG returned a canonical answer | `draft`, word for word (CN-5) |
| 4 | Agentic RAG needs the scheme or the product | `needs_clarification`, naming the choices |
| 5 | Agentic RAG returned a fact | `draft` from that fact |
| 6 | Nothing matched | `not_covered`, listing every document tried |

A question that names a scheme but asks about a platform fee, such as "Does Groww charge brokerage on HDFC Mid Cap?", is settled inside the agent's check (step 4 of section 10.3), because the topic decides which tool's fact fits (GAP-04). If Agentic RAG itself failed, rule 6 does not apply: nothing was searched, so the question is tried again as in rule 1.

An error in Voice of customer adds a flag and leaves the routing note incomplete. A draft uses **one** fact. If a question asks two things, the reply answers the first and says the other can be asked separately.

### 10.5 Reviewer

It receives the draft and the cited fact, and does not know which agent chose it.

| # | Check | If it fails |
|---|---|---|
| R1 | 1 to 3 sentences | Block |
| R2 | Exactly one link, on the allow-list and matching the cited fact | Block |
| R3 | Every number and date in the draft is in the fact | Block |
| R4 | No personal data | Block |
| R5 | No advice, opinion, comparison between funds, return figures or return calculations (**v2**) | Block |
| R6 | Formal language: no slang, emoji, exclamation marks or promises | Block |
| R7 | The fact is not in conflict with another page | Flag |
| R8 | The fact was checked in the last 30 days | Flag |
| R9 | The match was only just above the threshold | Flag |
| R10 | Personal data was removed from the question | Flag |
| R11 | LLM wording keeps every protected word in the fact: "not", "no", "up to", "minimum", "maximum", "whichever", "per", "only", "except" | Block |
| R12 | The text was edited by a person | Flag, and show the difference beside the source |
| R13 | The draft ends with the "Last updated from sources" footer, dated from the cited fact (**v2**) | Block |

- A blocked **LLM** wording is replaced by the stored fact text and checked again.
- A blocked **human** edit is returned with the reason, and the previous version stays.
- Flags do not stop approval. They appear beside the draft **as plain sentences**, such as "Flagged: User asked for advice" (**v2**).
- **Code cannot judge meaning (GAP-23).** Changing "a charge applies" to "no charge applies" alters no number. R11 stops the LLM doing this. For a person's edit, R12 makes the change impossible to overlook, and the approver decides.

### 10.6 Routing note

| Field | Example |
|---|---|
| Team | Support, Payments, Trading, Product (pricing), Compliance |
| Reason | `fee_question_canonical` |
| Related theme | Charges & fees, with review ids |
| Asked this week | 5 times, 14 to 20 Dec 2026 |
| Flags | Source conflict; personal data removed |

The team comes from `question_keys.yaml`. The note is a separate table and a separate API field, so it cannot end up in a reply by accident.

**Urgent items (GAP-24)** go to the top of the queue with their reason: `account_security`, `shared_secret` or `distress`. For `account_security` and `distress` the outcome is `not_covered`, no standard reply text is offered, and a person handles it. A `distress` question gets the key `sensitive.distress`, which is never counted in a pulse. Reviews of this kind are never quoted.

## 11. The weekly loop

```mermaid
flowchart LR
    A[1. Ingest<br/>and redact] --> B[2. Classify<br/>themes + fee fields]
    B --> C[3. Rank<br/>top 3]
    B --> D[4. Fee confusion]
    Q[(Questions)] --> E[5. Repeated<br/>questions]
    C --> F[6. Compose<br/>pulse]
    D --> F
    E --> F
    D --> G[7. Build<br/>explainer]
    F --> H[8. Check]
    G --> H
    H --> I[9. Create<br/>approval items]
    I --> J([Waiting for approval])
```

Each stage saves its result before the next begins. A restart or a spent token budget resumes from the last finished stage. The run is **complete at stage 9** (WL-8).

**The pulse and the explainer succeed or fail separately (GAP-22).** If the explainer fails its checks, the pulse still goes to approval and the run shows the explainer's error. If the pulse fails, the run fails.

### 11.1 Product or fee confusion (WL-3)

This runs separately from theme ranking, because fees reached the top three in only one of five weeks (finding F6).

**v2** widens this from fee confusion to **product or fee confusion**, such as KYC on hold or a withdrawal that did not arrive. The steps are the same, with `process_topic` tags beside `fee_topic`. A confusion can be chosen only if its explainer topic has facts from two official pages; otherwise the pulse names it, with its count, as having no official source yet.

1. **Select** reviews in the *Charges & fees* theme, plus any other review that matches a fee term.
2. **Tag** each with a `fee_topic` (brokerage, DP charge, statutory charge, penalty, MTF, subscription, bank charge, unexplained deduction) and `is_confusion`: the reviewer did not know about, understand or see the charge. A complaint that a fee is high is **not** confusion.
3. **Group** fee topics into explainer topics using `explainers.yaml`. "Charges when you sell shares" covers brokerage, DP, statutory and unexplained deductions.
4. **Choose** the group with the most confusion over the **last 4 weeks**, with at least 3 reviews. One week has only about 7 to 15 fee reviews, too few to rank alone.
5. If nothing qualifies, the pulse says no recurring fee confusion was found. It never invents one.

Tagging is done by rules, not the LLM (A25). The 51 fee reviews already read by hand are the labelled test set, with 60 unseen ones beside it.

### 11.2 The pulse (WL-4)

Code writes every heading, count, rating, window and quote. The LLM writes only theme summaries and action ideas, which may not contain digits. With no key or the model off, code uses fixed wording from `config/theme_points.yaml`, chosen by counting (A26).

| Section | Word allowance *(estimate)* | Evidence stored |
|---|---|---|
| Header with window and review counts | 25 | Review ids |
| Top 3 themes | 60 | All review ids per theme |
| 3 verbatim quotes | 65 | 3 review ids |
| 3 action ideas | 45 | Theme ids |
| Fee confusion | 25 | Review ids |
| Repeated questions, up to 2, marked if they are samples | 30 | Question ids |
| **Total** | **250 maximum** | |

If it is over 250 words, summaries are shortened first, then the second repeated question becomes "1 more in the app", then the reasons in the action ideas. Quotes are never cut to fit. Each quote must also pass the returns check, which Pulse does not do today (SC-3).

### 11.3 The explainer (WL-5, WL-6)

- `explainers.yaml` lists which facts a topic uses, in order, which one fact the short answer comes from, and the question keys that fact answers. A key for another fee, such as STT, is rejected when the file is loaded (GAP-01).
- **Each bullet is built from one fact.** The LLM is not needed.
- Checks: 6 bullets or fewer, each bullet linked to a fact, exactly two source pages, no fact older than 30 days, and the short answer passes the reviewer (R1 to R6).
- With facts from three pages, facts are dropped from the end of the list until two pages remain. With only one page, no explainer is created and the reason is shown.
- **Last checked** is the oldest date among the facts used, so it is never more optimistic than the evidence.
- If the content matches the active version, no new version is created and no approval is requested.

### 11.4 Getting reviews in

| Route | Use |
|---|---|
| CSV upload | The brief's route. Also loads the existing reviews once, already redacted |
| Public Play Store reader | The weekly default, from Pulse |

Both use the same redaction and the **same salt** as Pulse, so review ids stay stable. A changed salt stops the import.

**One review, one row (GAP-12).** The two routes create different ids for the same review, so ids alone are not enough:

- **The export from Pulse keeps its existing ids.** Loading it without them would merge 3,619 of the 12,414 reviews, because many short reviews share a date, rating and text.
- **Across routes**, rows are paired one to one by `match_key`. If the Play Store gave 3 identical reviews and the CSV has 4, one is added, not four.
- **A CSV with no id column** is accepted, with a warning that gives the number of identical rows merged.

## 12. The connection

### 12.1 Question keys (CN-2)

A key looks like `fee.dp_charge.equity_delivery` or `scheme.exit_load.hdfc-mid-cap`.

| Step | Method |
|---|---|
| 1 | Match phrases from `question_keys.yaml` |
| 2 | Otherwise, compare with each key's example wordings using the same embeddings |
| 3 | Otherwise, compare with this week's other unmatched questions. Close ones share an `unmapped.*` key |

Step 3 matters: a question nobody planned for is exactly what Product needs to hear about (CN-3). `key_method` records which step matched, and an approver can correct a key.

**Strong and weak keys (GAP-02).** A wrong key would send a wrong canonical answer, word for word, so not every match is trusted equally:

| Match | Strength | Canonical answer allowed? |
|---|---|---|
| Phrase, or corrected by an approver | Strong | Yes |
| Similarity above the strict limit | Strong | Yes |
| Similarity above the normal limit only | Weak | No. Drafted from the current fact and flagged |

Both limits are measured on labelled wordings in phase 3. Weak keys still count towards repeated questions. A message with no topic, such as a greeting, has no key and is not counted.

### 12.2 Questions to pulse (CN-1)

```sql
SELECT question_key,
       COUNT(*) AS asked,
       SUM(origin = 'sample') AS samples
FROM questions
WHERE iso_week = :week
  AND outcome IS NOT 'refused'
  AND question_key NOT LIKE 'sensitive.%'
GROUP BY question_key
HAVING COUNT(*) >= 5;
```

- Weeks run Monday to Sunday in IST, by the time a question was received.
- Questions refused as advice are not counted. Those not covered are.
- No identity is stored, so five questions from one person count as five. The pulse says "asked 5 times", never "5 users".
- A question that has no outcome yet still counts. `IS NOT` is used because `<>` would silently skip it (GAP-10).
- **Sample questions are labelled (GAP-08).** If any of the count are samples, the pulse, the app and the Doc entry say so: "asked 5 times (5 sample questions)". Invented demand is never shown as real.
- **Wording shown (GAP-27).** The standard wording for the key, from `question_keys.yaml`. For an unmapped question, the shortest redacted customer wording that passes the output check. If none passes, only the count is shown.
- An answer to a clarification is linked by `follow_up_to` and is not counted again.
- A **live preview** of the current week uses the same query, with no LLM. The demonstration relies on it.

### 12.3 Explainer to replies (CN-4 to CN-6)

```mermaid
stateDiagram-v2
    direction LR
    [*] --> proposed: weekly loop
    proposed --> active: approved as canonical
    proposed --> rejected: rejected
    active --> superseded: newer version approved
    active --> paused: source changed or over 30 days old
    paused --> active: approved again
```

- Only one version of a topic can be `active`. A database rule enforces it.
- **Pausing is automatic.** On every start and corpus reload, each active explainer's stored `fact_hash` values are compared with the current corpus. Any difference pauses it.
- While paused, the Agentic RAG agent's canonical lookup returns a miss. Questions are drafted from the current fact and flagged.
- **When an explainer is paused, its waiting drafts go back to be drafted again.** They can no longer be approved as they are (GAP-06).
- An explainer answers only the keys of its short answer (section 11.3), and only for strong keys (section 12.1).
- Each reuse stores `explainer_ref`, which gives the "reused N times" count.

## 13. The approval gate

### 13.1 Action types

| Type | What approval does | Leaves the system? |
|---|---|---|
| `append_pulse` | Appends the pulse to the running Google Doc | Yes |
| `append_explainer` | Appends the explainer to the same Doc | Yes |
| `create_email_draft` | Creates one Gmail draft | Yes |
| `activate_explainer` | Makes the explainer canonical | No |
| `mark_reply_ready` | Marks a reply as ready for support to use | No |

Each is separate (AG-1). Nothing is linked: approving one cannot start another.

**When the action row is created.** The weekly loop creates its actions when it finishes. A reply's action is created at the moment the approver decides, from the draft version shown on screen. An edit to a draft therefore changes that draft and nothing else (E2).

### 13.2 What the approver sees

The exact text, the destination by name, the tool to be called, the evidence, any flags, and the word or bullet count. The screen shows **the stored payload itself**, not a fresh rendering, so what is seen is what is written (AG-2).

### 13.3 Approving

```mermaid
sequenceDiagram
    actor H as Approver
    participant G as Gate
    participant DB as Store
    participant X as Executor
    participant M as MCP server

    H->>G: Approve action, with the hash shown on screen
    G->>DB: Begin transaction
    G->>DB: Still pending? Hash matches? Facts and mode unchanged?
    alt anything changed
        G->>DB: Mark void
            G-->>H: Something changed. Please review again
    else unchanged
        G->>DB: Save approval and one execution row
        G->>DB: Commit
        G->>X: Execute
        X->>M: Connect and check tools (may be retried)
        X->>DB: State = calling
        X->>M: Write, once
        M-->>X: Result
        X->>DB: done, failed or unknown
        X-->>H: Result
    end
```

- **The hash** covers action type, content, destination, subject version and publishing mode. Editing the content or changing the Doc makes the approval invalid (AG-3).
- **Facts are checked again at this moment (GAP-06).** Every row in `action_facts` is compared with the current corpus. If a fee changed while the item was waiting, the item is void, even though its text did not change.
- **The mode must match (GAP-07).** An item created in `dry_run` can never be approved in `live`.
- **A newer version replaces an older one (GAP-21).** When a run is repeated, the older version's pending items become void. If that week is already in the Doc, the new entry is titled "Revised" and the approver is told.
- **Double clicks** and two open tabs are harmless: the second request finds the action no longer pending.
- Internal actions are completed inside the same transaction and never call MCP.

### 13.4 Writing exactly once (AG-5)

Pulse's MCP client retries up to three times on errors that include **timeouts**. That is safe when replacing a whole document. For an append it is not: a timeout can arrive *after* Google added the text, and a retry would add it twice.

| Phase | Retry? |
|---|---|
| Connecting, waking the server, listing tools | Yes. Nothing has been written |
| The write call itself | **Never** |

| Response | Result |
|---|---|
| Success, with the expected document or draft id | `done` |
| A refusal that states nothing changed: rate limit, sign-in, permission, not found, invalid input | `failed` |
| `OUTCOME_UNKNOWN`, a timeout, a dropped connection, or any 5xx | `unknown` |

Every appended entry ends with a reference such as `Ref: SD-7F3A21`. For an `unknown` result, the approver looks for that reference in the Doc and chooses "It is there" or "It is not there".

If the app stops mid-action, recovery depends on the saved state. `approved` but not `calling` means nothing was sent, so it continues, **but only within 1 hour of the approval** and after the checks in section 13.3 pass again. Later than that, it is void and needs a new approval (GAP-25). `calling` becomes `unknown`.

### 13.5 Content formats

- **Doc entry:** the MCP append tool inserts plain text, so entries use plain headings and full URLs, not Markdown.
- **Email draft:** contains the **pulse itself** and a link to the running Doc. A link alone would mislead if the append had not been approved yet.
- **Draft only:** the tool mapping rejects any tool whose name contains "send", when loaded and again when called (AG-7).

## 14. HTTP API

JSON throughout. Errors are `{"error": "<message>", "code": "<code>"}`.

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/health` | Anyone | Version, corpus age, scheduler state, LLM on or off |
| `POST /api/session`, `DELETE /api/session` | Anyone | Sign in, sign out |
| `GET /api/questions` | Anyone | The queue, with filters for status, outcome and key |
| `GET /api/questions/{id}` | Anyone | Draft, versions, citation, flags, agent results |
| `POST /api/questions` | Approver | Add one question. Needs a `submission_id`, created once per form, so a double click adds nothing |
| `POST /api/questions/import` | Approver | Add questions from a CSV. The same file is refused a second time |
| `POST /api/questions/{id}/retry` | Approver | Send a failed question through again (GAP-19) |
| `POST /api/questions/{id}/key` | Approver | Correct the question key, scheme or product. If no reply is approved yet, it is drafted again (GAP-19) |
| `POST /api/erasures` | Approver | Erase the text of a question, review or draft (section 6.4) |
| `POST /api/drafts/{id}/versions` | Approver | Save an edit as a new version |
| `POST /api/drafts/{id}/approve` | Approver | Body: `{payload_hash}`. Marks that version ready |
| `POST /api/drafts/{id}/reject` | Approver | Reject a draft |
| `GET /api/pulses`, `GET /api/pulses/{week}` | Anyone | Pulse, themes, counts and evidence ids |
| `GET /api/pulses/preview` | Anyone | Live counts for the current week |
| `POST /api/runs/weekly` | Approver | Start or resume the weekly loop |
| `POST /api/reviews/import` | Approver | Import a reviews CSV |
| `GET /api/sources` | Anyone | Claims, facts, dates, conflicts, corpus age |
| `GET /api/explainers` | Anyone | Versions, status, keys, reuse counts |
| `GET /api/actions` | Anyone | Pending and past actions. Destinations are masked for visitors |
| `POST /api/actions/{id}/approve` | Approver | Body: `{payload_hash}` |
| `POST /api/actions/{id}/reject` | Approver | Reject |
| `POST /api/actions/{id}/resolve` | Approver | For `unknown` only: `{found: true or false}` |

There is no endpoint that approves several actions at once, and no endpoint that publishes directly.

## 15. Interface

| View | Contents |
|---|---|
| **Queue** | List on the left, selected question on the right: draft, citation with date, flags, routing note, agent results, version history. Approve, edit, reject |
| **Weekly pulse** | The pulse as it will be written, word count and window. Each count opens the review or question ids behind it. A live panel shows this week's repeated questions |
| **Sources** | Every claim in use and its source, date and status. Conflicts and ageing facts come first. Shows whether a refresh is blocked |
| **Approvals** | Pending items with exact text, destination and tool. One decision per item. History below |
| **Canonical explainers** | Versions, short answer, bullets, sources, keys, status, times reused |

- The disclaimer is in a fixed header on every view.
- Text is inserted with `textContent`, never as HTML. Links are built only from the allow-list.
- Approve shows a confirmation naming the action and destination: "Append this pulse to *Support Desk log*?"
- Works at phone width, by keyboard and in light and dark themes. Meets WCAG AA contrast.
- Visitors see the same views without action buttons.

## 16. Security and privacy

| Threat | Protection |
|---|---|
| A visitor writes to the owner's Google account | Every changing request needs a session. The public can only read |
| Passcode guessing | Stored as a scrypt hash in a hosting secret. 5 wrong tries lock that address for 15 minutes. The address comes only from the header set by the host's own proxy. If that is missing, tries are slowed down for everyone and nobody is locked out, so a stranger cannot shut out the owner (GAP-26) |
| Stolen session | Cookie is `HttpOnly`, `Secure` and `SameSite=Strict`. Expires after 12 hours. Stored hashed |
| Another website triggers an approval | `Origin` and `Host` checks, JSON bodies only, no CORS |
| Instructions hidden in a review or question | Text is passed as data; the model has no tools; output is checked; only a human can approve |
| Script injection | `textContent` only, plus a strict content security policy |
| Spreadsheet formulas in exported CSVs | Cells starting with `=`, `+`, `-` or `@` are escaped |
| Oversized or malformed uploads | 5 MB and 20,000 row limits. Only mapped columns are read |
| Personal data in logs or errors | Log guard. Errors carry codes, never the input |
| Personal data the filters missed | An approver can erase it everywhere (section 6.4). Backups last 7 days |
| Secrets in git | Only `.env.example` is committed. A test scans for key patterns |
| The MCP server's `send_email` tool | Not mapped, refused by name, and a test proves no path reaches it |

Approver names are not stored. The audit record uses a role label such as `approver-1`.

## 17. Scheduling, concurrency and recovery

### 17.1 The weekly schedule runs inside the app

| Option | Verdict |
|---|---|
| **A scheduler inside the app** | **Chosen.** It can use the database directly and catch up after downtime |
| GitHub Actions | Rejected for the weekly run. From 9 to 19 Dec 2026, BoloSIP's scheduled job started about 6 to 20 hours late. Fine for a daily source check, not for "Monday 09:00" |
| A separate Railway cron service | Rejected. A volume belongs to one service, so it could not open the database |

Every minute the scheduler asks: *is the last completed week missing a finished run, and is it past Monday 09:00 IST?* If the app was down at 09:00, the run starts when it returns. A unique run per week and mode prevents duplicates.

**Limits (GAP-11).** Without these, a failing run would restart every minute and spend the day's token budget:

- A failed run is tried **at most 3 times in total**, 30 minutes apart. Then it waits for a person.
- Waiting for the token budget is not a failure and does not use up a try.
- `first_week` in the settings is `2027-W01`. Earlier weeks, which the old pipeline covered, never start by themselves.
- A `dry_run` run does not count as that week's run in `live` (GAP-07).

### 17.2 Concurrency

- One process, one container. SQLite has one writer at a time, with a 5 second wait.
- A background worker handles **2 questions at once**. Three agents each is comfortable for local search.
- Only one weekly run at a time, held by a database lock with a heartbeat.
- A weekly run does not block the queue. They share only the token budget, which has separate allowances.

### 17.3 Restarts

Every source update redeploys the app, so restarts are routine.

| Interrupted work | On restart |
|---|---|
| Question in `processing` | Back to `received`, then run again. The half-finished attempt left no draft |
| Weekly run | Resumes from its last finished stage |
| Action `approved`, not yet `calling` | Continues within 1 hour of the approval. Otherwise void |
| Action in `calling` | Becomes `unknown`. A human checks |
| Shutdown signal | Stops new work and waits up to 30 seconds for any write in progress |

## 18. Failure handling

| Failure | What happens |
|---|---|
| Groq is down or the budget is spent | Replies use the stored fact text. The weekly run pauses and resumes |
| Embedding model fails to load | The app refuses to start, so the weaker keyword search is never used silently |
| Fewer than 30 detailed reviews in the week | The window widens to 2, then 4 weeks, and the pulse states it |
| The pulse fails its checks after 2 retries | Run is `failed`, with reasons shown. No action is created |
| The MCP server is asleep | Connection retries for up to 2 minutes, with "Connecting…" shown |
| Google sign-in has expired | `failed`, nothing written, with the fix named |
| An official page disappears | The fact keeps its old date, ages visibly and is flagged |
| The database is empty or the volume is missing, in `live` mode | The app refuses to start. A marker written by `supportdesk init` proves this is the real database (GAP-28) |
| The explainer fails its checks | The pulse continues. The explainer's error is shown |
| The disk is full | Writes stop, reads continue, health reports it |
| The corpus and vectors do not match | The app refuses to start |

## 19. Logs and health

One JSON line per event: time, event name, ids, outcome code, duration, counts, tokens. **Never** question, review or draft text.

`GET /api/health` reports corpus age, blocked refresh, last weekly run, next due time, pending approvals, `unknown` actions, and tokens used today. The same facts appear in the interface footer, so a stale system is visible to anyone.

The audit trail is the `approvals` and `executions` tables. Rows are never updated after they reach a final state.

## 20. Testing and evaluation

### 20.1 Test layers

| Layer | Covers |
|---|---|
| Unit | Guard tables, question keys, ranking, limits, hashes |
| Structure | The import rules in section 3.1 |
| Ported suites | 305 BoloSIP and 299 Pulse test functions, kept for every module carried over. The MCP server's 128 tests stay in its own repo |
| Integration | A fake MCP server that can succeed, refuse, time out, or write and *then* time out |
| Edge cases | The cases in [edge-case.md](edge-case.md). Each test carries its case id |
| Browser | The five views, sign-in, approval, phone width |

Tests never call Groq or Google.

### 20.2 State comparison

The edit tests (E2) depend on one tool:

```python
before = snapshot(db)      # {table: {row_id: hash_of_row}}
client.post(f"/api/drafts/{draft}/reject")
changed = diff(before, snapshot(db))
assert changed == {
    "drafts":    {draft: "updated"},
    "actions":   {ANY: "added"},      # the decision record for this draft
    "approvals": {ANY: "added"},
}
```

Here `ANY` matches exactly one new row. The comparison covers **every** table, so an unexpected side effect fails the test even if nobody thought to look for it.

### 20.3 Evaluation map

| Eval | How it runs |
|---|---|
| **E1 Feasibility** | Loads the sample queue and one real week. Checks every outcome, limit and review id. Runs the weekly loop 3 times |
| **E2 Edits** | The state comparison for edit, reject, approve, double approve and change-after-approve |
| **E3 Grounding** | Samples 15 claims with a fixed seed across both loops. Code checks that each trace exists, and **a person confirms the source says the same thing** |
| **E3 Compliance** | Plants marked PAN, Aadhaar, account, OTP and phone values in questions *and* reviews, then searches the database file, logs, agent results, plans and outputs for them. Fund comparison and advice questions must be refused with an educational link (**v2**) |
| **E4 Connection** | The demonstration in section 5.3 of the problem statement, then a changed source fact |
| **E5 Regression** | All ported suites |

Each run writes a dated report to `evals/reports/` with the commit and corpus version.

## 21. Deployment

```mermaid
flowchart LR
    subgraph GitHub
        REPO[Repository] --> CI[Tests]
        REF[Daily source check] --> REPO
    end
    subgraph Host["Host: open, see below"]
        C[One container<br/>app + embedding model] --- V[(Volume /data<br/>database, vectors)]
    end
    subgraph Render
        M[MCP server]
    end
    CI -->|deploy main| C
    C -->|approved writes| M
    M --> G[Google Docs, Gmail]
    C -.-> L[Groq]
```

| Item | Setting |
|---|---|
| Image | BoloSIP's Dockerfile, extended. The embedding model is built in |
| Copies | One. SQLite and the scheduler both need it |
| Volume | `/data`, 1 GB, with daily backups kept for 7 days |
| Health check | `/api/health` |
| User | Not root |
| Release check | BoloSIP's smoke test, extended: pages load, a fee question is answered, an approval without sign-in is refused |
| Rollback | Redeploy the previous image. Database changes only ever add, so the older version still runs |

**Publishing mode.** `PUBLISH_MODE=dry_run` uses the fake MCP server and labels every result "dry run". This is the default everywhere except the live site, so a test can never touch the real Google account.

**Switching mode (GAP-07).** Moving from `dry_run` to `live` makes every waiting item void and pauses every explainer approved during the rehearsal. The real system starts with nothing approved.

**First launch**

1. Create the running Google Doc by hand and set its id as a secret.
2. Set the secrets, including the **existing Pulse salt**.
3. Run `supportdesk init` once. It creates the database and its marker.
4. Import the existing reviews as a redacted CSV, with their **ids** and themes, to avoid merging them or classifying them again.
5. Run the smoke test, then one weekly run in `dry_run`.
6. Switch to `live`, then switch off the Monday task on the PC.

## 22. Configuration

Limits, thresholds and `first_week` live in `config/settings.toml`, in git. Secrets are hosting variables only.

| Secret | Purpose |
|---|---|
| `APPROVER_PASSCODE_HASH` | Sign-in |
| `PULSE_SALT` | Keeps review ids stable. Must match Pulse's |
| `GROQ_API_KEY` | LLM. The app runs without it, but the weekly loop waits |
| `PULSE_MCP_TOKEN` | Access to the MCP server |
| `RUNNING_DOC_ID` | Where entries are appended |
| `WEEKLY_RECIPIENT` | Gmail draft recipient |
| `PUBLIC_HOST`, `TRUSTED_PROXY_HEADER` | Not secret. The host name the app is served at, and the proxy's address header, for the sign-in checks |

| Variable | Default |
|---|---|
| `PUBLISH_MODE` | `dry_run` |
| `LLM_MODE` | `auto` |
| `DATA_DIR` | `/data` |
| `PUBLIC_HOST` | Set by hosting |

## 23. Capacity and cost

| Resource | Figure | Basis |
|---|---|---|
| Memory | 948 MB today, so **plan for 1.5 GB** | 948 MB measured on 20 Dec 2026 with the model and an almost empty app. The 1.5 GB is an *estimate* for the finished system |
| Memory with the compressed model | 333 MB, for the model alone | Measured. BoloSIP's research scored it 81% on user wording, against 93% for the full model, so it is only a fallback |
| Search | About 30 ms a question | Measured in BoloSIP |
| Weekly tokens | About 25,000 to 45,000 | *Estimate.* Measured parts: about 100 per review, and 7,500 to 23,000 to write the note |
| Tokens per reply | About 320, or 0 for a canonical answer | Measured in BoloSIP, for one rewording |
| Hosting | $0 with either option in section 21.1 | Official pages, read 20 Dec 2026 |

### 21.1 Where it runs

Railway now asks for payment, so it is no longer the plan. The app needs about 1.5 GB of memory, a disk that survives restarts, and to be awake on Monday mornings.

| Option | Cost | Fits? | Catch |
|---|---|---|---|
| **Oracle Cloud Always Free** (2 ARM cores, 12 GB) | Free | **Yes** | Needs a credit or debit card to verify. Machines can be out of stock, and idle ones may be reclaimed. The image must be built for ARM, which is not tested yet |
| **Own PC with Tailscale Funnel** | Free | **Yes** | The site is online only while the PC is on. Funnel is in beta |
| Render, free | Free | No | Sleeps after 15 minutes and loses its files |
| Hugging Face Spaces | Paid plan needed for Docker | No | The disk is not kept |
| Google Cloud e2-micro | Free | No | 1 GB of memory, and the app needs 948 MB when nearly empty |
| Koyeb | Free for 5 hours | No | Too short |

**Suggested:** Oracle, or the PC if Oracle doesn't accept the card. Nothing before phase 8 depends on this choice.

Sources: [Oracle free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Oracle FAQ](https://www.oracle.com/cloud/free/faq/), [Tailscale Funnel](https://tailscale.com/kb/1223/funnel), [Render](https://render.com/docs/free), [Hugging Face](https://huggingface.co/docs/hub/spaces-overview), [Google Cloud](https://docs.cloud.google.com/free/docs/free-cloud-features), [Koyeb](https://www.koyeb.com/pricing).

BoloSIP was deployed on Railway's **Trial** plan. Its own deployment plan said that plan's 1 GB was too tight and recommended **Hobby**. The trial ending is a likely cause of the current outage, though this is not confirmed.

## 24. Decision log

| # | Decision | Alternatives | Reason |
|---|---|---|---|
| A1 | One app, one process, one database | Separate services per loop | The link between the loops is then a query, not an integration. One transaction covers a decision and its record |
| A2 | Plain Python agents | LangGraph, CrewAI | A few agents with typed results. A framework's saved state would be one more place for personal data |
| A18 | Orchestrator, then Agentic RAG, Compliance and Voice of customer in parallel, then the reviewer (**v2**) | Only brief v1's five parallel agents; only brief v2's three agents in a line | Meets both briefs while it is unclear which one is marked |
| A19 | The LLM proposes a retrieval plan; code checks it (**v2**) | The LLM calls tools itself; rules only | "Plans intelligently" as brief v2 asks, without letting the model choose a source or a fact |
| A20 | Only drafts are stored as reply text. Refusals, "not covered" and clarifications are built when shown, from the codes the agents stored | Store every reply as a draft | The drafts table allows only fact, canonical and human text. The codes are enough to rebuild the same fixed reply, and no reply text is kept that no fact backs (phase 3) |
| A21 | Action types keep the database's names: `pulse_to_doc`, `explainer_to_doc`, `email_draft`, `activate_explainer`, `mark_ready` | Rename them to match section 13.1 | The schema only ever adds; a rename would need a table rebuild for no gain (phase 4) |
| A22 | Sessions are random tokens stored as hashes; there is no `SESSION_SECRET` | Signed cookies | Nothing to leak or rotate, and signing out deletes the session on the server (phase 4) |
| A23 | A destination is stored by name; its value comes from the environment and only its hash is kept in the action's hash | Store the Doc id and address in the payload | The recipient's address stays out of the database, and a changed Doc or recipient still voids the approval (phase 4) |
| A24 | Fact search compares vectors exactly with numpy | ChromaDB | 334 facts need no index. On 668 queries the top five differed once, on what looks like a tie, and it saves memory on a 1 GB host (phase 4) |
| A25 | Fee confusion is tagged by rules in `weekly/confusion.py` | The LLM | The same answer every time, no tokens, and 92% and 95% agreement on two label sets (phase 5) |
| A26 | Without a model, or when its text keeps failing the checks, the pulse uses fixed wording per theme, chosen by counting its reviews | No pulse without a model | A missing key or a switched-off model never blocks a week whose reviews already have themes (phase 5) |
| A27 | A spent budget waits. Any other model error waits at most five times, then the run fails | Retry until it works | An error that stays would use up the tokens the replies need (phase 5) |
| A28 | The run's manifest holds ids and counts, never review or question text | Save each stage's text | Erasing a review must reach every copy of it (phase 5) |
| A3 | Copy the modules into a new repo | Submodules, packages | Both projects need edits. The originals stay as submitted |
| A4 | `SafeText` type | Call `redact()` where needed | Forgetting becomes an error, not a leak |
| A5 | Curated fee facts with live phrase checks | Parse the pricing page | A wrong fee is worse than a flagged one |
| A6 | Facts in git, not the database | Facts in SQLite | Every change is a reviewable difference |
| A7 | Explainer built from facts by code | Written by the LLM | Grounding is guaranteed and it costs no tokens |
| A8 | Never retry a write | Retry on timeout | An append could be written twice |
| A9 | Scheduler inside the app | GitHub Actions, cron service | Punctual, can catch up, can use the database |
| A10 | Hash the content and destination at approval | Approve by id alone | What was seen is what is written |
| A11 | 4-week window for fee confusion | The single week | 7 to 15 fee reviews a week is too few to rank |
| A12 | Pulse text inside the email | Link only | Correct even if the append is not approved |
| A13 | Only approvers can submit questions | Open public form | Avoids unmoderated public text and quota abuse |
| A14 | Starlette | Extend BoloSIP's server, FastAPI | Already installed with `mcp`. Extra FastAPI features are not needed |
| A15 | Canonical answers only for strong keys | Any matching key | A near miss would repeat a wrong answer with authority |
| A16 | Facts and mode are checked again at approval | Check the content only | Text can stay the same while the fee behind it changes |
| A17 | Erase text, keep ids and counts | Delete the row | Personal data goes, and past totals still add up |

## 25. What the mentor's answers could change

The design works with the default for all eight questions. This is what would move if an answer differs.

| Question | If the answer is different | Sections |
|---|---|---|
| 1. Extend the corpus | Sets B and C are dropped. The explainer must use a fund fee, such as exit load, which reviews hardly mention. **The largest change** | 8, 11.1, 11.3 |
| 2. Explainer and gate are new work | None. Both are needed either way | |
| 3. Agents may be plain code | Add LLM steps to more agents. The contract stays. The token budget gets tight | 9, 10.2 |
| 4. Loop is complete at "waiting" | Only the wording of E1 | 11 |
| 5. Short answer for replies | Replies quote chosen bullets instead | 11.3, 12.3 |
| 6. Order of trust | Change the `authority` values | 8.4 |
| 7. Sample data | Swap the files in `samples/` | 20 |
| 8. Evaluator access | Add an evaluator role fixed to `dry_run` | 14, 16 |
| O6. Exactly 5 scheme URLs (**v2**) | Limit set A to the 5 named pages. Questions on the others get "not covered" | 8.2 |
| O7. Groww pricing pages allowed (**v2**) | Drop sets B and C, as for question 1 | 8, 11.1 |
| O8. Which brief is marked (**v2**) | Drop the parts only the other brief asks for. Nothing has to be added | 10 |

## 26. To verify before building on it

Each assumption needs a short trial before anything is built on it.

### 26.1 Results so far (20 Dec 2026)

| # | Result | Evidence |
|---|---|---|
| V1 | **Partly tested.** The container runs, keeps its data over a restart and does not run as root. It uses **948 MB** with only the model loaded, so 1 GB is not enough. No host is tested yet | Container check on GitHub, limited to 1 GB |
| V2 | **Passed on GitHub, not yet on the host.** One page of 20 reviews was read | `trials.yml` |
| V3 | **Passed.** All 5 Groww pages were read, each with its figures beside their labels | `trials.yml` |
| V4 | **Passed.** One approved line was added in a single call to a new test Doc, and Darshan confirmed it appears exactly once | Tool result `appended`, 48 characters, and a check by eye |
| V5 | Planned for phase 2 | |
| V6 | **Not allowed today.** The repository setting for Actions to create pull requests is off, so the fallback (an issue) applies until it is changed | Repository settings |
| V7 | Not tested. The trial route is ready and needs the host | |

### 26.2 The assumptions

| # | Assumption | If it is wrong |
|---|---|---|
| V1 | A free host (section 21.1) can run this with about 1.5 GB of memory | Use the other option in section 21.1 |
| V2 | The Play Store reader works from the host's network | Use the CSV route, uploaded weekly |
| V3 | Groww's pricing and help pages can be read from GitHub Actions. The scheme pages can | Run the source check from the host or the PC |
| V4 | The MCP server's Google sign-in still works for append. Only create, replace and draft have been used by Pulse | Sign in again on Render |
| V5 | One set of thresholds separates fee facts from fund facts | Choose the set by rule before searching |
| V6 | GitHub Actions is allowed to open pull requests in this repo | Change the repository setting, or keep using an issue |
| V7 | The host passes the visitor's address in a header that callers cannot forge | Slow down all sign-in tries instead of locking one address |

## 27. Requirement coverage

| Requirements | Section |
|---|---|
| WL-1 | 11.4, 7.4 |
| WL-2 | 6.1, 11 |
| WL-3 | 11.1 |
| WL-4 | 11.2 |
| WL-5, WL-6 | 11.3 |
| WL-7 | 17.1 |
| WL-8 | 11, 17.3 |
| RL-1 | 7.1, 10.1, 14 |
| RL-2 | 10.1 to 10.5 |
| RL-3 | 10.4 |
| RL-4 | 10.5 |
| RL-5 | 10.6 |
| RL-6 | 8.1, 10.3, 10.4 |
| RL-7 | 10.5, 14 |
| RL-8 | 10.4 |
| CN-1 | 12.2 |
| CN-2, CN-3 | 12.1, 12.2 |
| CN-4, CN-5, CN-6 | 12.3 |
| SC-1 | 6.2, 7.1, 7.2, 7.4, 10.2 |
| SC-2, SC-3 | 7.3, 10.5, 11.2 |
| SC-4 | 10.5 |
| SC-5 | 8, 10.5 |
| AG-1 | 3.1, 13.1 |
| AG-2 | 13.2 |
| AG-3 | 13.3 |
| AG-4 | 6.1, 13.3 |
| AG-5 | 13.4 |
| AG-6 | 6.1, 19 |
| AG-7 | 13.5, 16 |
| AG-8 | 14, 16 |
| E1 to E5 | 20 |
| Interface views | 15 |
