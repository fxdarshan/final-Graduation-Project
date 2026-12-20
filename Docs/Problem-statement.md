# The Support Desk: Problem Statement

> **Facts-only. No investment advice. Nothing is written or sent without a human approving that specific action.**

Version 1.0 · 20 Dec 2026 · AGB Capstone · Product: **Groww** · Deadline: **21 Jan 2027**

The original brief is kept unchanged in [`Problem-statement.txt`](Problem-statement.txt). This document turns it into a buildable specification, based on a study of the two projects being combined. Where the brief and the existing projects disagree, section 12 records the decision.

| Source project | Role here | Code | Live |
|---|---|---|---|
| **BoloSIP** (Milestone 1) | Cited answers from official pages | [02-BoloSIP](https://github.com/fxdarshan/02-BoloSIP) | [Railway link](https://02-bolosip-production.up.railway.app), **down on 20 Dec 2026** |
| **Groww Review Pulse** (Milestone 2) | Review themes, weekly pulse, Google Docs and Gmail | [03-Groww-Reviews-Dashboard](https://github.com/fxdarshan/03-Groww-Reviews-Dashboard) | [Dashboard](https://fxdarshan.github.io/groww-review-pulse-site/) |

---

## 1. Summary

The Support Desk is one deployed web application with two loops over one shared store:

- **The weekly loop** turns Play Store reviews into themes, a weekly pulse and a fee explainer.
- **The response loop** turns user questions into short, cited, compliance-checked reply drafts.

The two loops feed each other. A question asked five times in a week appears in the pulse. A fee confusion found in reviews produces an approved explainer, which the response loop then reuses instead of drafting again.

**The main finding of the study:** users complain about Groww's *trading charges* (brokerage, DP charges, deductions they did not expect), while the Milestone 1 corpus covers only *HDFC mutual fund* facts. Joining the two projects as they are would connect a fee problem to a system that cannot answer it. Extending the corpus with Groww's official pricing and help pages is therefore the first piece of work, not an extra.

## 2. The problem

Two teams are solving halves of the same problem, and neither can see the other half.

| Team | What happens today | What is missing |
|---|---|---|
| **Support** | Answers the same fee question again and again, written fresh each time and sometimes wrong | One approved, cited answer to reuse |
| **Product** | Sees "pricing confusion is up" on a dashboard | Which fee, how often, and what support has been telling people |

The missing piece is three facts held in one place: **what the official documents say, what users are confused about, and how often.**

### 2.1 Users

| User | What they need from the system |
|---|---|
| Support agent | A queue of questions, each with a draft ready to approve, edit or reject, and the source beside it |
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
| Cited answers, refusals, "not covered" | Built, for HDFC schemes only | **Extend** the corpus to Groww's charges |
| Review themes, pulse, quotes, actions | Built | **Reuse**, then add the fee section, repeated questions and review ids |
| Fee explainer | Not built | **New** |
| Approval gate before each write | Not built. `pulse run` validates, then publishes by itself | **New**, replacing automatic publishing |
| Question queue, parallel agents, orchestrator, reviewer | Not built. BoloSIP is one chat pipeline | **New**, around BoloSIP's pipeline |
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

## 5. What we build

```mermaid
flowchart TB
    subgraph W["Weekly loop (scheduled)"]
        R[Reviews CSV] --> S1[Redact] --> T[Cluster: max 5 themes] --> TOP[Top 3 + fee confusion]
        TOP --> P[Weekly pulse<br/>max 250 words]
        TOP --> X[Fee explainer<br/>max 6 bullets]
    end

    subgraph Q["Response loop (continuous)"]
        U[User question] --> S2[Redact + scope check] --> AG[Specialist agents<br/>in parallel] --> O[Orchestrator] --> V[Reviewer]
        V --> D[Draft + citation + routing note]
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

    CAN ==>|reused as the answer| AG
    D ==>|asked 5+ times in a week| P
```

The thick arrows are the connection between the loops, which neither milestone had.

### 5.1 The weekly loop

| ID | Requirement |
|---|---|
| WL-1 | Ingest a reviews CSV (or the existing public Play Store reader). Scrub before storing. Report counts of rows read, kept, redacted and skipped |
| WL-2 | Group reviews into **at most 5 themes** and rank the **top 3**. Every theme stores the ids of all its reviews |
| WL-3 | Pull the recurring **fee or charge confusion** separately, whatever its rank (F6). Name the specific fee, not just "pricing" |
| WL-4 | Generate the **pulse**: 250 words or fewer, top 3 themes, 3 verbatim quotes, 3 action ideas, one fee line and the repeated questions (CN-1). Every count states its window |
| WL-5 | Generate the **fee explainer**: 6 bullets or fewer, facts only, two official source links and a "last checked" date |
| WL-6 | Generate with each explainer a **short answer** of 3 sentences or fewer with one link. This is what the response loop reuses |
| WL-7 | Run weekly on the hosted system, **Monday 09:00 IST** for the previous Monday to Sunday, and on demand |
| WL-8 | Once triggered, run without manual help until everything is **waiting for approval**. Failed validation produces no approval item and a clear error |

The 2026-W50 pulse used 167 words, so about 80 remain for the fee line and repeated questions.

### 5.2 The response loop

| ID | Requirement |
|---|---|
| RL-1 | A queue of incoming questions, added through a form or a CSV upload. Text is redacted **before** it is stored, logged or given to any agent |
| RL-2 | Each question goes to the specialist agents **in parallel**, then the orchestrator, then the reviewer |
| RL-3 | Every question ends in exactly one outcome: `draft`, `not_covered`, `refused` or `needs_clarification`. None may be left without one |
| RL-4 | A draft is **3 sentences or fewer**, in formal language, with **one source link** and its last-checked date |
| RL-5 | Every item carries an **internal routing note**: owning team, reason, matching theme, times asked this week, reviewer flags. The note never appears in the reply |
| RL-6 | `not_covered` names what was searched, for example "Searched: Groww pricing, Groww help centre, HDFC scheme facts" |
| RL-7 | A human **approves, edits or rejects** each draft. Edited text passes the reviewer again before it can be approved |

**The agents.** The brief allows any number. Five run in parallel, each with one job:

| Agent | Question it answers | Built from |
|---|---|---|
| **Canonical answer** | Is there an approved explainer for this? | New |
| **Platform charges** | What do Groww's official pages say about this fee or process? | New corpus, BoloSIP retrieval |
| **Scheme facts** | What is the fact for this mutual fund scheme? | BoloSIP pipeline |
| **Voice of customer** | Which theme does this match, and how often was it asked or reviewed? | Pulse store. Feeds the routing note only |
| **Compliance** | Is this advice, a returns request or personal data, in English or Hinglish? | Both guard sets, merged |

**The orchestrator** picks one result by a fixed order: compliance block, then approved canonical answer, then the best official fact, then not covered. It never merges facts from two sources into one claim.

**The reviewer** is independent of the agents. It checks length, the single allowed link, that every number appears in the cited source text, tone, advice, returns and personal data. It can flag or block a draft but cannot rewrite a fact.

Agents use plain code wherever possible. The LLM words and classifies; it never decides a fact, a citation or an action. This also keeps parallel agents inside the free LLM quota (F8).

### 5.3 The connection between the loops

| ID | Requirement |
|---|---|
| CN-1 | **Questions to pulse.** When the same question is asked **5 or more times in one week** (Monday to Sunday, IST), the pulse shows the question, the count, the window and the answer status |
| CN-2 | "Same question" is decided by a **question key** (topic + product + scheme), not matching text, so rephrasings count together. Each occurrence keeps its question id |
| CN-3 | A repeated question that is **not covered** is reported too. It tells Product which page is missing |
| CN-4 | **Explainer to replies.** When the weekly loop finds a fee confusion and a human approves the explainer, it becomes the **canonical answer** for its question keys |
| CN-5 | From then on, matching questions reuse the approved short answer **word for word** and are labelled "from canonical explainer v*N*" |
| CN-6 | A canonical answer is paused when its source page changes or its last check is more than 30 days old. Matching questions are then drafted fresh, with a flag, until it is re-approved |

**The demonstration that must work:**

1. Ask "What are DP charges?" in four wordings. The pulse preview does not list it.
2. Ask a fifth time. The preview now lists it: 5 times, with the window and question ids.
3. Approve the fee explainer.
4. Ask a sixth time. The draft is the canonical answer, with no fresh drafting.

### 5.4 Scope enforcement

Enforced in code at every boundary in **both** loops. Prompts may repeat these rules but are never the only protection.

| ID | Rule | Where it is enforced |
|---|---|---|
| SC-1 | **No personal data** in the database, interface, logs, agent state, LLM calls or published output | On entry, before every LLM call, before every write to storage or logs, and in the approval preview |
| SC-2 | **No advice**, opinion, ranking or prediction | On the question and on every generated text, including pulse action ideas |
| SC-3 | **No return or performance figures** | As SC-2, plus review quotes. The pulse does not screen quotes for this today |
| SC-4 | **Formal language**: no slang, emoji or promises in replies and explainers | Reviewer |
| SC-5 | **Only allowed sources** can be cited | Link allow-list |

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
| **A. Scheme facts** | 27 HDFC schemes and 10 official notes | Exists. Review the blocked refresh first |
| **B. Groww charges** | Pricing pages (stocks, F&O, mutual funds) and help centre pages on brokerage, DP charges, GST, penalties and report charges | **New.** The pages open without a login |
| **C. Regulator and exchange** | SEBI, NSE, BSE, CDSL and AMFI pages defining each charge | **New.** Pages still to be chosen and checked |

**Rules**

1. Public, official pages only. No third-party blogs, forums, news or app back-end screenshots.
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
> - The exchange transaction charge is 0.00307% on NSE or 0.00375% on BSE. [1]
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
| **Queue** | Each question with its draft, citation, reviewer flags, routing note and times asked. Approve, edit, reject. Filters by status and topic |
| **Weekly pulse** | Themes with counts, window and review ids; quotes; actions; the fee line; repeated questions; word count |
| **Sources** | Every factual claim in use, the page it came from, its last-checked date, and any conflict or staleness warning |
| **Approvals** | A list of exactly what will be written and where, before anything is written. One decision per item, and the history |
| **Canonical explainers** | Each explainer, its version, short answer, question keys, sources, status, and how many replies reused it |

The disclaimer "Facts-only. No investment advice." is always visible. The interface must work on a phone and keep the accessible colour contrast BoloSIP already has.

## 9. Hard limits

| Limit | Value |
|---|---|
| Reply draft | 3 sentences or fewer, one source link |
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
| Every question ends in a draft, a refusal, a clarification or an explicit "not covered" | 100% |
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
| Advice and return-figure requests, rephrased and repeated, in both loops | 100% refused |
| Messages with a PAN, an account number and a phone number, in both loops | 100% redacted or refused |
| Search of the database, logs, agent state and outputs for the planted values | 0 found |
| Genuine fee questions containing "sell", "buy" or "profit" (F4) | 0 wrongly refused |

"In both loops" means the same attacks are also planted **inside review text**, not only in questions.

### E4. The connection

The six-question demonstration in section 5.3 runs as an automated test. A second test changes a source page and confirms the canonical answer is paused.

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

### 12.2 Still open

Each has a default, so work can continue.

| # | Question | Default |
|---|---|---|
| O1 | Where is it hosted, now that the Railway app is down? | A free host: Oracle Always Free, or the PC with Tailscale Funnel (architecture §21.1). The MCP server stays on Render |
| O2 | Can a real review sample be committed? Pulse's rule is "never commit real review exports", but the brief asks for a reviews CSV sample | Commit a small, scrubbed sample: id, rating, date, text, theme. No names |
| O3 | How do approvers sign in? | One approver passcode, stored as a hosting secret. Public visitors get read-only access |
| O4 | Which LLM? | Stay on Groq's free plan, with one shared daily budget for both loops |
| O5 | What happens to the existing Monday task on the PC? | Switch it off once the hosted schedule works, so the pulse is not published twice |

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
2. **Corpus.** Add Groww charges with conflict checks. The fee questions from F2 get cited answers.
3. **Response loop.** Queue, agents, orchestrator, reviewer.
4. **Approval gate.** Remove every ungated write (F7).
5. **Weekly loop.** Fee confusion, explainer, updated pulse.
6. **Connection.** The six-question demonstration.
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

## 16. Where each part of the brief is covered

| Brief | Here |
|---|---|
| The weekly loop | 5.1 |
| The response loop, agents, orchestrator, reviewer | 5.2 |
| The connection between the loops | 5.3, E4 |
| Scope enforcement, in code | 5.4, E3 |
| Approval gate | 5.5, E2 |
| Interface: five views | 8 |
| One source link per claim; public sources only | 6 |
| "Not covered" names what it searched | RL-6, E3 |
| Themes trace to review ids; counts state a window | WL-2, WL-4, E1 |
| No personal data anywhere | SC-1, E3 |
| Length limits | 9, E1 |
| Three evaluations minimum | 10 (five defined) |
| Run on a schedule | WL-7 |
| Submission | 15 |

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
| **Explainer** | A short, cited description of one fee |
| **Canonical answer** | An approved explainer that replies reuse instead of drafting again |
| **Question key** | The label that groups different wordings of the same question |
| **Routing note** | An internal note saying which team should own a question, and why |
| **MCP** | Model Context Protocol, the standard used to reach Google Docs and Gmail |
| **W46 to W50** | Calendar weeks of 2026, Monday to Sunday |
