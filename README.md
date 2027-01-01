# AI system design

What it takes to turn a small AI app into one that many people can rely on: sign-in, access rules, search, checking, traffic, cost and safe releases. Explained in plain language, with a working example. All companies, policies and numbers are made up.

## Start here

| Open | What it is |
|---|---|
| 1. `AI system design walkthrough (narrated).html` | Follows one planner's question through the whole system |
| 2. `ai-system-design-simulator.html` | Change the settings and see where a slow request spends its time |
| 3. `Policy Desk walkthrough (narrated).html` | The working example, and the stages that built it |
| 4. [`policy-desk-production`](policy-desk-production/README.md) | The working example itself |
| 5. [`audit-mesh`](audit-mesh/README.md) | In progress: checks past order promises against the same policies |

GitHub shows the code of an `.html` file, not the page. To see the pages:

1. Click the green **Code** button, then **Download ZIP**.
2. Unzip the file and double-click a page.
3. In the walkthroughs, click **Play narration**. Microsoft Edge has the best voices.

## Try the Policy Desk

It finds the right policy for a question, checks that the passage really answers it, and says so when there is no answer.

Open `policy-desk-production` and double-click `START.cmd`. The first run sets itself up and needs Windows, Python 3.11 or newer, and internet. The [README](policy-desk-production/README.md) covers each stage, with its results and what is still open.

## Good to know

- This is for learning. Don't put real company data in it.
- The test results come from single runs on made-up questions.
- [`AT-WORK.md`](policy-desk-production/AT-WORK.md) is about using these ideas at work.
