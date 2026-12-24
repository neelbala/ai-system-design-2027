# What would change at Micron

This desk is a learning model on made-up data. The ideas carry over; most of the parts don't. Treat this as a list to discuss with IT and security, not a design they have approved.

| On this PC | At work | Why |
|---|---|---|
| Passwords in `private/accounts.json` | Company sign-in, such as Microsoft Entra ID | Nobody should build their own password store |
| Access groups typed into the code | The permissions already on each SharePoint site or document | They must follow when someone changes role |
| `desk-assistant` | An agent identity registered with IT, with a named owner | It can be reviewed and switched off centrally |
| Markdown and PDF files in a folder | SharePoint, SAP and Blue Yonder, read-only | One source of truth, and freshness matters most for allocations |
| Chroma on disk | A managed search service that filters by permission | Backups, scale, and access checks inside the search |
| Sessions, limits, queue and answers in memory | A shared store | Several servers must agree on who is signed in and who is over their limit |
| One container | Several, behind a load balancer | One can fail or be updated without stopping the desk |
| API key typed in at start | A managed secret store, or a sign-in without keys | Keys leak |
| Claude only | A second approved provider or region | The backup here uses the same provider |
| `results/audit.jsonl` | Central logging that the desk itself can't edit | A log is only proof if its subject can't change it |
| `release.py` run by hand | The same checks in the company's build pipeline | Nobody can skip them |

## What carries over unchanged
1. Write the exam before changing the system, and keep fresh questions back.
2. Filter by permission before the search, in code.
3. A similar passage isn't an answer. Have something read it, and confirm the quote.
4. When a check can't be done, a person decides. Never fall back to "yes".
5. Turn work away early when demand is above capacity. A longer queue makes it worse.
6. Measure the cost of a correct answer, including people's time.
7. Drop what doesn't help. The second opinion looked sensible and fixed nothing.

## Settle before any pilot
- Who owns each document, and who may change it?
- Which questions must never be answered by the desk?
- What may be sent to an outside model, and what may be logged?
- 50 to 100 real planner questions, with answers their experts agree on.
- What does a wrong "yes" cost, and who carries it?
