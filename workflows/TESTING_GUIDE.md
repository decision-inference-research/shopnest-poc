# ShopNest n8n Workflow: Beginner Testing Guide

Last updated 2026-10-18. Written for someone who has never used n8n.

## What you are testing

You send one customer support ticket into n8n and get back one answer. That answer holds a decision about the ticket, a summary for the support agent, a draft reply to the customer, and a quality grade for each of the two texts. When something goes wrong, you get a clear reason instead.

Everything runs on your Mac. You need no API keys for any test in this guide.

```mermaid
flowchart TD
    A[Ticket arrives] --> B[Check the ticket]
    B --> C[Decision - Jev]
    C --> D[Agent summary] --> E[Summary judge]
    C --> F[Customer reply] --> G[Reply judge]
    E --> H[Combine results]
    G --> H
    B -. invalid ticket .-> H
    C -. decision unusable .-> H
    H --> I[Pick 1 of 11 outcome routes] --> J[Answer the caller, log the run]
    classDef ai fill:#e8f0fe,stroke:#1a73e8,stroke-width:2px
    class C,D,E,F,G ai
```

Highlighted boxes call an AI service: the stand-ins in mock mode, the WS1 backend in live mode. A ticket that fails the check, or gets no usable decision, skips the AI steps and goes straight to the result, so you always get an answer back.

### The three workflows

| Workflow name in n8n | What it does | Do you run it yourself? |
| --- | --- | --- |
| ShopNest · Ticket Intelligence Orchestrator (WS2 · HQ05/HQ06) | The real pipeline: checks the ticket, calls the five AI steps, combines the results and decides where the ticket goes next | Yes, in Tests 1, 2, 3 and 5 |
| ShopNest · Mock WS1/WS3 Endpoints (HQ05) | Stand-in AI services that return prepared answers, so you can test without keys or costs | No. It works in the background and only has to stay published |
| ShopNest · Mock Scenario Runner (HQ05 tests) | Sends all 29 test cases through the pipeline and marks each one pass or fail | Yes, in Test 4 |

### Mock mode and live mode

- **Mock mode** (the default): the five AI steps are answered by the stand-in workflow. Answers are instant and always the same, which makes them good for testing the wiring.
- **Live mode**: the decision, summary and reply steps call your teammate's Python backend (WS1). The public webhook is pinned to mock mode; live runs require an internal workflow trigger with operator-controlled Pipeline Config. Live mode is wired and tested in HQ06, which adds a live-mode test to this guide.
- **Live mode**: the decision, summary and reply steps call your teammate's Python backend (WS1). The two grading steps (HQ07/HQ08) are not built yet, so they still use the stand-ins and the result is always flagged for review.
- Live mode costs money, so it has its own locked address: `http://localhost:5678/webhook/shopnest/tickets-live`. n8n only lets a ticket in when it carries the right key in the `X-ShopNest-Live-Key` header. The normal address is always mock mode and refuses `"mode":"live"`. Test 6 shows how to set the key up.

### n8n words you will see

| Word | What it means here |
| --- | --- |
| Workflow | One automation, drawn as boxes joined by lines |
| Canvas | The drawing area where you see a workflow's boxes |
| Node | One box on the canvas. Each node does one job, such as "call the decision service" |
| Trigger | The node that starts a workflow: a button click, a web request, or another workflow |
| Webhook | A web address that starts a workflow when something sends data to it |
| Execution | One run of a workflow. n8n keeps a record of each run that you can open later |
| Publish | Switches a workflow on, so its webhook addresses listen for requests |
| Data table | A small spreadsheet stored inside n8n. The pipeline writes one row per run into it |

## Before you start

You need Docker running, n8n open in your browser, and a Terminal window. Setup takes about five minutes the first time.

**How to open Terminal:** press Cmd + Space, type Terminal, press Return. In this guide, every grey code box is one command. Copy the whole box, paste it into Terminal and press Return.

- [ ] **Start Docker Desktop.** Open Docker from Applications and wait until it says the engine is running. n8n lives inside Docker, so nothing works without it.
- [ ] **Start n8n.** It may already be running. Running the start script again is harmless:

```bash
cd ~/Documents/cus-690-n8n-server/n8n-local-dev && ./scripts/start.sh
```

- [ ] **Check that n8n answers.** This command should print `{"status":"ok"}`:

```bash
curl -s http://localhost:5678/healthz
```

- [ ] **Sign in.** Open http://localhost:5678 in your browser. Sign in with the owner email and password you created when you first set n8n up. Email password reset is not configured on this local copy, so keep that password safe.
- [ ] **Check the three workflows are there.** On the **Overview** page, the **Workflows** tab should list the three ShopNest workflows from the table above. The Orchestrator and the Mock Endpoints should both show a **Published** badge. The Scenario Runner does not need one.
- [ ] **Open the project folder** (needed for Test 4 only). This puts Terminal in the right place and makes sure you are on the branch with all the test files:

```bash
cd ~/Documents/cus-690-n8n-server/shopnest-poc && git switch hq-05-n8n-mock-workflow
```

The Terminal check validates every answer against the shared contract, so it needs the project's Python packages. Install them once with [uv](https://docs.astral.sh/uv/) (the same command CI uses):

```bash
uv sync --locked --extra dev
```

If any step fails, see Troubleshooting near the end.

## A five-minute tour of n8n

Open the Orchestrator once before testing, so the screens in later steps look familiar.

1. On the **Overview** page you will see four tabs: **Workflows**, **Credentials**, **Executions** and **Data tables**. You will use Workflows, Executions and Data tables.
2. Click **ShopNest · Ticket Intelligence Orchestrator (WS2 · HQ05/HQ06)** to open it. This is the canvas.
3. Click **Zoom to Fit** in the small control bar at the bottom left to see the whole workflow. It reads left to right, in numbered groups:

| Group on the canvas | What happens there |
| --- | --- |
| Triggers (far left, outside the groups) | Three ways to start: **Ticket Intake (Webhook)**, **Run Demo Ticket** (a button) and **Called by Scenario Runner** |
| 1 · Intake & validation | Loads settings, checks the ticket fields and builds the standard request |
| 2 · Decision (WS1 · HQ02 · Jev) | Calls the decision service, checks its answer, and stops early if the answer is unusable |
| 3a · Agent summary and 3b · Summary judge | Calls the summary service, then grades the summary |
| 4a · Customer response and 4b · Response judge | Calls the reply service, then grades the reply. Runs side by side with 3a and 3b |
| 5 · Aggregate, route, respond & log | Combines everything, sends the ticket down one of 11 outcome lanes, answers the caller and writes a log row |

4. **Double-click any node** to open it. The left side shows what came in, the middle shows its settings, and the right side shows what came out. Press Esc to go back to the canvas.
5. Yellow boxes are **sticky notes**: short explanations written on the canvas. If a group looks like a single collapsed box, click it and choose **Expand**.
6. At the top of the page are two tabs: **Editor** (the canvas) and **Executions** (the history of runs for this workflow). The top right shows the **Published** badge.

Two things to avoid while testing:

- Do not click **Unpublish** on the Orchestrator or the Mock Endpoints. Their web addresses stop answering until you publish again.
- Avoid changing node settings. Dragging nodes around is harmless; it only moves boxes.

## Test 1: run the demo ticket

This test needs no Terminal. You press one button and watch the ticket travel through every stage. It takes about two seconds.

The demo ticket is built into the workflow: TKT-DEMO-001, "I received the wrong item in my order. It's supposed to be a black hoodie but I got a blue one."

1. Open the Orchestrator and stay on the **Editor** tab.
2. Do not use the big **Execute workflow** button at the bottom. This workflow has three triggers, and that button starts the webhook trigger, which then sits and waits (see the box below).
3. Instead, hover over the **Run Demo Ticket** node at the far left and click the play button that appears beside it.
4. Watch the canvas. Each node that runs gets a green tick and a small item count. The path runs through the Decision group, splits into the summary and reply branches, joins again, and ends at **Draft Ready for Agent** and **Return Final Result**.
5. Double-click **Return Final Result** (far right). On the right side, click **JSON**.

**It passed if you see:**

- `"status": "completed"` near the top
- `"route": "draft_ready_for_agent"` and `"http_status": 200`
- under `stage_statuses`, all five stages say `"completed"`
- `"mode": "mock"`

The summary and reply text talk about order SNX-1234, not a hoodie. That is expected: in mock mode the stand-in services always return the same prepared text. Only the ticket and request IDs are copied from your ticket.

**If Ticket Intake (Webhook) says "Waiting for you to call the test URL":** you started the webhook trigger. n8n is now listening for one ticket on a temporary test address. You have two choices:

- **Stop and use the demo:** click **Stop** (or the X on the waiting message), then follow step 3 above.
- **Feed it a ticket:** leave the canvas waiting and run the command below in Terminal. The ticket arrives at the test address, and you watch it travel through the canvas live. This test address works only while the canvas is waiting, and only for one ticket.

```bash
curl -s -X POST http://localhost:5678/webhook-test/shopnest/tickets -H 'Content-Type: application/json' -d '{"support_ticket_id":"TKT-102","support_ticket_desc":"My order SNX-5521 arrived with a cracked screen. I want a replacement."}' | python3 -m json.tool
```

The address differs from Test 2 by one word: `webhook-test` reaches the editor while it waits, and `webhook` reaches the published workflow at any time.

## Test 2: send your own ticket

This is how a real system would use the pipeline: it sends a ticket to a web address (the webhook) and gets the result back. You do the same from Terminal with `curl`, a built-in Mac tool for sending web requests.

The webhook address is `http://localhost:5678/webhook/shopnest/tickets`. It only answers while the Orchestrator is published.

### What a ticket looks like

A ticket is a small piece of JSON text with two required fields. These are the same fields as the course data file.

| Field | Required | Example | Rule |
| --- | --- | --- | --- |
| `support_ticket_id` | Yes | `"TKT-101"` | Text in quotes. `"1"` works, a bare `1` is rejected |
| `support_ticket_desc` | Yes | `"My order SNX-5521 arrived cracked."` | Text that is not empty and not only spaces |
| `request_id` | No | `"my-test-1"` | Your own label for the run. Left out, n8n makes one such as `req-245` |
| `mode` | No | `"mock"` | This address is always mock. `"live"` is refused with HTTP 400; live tickets use the locked address in Test 6 |
| `mock_scenario` | No | `"decision_refused"` | Mock mode only. Picks a test situation (Test 3) |

### Send it

Copy this whole box into Terminal and press Return:

```bash
curl -s -D - -o /tmp/shopnest.json -X POST http://localhost:5678/webhook/shopnest/tickets -H 'Content-Type: application/json' -d '{"support_ticket_id":"TKT-101","support_ticket_desc":"My order SNX-5521 arrived with a cracked screen. I want a replacement."}' | grep -iE '^HTTP|x-shopnest'; python3 -m json.tool /tmp/shopnest.json
```

The first three lines are the HTTP status and two labels from n8n. The rest is the result, laid out for reading:

```text
HTTP/1.1 200 OK
x-shopnest-route: draft_ready_for_agent
x-shopnest-mode: mock
{
    "schema_version": "result.v1",
    "request_id": "req-245",
    "support_ticket_id": "TKT-101",
    "status": "completed",
    ...
```

**It passed if** the status line says `200 OK`, the route is `draft_ready_for_agent`, and `support_ticket_id` is the ID you sent. Your `request_id` number will differ.

### More tickets to try

These come from the course data file. Change the text between the quotes after `-d` and send again:

- Ticket 2, heavy jargon: `{"support_ticket_id":"2","support_ticket_desc":"Ord SNX-8902 ACH debit failed at checkout, tried 2x. CC also declined. Need NDD before the 15th."}`
- Ticket 18, not even a ShopNest order: `{"support_ticket_id":"18","support_ticket_desc":"Your DoorDash driver was over an hour late and my food arrived completely cold. I want a full refund."}`
- Ticket 23, shorthand: `{"support_ticket_id":"23","support_ticket_desc":"SNX-3301. DOA unit. Need RMA issued. Escalate to L2."}`
- A ticket that should be rejected, with a blank description: `{"support_ticket_id":"99","support_ticket_desc":"   "}`. Expect `HTTP/1.1 400 Bad Request` and the route `rejected_invalid_input`

In mock mode the first three give the same prepared answers, because the stand-in services do not read the text. They show that n8n accepts each format and keeps your IDs. Live mode (HQ06) is where the text matters.

**Typing tip:** do not use an apostrophe (') inside the ticket text, as in "didn't". The command wraps the JSON in apostrophes, so an extra one ends it early. Write "did not" instead.

## Test 3: make things go wrong on purpose

The stand-in services can act out 17 situations, from everything working to timeouts and broken replies. You choose one with the `mock_scenario` field, and the pipeline should send the ticket down the matching lane every time.

Use this command. Change only the word after `S=` at the start, then press Return:

```bash
S=decision_refused; curl -s -D - -o /tmp/shopnest.json -X POST http://localhost:5678/webhook/shopnest/tickets -H 'Content-Type: application/json' -d '{"support_ticket_id":"TKT-001","support_ticket_desc":"Order SNX-1234 has not arrived; please check status.","mock_scenario":"'"$S"'"}' | grep -iE '^HTTP|x-shopnest'; python3 -m json.tool /tmp/shopnest.json
```

| `S=` value | What the stand-in pretends | Expected HTTP | Expected route | Final status |
| --- | --- | --- | --- | --- |
| `success` | Everything works | 200 | `draft_ready_for_agent` | completed |
| `incomplete_ticket` | The decision says the ticket is too vague to act on | 200 | `review_incomplete_ticket` | needs_review |
| `decision_flagged` | The decision is unsure about one of its choices | 200 | `review_decision_flagged` | needs_review |
| `summary_judge_low` | The summary judge gives low scores and a critical flag | 200 | `review_quality_flagged` | needs_review |
| `response_judge_critical` | The reply claims a refund was already made, and the judge catches it | 200 | `review_quality_flagged` | needs_review |
| `judge_verdict_conflict` | A judge says "pass" but gave a score of 2 | 200 | `review_quality_flagged` | needs_review |
| `summary_judge_other_reason` | The summary judge passes the summary but still asks a person to look (a deliberately broken judge reply) | 200 | `review_other` | needs_review |
| `summary_malformed_json` | The summary service sends broken text instead of JSON | 200 | `review_stage_failure` | needs_review |
| `response_upstream_503` | The reply service is down | 200 | `review_stage_failure` | needs_review |
| `summary_judge_no_body` | The summary judge answers with an empty error | 200 | `review_stage_failure` | needs_review |
| `response_judge_timeout` | The reply judge never answers. Takes about 3 seconds | 200 | `review_stage_failure` | needs_review |
| `judge_artifact_mismatch` | The reply judge graded a different draft | 200 | `review_stage_failure` | needs_review |
| `decision_refused` | The decision service refuses the ticket | 422 | `agent_handling_required` | refused |
| `decision_failed_timeout` | The decision service reports that it timed out | 504 | `dependency_timeout` | failed |
| `decision_transport_timeout` | The decision service never answers. Takes about 3 seconds | 504 | `dependency_timeout` | failed |
| `decision_schema_invalid` | The decision answer is missing required fields | 502 | `invalid_upstream_output` | failed |
| `decision_review_lost` | The decision asks for more information but still claims it needs no review | 502 | `invalid_upstream_output` | failed |
| `decision_id_mismatch` | The decision answer belongs to a different request | 502 | `invalid_upstream_output` | failed |

A name that is not in this table is refused straight away: HTTP 400, route `rejected_invalid_input`, and no step runs.

**Why some failures still return 200:** when the decision works but a later step fails, the agent still gets useful partial output, so the ticket goes to a human with the reason attached. When the decision itself fails, nothing after it can run, so the result is `failed` or `refused` with an error code.

### What to look at in each result

- `stage_statuses` shows which of the five steps completed, failed or were skipped. A skipped step always has `null` data: n8n never pretends a step ran.
- `review.reasons` lists every reason a human must look, each starting with the step it came from, for example `response_evaluation:critical_flag:fabricated_completed_action`.
- `error` is filled in only when the final status is `failed` or `refused`. It names the code, for example `PROVIDER_TIMEOUT`.

A good first try: run `decision_refused`, then `response_judge_critical`, and compare the two `stage_statuses` blocks.

## Test 4: run all 29 test cases at once

The 29 cases cover the situations from Test 3, six kinds of bad input (one is a description over the 16,384-character limit), one plain course-format ticket, one blocked test URL, one unknown situation name, two deliberately broken requests from the pipeline to a stand-in (the stand-in must refuse them, as the real service would) and a decision that hides its own need for review. Each case knows its expected route, status, HTTP code and reasons, and every answer must also match the shared contract's final-result shape. Each case gets marked pass or fail. Both ways below take about 15 seconds and should end with **29 of 29 passed**.

### In n8n

1. Go back to **Overview** and open **ShopNest · Mock Scenario Runner (HQ05 tests)**. It has four nodes in a row.
2. Click **Execute workflow** at the bottom. This workflow has only one trigger, so no choice appears.
3. Wait until all four nodes show a green tick. The middle node runs the Orchestrator once per case, so it is the slow one.
4. Double-click **Compare With Expected Routes** and choose **Table** on the right side.

**It passed if** the first row, `SUMMARY`, shows `total` 29, `passed` 29 and `failed` 0. Every other row has `pass` set to true and an empty `failures` list. If a row fails, its `failures` column says exactly what differed, for example `route: expected "dependency_timeout", got "invalid_upstream_output"`.

### From Terminal

The same 29 cases, sent through the webhook like a real client would. Run it from the project folder (the last steps in Before you start):

```bash
cd ~/Documents/cus-690-n8n-server/shopnest-poc && uv run --locked python tests/workflows/run_scenarios.py
```

It prints one line per case and ends like this:

```text
PASS  MOCK-28  400  rejected_invalid_input     Ticket description over HQ27's 16,384-character limit is rejected at intake (no stage is called)
PASS  MOCK-29  502  invalid_upstream_output    Decision comes back completed although it asks for clarification: HQ27 review signal lost, typed invalid output

29/29 scenarios passed (ws2-mock-scenarios.v6)
```

To keep a record for your report, add `--out` with a file name. The file holds every request, result and verdict:

```bash
uv run --locked python tests/workflows/run_scenarios.py --out ~/Desktop/shopnest-test-run.json
```

The case list itself lives in `tests/workflows/scenarios.json` if you want to read what each case sends and expects.

## Test 5: look inside a run

n8n records every run, so you can replay what happened step by step. The pipeline also writes one row per ticket into a data table. Do Test 3 first, so there are some interesting runs to look at.

### The Executions list

1. Open the Orchestrator and click the **Executions** tab at the top.
2. You will see your runs, newest first, each with a status and a time. Click one, for example the `decision_refused` run from Test 3.
3. The canvas appears again, read-only, as it looked during that run. Nodes that ran have a green tick. Nodes that never ran stay grey. In the refused run, both the summary and the reply branches are grey: they were skipped, exactly as `stage_statuses` reported.
4. Double-click a node to see its data from that run. Good ones to open:
    - **POST /v1/decisions**: the raw answer from the decision service, with its HTTP status code
    - **Check Decision Result**: the same answer after n8n checked it, including any reasons it was rejected
    - **Aggregate Final Result**: the finished result and the chosen route

**Important:** a run listed as **Success** means the workflow itself did its job. It does not mean the ticket succeeded. A refused or failed ticket is still a successful run, because the pipeline handled the problem and answered correctly. The ticket's own outcome is in the result.

The Mock Endpoints workflow also fills its own Executions list, about five runs per ticket, one for each stand-in step. That is normal.

### The run log table

1. Go to **Overview** and click the **Data tables** tab.
2. Open **shopnest_ticket_runs**.
3. Each row is one ticket. Find your `TKT-101` ticket from Test 2.

| Column | What it tells you |
| --- | --- |
| `request_id`, `support_ticket_id` | Which run and which ticket |
| `mode`, `mock_scenario` | Mock or live, and which test situation was used |
| `final_status`, `route`, `http_status` | The outcome |
| `stage_statuses`, `stage_sources`, `stage_http` | Per step: its status, whether it was mock or live, and the HTTP code it returned |
| `component_versions` | Which model or stand-in answered each step |
| `review_reasons` | Why a human must look, if at all |
| `result_json` | The complete result, exactly as the caller received it |
| `started_at`, `finished_at` | When the run started and finished |

## Test 6 (optional): live mode

Live mode sends the decision, summary and reply steps to your teammate's Python backend (WS1) instead of the stand-ins. You need two Terminal windows: one keeps the backend running, the other sends tickets. Open a second window with Cmd + N.

The decision, summary and reply steps call WS1 in live mode. The summary and reply grading steps remain on stand-ins, so live results require human review for those evaluations.

### Step 0: set up the live key (once)

The live address only accepts tickets that carry a secret key, so nobody else can spend your API credits through n8n. You make the key once and store it in two places: the project's `.env` file and an n8n credential.

1. Make a random key and add it to `.env` (window 2):

```bash
cd ~/Documents/cus-690-n8n-server/shopnest-poc && python3 -c 'import secrets; print("SHOPNEST_N8N_LIVE_KEY=" + secrets.token_urlsafe(32))' >> .env && grep '^SHOPNEST_N8N_LIVE_KEY=' .env
```

2. In n8n, open **Overview**, then the **Credentials** tab, and click **Create credential**. Pick **Header Auth**. Set **Name** to `X-ShopNest-Live-Key` and **Value** to the text after `=` from the line above. Rename the credential (top left) to `ShopNest live intake key` and click **Save**.
3. Open the Orchestrator, double-click **Live Ticket Intake (Header Auth)**, pick `ShopNest live intake key` under **Credential for Header Auth**, close the node, then click **Save** and **Publish**.

The key never goes into git: `.env` is ignored, and the workflow file stores only the credential's name.

### Step 1: start the backend (window 1)

```bash
cd ~/Documents/cus-690-n8n-server/shopnest-poc && .venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Wait for the line `Uvicorn running on http://127.0.0.1:8000`, then leave this window alone. Each request shows up there as a log line. Press Ctrl + C in this window to stop it.

### Step 2: send a live ticket (window 2)

This is the Test 2 command sent to the live address, with the key from `.env` and `"mode":"live"` added:

```bash
cd ~/Documents/cus-690-n8n-server/shopnest-poc && curl -s -D - -o /tmp/shopnest.json -X POST http://localhost:5678/webhook/shopnest/tickets-live -H 'Content-Type: application/json' -H "X-ShopNest-Live-Key: $(grep '^SHOPNEST_N8N_LIVE_KEY=' .env | cut -d= -f2-)" -d '{"support_ticket_id":"1","support_ticket_desc":"Order SNX-4421 for a Bosch dishwasher. Delivered wrong model. Want replacement.","mode":"live"}' | grep -iE '^HTTP|x-shopnest'; python3 -m json.tool /tmp/shopnest.json
```

### What to expect

| Backend setup | How to set it up | Expected result |
| --- | --- | --- |
| No API keys | Step 1 as written | HTTP 503, route `dependency_unavailable`, error `provider_not_configured: TYPESAFE_API_KEY is not set`. The four later steps are `skipped` |
| Fake models, no keys needed | In window 1, press Ctrl + C, then run `.venv/bin/python tests/workflows/ws1_stub_provider_server.py --port 8000` | HTTP 200, route `review_quality_flagged`, all five steps usable. The fake reply names order SNX-1234, which this ticket does not mention, so the order-number checks flag it. `component_versions` in the run log says `STUB-not-live` |
| Fake models, vague ticket | Same, send `"support_ticket_desc":"not working. please help."` | HTTP 200, route `review_incomplete_ticket`, three missing details listed |
| Real API keys | Add the keys to `.env` (below), then restart Step 1 | HTTP 200 with real labels and real text. The route depends on the ticket |
| Backend stopped | Press Ctrl + C in window 1 and send again | HTTP 503, route `dependency_unavailable`, error mentions `ECONNREFUSED` |
| Key missing or wrong | Send without the `X-ShopNest-Live-Key` line, or skip Step 0 | HTTP 403 `Authorization data is wrong!`. n8n does not start the pipeline, so nothing is spent |
| Live asked on the normal address | Send the Step 2 ticket to `/webhook/shopnest/tickets` | HTTP 400, route `rejected_invalid_input`, every step `skipped` |

The fake-model server runs your teammate's real code and only replaces the two outside AI services. It proves the wiring works, but its text is not real model output.

### Adding API keys later

1. In window 1, open the settings file: `open -e ~/Documents/cus-690-n8n-server/shopnest-poc/.env`
2. Paste the Jev key after `TYPESAFE_API_KEY=` and the OpenAI key after `OPENAI_API_KEY=`, with no spaces or quotes. Save and close.
3. Restart the backend: Ctrl + C in window 1, then run Step 1 again.

Each live ticket makes one Jev call and two gpt-4o-mini calls, so it costs a small amount per ticket. The `.env` file is ignored by git and is never uploaded.

### Several tickets at once

With the backend running (real keys or the fake-model server), this sends course dataset tickets to the live address with the key from `.env` (Step 0) and checks each answer. Without the key it sends nothing and stops with an error. With real keys it costs about $0.001 per ticket; with the fake-model server it costs nothing:

```bash
cd ~/Documents/cus-690-n8n-server/shopnest-poc && .venv/bin/python scripts/live_smoke.py --via-n8n --ids 1 3
```

Each ticket gets one line with its HTTP code, route, status and decision labels, followed by its review reasons. Lines starting with `!` are problems: the answer was not live, lost your IDs, was missing the output of a WS1 step, came from a stand-in for a WS1 step, or never arrived. A ticket number that is not in the dataset is also a problem, and nothing is sent for it. The last line says how many tickets failed, and the full log is saved in the `evidence` folder.

## How to read the result

Every answer has the same shape, whatever happened. Read three things first: `status` (the outcome), `data.stage_statuses` (which steps worked) and `review.reasons` (why a human must look).

### The fields

| Field | What it means |
| --- | --- |
| `request_id` | The run's label: yours if you sent one, otherwise `req-` plus a number |
| `support_ticket_id` | Your ticket ID, copied back. `null` only when the ID itself was invalid |
| `status` | `completed` (all good, ready for an agent), `needs_review` (usable, but a human must check), `failed` (a technical problem stopped it) or `refused` (the decision service declined) |
| `data.decision` | The ticket's classification: `issue_type`, `customer_intent`, `next_action`, `needs_clarification`, `missing_information` |
| `data.agent_summary.text` | The short summary for the support agent |
| `data.customer_response.text` | The draft reply. It is never sent anywhere automatically |
| `data.summary_evaluation`, `data.response_evaluation` | The two grades: four scores from 0 to 4, `critical_flags` and a `verdict` of `pass` or `needs_review`. Pass means every score is 3 or more and there are no flags |
| `data.stage_statuses` | Each of the five steps: `completed`, `needs_review`, `failed`, `refused` or `skipped` |
| `data.mode` | `mock` or `live` |
| `error` | Filled in only for `failed` or `refused`: a `code`, a `message`, and whether a retry could help (`retryable`) |
| `review.required`, `review.reasons` | Whether a human must look, and every reason why, each prefixed with the step it came from |

The `artifact_id` inside each grade always matches the text it graded. If it does not, n8n treats the grade as broken.

### The 11 routes

The route is not in the JSON itself. You see it in the `x-shopnest-route` line of the curl output, in the run log table, and in the last nodes of each execution.

| Route | Status | HTTP | What it means | Queue the ticket goes to |
| --- | --- | --- | --- | --- |
| `draft_ready_for_agent` | completed | 200 | Every step worked and both grades passed. Still a draft a person sends | agent_draft_queue |
| `review_incomplete_ticket` | needs_review | 200 | The ticket lacks key details. The draft asks the customer for them | clarification_queue |
| `review_decision_flagged` | needs_review | 200 | The decision is uncertain, out of scope or suggests escalation | human_review_queue |
| `review_quality_flagged` | needs_review | 200 | A grade failed, or a safety check caught a risky claim in a draft | quality_review_queue |
| `review_stage_failure` | needs_review | 200 | A later step failed or was skipped, so the result is partial | partial_result_queue |
| `review_other` | needs_review | 200 | Any other reason, such as a stand-in step during a live run | human_review_queue |
| `rejected_invalid_input` | failed | 400 | The ticket itself was invalid. No step was called | intake_rejects |
| `agent_handling_required` | refused | 422 | The decision service declined the ticket | agent_handling_queue |
| `dependency_timeout` | failed | 504 | The decision service took too long | ops_retry_queue |
| `dependency_unavailable` | failed | 503 | The decision service is down or not set up | ops_failure_queue |
| `invalid_upstream_output` | failed | 502 | The decision service sent an answer that broke the agreed format | ops_failure_queue |

There is also a twelfth exit, `unexpected`, as a safety net. No test reaches it.

## Troubleshooting

Most problems come from something not running or not published. Check those two first.

| What you see | Why | What to do |
| --- | --- | --- |
| `curl: (7) Failed to connect to localhost port 5678` | Docker or n8n is not running | Start Docker Desktop, run the start command from Before you start, then check `healthz` again |
| `The requested webhook "POST shopnest/tickets" is not registered` | The Orchestrator is not published | Open the Orchestrator and click **Publish** at the top right |
| Every mock ticket returns 502 `invalid_upstream_output`, and the message ends in `(HTTP 404)` | The Mock Endpoints workflow is not published, so the stand-ins do not answer | Open **ShopNest · Mock WS1/WS3 Endpoints (HQ05)** and click **Publish** |
| Terminal shows `dquote>` or `quote>` and waits | The ticket text has an apostrophe, or the paste was cut short | Press Ctrl + C, remove the apostrophe (write "did not", not "didn't") and send again |
| `Expecting value: line 1 column 1` after the command | n8n sent no result back, so there was nothing to lay out | Read the first lines of the output for the HTTP status, then check the two rows above |
| A run takes about 3 seconds | You picked a timeout situation. n8n waits 3 seconds, then gives up (no automatic retries) | Nothing. This is the expected behaviour |
| **Waiting for you to call the test URL** on the Ticket Intake node | You started the webhook trigger in the editor | Click Stop and use the **Run Demo Ticket** play button, or send a ticket to the test address (Test 1) |
| Live: 403 `Authorization data is wrong!` | The `X-ShopNest-Live-Key` header is missing, or does not match the n8n credential | Redo Test 6, Step 0, and check the Live Ticket Intake node uses `ShopNest live intake key` |
| 400 `live mode is only available on the authenticated live webhook` | `"mode":"live"` was sent to the normal address | Send it to `/webhook/shopnest/tickets-live` with the key (Test 6) |
| Live: 503 with `provider_not_configured` | The backend has no API keys | Expected today. Add keys as described in Test 6, or use the fake-model server |
| Live: 503 with `ECONNREFUSED` and port 8000 | The backend is not running | Start it in Terminal window 1 (Test 6, Step 1) |
| `address already in use` when starting the backend | Another server already uses port 8000, often the fake-model server | Press Ctrl + C in the other Terminal window, then start again |
| `.venv/bin/uvicorn: No such file or directory` | The backend's Python setup is missing | Run the setup command below once, then start the backend again |
| `no reply: URLError: [Errno 61] Connection refused` from `live_smoke.py --via-n8n` | n8n is not running, so nothing answers on port 5678 | Start n8n (Before you start) and check `healthz`, then run it again |
| Scenario Runner fails with a missing-workflow error | The runner points at an old copy of the Orchestrator, usually after an import | Double-click **Run Orchestrator per Scenario** and pick the Orchestrator from the Workflow list |
| The Scenario Runner and the Terminal run show a different number of cases | The runner carries its own copy of the case list, and that copy is out of date | Run `python3 tests/workflows/sync_runner_pack.py` in the project folder, then import `workflows/shopnest-hq05-scenario-runner.json` again |

## Quick reference

### Addresses

| What | Address |
| --- | --- |
| n8n editor | http://localhost:5678 |
| n8n health check | http://localhost:5678/healthz |
| Ticket webhook (send tickets here, mock only) | http://localhost:5678/webhook/shopnest/tickets |
| Live ticket webhook (needs the `X-ShopNest-Live-Key` header, Test 6) | http://localhost:5678/webhook/shopnest/tickets-live |
| Ticket test address (only while the editor waits) | http://localhost:5678/webhook-test/shopnest/tickets |
| Stand-in services | http://localhost:5678/webhook/shopnest-mock/v1/... (used by n8n, not by you) |

### Smallest valid ticket

```json
{"support_ticket_id": "TKT-101", "support_ticket_desc": "My order SNX-5521 arrived with a cracked screen."}
```

Optional extras: `"request_id": "my-test-1"`, `"mock_scenario": "decision_refused"`. The public webhook rejects `"mode": "live"`; live mode requires an internal workflow trigger.
Optional extras: `"request_id": "my-test-1"`, `"mock_scenario": "decision_refused"`, and `"mode": "live"` on the live address only.

### Commands

| To do this | Run this |
| --- | --- |
| Start n8n | `cd ~/Documents/cus-690-n8n-server/n8n-local-dev && ./scripts/start.sh` |
| Check n8n | `curl -s http://localhost:5678/healthz` |
| Run all 29 cases | `cd ~/Documents/cus-690-n8n-server/shopnest-poc && uv run --locked python tests/workflows/run_scenarios.py` |
| Start the live backend | `cd ~/Documents/cus-690-n8n-server/shopnest-poc && .venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000` |
| Start the fake-model backend | `cd ~/Documents/cus-690-n8n-server/shopnest-poc && .venv/bin/python tests/workflows/ws1_stub_provider_server.py --port 8000` |
| Send live tickets through n8n and check them | `cd ~/Documents/cus-690-n8n-server/shopnest-poc && .venv/bin/python scripts/live_smoke.py --via-n8n --ids 1 3` |
| Stop a backend | Ctrl + C in its Terminal window |

### Pipeline words

| Word | Meaning |
| --- | --- |
| Stage or step | One of the five AI calls: decision, agent summary, customer response, summary judge, response judge |
| Decision | The classification of the ticket by Jev, TypeSafe's model: issue type, customer intent, next action, missing details |
| Judge | An AI step that grades a text on four scores from 0 to 4 |
| Artifact | A generated text (the summary or the reply) together with its ID |
| Route | The outcome lane a ticket ends in; there are 11 |
| Stand-in (mock) | A fake service that returns prepared answers for testing |
| WS1, WS2, WS3 | The team's workstreams: AI backend, n8n orchestration (your part), evaluation |
| result.v1 | The agreed format of every answer, so all parts of the system read each other the same way |
