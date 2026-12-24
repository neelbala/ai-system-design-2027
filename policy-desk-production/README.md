# Policy Desk, production edition

A copy of the Policy Desk from the "Agentic ai" folder, being turned into a production-style system one step at a time. The original isn't changed. All data is made up.

Double-click **START.cmd**. The first run sets itself up and needs Python 3.11 or newer.

## Stage 1: measure before changing anything (done)

| Part | File |
|---|---|
| The Policy Desk, unchanged | `policy_desk/` |
| Tracing: every step, its time and its evidence | `desk/traced.py` |
| 30 questions with known answers | `exam/questions30.json` |
| Marking, and naming the step that failed | `exam/run_exam.py` |
| Optional: real Claude writes the answers | `exam/claude_exam.py` |

**Baseline, 23 December 2026: 21 of 30.** Nothing restricted leaked.

- Finding the right rule: 20 of 22.
- Saying "not found" when it should: 1 of 8. This is the main weakness.
- A higher minimum match score doesn't solve it. A question with no answer scored 0.47, and a real one scored only 0.30.

The questions were written by the same AI that built this copy, after reading the documents and before the first run. Add questions from real planners.

## Stage 2: a second check that reads the passages (done)

| Part | File |
|---|---|
| The check: search keeps 5 passages, Claude copies the words that answer the question, code confirms the quote | `desk/checker.py` |
| The call to Claude, through your own sign-in | `desk/claude_cli.py` |
| The exam: 42 questions, three versions side by side | `exam/stage2.py` |
| 12 fresh questions, never used to shape this stage | `exam/questions_fresh12.json` |

Result with real Claude (Haiku), 23 December 2026, one run:

| | 3 passages | 5 passages | + second check |
|---|---|---|---|
| Original 30 | 21 | 23 | 28 |
| Fresh 12 (the fair test) | 6 | 6 | 12 |

It refused all 14 questions that have no answer. It also wrongly refused two that do (Q12, Q21), so a "no" now names the closest rule the person may see.

If the check fails or Claude is unavailable, the desk says a person must decide. It never falls back to "yes".

## Stage 3: security (built)

| Part | File |
|---|---|
| Passwords, sessions that expire, and agent identity | `desk/signin.py` |
| The front door: every question and promise goes through it | `desk/secure.py` |
| Activity log that shows if a line was changed | `desk/audit.py` |
| 14 attack drills, 3 that still work, and 4 poisoned passages for real Claude | `exam/drills.py` |

All 14 drills are blocked. Stage 2 let through 6 of the 7 it could face; the other 7 target things it didn't have.

Still open:
- A fooled reader: if Claude is tricked into quoting a real but irrelevant passage, the desk accepts it.
- Many small orders can use up the stock without anyone approving.
- Anyone who can edit this folder can change the rules, the code or the accounts.
- The exam (menus 3, 4, 5 and 7) runs as every user, and its reports contain manager-only passages. Treat `results` as restricted.

Forgot a password? Delete `private/accounts.json` and start again. Anyone with this folder can do the same, which is why real systems keep accounts on a server. At work, use Microsoft Entra ID.

## Stage 4: traffic (built)

| Part | File |
|---|---|
| Rate limit, reused answers, a short line and 4 workers | `desk/traffic.py` |
| The traffic spike test | `exam/spike.py` |

A test on 23 December 2026, with a stand-in for Claude at an assumed 5 seconds per check. Traffic was 3 times what the desk can handle, a third of it from one runaway script. Of 160 planner questions:

| Version | Answered in time | Claude calls |
|---|---|---|
| No protection | 55 | 75 |
| Queue only | 26 | 239 |
| Queue + reuse | 108 | 157 |
| Everything | 160 | 99 |

A queue on its own did worse than nothing: work piled up for people who had already given up.

- Menu 13 measures your real Claude speed, and menu 14 then uses it.
- Reused answers are kept for 15 minutes, never shared between people with different access, and dropped when a document changes.
- This runs on one PC. More servers, and a load balancer in front of them, would need shared storage for sessions, limits and answers.
- The test has one traffic pattern. Real traffic could be spikier or less repetitive.

## Stage 5: model gateway (done)

| Part | File |
|---|---|
| Routing, backup, budgets and the spending record | `desk/gateway.py` |
| Daily limits in dollars, and the second opinion on or off | `desk/limits.json` |
| Outage and budget drills, no Claude calls | `exam/gateway_drills.py` |
| The exam: Haiku alone against Haiku plus Sonnet | `exam/stage5.py` |

Result with real Claude, 23 December 2026, one run of 54 questions: Haiku alone 51, Haiku plus a second opinion from Sonnet 51. Sonnet agreed all 21 times, fixed nothing and nearly doubled the cost, so the second opinion is switched off.

The three misses:
- Q12: the rule says "held lot" and never mentions a failed inspection. Better fixed in the document.
- Q21: refusing to answer about an unofficial version 3 is reasonable.
- G06: scored 0.247, just under the 0.25 minimum, so Claude was never asked.

Both models use the same provider, so the backup doesn't help if the whole provider is down. Spending can pass a limit by a cent or so, because a call's cost is known only afterwards.

## Stage 6: cost per correct answer (done)

| Haiku on 54 questions, 23 December 2026 | Claude Code | Direct API |
|---|---|---|
| Right | 51 | 50 |
| Wrong "yes" | 0 | 0 |
| Per 1,000 questions | $16.68 | $0.18 |
| Time per check | 5.5 s | 1.3 s |

The API is about 90 times cheaper. The two routes disagreed on one question (Q22), in one run each. Search alone is free, but 22 of its 54 results were a wrong "yes". See `desk/api_call.py` and `exam/stage6.py`.

## Stage 7: packaging (done)

| Part | File |
|---|---|
| API first, Claude Code as the backup route | `desk/reader.py` |
| The desk as a web page | `web.py`, `page.html` |
| The box, and how it is started | `Dockerfile`, `compose.yaml` |
| May this version go out? (menu 20) | `release.py`, limits in `exam/release.json` |
| What would change at Micron | `AT-WORK.md` |

- Menu 21 starts the packaged desk at http://localhost:8000. Only this PC can reach it. Menu 22 stops it.
- Change a document, a question or the instructions, and the release check blocks until Claude has been asked again (menu 19).
- Don't ask questions in the menu and in the packaged desk at the same time: both write to the same log.
- While the desk runs, its API key is visible to anyone who can use Docker on this PC.
- Accounts are created in the menu, not on the web page.

## Good to know
- Times include tracing work, so they are slower than the desk alone.
- If you change the system because of one of these questions, it is no longer a fair test. Write a new one.
- `results/traces.jsonl` stores every question typed in. Don't use real company data.
- Real Claude resisted all 4 poisoned passages (menu 11, one run). Menu 5 hasn't been run with real Claude yet.
- Finished checks are kept in `results/saved_checks.json`. Delete it to ask Claude everything again.
- `private/` holds the accounts and a signing key. `.gitignore` keeps it out of Git.
