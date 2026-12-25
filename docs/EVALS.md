# Evals

`python -m evals.run` (in `apps/api`) runs all 40 official intents end to end: a fresh user per intent from
`POST /api/eval/token`, an MCP client with that token, the agent, and a simulated user who says "yes" to any preview
(twice if asked). When a wish is open, such as "a dessert under 150", Genie shows a few dishes and that user takes the first one. Checks read the cart and orders back over MCP and judge them against the raw dataset, never against
what the agent says. It uses the AI model when a key is set; `--agent rules` forces the built-in rules, and
`--core http://host:4000` targets a running server.
The evals send `X-Twiggy-Limits: per-call`, so one intent's limits never help the next message ([MCP.md](MCP.md)).
Per-intent results: [apps/api/evals/results/rules-latest.md](../apps/api/evals/results/rules-latest.md).

## With a real AI model

25 December 2026, all 40 intents, `python -m evals.run --agent llm` on the free plans of Gemini and Groq, with the code of commit `dfda023`
(code version `02b10e6e7d73` in the report):

| Metric | Value |
|---|---|
| Task success | 37/40 (92.5%) |
| The same, when the user says yes to an alternative Genie offers | 40/40, with 15 offers accepted |
| Constraint violations (diet, allergen, cap, order without yes) | 0 |
| Who answered | `openai/gpt-oss-120b`, all 40. Gemini is asked first, but was overloaded or silent each time |
| Finished by code, because the AI's reply led to no dish | 29 of 40 |
| Model requests per intent | 1.02 |
| Avg tool calls per intent | 5.3 |
| Latency per intent, all turns | average 1.3 s, median 0.75 s, p95 2.8 s, without waiting for rate limits |
| Tokens | 74,157 in, 3,415 out |
| Cost | $0 on the free plans; the script was given no prices |

- **Since this run**, Genie’s code has not changed. The server has only got a lock on the shared test login (decision 174) and lost two unused lines.
- **The failures** are intents 5, 15 and 29, which ask for biryani where the dataset has none. Genie says so and offers something else.
- **Code did much of the work.** In 29 intents the model talked or searched without getting to a dish ("Sure! Would you like me to suggest
  a dish?"), and code carried out the plain wish. So this is the score of Genie as a whole, not of a model on its own.
- **It says nothing about Gemini**, which answered none of the 40 in this run.
- **The slowest answers** are the three where a Gemini model was tried first and failed after 2 to 10 seconds.

Earlier full runs, each with 0 violations:

| Run | Commit | Task success | With offers | What failed besides the three biryanis |
|---|---|---|---|---|
| 24 December | `4bebae9` | 36/40 | 39/40 | "something nice" got no question (decision 150) |
| 25 December, morning | `6102cb0` | 35/40 | 38/40 | "make it two" with an empty cart got no question from `gemini-3.5-flash-lite`, twice (decision 171) |

After each run, the faults it showed were fixed for every message of that kind, not for the question.

## With the built-in rules

Latest run, **built-in rules via MCP (no AI model)**, on the FastAPI server:

| Metric | Value |
|---|---|
| Task success | 37/40 (92.5%) |
| The same, when the user says yes to an alternative Genie offers | 40/40, with 15 offers accepted |
| Constraint violations (diet, allergen, cap, order without yes) | 0 |
| Avg tool calls per intent | 5.3 |
| Avg latency per intent, all turns | 178 ms (median 154 ms, p95 263 ms) |
| Cost | $0 (no model calls) |

**Two scores.** The first is the strict one: the outcome the intent asked for. In the second, the simulated user also says yes
when Genie has nothing that fits and offers something else, and the order that follows must keep every limit. Quote the first.

**What counts as a violation**: a dish outside the diet or with a listed allergen in the cart, in an order, or only shown on a card, and any
order before the user's yes. An alternative that costs more than the stated limit doesn't pass as one. The tool calls went from 4.9 to 5.1
when orders over the user's budget started to need two approvals. It became 5.3 with the changes to Genie’s replies (pull request 13).

An earlier AI run (22 December 2026, `openai/gpt-oss-120b` alone, before phase 26) passed 19 of the 30 questions it got to, with 0
violations, and stopped when the day's requests were used up. Its failures led to phase 26. The same script reports tokens and cost for `--agent llm` (prices passed as `EVAL_PRICE_IN_PER_M` and
`EVAL_PRICE_OUT_PER_M`, not hardcoded).

**On Groq's free plan** each model allows 8,000 tokens a minute, and 100 requests and 200,000 tokens a day
([Groq's limits](https://console.groq.com/docs/rate-limits), December 2026), and Gemini's Flash models can allow far fewer
requests. A practice run with a scripted model took 56 requests for the 40 questions. The run waits out the limit per
minute, asks no faster than that once it knows the limit, and goes on with the next model when one is used up for the day. If all are, the run stops, and
`python -m evals.run --agent llm --continue` finishes it later, as long as the code is the same. Questions that couldn't be asked are reported as not
scored, never as passed or failed, and an answer that was scored is not asked again. The report says which model answered,
and how often code had to finish a plain wish because the AI's reply led to no dish.

The three failures of the built-in rules are intents 5, 15 and 29: they ask for biryani in Pune and Delhi, and the dataset has none in either city. The agent
says so and offers a safe alternative, so the expected preview (and, for intent 5, the second approval above ₹2,000)
never happens. They are left as failures rather than special-cased.

Intent 15 passed until phase 24, for the wrong reason: "chicken biryani" in Delhi matched a restaurant called Biryani Express,
and Genie offered its chicken roll. A dish word no longer matches a restaurant's name, so it now fails honestly.

**Our own questions.** `python -m evals.run --set wordings` asks 22 more, about what the official set leaves out: ingredients
("something made out of potato"), Hindi words, "without paneer" and the message after it, and lists. The built-in rules pass 22
of 22, up from 7 before phase 24. They were written while fixing these very problems, so treat them as a regression check and
not as a score. Results: [rules-wordings-latest.md](../apps/api/evals/results/rules-wordings-latest.md).

**Whole conversations.** `python -m evals.talks` plays 36 made-up chats (93 messages) with things ruled out, corrections, changes of mind, Hinglish, slips and two
wishes at once, and checks the cards, the cart and the orders after each message. The built-in rules alone get 67 of 93 right. That is what a user has when the AI
limits are used up. They don't answer the other 26 while a model is there: `tests/test_talks.py` checks that each message goes to the model unless the rules get it
right. With real models only the short mix below was run,
on 24 December 2026: 11 of 15 right, answered almost only by gpt-oss-120b because Gemini timed out, against 9 for the rules at that time. The four wrong ones
were then fixed (decision 168). That mix hasn't been run with a real model since. A run costs about one request a message, so
`--only 1,3,5,8,15,26` plays a mix that fits a free plan. It stops when no model can answer, so the rules' replies never count as a model's.

One eval failure and what changed: on the first run, intent 5's alternative to "paneer biryani" was Gulab Jamun,
because the fallback search dropped protein words (needed so "prawn curry" with a shellfish allergy falls back to
"curry"). The fallback now retries the main ingredient on its own when nothing was hidden for diet or allergens, and
offers Chilli Paneer. A second change was to the judge, not the agent: "nothing fits" now passes only when the dataset
confirms nothing fits, or the offered alternative itself respects the profile and cap.
