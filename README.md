# Twiggy Genie

Order food by talking: in Twiggy's own chat, or from any assistant that speaks MCP. Genie finds dishes that fit your diet,
allergies, budget and time, fills the cart, shows the order, and waits for your yes. Those limits are kept by the server's code,
so no AI model can talk its way past them.

**[Open Twiggy](https://twiggy-ginnie-final.vercel.app)** with the [test login](#test-logins) or an account of your own, or
**[try to break it](https://twiggy-ginnie-final.vercel.app/break)**: seven tricks that could fool an AI, run against the live server.

[Test logins](#test-logins) · [Feature status](#feature-status) · [Scores](#how-it-scores) · [Setup](#run-it) ·
[AI usage log](#ai-usage-log) · [Architecture](ARCHITECTURE.md) · [GitHub repository](https://github.com/taneeshpatel/Twiggy_Ginnie_Final)

## Test logins

| For | How |
|---|---|
| The website | [Sign in](https://twiggy-ginnie-final.vercel.app/login) with `demo@example.com` and `Tiffin-Demo-2026!` |
| The MCP server | Get a token with the command below. Each call makes a new user |

The demo customer is vegetarian, allergic to peanuts, in Bengaluru, with a usual budget of ₹500 and one delivered order. Everyone who uses this
login shares its cart, chats and daily AI messages, and nobody can change its password or delete it. For a clean start, [sign up](https://twiggy-ginnie-final.vercel.app/signup): any email will do, and none is sent.

### Test token, and connecting your own assistant

The MCP server is `https://twiggy-ginnie-final.onrender.com/mcp` (Streamable HTTP, one bearer token per user). Get a test token:

```bash
curl -X POST https://twiggy-ginnie-final.onrender.com/api/eval/token -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Setup for Claude Desktop, Cursor and MCP Inspector, and all 15 tools: [docs/MCP.md](docs/MCP.md).

## Feature status

As of 25 December 2026. "Live" means that it was tried on the live site.

| | Feature | Status |
|---|---|---|
| M1 | Sign-up, sign-in, and a profile with address, diet, allergens and budget | Done, live |
| M2 | Search with filters and ETA, menus, carts, order steps by a simulator, closed restaurants | Done, live |
| M3 | MCP server: the 8 required tools and 7 more, typed, one token per user | Done, live with MCP Inspector. The Claude Desktop and Cursor setups are written down, but not confirmed in those apps |
| M4 | Genie: orders over several messages, asks when unclear, preview and yes before every order | Done, live. A model can still misread an unusual sentence |
| M5 | Diet, allergens, limits, a second yes above ₹2,000, hidden instructions ignored: all in code | Done, live. 0 violations in the evals |
| M6 | Eval script for all 40 intents | Done: 37/40 with real AI |
| G1 | Streamed replies with a tool-call trace | Done, live |
| G2 | "Your usual" from past orders | Done, live |
| G3 | Order tracking pushed into the chat | Done, live |
| Bonus | Hinglish, group orders by link, suggestions by weather and time of day | Done, live |
| Bonus | Voice in and out | Built. An early try with a real microphone misheard noise. That was fixed, but **not yet confirmed with a real microphone** |
| Extra | Sign in with Google | On, but not yet confirmed with a real Google account |
| Extra | Pages for restaurants, riders and the admin | Built and tested in a browser. On the live site they need the admin's approval, so there is no test login for them |

Not included: real payments, emails (so no "forgot password") and OAuth for MCP.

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

**Settings.** [`apps/api/.env.example`](apps/api/.env.example) lists and explains every setting of the server; copied to `apps/api/.env`, it works as it
is, without any key, on a temporary database and the built-in rules. The website needs a file only if the server isn't on port 4000:
[`apps/genie/.env.example`](apps/genie/.env.example), copied to `apps/genie/.env.local`. Git ignores both copies, so keys stay out of the repository.

For the AI, put a free `GOOGLE_GENERATIVE_AI_API_KEY`, `GROQ_API_KEY` or both in `apps/api/.env`; for Postgres, set `DATABASE_URL` ([docs/DATABASE.md](docs/DATABASE.md)).
`python -m twiggy.check` says what is set up. Tests need `requirements-dev.txt`: `python -m pytest` and `python -m ruff check` in
`apps/api`, `pnpm test`, `pnpm lint`, and `pnpm --filter @twiggy/genie e2e`. After pulling, restart both programs.

## AI usage log

Claude Code wrote nearly all of the code, tests and documents from my instructions. I decided what to build, chose the design, tried the app,
reported faults, merged the pull requests and ran the evals with real models. One example: in one eval run, "make it two" with an empty cart
got no question back. After the fixes, the score went from 35/40 to 37/40.

What I asked for in my own words, where I overruled the AI, and what it got wrong: **[docs/AI_USAGE.md](docs/AI_USAGE.md)**.

## Read more

| | |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diagram, data model, trade-offs, and where each rule is enforced |
| [docs/GUIDE.md](docs/GUIDE.md) | Everything it does: voice, Hinglish, group orders, restaurants, riders, and what is simulated |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Why it is built this way |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Putting it online for free |

Built by Taneesh Patel. AI use: [docs/AI_USAGE.md](docs/AI_USAGE.md).

Weather data by [Open-Meteo.com](https://open-meteo.com/) and [MET Norway](https://api.met.no/), maps by OpenStreetMap, photos credited on `/credits`.
