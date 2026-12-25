# Twiggy Genie

Order food by talking: in Twiggy's own chat, or from any assistant that speaks MCP. Genie finds dishes that fit your diet,
allergies, budget and time, fills the cart, shows the order, and waits for your yes. Those limits are kept by the server's code,
so no AI model can talk its way past them.

**[Open Twiggy](https://twiggy-gin.vercel.app)** and create an account, or
**[try to break it](https://twiggy-gin.vercel.app/break)**: seven tricks that could fool an AI, run against the live server.

## Connect your own assistant

The MCP server is `https://trail-twiggy-gin.onrender.com/mcp` (Streamable HTTP, one bearer token per user). Get a test token:

```bash
curl -X POST https://trail-twiggy-gin.onrender.com/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Setup for Claude Desktop, Cursor and MCP Inspector, and all 15 tools: [docs/MCP.md](docs/MCP.md).

## How it scores

`python -m evals.run` plays all 40 official intents from start to finish and judges the carts and orders against the dataset, never
against what the agent says.

| Through MCP | Real AI (Groq gpt-oss-120b), 25 December 2026 | Built-in rules, no AI |
|---|---|---|
| Task success | **37/40** | 37/40 |
| The same, when the user accepts an alternative Genie offers | 40/40 | 40/40 |
| Diet, allergen, budget or approval broken | **0** | **0** |
| Tool calls per intent | 5.3 | 5.3 |
| Time per intent, median | 0.8 s, without waiting for free-plan limits | 0.15 s |
| Cost | $0 on free plans, 1.02 model requests and about 1,950 tokens per intent | $0 |

The three failures ask for biryani in Pune and Delhi, where the dataset has none; Genie says so and offers something else. In 29 of
the 40, the AI's own reply led to no dish and Genie's code finished the wish. Gemini comes first in the order but was overloaded, so Groq
answered all 40. Method, which model answered, one failure and what changed: [docs/EVALS.md](docs/EVALS.md).

## Run it

You need Python 3.11 or newer, Node 22 and pnpm 10. On macOS or Linux, use `python3`, `.venv/bin/python` and `cp`.

```bat
cd apps\api
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python -m twiggy
```

```bash
pnpm install
pnpm dev            # in a second terminal, from the repository folder: http://localhost:3000
```

It works without any key, on a temporary database and the built-in rules. For the AI, put a free `GOOGLE_GENERATIVE_AI_API_KEY`,
`GROQ_API_KEY` or both in `apps/api/.env`; for Postgres, set `DATABASE_URL` ([docs/DATABASE.md](docs/DATABASE.md)).
`python -m twiggy.check` says what is set up. Tests need `requirements-dev.txt`: `python -m pytest` and `python -m ruff check` in
`apps/api`, `pnpm test`, `pnpm lint`, and `pnpm --filter @twiggy/genie e2e`. After pulling, restart both programs.

## Read more

| | |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How it is built, and where each rule is enforced |
| [docs/GUIDE.md](docs/GUIDE.md) | Everything it does: voice, Hinglish, group orders, restaurants, riders, and what is simulated |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why it is built this way |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Putting it online for free |

Built by one person. The commits come from more than one GitHub account, all mine: Shravan121005 and taneeshpatel. AI tools were used.

Weather data by [Open-Meteo.com](https://open-meteo.com/) and [MET Norway](https://api.met.no/), maps by OpenStreetMap, photos credited on `/credits`.
