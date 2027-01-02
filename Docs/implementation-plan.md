# The Support Desk: Implementation Plan

> **Facts-only. No investment advice. Nothing is written or sent without a human approving that specific action.**

Version 1.2 · 1 Jan 2027 · Builds [architecture.md](architecture.md) v1.2 to meet [Problem-statement.md](Problem-statement.md) v2.0, which covers both versions of the brief, and handles the cases in [edge-case.md](edge-case.md) · **Submission deadline: Thursday 21 Jan 2027**

This plan says what to build, in what order, and how to know each phase is finished. **Version 1.2** adds the work brief v2 asks for: KYC facts (P2.9), a guard fix for fund process questions (P2.10), and the Agentic RAG agent in phase 3. Changes are marked **v2**. Requirement ids (`WL-3`) come from the problem statement. Assumption ids (`V1`) and section numbers (§) come from the architecture.

## Contents

1. [Plan at a glance](#1-plan-at-a-glance)
2. [Working rules](#2-working-rules)
3. [What only Darshan can do](#3-what-only-darshan-can-do)
4. [Phase 0: Trials and setup](#phase-0-trials-and-setup)
5. [Phase 1: Foundation](#phase-1-foundation)
6. [Phase 2: Corpus](#phase-2-corpus)
7. [Phase 3: Response loop](#phase-3-response-loop)
8. [Phase 4: Approval gate](#phase-4-approval-gate)
9. [Phase 5: Weekly loop](#phase-5-weekly-loop)
10. [Phase 6: Connection](#phase-6-connection)
11. [Phase 7: Interface](#phase-7-interface)
12. [Phase 8: Go live](#phase-8-go-live)
13. [Phase 9: Evaluate and submit](#phase-9-evaluate-and-submit)
14. [If time runs short](#14-if-time-runs-short)
15. [Risks to the schedule](#15-risks-to-the-schedule)
16. [Requirement tracker](#16-requirement-tracker)

---

## 1. Plan at a glance

```mermaid
flowchart LR
    P0[0. Trials<br/>and setup] --> P1[1. Foundation]
    P1 --> P2[2. Corpus]
    P1 --> P4[4. Approval gate]
    P1 --> P5[5. Weekly loop]
    P2 --> P3[3. Response loop]
    P2 --> P5
    P3 --> P6[6. Connection]
    P5 --> P6
    P4 --> P6
    P6 --> P7[7. Interface]
    P7 --> P8[8. Go live]
    P8 --> P9[9. Evaluate<br/>and submit]
```

| Phase | Delivers | Target date | Status |
|---|---|---|---|
| **0. Trials and setup** | Assumptions tested, empty app running online | Tue 22 Dec | **In progress** |
| **1. Foundation** | One repo, one database, one guard | Sat 26 Dec | **Built, in review** |
| **2. Corpus** | Groww fee and KYC questions get cited facts | Tue 29 Dec | **Fee facts built. D4 done; waits for D5** ([review sheet](fact-review.md)). KYC facts (**v2**) built, wait for D5 |
| **3. Response loop** | Questions become reviewed drafts, through the orchestrator, Agentic RAG and reviewer agents | Sat 2 Jan | **Built, in review.** Still open: key matching by similarity and its limits (needs the model), Compliance's LLM second opinion |
| **4. Approval gate** | Nothing is written without approval | Mon 4 Jan | **Built, in review.** Waits for one real append to the scratch Doc, approved by Darshan |
| **5. Weekly loop** | Reviews become a pulse and an explainer | Thu 7 Jan | **Built, in review.** Still open: a run with the live model (needs `GROQ_API_KEY`) |
| **6. Connection** | Each loop feeds the other | Fri 8 Jan | Not started |
| **7. Interface** | The five views | Sat 9 Jan | Not started |
| **8. Go live** | Hosted, scheduled, writing to the real Doc | Sun 10 Jan | Not started |
| **9. Evaluate and submit** | Evidence, README, submission | Tue 19 Jan | Not started |
| *Buffer* | Fixes only | 20 to 21 Jan | |

Target dates are worked back from the deadline. They are not measured estimates. Phases 4 and 5 do not depend on phase 3, so their order can change if one is held up.

### 1.1 Why it must be live by 10 January

The weekly loop reports on the previous Monday to Sunday, so it needs real Mondays to prove the schedule. Going live on 10 January gives **two** before the deadline.

| Monday, 09:00 IST | Reports on | Run by |
|---|---|---|
| 21 Dec | 2026-W51 (14 to 20 Dec) | Old pipeline on the PC |
| 28 Dec | 2026-W52 | Old pipeline on the PC |
| 4 Jan | 2026-W53 (28 Dec to 3 Jan) | Old pipeline on the PC |
| **11 Jan** | **2027-W01** (4 to 10 Jan) | **New system, first scheduled run** |
| **18 Jan** | **2027-W02** (11 to 17 Jan) | **New system, the entry to submit** |

The year changes during the build. 2026 has a week 53, and it runs into January, so week labels, 4-week windows and week-on-week changes are tested across that boundary.

### 1.2 Decision points

| Gate | When | Decision |
|---|---|---|
| **G1. Mentor's answers** | Wed 23 Dec | No reply means going ahead with the defaults. Question 1 (extend the corpus) must be settled before phase 2 |
| **G2. Hosting** | Before phase 8 | Oracle Always Free, or your PC with Tailscale Funnel (architecture §21.1). Railway is dropped because it costs money |
| **G3. Live writing** | Phase 8 | Switch from `dry_run` to `live`, once the gate's tests pass |
| **G4. Feature freeze** | Fri 15 Jan | After this, only fixes, evaluation and documents |

## 2. Working rules

1. **A phase ends in something that works** and can be shown, not in code waiting for the next phase.
2. **A phase is finished only when its exit checklist passes**, along with the edge cases listed for that phase in [edge-case.md](edge-case.md#22-coverage-by-phase). Then update the status table above.
3. **Tests come with the code.** Each test is named after its requirement or edge case, such as `test_AG_04_double_approve_writes_once` or `test_GAT_03_timeout_after_write_is_not_retried`.
4. **Port first, change second.** Copy a module with its tests, see them pass, commit, and only then edit. If something breaks, it is clear which step did it.
5. **The main branch always works.** Build on a branch, merge when CI passes. From phase 8, every merge deploys.
6. **`dry_run` everywhere** until gate G3. No test may reach Google or Groq.
7. **Real reviews and secrets never enter git.** The only exception is the small redacted sample (P9.6).
8. If the design changes, update `architecture.md` in the same commit.

## 3. What only Darshan can do

These need your accounts or judgement. Late items here will block a phase.

| # | Task | Needed by |
|---|---|---|
| D1 | Forward the eight questions to Saksham and share any reply | Now, then G1 |
| D2 | Choose the free host. For Oracle: create the account yourself, with your own card | Before phase 8, ideally by 4 Jan |
| D3 | Keep the PC on and signed in for the Monday runs on 21 Dec, 28 Dec and 4 Jan | Each Monday |
| D4 | Review BoloSIP's blocked refresh: are the changed facts genuine? | Phase 2 |
| D5 | Check each curated Groww fee and KYC fact against its page, once ([review sheet](fact-review.md)) | Phase 2 |
| D6 | Create the running Google Doc by hand | Phase 4 |
| D7 | Enter all secrets in the hosting dashboard, including the existing `PULSE_SALT`. Never paste them in chat | Phase 8 |
| D8 | Approve real items on 11 and 18 Jan | Phases 8 and 9 |
| D9 | Confirm the 15 sampled claims against their sources | Phase 9 |
| D10 | Submit | 19 Jan |
| D11 | Ask Saksham which brief is marked, whether exactly 5 scheme URLs are required, and whether Groww's pricing pages count as "Groww URLs provided" (O6 to O8, **v2**) | Now |

---

## Phase 0: Trials and setup

**Goal:** find out early which assumptions are wrong, while changing course is cheap.
**Target:** Tue 22 Dec · **Depends on:** D2

| Task | Detail |
|---|---|
| **P0.1** Repo skeleton | Folders from architecture §5, `pyproject.toml` for Python 3.12 with `uv`, `.gitignore` (secrets, databases, review files, tool caches), `.env.example` |
| **P0.2** Automated checks | `tests.yml`: lint, format, tests, and a scan for secrets |
| **P0.3** Trial V1: hosting | Deploy a page with `/api/health`, the embedding model loaded and a volume attached. Record memory use. Also trial V7: which header carries the visitor's address, and whether a caller can forge it |
| **P0.4** Trial V2: reviews | From the host, read one page of public Play Store reviews. Store nothing |
| **P0.5** Trial V3: source pages | From GitHub Actions, fetch Groww's pricing pages and two help pages. Confirm known phrases are present |
| **P0.6** Trial V4: append | Append one test line to a scratch Google Doc through the MCP server, with Darshan's approval. Confirm it appears once |
| **P0.7** Trial V6: pull requests | Let a workflow open a test pull request, then close it |

V5, the retrieval thresholds, is tested in phase 2, because it needs the new facts.

**If a trial fails**

| Trial | Fallback |
|---|---|
| V1 | Another host with a persistent disk. Only §21 of the architecture changes |
| V2 | Upload a reviews CSV each week |
| V3 | Run the source check on the host or the PC |
| V4 | Sign in to Google again on the Render server |
| V6 | Keep opening an issue, with the differences pasted in |
| V7 | Slow down all sign-in tries instead of locking one address |

**Exit checklist**

- [ ] The empty app answers at a public address and keeps a file after a redeploy
- [ ] Memory use is recorded (done: 948 MB, see architecture §26.1) and fits the chosen plan (G2)
- [ ] Every trial has a written result, pass or fallback, in architecture §26
- [x] CI passes (22 tests, lint, secret scan and the container check)

---

## Phase 1: Foundation

**Goal:** both projects' working parts in one codebase, behind one guard and one database.
**Target:** Sat 26 Dec · **Covers:** SC-1, SC-2, SC-3 (guard), AG-1 (import rules)

### Tasks

| Task | Detail |
|---|---|
| **P1.1** Port, unchanged | From BoloSIP: guards, schemes, retriever, embedder, vector store, composer, formatter. From Pulse: scrubber, ingest, classify, rank, compose, LLM client, budget, publish. Copy their tests and see them pass |
| **P1.2** `SafeText` | The type, `redact()`, a safe printed form, and an error when created anywhere else (§7.1) |
| **P1.3** Personal data patterns | Clean a copy of the text first (GAP-16). Merge both sets. Add "acc 12345678" and digits written as words, in English and Hinglish. Exempt rupee amounts, ISINs and 1800 numbers. Allow our own links and references in output (GAP-15) |
| **P1.4** Advice and returns | The rule from §7.3. A tolerant input check and a strict output check. Hindi wordings, misspellings and urgent messages (GAP-17, GAP-24) |
| **P1.5** Database | All tables from §6.1, versioned migrations, WAL mode, a unique `action_id` in `executions`, one active explainer per topic, one pending action per subject, and the erase function (§6.4, GAP-18) |
| **P1.6** State snapshot | `snapshot()` and `diff()` over every table (§20.2). Built now because every later phase tests with it |
| **P1.7** LLM gateway | One entry point, one stored budget, weekly and response allowances, `None` on any failure |
| **P1.8** Log guard | Scans every log line and replaces anything that looks personal |
| **P1.9** Import rules | The test that reads each module's imports (§3.1) |

### Test data to build

| Set | Contents |
|---|---|
| Personal data | The 24 samples behind finding F5, then 40 or more new ones, including Hinglish |
| Fee questions that must pass | 30 or more containing "sell", "buy", "profit" or "should I pay" |
| Advice that must be refused | The 80 advice questions in BoloSIP's set of 121, plus 30 or more in Hinglish. The other 41 are look-alikes that must **not** be refused |
| Mixed | "Why are charges high, and should I sell?" must be refused |

Keep a fifth of each set aside, unseen while tuning, and run it once at the end of the phase.

**Exit checklist**

- [x] All ported tests pass: 134 of BoloSIP's and 386 of Pulse's. The real-model search tests run on GitHub, not on the PC
- [x] 24 of 24 original personal data samples are caught (22 is the best the two old filters manage together)
- [x] All four example questions from finding F4 behave correctly
- [x] On the held-back sets: every personal data sample caught (10 of 10), every advice request refused (10 of 10), no fee question refused (8 of 8)
- [x] Removing an import rule's protection makes a test fail (13 broken examples)
- [x] With the LLM switched off, the app still starts

**The held-back result is too kind.** The same author wrote the rules and the questions. Two fresh batches in new styles gave much lower results for advice: 13 of 28, then 16 of 25. Both are now part of the tests. Details are in [eval.md](eval.md#31-phase-1-results-20-dec-2026).

**To show:** paste a message containing a PAN. Show the database, the log and the screen, with no PAN in any of them.

---

## Phase 2: Corpus

**Goal:** Groww fee questions get a correct, cited fact.
**Target:** Tue 29 Dec · **Covers:** SC-5, RL-6 (search names) · **Depends on:** G1, D4, D5

### Tasks

| Task | Detail |
|---|---|
| **P2.1** Clear the blocked refresh | Review the changed stable facts in set A, 23 in the latest run, then accept or correct them. **Done 1 Jan 2027:** all 23 accepted ([review](fact-review.md)) |
| **P2.2** Extend the fact format | `set`, `product`, `fact_key`, `fact_value`, `authority`, `valid_from`, `fact_hash` (§8.1, GAP-14) |
| **P2.3** Set B: Groww charges | Curate the facts below. Each figure is checked together with its label (GAP-13) |
| **P2.4** Set C: regulators | Choose one official page each for STT, stamp duty, SEBI turnover charge, GST, DP charges and the contract note. Record which were checked. **Result:** one NSE page covers STT, stamp duty, SEBI charge and GST. No current official page was found for the contract note, so it is not covered |
| **P2.5** Conflict check | Same `fact_key`, different value. Add the brokerage calculator as *watch only* |
| **P2.6** Daily source check | Port the workflow. A blocked change opens a pull request showing old and new facts |
| **P2.7** Retrieval by set | Filter by set and product. Fees are found by name, so there is no threshold to measure (architecture §8.5) |
| **P2.9** Set D: KYC facts (**v2**) | **Done 1 Jan 2027:** 15 facts from AMFI's KYC page and SEBI's KYC FAQ, in `data/kyc.yaml`. Choose official pages from AMFI, SEBI and a KYC registration agency. Curate general facts: documents needed, what each KYC status means, how to update details. Check figures and labels as for set B. Record which pages were checked |
| **P2.10** Fund process questions pass the guard (**v2**) | **Done 1 Jan 2027:** 30 of 30 visible and 6 of 6 held out pass. |
| *(original task)* | "How long does redemption take for HDFC Liquid Fund?" is refused as advice today (F9). Fix as for F4, and add such questions to the must-pass set |
| **P2.8** Product names | Recognise delivery, intraday, F&O, MTF, SIP and their common spellings. List other brokers and fund houses (GAP-05) |

### Set B: facts to curate

| Topic | Facts |
|---|---|
| Brokerage | Equity rate, cap and minimum; F&O flat fee; mutual funds at ₹0 |
| DP charge | Amount, its two parts, the rate for women, the rule below ₹100, charged per sell order |
| Account | Opening, maintenance |
| Statutory | STT, stamp duty, exchange, SEBI and investor protection charges, by product |
| GST | Rate, and what it applies to |
| Penalties | Auto square-off, delayed payment, auction |
| Other | MTF interest, pledge, DDPI, API charges |

### Known conflict to resolve

The NSE transaction charge is 0.00307% on the pricing page and 0.00297% in the help centre. **Resolved:** NSE's circular FA/73061 raised the rate on 1 March 2026, so 0.00307% is right and the help centre is out of date.

**Exit checklist**

- [x] The fee questions from finding F2 return the right fact and link, or "not covered" where no official page states it
- [x] A new held-out set of 40 fee questions is run once: at least 90% correct, and **no wrong fee given**: 40 of 40. A tougher batch of 60, written afterwards, gave 48 at first: 10 wrongly "not covered" and 2 given the wrong fact ([eval.md](eval.md#32-phase-2-results-20-dec-2026))
- [x] BoloSIP's held-out results do not get worse on scheme questions: none of them gets a Groww fee, and the scheme index is unchanged
- [x] 100% of facts carry a link, a date and a set
- [x] The DP charge conflict is detected and reported
- [x] Deleting a required phrase from a saved page blocks the refresh
- [x] The three KYC questions from finding F9 return a cited KYC fact, or "not covered" naming the KYC pages searched (**v2**)
- [x] At least 30 fund process questions, such as redemption time, pass the guard: 0 wrongly refused (**v2**)

**To show:** "Why was I charged when I sold shares?" returns the DP charge fact with its source. BoloSIP refused this question.

---

## Phase 3: Response loop

**Goal:** a question goes in, and a reviewed draft with a citation, a "last updated" footer and a routing note comes out.
**Target:** Sat 2 Jan · **Covers:** RL-1 to RL-8, SC-4

### Tasks

| Task | Detail |
|---|---|
| **P3.1** Queue | Save redacted questions. Background worker, two at a time. Recover after a restart. Ignore double clicks and repeated files (GAP-09) |
| **P3.2** Question keys | `question_keys.yaml` with example wordings and teams. Match by phrase, then similarity, then group unknown questions. Measure the limits for strong and weak keys (§12.1, GAP-02) |
| **P3.3** Agent contract | `AgentInput`, `AgentResult`, `PlanStep`, parallel running, a 10 second limit, 4 seconds for the LLM opinion (GAP-20) and 3 for the plan proposal, stored start and end times |
| **P3.4** Agents (**v2**) | **Agentic RAG** (§10.3): canonical lookup first (returns a miss until phase 6), then a plan from rules or a checked LLM proposal, the four tools, the scheme and topic check, one re-plan, and the list of documents tried. **Compliance** and **Voice of customer** as before. All three run in parallel |
| **P3.5** Orchestrator | The six rules of §10.4, in order. Refusals are polite and carry an AMFI or SEBI education link (RL-8) |
| **P3.6** Reviewer | Checks R1 to R13, including the footer. Flags are shown as sentences. Blocked LLM wording falls back to the stored fact (GAP-23) |
| **P3.7** Routing note | Team, reason, theme, count, flags. Kept separate from the reply. Urgent items first (GAP-24) |
| **P3.8** Drafts and versions | Edits add a version. Every edit goes through the reviewer |
| **P3.9** Sample questions | 25 invented questions, clearly labelled as samples |
| **P3.10** API routes | Questions, drafts and versions from §14, with retry and key correction (GAP-19) |

### The 25 sample questions

| Type | Count | Purpose |
|---|---|---|
| HDFC scheme facts, such as expense ratio and exit load | 6 | The main path in brief v2 |
| The same mutual fund question, worded five ways | 5 | The connection (phase 6) |
| KYC | 3 | New in brief v2 |
| Groww charges | 3 | The main path in brief v1 |
| Not covered | 2 | Names the documents searched |
| Advice, fund comparison or returns | 3 | Refused with an education link, one in Hinglish |
| Containing invented personal data, including Aadhaar and OTP | 3 | Redacted, then answered |

**Exit checklist**

- [x] All 25 finish with exactly one outcome each, matching the expected one
- [x] Stored times show the three agents overlapping
- [x] Every draft and miss stores the plan that produced it. An LLM plan that names an unknown tool or scheme is dropped, and rules plan instead
- [x] No question takes more than two plans
- [x] If Compliance fails, no draft is produced
- [x] If any other agent fails, the question still finishes, with a flag
- [x] Stopping the app mid-question loses nothing and creates no duplicate
- [x] With the LLM off, all 25 outcomes are the same
- [x] A snapshot shows that editing or rejecting one draft touches nothing else

**Built 1 Jan 2027** in `src/supportdesk/response/`, with the routes in `web/questions.py`. Each checklist item has a test in `tests/response/`. The 25 samples got the expected outcome on the first run, with the LLM off.

**Not built yet, and why:**

- **Key matching by similarity (P3.2 step 2) and the strong and weak limits.** It needs the embedding model, which runs only on GitHub. Keys now come from phrases, then from the same rules that search the facts, then from a group of main words. A grouped key is weak, so it never gets a canonical answer.
- **Compliance's optional LLM second opinion.** Rules decide alone, which the design allows when the LLM is slow or off. It can be added without changing the agent's result.
- **LLM wording of drafts.** A draft is the fact's own text. Check R11 is built and tested for when wording is added.
- **Sign-in for the routes.** The routes have no sign-in yet; it comes with the interface (phase 7), before going live.
- **Related reviews in the routing note.** There are no reviews until phase 5, so the note gives the theme from the key family only.

**To show:** load the 25 questions and open four: a fund answer with its plan, a fee answer, a "not covered" naming its documents, and a refusal with its education link.

---

## Phase 4: Approval gate

**Goal:** one guarded door to Google, with no other way through.
**Target:** Mon 4 Jan · **Covers:** AG-1 to AG-8 · **Depends on:** phase 1, D6

### Tasks

| Task | Detail |
|---|---|
| **P4.1** Actions | Five types (§13.1), the stored payload, the facts it relies on, and a hash over type, content, destination, version and mode (GAP-07) |
| **P4.2** Approvals | One transaction: still pending, hash matches, facts unchanged (GAP-06), save approval and execution row |
| **P4.3** Executor | States `approved`, `calling`, then `done`, `failed` or `unknown`. A recovery step at startup. Approvals expire after 1 hour if not started (GAP-25) |
| **P4.4** MCP client | Add append. **Remove retries from writes.** Keep them for connecting |
| **P4.5** Plain text format | Doc entries with a closing `Ref: SD-…` line |
| **P4.6** Fake MCP server | Can succeed, refuse, time out, and *write then time out*. Also used by `dry_run` |
| **P4.7** Sign-in | Passcode hash, sessions, lockout by trusted address (GAP-26), `Origin` and `Host` checks |
| **P4.8** Resolve `unknown` | The approver records whether the entry is in the Doc |
| **P4.9** API routes | Sessions, actions, draft approval, erasures (GAP-18) |

### Tests that matter most

| Test | Expected |
|---|---|
| Approve the Doc entry | One append. The email action is still pending |
| Approve twice, at the same moment | One append |
| Change the content or destination after viewing | Approval void, nothing written |
| The server writes, then times out | `unknown`, and **no second call** |
| The app stops just before the call, and during it | Continues in the first case. `unknown` in the second |
| A cited fee changes while the item waits | Approval void, though the text is the same |
| Approve in `live` an item made in `dry_run` | Refused |
| Approve without signing in | Refused |
| Map a tool with "send" in its name | The app refuses to start |

**Exit checklist**

- [x] Every test above passes, each checked with a before-and-after snapshot
- [x] The import test proves only the executor can reach the MCP client
- [ ] One real append to the scratch Doc works from start to finish, approved by Darshan

**Built 1 Jan 2027** in `src/supportdesk/gate/` and `src/supportdesk/publish/`, with the routes in `web/gate_routes.py` and `web/access.py`. Each of the nine tests above is in `tests/gate/`, with a snapshot of the database before and after.

**Still open:**

- **One real append to the scratch Doc.** It needs Darshan's yes, the scratch Doc's id in `RUNNING_DOC_ID`, the MCP token, and `config/publish.toml` copied from `config/publish.example.toml`.
- **Approve draft actions from the interface.** The routes exist. The screens come in phase 7.
- **Lockout is per app start.** A restart clears wrong tries, which helps only the owner; the passcode hash is the real protection.

**To show:** approve a Doc entry in `dry_run`, then show the audit record and the untouched email action.

---

## Phase 5: Weekly loop

**Goal:** one trigger takes a week of reviews to a pulse and an explainer, waiting for approval.
**Target:** Thu 7 Jan · **Covers:** WL-1 to WL-6, WL-8, SC-3 (quotes) · **Depends on:** phases 1 and 2

### Tasks

| Task | Detail |
|---|---|
| **P5.1** Review import | CSV upload and the Play Store reader. Same salt as Pulse. Match reviews across routes (GAP-12). Counts of read, kept, redacted and skipped |
| **P5.2** Load the existing reviews | Export from the old database, redacted, with **its existing ids** and themes. Check that all 12,414 arrive. **Keep this file out of git** |
| **P5.3** Fee tags | Topic and confusion for each fee review. Label the 51 known reviews first, then measure against them |
| **P5.4** Fee confusion | Group, rank over 4 weeks, at least 3 reviews, or state that there is none |
| **P5.5** Evidence | One row for every review id behind each theme, quote and count |
| **P5.6** Pulse | Add the fee line and repeated questions. Enforce word allowances and the shortening order (§11.2) |
| **P5.7** Quote check | Reject quotes with return figures or advice |
| **P5.8** Explainer | Built from facts, 6 bullets or fewer, two sources, last-checked date. The short answer is linked only to its own fee (GAP-01). A failed explainer does not stop the pulse (GAP-22) |
| **P5.9** Run control | Nine stages, saved one by one. Resume after a restart or a spent budget. A repeat run replaces older waiting items (GAP-21) |
| **P5.10** Create actions | Pulse to Doc, explainer to Doc, email draft, activate explainer |
| **P5.11** Year boundary | Tests for W53 to W01: labels, 4-week windows and week-on-week change |

**Exit checklist**

- [x] The loop runs three times on stored weeks and reaches "waiting for approval" with no help
- [x] The pulse is 250 words or fewer in all three, including the longest case
- [x] Every count has a window, and its evidence rows add up to it
- [x] Re-running W50 gives the same three top themes as the published pulse
- [x] On the 51 labelled reviews, fee confusion agrees with the hand label at least 85% of the time
- [x] A week with no fee confusion says so
- [x] Stopping the run at each stage and restarting gives the same result
- [ ] Tokens used per run are recorded and fit the Monday allowance. Recorded: yes. The fit needs one run with the live model

**Built 2 Jan 2027** in `src/supportdesk/weekly/`, with the routes in `web/weekly_routes.py` and tests in `tests/weekly/` (invented reviews only).

**Measured on the stored reviews** (W48, W49 and W50, run on a copy of the database, model off):

| Check | Result |
|---|---|
| Reviews loaded from Pulse | 12,414 of 12,414, with their ids |
| Status after each run | Complete, items waiting for approval, no help |
| Words in each pulse | 190, 190 and 197. The longest invented case is cut to 250 or fewer with its quotes whole |
| W50 top three | The same themes, shares and ratings as the published pulse |
| Fee confusion, the 51 labelled reviews | 47 agree (92.2%). Always answering "no" would give 73%. The labels were read before the rules were written |
| Fee confusion, 60 unseen reviews | 57 agree (95%). Always answering "no" would give 88%. It found 5 of the 7 confused ones |

**Still open:**

- **The live model.** There is no `GROQ_API_KEY` yet, so classifying and model wording are tested only with a stand-in. Without a key the pulse uses fixed wording from `config/theme_points.yaml`, and new reviews wait to be classified.
- **Three stored Groww fees no longer match the pricing page** (2 Jan): `exchange_charge_equity`, `ipft_equity` and `exchange_charge_options`. The explainers don't use them. A person corrects `data/fees.yaml`.
- **Five explainer topics have too few official pages:** MTF, subscription and account charges have one; bank charges and withdrawals have none. The pulse names them without an explainer.
- **The weekly schedule** is phase 8. A run is started by hand until then.

**To show:** start a run for a stored week and watch it arrive at four items waiting for approval.

---

## Phase 6: Connection

**Goal:** the part neither milestone had, working in both directions.
**Target:** Fri 8 Jan · **Covers:** CN-1 to CN-6 · **Depends on:** phases 3, 4 and 5

### Tasks

| Task | Detail |
|---|---|
| **P6.1** Repeated questions | Count by key and week. Exclude refused questions. Include those not covered or unfinished (GAP-10). Label samples (GAP-08). Use the standard wording (GAP-27) |
| **P6.2** Live preview | The current week's counts, with no LLM |
| **P6.3** Canonical answers | Approving an explainer makes it active. The Agentic RAG agent's canonical lookup now returns hits, for strong keys only, before any search (GAP-02) |
| **P6.4** Reuse | Word for word, labelled with its version, counted |
| **P6.5** Automatic pause | Compare fact hashes at startup and on reload. Pause after 30 days. Send waiting drafts back (GAP-06) |
| **P6.6** Key correction | An approver can move a question to the right key |
| **P6.7** Demonstration script | The demonstration in problem statement §5.3 as one automated test: a mutual fund question asked five times, then an approved explainer reused with no search |

**Exit checklist**

- [ ] Four askings: not in the preview. Five: listed, with count, window, ids and answer status
- [ ] After approval, a matching question returns the canonical answer word for word, and its stored plan shows no search
- [ ] Five wordings of one question share a key. Five different fee questions do not
- [ ] Changing a source fact pauses the explainer, and the next question is drafted fresh with a flag
- [ ] The demonstration's questions are labelled as samples everywhere they are counted
- [ ] A question about STT never receives the DP charge short answer
- [ ] A repeated question that is not covered appears in the pulse
- [ ] Questions asked on Sunday 23:59 and Monday 00:01 IST count in different weeks

**To show:** the demonstration, start to finish. This is the centre of the final presentation.

---

## Phase 7: Interface

**Goal:** five clear views that a support agent could use without instructions.
**Target:** Sat 9 Jan · **Covers:** problem statement section 8, AG-2 (display)

Build a plain working version of each view during the phase that needs it: Queue in phase 3, Approvals in phase 4, Pulse in phase 5, Explainers in phase 6. This phase adds Sources and finishes all five.

### Tasks

| Task | Detail |
|---|---|
| **P7.1** Shared layout | Fixed disclaimer, navigation, sign-in, system status in the footer |
| **P7.2** Queue | List and detail, flags, routing note, versions, filters, approve, edit, reject |
| **P7.3** Weekly pulse | Pulse text, word count, window, evidence behind each count, live preview |
| **P7.4** Sources | Claims, links, dates. Conflicts and ageing facts first |
| **P7.5** Approvals | Exact text, destination, tool, flags, confirmation, history |
| **P7.6** Canonical explainers | Versions, short answer, sources, status, reuse count |
| **P7.7** Every state | Empty, loading, error, "Connecting…", read-only visitor |
| **P7.8** Access and safety | Keyboard use, contrast, phone width, safe text display, content security policy |

**Exit checklist**

- [ ] Browser tests cover each view at 360, 768 and 1280 pixels, in light and dark
- [ ] Every action works by keyboard alone
- [ ] Text containing HTML or script is shown as plain text
- [ ] A visitor sees no action buttons, no recipient address and no Doc id
- [ ] The text on the approval screen is identical to the stored payload
- [ ] Someone who has not seen the app can find, edit and approve a draft without help

---

## Phase 8: Go live

**Goal:** the real system, online, ready for Monday 09:00.
**Target:** Sun 10 Jan · **Covers:** WL-7 · **Depends on:** D7, G3

### Tasks

| Task | Detail |
|---|---|
| **P8.1** Production image | BoloSIP's Dockerfile, extended. Not root. Model built in |
| **P8.2** Scheduler | Inside the app, checked every minute. Catches up if the app was down. One run per week, 3 tries at most, starting with `2027-W01` (GAP-11) |
| **P8.3** Safe shutdown | Wait for a write in progress. Mark anything uncertain as `unknown` |
| **P8.4** Secrets and volume | Entered by Darshan. Daily volume backups on, kept 7 days. Run `supportdesk init` once (GAP-28) |
| **P8.5** Load data | Import the existing reviews and the 25 sample questions |
| **P8.6** Smoke test | Pages load, a fee question is answered, approval without sign-in is refused |
| **P8.7** Full rehearsal | One weekly run and every approval, in `dry_run`, on the live site |
| **P8.8** Switch to `live` | Gate G3, on Darshan's word. Everything from the rehearsal becomes void (GAP-07) |
| **P8.9** Retire the old job | Switch off the Monday task on the PC, so the pulse is not published twice |

**Monday 11 Jan, 09:00 IST**

1. The run starts by itself and reaches "waiting for approval".
2. Darshan reviews and approves each item, one at a time.
3. Check that the Doc has one new entry, Gmail has one draft, and nothing was sent.

**Exit checklist**

- [ ] The smoke test passes on the public address
- [ ] The app survives a redeploy with its data and pending approvals intact
- [ ] The 11 January run started on schedule, with nobody triggering it
- [ ] The old scheduled task is off
- [ ] A database backup has been restored once, as a test

---

## Phase 9: Evaluate and submit

**Goal:** evidence that it works, and a complete submission.
**Target:** Tue 19 Jan · **Covers:** E1 to E5

The method, pass marks and report format are in [eval.md](eval.md).

### Tasks

| Task | Detail |
|---|---|
| **P9.1** E1 Feasibility | All outcomes, limits, ids and windows. Three weekly runs |
| **P9.2** E2 Edits | Edit, reject, approve, double approve, change after approval |
| **P9.3** E3 Grounding and compliance | 15 claims, confirmed by a person. Attacks in questions **and** reviews. Search everything for the planted values |
| **P9.4** E4 Connection | The demonstration and the paused explainer |
| **P9.5** E5 Regression | All ported suites |
| **P9.6** Sample files | Redacted reviews CSV, five questions with drafts, the Doc entry, the email draft |
| **P9.7** README | See below |
| **P9.8** Final weekly run | Monday 18 Jan, approved. This is the entry to submit |
| **P9.9** Fresh start test | Follow the README on a clean copy. Fix whatever is unclear |
| **P9.10** Recording | A demo video under 10 minutes, required by brief v1 only if the app cannot be hosted, and made anyway as insurance: the weekly loop end to end, one question through the response loop, one reviewer rejection, the approval gate and one evaluation |

Run the evaluations **once by 13 January**, to leave time for fixes, and again on the final version. Publish both reports, including failures.

### README contents

| The brief asks for | Source |
|---|---|
| Architecture and setup | `architecture.md`, shortened |
| Source list | Generated from the corpus |
| Where the approval gate sits | §13 |
| How the two loops connect | §12, with the demonstration |
| The fee issue in the reviews | Finding F1, updated with the latest weeks |
| How to run the evaluations | One command each |
| Known limits | Written honestly, including anything cut |

**Exit checklist**

- [ ] Every evaluation passes, or its failure is explained in the README
- [ ] No planted personal data found anywhere
- [ ] Every item in section 15 of the problem statement is ticked
- [ ] The public link works in a private browser window and on a phone
- [ ] The repository contains no secrets, personal data or full review export
- [ ] Submitted by 19 January

**20 and 21 January** are for emergencies. Check the live link both days.

---

## 14. If time runs short

Cut from the top of this list. Everything below the line is required by the brief.

| Cut first | Saves | What is lost |
|---|---|---|
| 1. LLM second opinion on advice | Some of P3.4 | The rules still decide |
| 2. LLM rewording of replies | Some of P3.6 | Replies use the source text, which is already a full sentence |
| 3. Grouping unknown questions | Some of P3.2 | Unplanned repeated questions are not found |
| 4. Play Store reader on the host | Some of P5.1 | Reviews come by CSV, which is what the brief asks for |
| 5. Set C, regulators | P2.4 | Groww's own pages still cover its fees. The NSE conflict stays flagged |
| 6. Dark theme and light polish | Some of P7 | Appearance only |

**Never cut:** redaction, the approval gate, the connection between the loops, the five views, the three required evaluations.

**Check on Mon 4 Jan:** if phase 3 is not finished, make cuts 1 to 3 that day. If phase 5 is not finished by 9 Jan, make cuts 4 and 5.

## 15. Risks to the schedule

| Risk | Early sign | Response |
|---|---|---|
| Mentor says not to extend the corpus | Reply by 23 Dec | Use a fund fee for the explainer. Phase 2 shrinks, but reviews hardly mention such fees |
| Mentor replies after work has started | Later than 23 Dec | Architecture §25 lists what each answer changes |
| Holidays slow things down | Phase 1 not finished by 26 Dec | Phases 4 and 5 can start while the corpus waits for checking |
| Ported code is harder to join than expected | P1.1 tests fail | Keep the module as it was and wrap it. Tidy up later |
| Groq's limits slow development | Budget spent before evening | Develop with the LLM off. Use it only for planned runs |
| The 11 Jan run fails | No items at 09:30 | The same run can be started by hand. 18 Jan is the second chance |
| Hosting fails near the deadline | Daily check | Redeploy the last good image. Submit the recording with the link |

## 16. Requirement tracker

| Requirements | Phase | Evidence |
|---|---|---|
| WL-1, WL-2, WL-3, WL-4, WL-5, WL-6, WL-8 | 5 | E1, E3 |
| WL-7 | 8 | The 11 and 18 Jan runs |
| RL-1 to RL-8 | 3 (RL-6 begins in 2) | E1, E2, E3 |
| CN-1, CN-2, CN-3, CN-4, CN-5, CN-6 | 6 | E4 |
| SC-1 | 1, then every phase | E3 |
| SC-2, SC-3 | 1, 3 and 5 | E3 |
| SC-4 | 3 | E3 |
| SC-5 | 2 and 3 | E3 |
| AG-1, AG-2, AG-3, AG-4, AG-5, AG-6, AG-7, AG-8 | 4 (display in 7) | E2 |
| Five views | 7 | Browser tests |
| E1, E2, E3, E4, E5 | 9 | Reports in `evals/reports/` |
| Assumptions V1, V2, V3, V4, V6, V7 | 0 | Architecture §26 |
| Assumption V5 | 2 | Held-out results |
