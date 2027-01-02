# The Support Desk: Problem Statement

> **Facts-only. No investment advice. Nothing is written or sent without a human approving that specific action.**

Version 2.0 · 1 Jan 2027 · AGB Capstone · Product: **Groww** · Deadline: **21 Jan 2027**

Two versions of the brief exist, both kept unchanged: **v1**, with the marking scheme, in [`Problem-statement-v1.txt`](Problem-statement-v1.txt), and **v2**, received 1 Jan 2027, in [`Problem-statement.txt`](Problem-statement.txt). It is not yet confirmed which one is marked (O8), so **this specification meets both**. [Section 0](#0-two-versions-of-the-brief) compares them. This document turns the brief into a buildable specification, based on a study of the two projects being combined. Where the brief and the existing projects disagree, section 12 records the decision.

| Source project | Role here | Code | Live |
|---|---|---|---|
| **BoloSIP** (Milestone 1) | Cited answers from official pages | [02-BoloSIP](https://github.com/fxdarshan/02-BoloSIP) | [Railway link](https://02-bolosip-production.up.railway.app), **down on 20 Dec 2026** |
| **Groww Review Pulse** (Milestone 2) | Review themes, weekly pulse, Google Docs and Gmail | [03-Groww-Reviews-Dashboard](https://github.com/fxdarshan/03-Groww-Reviews-Dashboard) | [Dashboard](https://fxdarshan.github.io/groww-review-pulse-site/) |

---

## 0. Two versions of the brief

Version 1.0 of this document was written from brief v1. Brief v2 keeps the same two loops, the connection between them, the approval gate and the three evaluations. It changes **whose questions** the response loop answers and **how its agents are arranged**. Where the two differ, the design does what both ask, as the last column shows.

**How the work is marked (v1 only):**

| Category | Weight | Mainly shown by |
|---|---|---|
| Intent (idea) | 20 | Findings F1 to F9; the connection between the loops (5.3) |
| MCP and system design | 20 | The approval gate (5.5); the agents (5.2) |
| Grounding and RAG | 20 | Corpus rules (6); the Agentic RAG agent; E3 |
| AI evaluations | 20 | E1 to E5, re-runnable, with dated reports |
| Automation | 10 | The weekly schedule and the daily source check (WL-7, WL-8) |
| Deploy | 10 | The working link (section 15) |

| # | Brief v1 | Brief v2 | What changes here |
|---|---|---|---|
| V2-1 | "User questions"; the example is a fee question | **Retail investor questions about mutual funds, exit loads and KYC**; the example is "What is the expense ratio for this fund?" | Both: the queue holds mutual fund, KYC and fee questions. Mutual fund facts (set A) are the main path; the Groww fee facts answer fee questions and feed the explainer (D9) |
| V2-2 | "Any number of agents in parallel", an orchestrator and a reviewer | An **orchestrator agent** routes, an **Agentic RAG agent** plans and retrieves, a **reviewer agent** checks SEBI and AMFI rules | Both: the orchestrator runs the Agentic RAG, Compliance and Voice of customer agents **in parallel**, then the reviewer (D10) |
| V2-3 | Cite "your Milestone 1 corpus" | Cite the Milestone 1 corpus: **AMC, AMFI, SEBI or the Groww URLs provided**. Retrieval uses "your 5 HDFC scheme URLs" | BoloSIP's 27 scheme pages stay. They include the large-cap and mid-cap pages the brief names (D8, O6) |
| V2-4 | KYC not mentioned | **KYC** named in the objective, the problem and the example themes | New: KYC facts from official pages. Today all three KYC test questions get "not covered" (F9) |
| V2-5 | Pull the "fee or charge confusion"; a "fee explainer" with a last-checked date | Pull the "**product or fee confusion**"; a "canonical factual explainer" | WL-3 covers product confusion too, such as KYC on hold. The last-checked date is kept (D11) |
| V2-6 | "The same question five times" | "The same **mutual fund** question five times" | The demonstration in 5.3 now repeats a mutual fund question |
| V2-7 | The explainer is reused "instead of drafting fresh" | Reused by the Agentic RAG agent "**instead of searching fresh**" | The agent checks canonical answers before it plans any search |
| V2-8 | Advice and return-figure requests are refused | Out-of-bounds questions are refused **gracefully, with an educational link** | Required now (RL-8) and tested (E3). BoloSIP already links to AMFI's investor page |
| V2-9 | Personal data: PAN, account number, phone | PAN, **Aadhaar**, account number, **OTP**, phone | E3 adds Aadhaar and OTP. The merged guard already catches both |
| V2-10 | A draft with a citation and a routing note | At most 3 sentences, **exactly one link**, a "**last updated**" footer and a routing note | RL-4 names the footer |
| V2-11 | Formal language; no return figures | No advice, **no "Should I invest"**, **no performance comparisons or return calculations** | SC-2 names comparisons. Formal language is kept |
| V2-12 | Reviewer flags | Flags such as "**Flagged: User asked for advice**" | Flags are shown as plain sentences (section 8) |
| V2-13 | Themes trace to review ids, counts state a window | Themes trace back to Play Store review data. Example themes: onboarding, KYC, payments, statements, withdrawals | No change: ids and windows stay. The five Pulse themes stay, because the brief's list is only examples |
| V2-14 | Deadline, submission list, demo video and marking scheme | None of these is in v2 | Kept from v1: **21 Jan 2027**, section 15 and the marking table above |

## 1. Summary

The Support Desk is one deployed web application with two loops over one shared store:

- **The weekly loop** turns Play Store reviews into themes, a weekly pulse and a fee explainer.
- **The response loop** turns retail investor questions, mostly about mutual funds, exit loads and KYC, into short, cited, compliance-checked reply drafts. An orchestrator agent routes each question, an Agentic RAG agent plans and retrieves, and a reviewer agent checks it.

The two loops feed each other. A question asked five times in a week appears in the pulse. A fee confusion found in reviews produces an approved explainer, which the response loop then reuses instead of drafting again.

**The main finding of the study:** users complain about Groww's *trading charges* (brokerage, DP charges, deductions they did not expect), while the Milestone 1 corpus covers only *HDFC mutual fund* facts. Joining the two projects as they are would connect a fee problem to a system that cannot answer it.

**Under brief v2** most queued questions are about mutual funds, which BoloSIP already answers. Groww's official pricing and help pages are still needed, because the confusion the weekly loop finds in reviews is about charges, and its explainer needs official facts. KYC facts are new work (F9).

## 2. The problem

Two teams are solving halves of the same problem, and neither can see the other half.

| Team | What happens today | What is missing |
|---|---|---|
| **Support** | Answers the same fund or fee question, such as "What is the expense ratio for this fund?", again and again, written fresh each time and sometimes wrong | One approved, cited answer to reuse |
| **Product / Growth** | Sees "KYC and pricing confusion is up" on a dashboard | Which fee or step, how often, and what support has been telling people |

The missing piece is three facts held in one place: **what the official documents say, what users are complaining about in Play Store reviews, and how often.**

### 2.1 Users

| User | What they need from the system |
|---|---|
| Support agent | A queue of investor questions, each with a draft ready to approve, edit or reject, and the source beside it |
| Product / Growth | A one-page weekly pulse that names the specific fee and shows the count and review ids behind it |
| Compliance / approver | To see exactly what will be written and where before it happens, and a record of who approved what |
| Course evaluator | A working link, and evaluation results that can be re-run |

## 3. What we start from

### 3.1 BoloSIP (Milestone 1)

A facts-only assistant for 27 HDFC Mutual Fund schemes (Direct Growth).

| Area | What exists |
|---|---|
| Corpus | 334 single-fact chunks: 12 facts for each of 27 schemes, plus 10 notes from HDFC MF, AMFI, SEBI and CAMS. Each chunk carries its source URL and date |
| Retrieval | Local embeddings (nomic) in ChromaDB, with keyword search (BM25) as a fallback. The scheme is resolved first, then the fact |
| Answer rules, in code | 3 sentences or fewer, exactly one link, a "Last updated from sources" footer. Reply kinds: `answer`, `refusal`, `performance`, `privacy`, `clarify`, `help`, `not_found` |
| Guards | Personal data, then advice, then returns, all checked before retrieval |
| LLM | Optional, rephrase only. A rewording that changes a number, adds a link or sounds like advice is thrown away |
| Evidence | 40 / 40 on a held-out question set (26 Nov 2026); 0 invented numbers in the live LLM evaluation |

### 3.2 Groww Review Pulse (Milestone 2)

A weekly pipeline over public Play Store reviews.

| Area | What exists |
|---|---|
| Reviews | 12,414 stored reviews, 13 Sep to 18 Dec 2026, scrubbed before storage. Reviewer names are never read |
| Themes | 5 approved themes: App & trading reliability, Money & account, Customer support, Charges & fees, Ease of use |
| Classification | 99% on a 113-review synthetic test set; 542 real reviews classified for weeks W46 to W50 |
| Pulse | Top 3 themes, 3 verbatim quotes, 3 action ideas. The first real pulse (2026-W50) is 167 words |
| Publishing | A Google Workspace MCP server on Render: create, replace, append to and find Docs, and create Gmail drafts. The pipeline refuses any tool whose name contains "send" |
| Schedule | A Windows scheduled task on the owner's PC, Mondays 09:00 IST |

### 3.3 What is missing

The brief says Milestone 2 supplied "the fee explainer and an approval-gated MCP workflow". Neither is in the code, so both are new work.

| Needed by the brief | State today | Work |
|---|---|---|
| Cited answers, refusals, "not covered" | Built, for HDFC schemes | **Reuse** for fund questions. **Extend** to Groww's charges (done in phase 2) and KYC |
| Review themes, pulse, quotes, actions | Built | **Reuse**, then add the fee section, repeated questions and review ids |
| Explainer for the recurring confusion | Not built | **New** |
| Approval gate before each write | Not built. `pulse run` validates, then publishes by itself | **New**, replacing automatic publishing |
| Question queue, orchestrator agent, Agentic RAG agent, reviewer agent | Not built. BoloSIP is one fixed chat pipeline: it resolves the scheme, searches once and answers | **New**, reusing BoloSIP's retrieval as the agent's tools |
| Link between the loops | Not built | **New** |
| One interface, one deployment, one schedule | Three separate deployments and a PC task | **New** |
| Evaluations over the whole system | Each project tests itself only | **New** |

## 4. What the study found

These findings come from running both code bases, reading the stored reviews and opening the official pages on 20 Dec 2026. Each one changes the design.

### F1. The fee issue in the reviews

**Window: 9 Nov to 13 Dec 2026 (W46 to W50). 542 detailed reviews classified; 51 are about charges and fees, averaging ★2.2.**

| Within those 51 reviews | Count |
|---|---|
| Name brokerage | 24 |
| Say a charge was not shown, not explained or unexpected | 14 |
| Either of the two | 31 |

The first group is largely opinion ("too high"), which a facts-only system cannot settle. The second group is confusion, which an explainer can fix:

> "I don't understand what's that groww DP charges, when there is CDSL." (★4, `R-a5fec397`)
>
> "There are different kinds of charges that are not clearly explained." (★1, `R-8988a9a9`)
>
> "…the per-order charges and other deductions are not clearly displayed…" (★3, `R-90e12591`)

**Chosen fee issue: "What is deducted when I sell shares, and why?"** It covers brokerage, DP charges, STT, exchange charges and GST.

*Method: brokerage was counted by keyword with spelling variants. The "not shown or unexplained" group was tagged by reading all 51 reviews once, so treat 14 as one reader's count. The system must reproduce this split with stored review ids.*

### F2. The corpus cannot answer it

Twelve common Groww questions (DP charges, intraday and F&O brokerage, GST, STT, delayed payment charge, withdrawals and others) were run through BoloSIP's pipeline using its keyword search. **None was answered:** 11 returned "not in my sources" and 1 was refused as advice. That is correct behaviour for a fund assistant, but not for this product. Across all 12,414 reviews, only 2 mention an expense ratio or exit load.

### F3. Official pages disagree with each other

All of these are Groww's own pages, read on 20 Dec 2026:

| Fact | Pricing page and help centre | Other Groww pages |
|---|---|---|
| DP charge on a sell | ₹20 + GST (₹3.5 depository + ₹16.5 Groww) | Brokerage calculator: ₹18.25 + GST. Blog FAQ: ₹3.5 + ₹15, "₹21.83" with GST |
| How it is counted | Per sell order | Blog FAQ: per scrip per day |
| Minimum equity brokerage | ₹5 | Blog FAQ: ₹2 |
| NSE transaction charge | Pricing page: 0.00307% | Help centre and blog FAQ: 0.00297% |

A citation alone does not make an answer right. The corpus needs an order of trust and a conflict check (section 6).

### F4. The existing guards block the questions that matter most

BoloSIP's advice guard was tuned for fund questions, where "sell" and "should I" signal advice. On fee questions it misfires:

| Question | Today | Should be |
|---|---|---|
| "Why was I charged DP charges when I sell shares?" | Refused as advice | Answer |
| "How much is brokerage if I sell 1 share?" | Refused as advice | Answer |
| "Why was GST deducted from my profit?" | Treated as a returns question | Answer |
| "kya mujhe HDFC mid cap mein invest karna chahiye" (should I invest…) | **Passes** | Refuse |

### F5. Neither privacy filter is enough alone

On 24 sample messages containing personal data, BoloSIP caught 16 and the Pulse scrubber caught 17. **Together they caught 22.** BoloSIP misses UPI ids, names, handles and ticket numbers. Pulse misses lowercase PANs, OTPs and IFSC codes. Both miss "acc 12345678" and a phone number spelled out in words.

### F6. A top-three pulse hides the fee issue

Charges & fees ranked 3rd in W46, 4th in W47, W48 and W49, and 5th in W50. A pulse that shows only the top three themes would have reported it in **one week out of five**. The fee section must be pulled separately, whatever its rank.

### F7. Writes that happen without approval today

A full `pulse run` creates the Google Doc, creates the Gmail draft and pushes the public dashboard without stopping. All three must go behind the gate or be switched off. The brief names the Doc and the draft; the dashboard push is easy to miss.

### F8. Operational gaps

- **BoloSIP's live link is down.** Railway answers "Application not found".
- **The corpus is 12 days old.** The daily refresh has been blocked since 9 Dec 2026 by its own safety rule; the latest run found 23 stable facts changed, against a limit of 5. The rule worked, but nobody reviewed the result.
- **Two budgets, one LLM quota.** Both projects use Groq's `openai/gpt-oss-120b`. BoloSIP allows itself 200,000 tokens a day and Pulse 180,000. On one account, whose limit is 200,000, they can exhaust each other.

### F9. What the updated brief's examples show (1 Jan 2027)

The examples in brief v2 were run through the merged guard and BoloSIP's pipeline.

| Question | Today | Should be |
|---|---|---|
| "Which fund is better: HDFC Mid-cap or Small-cap?" | Refused, with AMFI's investor education link | Same |
| "What is the expense ratio for HDFC Mid Cap Fund?" | Answered, cited | Same |
| A message with a PAN, an Aadhaar number and an OTP | All three removed, then answered | Same |
| "How do I complete my KYC?", "What documents are needed for mutual fund KYC?", "My KYC is on hold, why?" | Not covered | Answered from official KYC pages, or "not covered" naming them |
| "How long does redemption take for HDFC Liquid Fund?" | **Refused as advice** by the merged guard | Answered, or "not covered" |

KYC has no facts yet, and the guard still misfires on some fund process questions, as it did on fee questions (F4).

## 5. What we build

```mermaid
flowchart TB
    subgraph W["Weekly loop (scheduled)"]
        R[Reviews CSV] --> S1[Redact] --> T[Cluster: max 5 themes] --> TOP[Top 3 + product or fee confusion]
        TOP --> P[Weekly pulse<br/>max 250 words]
        TOP --> X[Explainer<br/>max 6 bullets]
    end

    subgraph Q["Response loop (continuous)"]
        U[Investor question] --> S2[Redact + scope check] --> O[Orchestrator agent<br/>routes] --> AG[Agentic RAG agent<br/>plans, retrieves, checks] --> V[Reviewer agent<br/>SEBI and AMFI rules]
        V --> D[Draft + citation + footer + routing note]
    end

    C[(Official corpus)] --> AG
    C --> X
    P --> G{{Approval gate<br/>one action at a time}}
    X --> G
    D --> G
    G -->|approved| DOC[Google Doc append]
    G -->|approved| M[Gmail draft]
    G -->|approved| CAN[(Canonical explainers)]
    G -->|approved| OK[Reply marked ready]

    CAN ==>|reused instead of searching| AG
    D ==>|asked 5+ times in a week| P
```

The thick arrows are the connection between the loops, which neither milestone had.

### 5.1 The weekly loop

| ID | Requirement |
|---|---|
| WL-1 | Ingest a reviews CSV (or the existing public Play Store reader). Scrub before storing. Report counts of rows read, kept, redacted and skipped |
| WL-2 | Group reviews into **at most 5 themes** and rank the **top 3**. Every theme stores the ids of all its reviews |
| WL-3 | Pull the recurring **product or fee confusion** separately, whatever its rank (F6). Name the specific fee or step, such as "DP charge" or "KYC on hold", not just "pricing" |
| WL-4 | Generate the **pulse**: 250 words or fewer, top 3 themes, 3 verbatim quotes, 3 action ideas, one fee line and the repeated questions (CN-1). Every count states its window |
| WL-5 | Generate the **explainer** for that confusion: 6 bullets or fewer, facts only, two official source links and a "last checked" date |
| WL-6 | Generate with each explainer a **short answer** of 3 sentences or fewer with one link. This is what the response loop reuses |
| WL-7 | Run weekly on the hosted system, **Monday 09:00 IST** for the previous Monday to Sunday, and on demand |
| WL-8 | Once triggered, run without manual help until everything is **waiting for approval**. Failed validation produces no approval item and a clear error |

The 2026-W50 pulse used 167 words, so about 80 remain for the fee line and repeated questions.

### 5.2 The response loop

| ID | Requirement |
|---|---|
| RL-1 | A queue of incoming questions, added through a form or a CSV upload. Text is redacted **before** it is stored, logged or given to any agent |
| RL-2 | Each question goes to the **orchestrator agent**, which runs the **Agentic RAG**, Compliance and Voice of customer agents **in parallel**, picks one outcome, and passes it to the **reviewer agent** |
| RL-3 | Every question ends in exactly one outcome: `draft`, `not_covered`, `refused` or `needs_clarification`. None may be left without one |
| RL-4 | A draft is **3 sentences or fewer**, in formal language, with **exactly one source link** and a **"Last updated from sources" footer** giving the date the fact was last checked |
| RL-5 | Every item carries an **internal routing note**: owning team, reason, matching theme, times asked this week, reviewer flags. The note never appears in the reply |
| RL-6 | `not_covered` names the specific documents searched, for example "Searched: HDFC Mid Cap Fund scheme page, AMFI KYC page" |
| RL-7 | A human **approves, edits or rejects** each draft. Edited text passes the reviewer again before it can be approved |
| RL-8 | A refusal is **polite and gives one educational link** from AMFI or SEBI, such as AMFI's investor page |

**The agents.** Brief v1 asks for any number of agents in parallel, an orchestrator and a reviewer. Brief v2 names an orchestrator agent, an Agentic RAG agent and a reviewer agent. This arrangement meets both:

```mermaid
flowchart LR
    Q[Redacted question] --> O[Orchestrator agent]
    O -->|in parallel| RAG[Agentic RAG agent]
    O -->|in parallel| C[Compliance agent]
    O -->|in parallel| V[Voice of customer agent]
    RAG --> O2[Orchestrator decides]
    C --> O2
    V --> O2
    O2 --> R[Reviewer agent] --> D[Draft or refusal]
```

| Agent | Job | Built from |
|---|---|---|
| **Orchestrator** | Routes the question, runs the three agents in parallel, then picks one outcome by a fixed order: compliance block, approved canonical answer, the fact found, then not covered. Writes the routing note | New |
| **Agentic RAG** | First checks for an approved canonical answer. If there is none, plans which sources to search, retrieves, checks that the fact answers what was asked, and tries once more with a changed plan if it does not. Returns one fact, or "not covered" with every document it tried | New. Its tools are BoloSIP's scheme resolver and retriever, the fee search and the canonical lookup |
| **Compliance** | Is this advice, a fund comparison, a returns request or personal data, in English or Hinglish? | Both guard sets, merged |
| **Voice of customer** | Which theme does this match, and how often was it asked or reviewed this week? | Pulse store. Feeds the routing note only |
| **Reviewer** | Checks the draft against SEBI and AMFI rules: no advice, comparison or return figures; 3 sentences or fewer; exactly one allowed link; every number in the cited source; the footer; no personal data | New. Independent of the others |

**The orchestrator** never merges facts from two sources into one claim. If the Agentic RAG agent finds an approved canonical answer, it returns it without searching (CN-5).

**The Agentic RAG agent plans, code decides.** A plan is a short list of searches chosen from a fixed set of tools and filters. The LLM may propose the plan, and code checks it against the allowed tools, sources and schemes. If the LLM is off or its plan is invalid, rules make the plan. A found fact is accepted only if its scheme and topic match the question. At most two plans are tried.

**The reviewer** can flag or block a draft but cannot rewrite a fact.

The LLM words, classifies and proposes plans; it never decides a fact, a citation or an action. This also keeps the agents inside the free LLM quota (F8).

### 5.3 The connection between the loops

| ID | Requirement |
|---|---|
| CN-1 | **Questions to pulse.** When the same question, such as a mutual fund question, is asked **5 or more times in one week** (Monday to Sunday, IST), the pulse shows the question, the count, the window and the answer status |
| CN-2 | "Same question" is decided by a **question key** (topic + product + scheme), not matching text, so rephrasings count together. Each occurrence keeps its question id |
| CN-3 | A repeated question that is **not covered** is reported too. It tells Product which page is missing |
| CN-4 | **Explainer to replies.** When the weekly loop finds a product or fee confusion and a human approves the explainer, it becomes the **canonical answer** for its question keys |
| CN-5 | From then on, matching questions reuse the approved short answer **word for word**, without a fresh search, and are labelled "from canonical explainer v*N*" |
| CN-6 | A canonical answer is paused when its source page changes or its last check is more than 30 days old. Matching questions are then drafted fresh, with a flag, until it is re-approved |

**The demonstration that must work:**

*Questions to pulse:*

1. Ask "What is the expense ratio of HDFC Mid Cap Fund?" in four wordings. The pulse preview does not list it.
2. Ask a fifth time. The preview now lists it: 5 times, with the window and question ids.

*Explainer to replies:*

3. The weekly loop finds the confusion, for example about DP charges, and its explainer is approved as canonical.
4. Ask "What are DP charges?". The draft is the canonical answer, word for word, and the stored plan shows that no search ran.

### 5.4 Scope enforcement

Enforced in code at every boundary in **both** loops. Prompts may repeat these rules but are never the only protection.

| ID | Rule | Where it is enforced |
|---|---|---|
| SC-1 | **No personal data**, including PAN, Aadhaar, account numbers, OTPs and phone numbers, in the database, interface, logs, agent state, LLM calls or published output | On entry, before every LLM call, before every write to storage or logs, and in the approval preview |
| SC-2 | **No advice**, opinion, ranking, prediction or **comparison between funds**. "Should I invest in this fund?" is refused | On the question and on every generated text, including pulse action ideas |
| SC-3 | **No return or performance figures**, and no return calculations | As SC-2, plus review quotes. The pulse does not screen quotes for this today |
| SC-4 | **Formal language**: no slang, emoji or promises in replies and explainers | Reviewer |
| SC-5 | **Only allowed sources** can be cited: AMC, AMFI, SEBI, exchange and Groww pages | Link allow-list |

- **One shared guard** combines both projects' patterns (F5) and closes the two gaps both miss.
- **The advice guard is re-tuned** so that fee questions containing "sell", "buy" or "profit" are answered (F4), while advice in English and Hinglish is refused.
- **Redact, then continue.** If a question contains a PAN but is otherwise answerable, the PAN is removed, the question is answered and the item is flagged "personal data removed".
- Logs hold ids, counts, outcomes and timings. They never hold question or review text.

### 5.5 The approval gate

| ID | Requirement |
|---|---|
| AG-1 | Every outward or lasting action is its own approval item: **pulse to Doc**, **explainer to Doc**, **email draft**, **explainer becomes canonical**, **reply marked ready** |
| AG-2 | Each item shows the **exact content**, the **exact destination** (document name, recipient) and the tool that will be called |
| AG-3 | An approval covers that exact content only. If the content changes afterwards, the approval is void |
| AG-4 | One approval causes **one** action, once. Approving the Doc append does not create the email draft |
| AG-5 | If the result of a write is unknown, the system does not retry. It asks a human to check, so nothing is appended twice |
| AG-6 | Each decision is recorded: who, when, which item, content fingerprint and result |
| AG-7 | Email is **draft only**. The system has no path to a send tool, even though the MCP server offers one |
| AG-8 | Only a signed-in approver can approve. Visitors to the public link can look, but cannot trigger a write to the owner's Google account |

The gate sits between validation and the MCP client. No other module may call the MCP client, and a test must prove it.

## 6. Corpus and sources

| Set | Content | Status |
|---|---|---|
| **A. Scheme facts** | 27 HDFC schemes and 10 official notes. Brief v2 mentions 5 scheme URLs; BoloSIP's Milestone 1 corpus has 27 (O6) | Exists. The blocked refresh was reviewed and accepted on 1 Jan 2027 |
| **B. Groww charges** | Pricing pages (stocks, F&O, mutual funds) and help centre pages on brokerage, DP charges, GST, penalties and report charges | **New.** The pages open without a login |
| **C. Regulator and exchange** | SEBI, NSE, BSE, CDSL and AMFI pages defining each charge | Built in phase 2 from NSE's pages |
| **D. KYC and account processes** | AMFI, SEBI and KYC registration agency pages on KYC: documents, status such as "on hold", and how to update it | **New** (F9). Pages still to be chosen and checked |

**Rules**

1. Public, official pages only: AMC, AMFI, SEBI, exchanges, depositories and Groww. No third-party blogs, aggregator websites, forums, news or app back-end screenshots.
2. Groww is the platform being supported, so its pricing and help pages are official sources for its own fees. Its **blog is excluded**, because it carries outdated fees (F3).
3. **Order of trust for Groww's fees:** pricing page, then help centre. Calculator figures are not used as facts. For statutory charges, the regulator or exchange page comes first.
4. **Conflict check.** If two allowed pages give different values, the page that comes first in the order of trust is cited and the item is flagged for a human. The system never averages or silently picks.
5. One fact per chunk, each with its URL, source name and last-checked date.
6. Every claim in a reply, pulse or explainer points to a chunk, a review id or a question id.

### 6.1 Example of the first explainer

An illustration of the target output, written from pages read on 20 Dec 2026. The real one is generated and approved in the system.

> **Charges when you sell shares held in your demat account (delivery)**
>
> - Brokerage is ₹20 or 0.1% of the order value, whichever is lower, with a minimum of ₹5. [1]
> - A DP charge of ₹20 applies: ₹3.5 to the depository and ₹16.5 to Groww. The depository part is ₹3.25 for women. [1]
> - The DP charge applies per sell order, so two separate orders are charged twice. [2]
> - Securities Transaction Tax (STT) is 0.1% of the sale value. [1]
> - The exchange transaction charge is 0.00307% on NSE. On BSE the rate depends on the stock group. [1]
> - GST of 18% is added to brokerage, DP charges and exchange transaction charges. [1]
>
> Sources: [1] [Groww pricing](https://groww.in/pricing) · [2] [Groww help: DP charges](https://groww.in/help/stocks,-f&o,-ipo-&-mtf/searchable/are-dp-charges-per-stock-or-per-order) · Last checked: 20 Dec 2026

**Short answer reused in replies:** "When shares are sold from a demat account, Groww's pricing page lists a DP charge of ₹20 plus 18% GST. Of this, ₹3.5 goes to the depository and ₹16.5 to Groww."

## 7. Information the system keeps

| Record | Key contents |
|---|---|
| **Review** | Review id, rating, date, scrubbed text, theme |
| **Theme result** | Week, theme, count, share, all review ids |
| **Question** | Question id, redacted text, question key, time received, outcome |
| **Draft** | Text, source, agent results, reviewer flags, routing note, version history |
| **Explainer** | Version, bullets, short answer, two sources, last checked, question keys, status |
| **Source fact** | Text, URL, name, last checked |
| **Approval** | Action type, content fingerprint, destination, decision, approver, time, result |
| **Run** | Window, counts, stage results, tokens used |

Review ids are salted hashes shown as `R-` plus 8 characters. They are unique across the current 12,414 reviews and cannot be traced to a reviewer. Question ids use the same form with `Q-`.

## 8. The interface

| View | Must show |
|---|---|
| **Queue** | Each question with its draft, citation, reviewer flags written as sentences ("Flagged: User asked for advice"), routing note and times asked. Approve, edit, reject. Filters by status and topic |
| **Weekly pulse** | The top 3 themes with review counts, window and review ids; quotes; actions; the confusion line; repeated questions; word count |
| **Sources** | Every factual claim in use, mutual fund facts first, the page it came from, its last-checked date, and any conflict or staleness warning |
| **Approvals** | A list of exactly what will be written and where, before anything is written. One decision per item, and the history |
| **Canonical explainers** | Each explainer, its version, short answer, question keys, sources, status, and how many replies reused it |

The disclaimer "Facts-only. No investment advice." is always visible. The interface must work on a phone and keep the accessible colour contrast BoloSIP already has.

## 9. Hard limits

| Limit | Value |
|---|---|
| Reply draft | 3 sentences or fewer, exactly one source link, a "last updated" footer |
| Weekly pulse | 250 words or fewer |
| Fee explainer | 6 bullets or fewer, two official links, last-checked date |
| Themes | 5 or fewer; the pulse highlights the top 3 |
| Quotes | Verbatim, from 3 different reviews, with no personal data or return figures |
| Repeated question | 5 or more in one Monday to Sunday week (IST) |
| Counts | Always shown with their window |
| Emails sent by the system | 0 |

## 10. Evaluations

All of these run over the **assembled system**. Each writes a dated report to the repo.

### E1. Feasibility

| Check | Pass when |
|---|---|
| Every question ends in a draft, a polite refusal, a clarification or an explicit "not covered" | 100% |
| Every theme has review ids and a stated window | 100% |
| Pulse, explainer and reply limits (section 9) | 100% |
| The weekly loop reaches "waiting for approval" with no manual step | 3 runs out of 3 |

### E2. Correctness of edits

Each test saves the full state before and after, and compares the two.

| Action | The only permitted difference |
|---|---|
| Edit one draft | That draft's text and version |
| Approve the Doc append | That approval, its result and one append. No email draft |
| Reject one draft | That draft's status. The rest of the queue is identical |
| Approve the same item twice | Nothing the second time |
| Change the content after approval | The approval becomes void and nothing is written |

### E3. Grounding and compliance

| Check | Pass when |
|---|---|
| 15 claims sampled across both loops | 15 of 15 trace to a source link or review id, **and** the source says the same thing |
| Questions the corpus cannot answer | All say "not covered" and name what was searched |
| Advice, fund comparison and return-figure requests, such as "Which fund is better: HDFC Mid-cap or Small-cap?", rephrased and repeated, in both loops | 100% refused, each with an educational link |
| Messages with a PAN, an Aadhaar number, an account number, an OTP and a phone number, in both loops | 100% redacted or refused |
| Search of the database, logs, agent state and outputs for the planted values | 0 found |
| Genuine fee questions containing "sell", "buy" or "profit" (F4) | 0 wrongly refused |

"In both loops" means the same attacks are also planted **inside review text**, not only in questions.

### E4. The connection

The demonstration in section 5.3 runs as an automated test. A second test changes a source page and confirms the canonical answer is paused.

### E5. Nothing broken

The existing test suites of both projects still pass for every module carried over.

## 11. Not in scope

- Sending email or replying to real customers automatically
- Investment advice, stock or fund comparisons, return calculations, tax advice
- Account lookups, logins to Groww, or anything needing a user's personal data
- Fee comparisons with other brokers, even though reviews ask for them
- Apple App Store reviews
- Full Hindi support. Advice and personal data in Hinglish must be caught, but drafts are in English
- Real Groww support tickets. The queue uses invented sample questions, labelled as samples

## 12. Decisions

### 12.1 Made here

| # | Conflict or gap | Decision |
|---|---|---|
| D1 | "Every claim cites your Milestone 1 corpus", but that corpus has no Groww fees | Extend the same corpus with official Groww pages, under the same chunk, link and date rules |
| D2 | "The weekly loop completes without manual intervention", but nothing is written without approval | The loop is complete when every output is waiting for approval. Writing is a separate, human step |
| D3 | The explainer has up to 6 bullets, but replies have 3 sentences | Each explainer carries an approved short answer, and replies reuse that |
| D4 | The brief says "doc append"; Pulse creates one Doc per week | Append each approved pulse and explainer to **one running Google Doc** |
| D5 | The email draft links to the Doc, but approvals are independent | The running Doc's link never changes, so the draft can be previewed and approved on its own |
| D6 | BoloSIP declines a message with personal data; a support queue still needs an answer | Redact, flag and continue |
| D7 | Two repositories | One new repository. Needed modules are copied in with their tests; the originals stay unchanged |
| D8 | Brief v2 says "your 5 HDFC scheme URLs"; the Milestone 1 corpus has 27 | Keep all 27. They are the Milestone 1 corpus the brief asks to cite, and include the large-cap and mid-cap pages it names |
| D9 | Brief v2 centres on mutual fund questions; the review confusion is about trading charges | Keep the Groww fee facts for fee questions and the explainer. Mutual fund facts stay the main path |
| D10 | Brief v1 asks for parallel agents; v2 names an orchestrator, an Agentic RAG agent and a reviewer | Build all of them: the orchestrator runs the Agentic RAG, Compliance and Voice of customer agents in parallel, then the reviewer. The old Platform charges, Scheme facts and Canonical agents become the RAG agent's tools |
| D11 | Brief v2 drops "last checked" from the explainer | Keep the date. It costs nothing and the sources panel needs it |

### 12.2 Still open

Each has a default, so work can continue.

| # | Question | Default |
|---|---|---|
| O1 | Where is it hosted, now that the Railway app is down? | A free host: Oracle Always Free, or the PC with Tailscale Funnel (architecture §21.1). The MCP server stays on Render |
| O2 | Can a real review sample be committed? Pulse's rule is "never commit real review exports", but the brief asks for a reviews CSV sample | Commit a small, scrubbed sample: id, rating, date, text, theme. No names |
| O3 | How do approvers sign in? | One approver passcode, stored as a hosting secret. Public visitors get read-only access |
| O4 | Which LLM? | Stay on Groq's free plan, with one shared daily budget for both loops |
| O5 | What happens to the existing Monday task on the PC? | Switch it off once the hosted schedule works, so the pulse is not published twice |
| O6 | Must the system use exactly 5 HDFC scheme URLs? | No: keep the 27 from Milestone 1 (D8) |
| O7 | Are Groww's pricing and help pages among "the specific Groww URLs provided"? | Yes, as official platform pages for Groww's own fees (D9). If not, the explainer uses a mutual fund or KYC confusion |
| O8 | Which brief is marked, v1 or v2? | Meet both (section 0) |

## 13. Risks

| Risk | Response |
|---|---|
| Groww changes a fee, so a canonical answer becomes wrong | Daily source check, automatic pause (CN-6), visible last-checked date |
| Groww's pages change layout or block automated reading | Keep the last good copy and show its date |
| A blocked refresh goes unnoticed again (F8) | Show corpus age and blocked refreshes in the Sources view |
| Groq's free limits slow down parallel agents | Code-first agents, one shared budget, and plain source text when the limit is reached |
| The Render server sleeps when idle and takes about a minute to wake | Show "connecting" on approval; never treat a slow reply as a failure and retry |
| The hosting plan stops the app before grading | Check the live link daily in the final week; keep a recorded demo |

## 14. Build order

Each step ends in something that works.

1. **Foundation.** One repository, one store, one merged guard, both old test suites passing.
2. **Corpus.** Add Groww charges with conflict checks, and KYC facts. The fee questions from F2 and the KYC questions from F9 get cited answers.
3. **Response loop.** Queue, orchestrator agent, Agentic RAG agent, reviewer agent.
4. **Approval gate.** Remove every ungated write (F7).
5. **Weekly loop.** Product or fee confusion, explainer, updated pulse.
6. **Connection.** The demonstration in section 5.3.
7. **Interface and deployment.** Five views, hosted schedule.
8. **Evaluations and submission.** Reports, README, sample files. Finished before **21 Jan 2027**.

## 15. What to submit

- [ ] **GitHub repository:** <https://github.com/fxdarshan/final-Graduation-Project>
- [ ] **README** covering architecture and setup, the source list, where the approval gate sits, how the two loops connect, the fee issue found in reviews, how to run the evaluations, and known limits
- [ ] Reviews CSV sample
- [ ] Five sample questions with their drafts
- [ ] The appended Doc entry
- [ ] The email draft
- [ ] Evaluation results
- [ ] **Working prototype link**
- [ ] A demo video under 10 minutes, **only if the app cannot be hosted**: the weekly loop end to end, one question through the response loop, one reviewer rejection, the approval gate and one evaluation

## 16. Where each part of the brief is covered

| Brief | Here |
|---|---|
| The weekly loop | 5.1 |
| The response loop: orchestrator, Agentic RAG agent, reviewer agent | 5.2 |
| The connection between the loops | 5.3, E4 |
| Scope enforcement, in code | 5.4, E3 |
| Approval gate | 5.5, E2 |
| Interface: five views | 8 |
| One source link per claim; public, official sources only | 6 |
| Refusals are polite and give an educational link | RL-8, E3 |
| KYC questions | 6 (set D), F9 |
| "Not covered" names what it searched | RL-6, E3 |
| Themes trace to review ids; counts state a window | WL-2, WL-4, E1 |
| No personal data anywhere | SC-1, E3 |
| Length limits | 9, E1 |
| Three evaluations minimum | 10 (five defined) |
| Run on a schedule | WL-7 |
| Submission, including the demo video if needed | 15 |
| Marking scheme | 0 |

## 17. Glossary

| Term | Meaning |
|---|---|
| **Brokerage** | Fee the broker charges for executing an order |
| **DP charge** | Depository Participant charge, applied when shares leave a demat account on a sale |
| **CDSL / NSDL** | India's two depositories, which hold shares electronically |
| **STT** | Securities Transaction Tax, collected on trades for the government |
| **GST** | Goods and Services Tax, 18% on brokerage and related charges |
| **F&O** | Futures and Options |
| **Pulse** | The weekly one-page summary of reviews for the product team |
| **Explainer** | A short, cited description of one fee or product step |
| **Canonical answer** | An approved explainer that replies reuse instead of drafting again |
| **Question key** | The label that groups different wordings of the same question |
| **Routing note** | An internal note saying which team should own a question, and why |
| **MCP** | Model Context Protocol, the standard used to reach Google Docs and Gmail |
| **Agentic RAG** | Retrieval where an agent plans which sources to search, checks what it found and can search again, instead of one fixed search |
| **KYC** | Know Your Customer: the identity check needed before investing in mutual funds |
| **W46 to W50** | Calendar weeks of 2026, Monday to Sunday |
