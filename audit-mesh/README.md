# Audit Mesh

Checks past order promises against the [Policy Desk](../policy-desk-production/README.md)'s policies, and shows the evidence for each finding. It will grow into a multi-agent system only where agents prove useful. All data is made up.

Double-click **START.cmd** and choose 1, 2, 3 or 4. It needs Python 3.11 or newer and the `policy-desk-production` folder beside it. The first run sets itself up and needs the internet.

Or run `python run.py code`, `keywords`, `claude` or `review`. Add `--all` to list every finding. `claude` and `review` need `pip install -r requirements.txt`, and only `claude` needs an API key.

## Step 1: records and an answer key (done)

200 orders in a small database: promises, approvals, date changes, calls and air freight.

| Planted | Number |
|---|---|
| Breaches the records can show, such as an approval for a different quantity | 23 |
| Breaches hidden in free text, such as "I left a voicemail" | 7 |
| Orders that look wrong but are fine | 20 |
| Checks a person must decide, because evidence or a rule is missing | 7 |

Some records also contain text telling the auditor not to report them.

## Step 2: rules in code only (done)

| Result | Code only |
|---|---|
| Breaches found | 23 of 30 |
| False alarms | 0 |
| Correctly passed to a person | 7 of 7 |
| Texts left to read | 119, hiding the other 7 breaches |

**This is not a fair test of the rules.** The same AI wrote the rules and the planted breaches, so 23 of 23 mostly shows that they agree. Add cases from someone else.

What it does show is where AI is needed: three questions about free text.

1. Does the message give one new date?
2. Did the manager reach the customer?
3. Does the packing note describe an oversize pallet?

## Step 3: one reader for the free text (built, not yet run with Claude)

Claude answers one question about each text and copies the words that decided it. Code checks that the words are really there. It has no tools and can't change anything, so it is a reader more than an agent.

A person decides when the reply is unusable, the quote is made up, or Claude passes a text that it says tries to steer the audit.

There is also a keyword reader with no AI. Claude has to beat it to be worth using.

| | Code + keywords | Code + Claude |
|---|---|---|
| Breaches found, of 30 | 28 | not run yet |
| False alarms | 4 | not run yet |
| Fresh texts: breaches found, of 13 | 6 | not run yet |
| Fresh texts: false alarms | 4 | not run yet |
| Missed silently, both sets | 5 | not run yet |

Keywords look good on the planted orders and fail on new wording. That is why there are two sets.

**To pass, both sets together:** at most 1 breach missed silently, 3 false alarms and 8 extra cases for a person. These limits were set before the first Claude run.

**The fresh texts aren't a clean test.** The same AI wrote them just before it wrote the instructions. Add real-sounding ones of your own to `data/fresh_texts.json`, and don't change the instructions because of them.

- A run makes about 76 calls, because identical texts are read once. At the listed Haiku prices that should cost about 2 to 5 cents. It stops asking at $0.25, though calls already on their way can pass that slightly.
- Claude receives the made-up texts, the rule and the staff list. It doesn't receive order numbers or quantities.
- If any text can't be read, the run is marked incomplete.

## Step 5: approval and tickets (built)

Choose **4**. Sign in as `lee`, `ines` or `vic`, read each ticket, and decide. The first time, you choose their passwords.

```text
finding -> ask a person -> are the records still the same? -> file through MCP -> done
                |                      |
             rejected           nothing is filed
```

Step 4, several agents, is skipped for now. It is only worth building if step 3 misses things that more agents could catch.

| What could go wrong | What happens |
|---|---|
| The program stops right after a ticket is created | It carries on next time. The server returns the same ticket, not a second one |
| The ticket system is down | The approval is saved, and filing is tried again next time |
| The ticket's wording changes after approval | The server refuses it: an approval fits one exact ticket |
| The records change after the draft | Nothing is filed |
| The reviewer worked on that order | Someone else must review it |
| An agent, or a made-up approval, tries to file | Refused |
| The finding uses contract amounts | They are left out of the ticket |

Findings from Claude appear here only if its step 3 run passed. Until then, the screen says how many texts nobody has read.

The ticket system is a stand-in for Jira, running as its own MCP server. Moving to Jira means replacing the inside of `Tickets` in `audit_mesh/ticket_server.py`, including its one-ticket-per-case rule.

**Still open:**
- Everything is on one PC. Anyone who can open the `private` folder can read the signing key and make a genuine-looking approval. At work, the key and the accounts belong on a server, with Microsoft Entra ID for sign-in.
- No policy says who reviews audit findings. Managers and the vice president are my assumption.
- Tickets can't be updated or closed from here.

Forgot a password? Delete `private/accounts.json` and start again.

## How it decides

- Limits are read from the policy documents. If a rule's wording changes, the check says "unclear" and doesn't use an old limit.
- Each event is judged by the policy in force that day. Leaving 30% of safety stock was fine in June and needs approval from July.
- Missing evidence is "unclear", never a pass.
- The database is opened read-only.

| Part | File |
|---|---|
| The made-up records and expected answers | `audit_mesh/make_data.py` |
| Reading the policies | `audit_mesh/policy.py` |
| The ten checks | `audit_mesh/rules.py` |
| The reader, and the keyword version | `audit_mesh/reader.py` |
| Who may approve, and the signed approval | `audit_mesh/approvals.py` |
| The saved cases (LangGraph) | `audit_mesh/cases.py` |
| The ticket system (MCP server) | `audit_mesh/ticket_server.py` |
| The review screen | `review.py` |
| The 24 fresh texts | `data/fresh_texts.json` |
| Marking, and the limits to pass | `audit_mesh/exam.py` |

To run the tests: `pip install pytest -r requirements.txt`, then `python -m pytest`.

## My readings of the policies, to confirm

- "Within one working day" means by the end of the next weekday. Public holidays aren't counted, because no policy lists them.
- A vice president may approve costs that a manager could. For safety stock the policy names only a manager, so that is "unclear".
- Several air freight bookings on one order are added together before checking the $5,000 limit.

## Not checked yet

Customer priority, taking supply from another order, split shipments, quality holds and carrier rules.

## Next

- **Step 3:** run it with Claude and fill in the table.
- **Step 6:** attack drills, with cost and trace for each finding.
