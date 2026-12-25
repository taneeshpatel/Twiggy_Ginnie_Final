# Progress

| Phase | Scope | Status |
|---|---|---|
| 0 | Contracts: schemas, error codes, stream events, policy, ETA, injection scanner, dataset checks | Done (frontend-side). Repo scaffold, CI |
| 1 | Frontend on replaceable data: auth, onboarding, chat, trace, cart, preview, tracking, browse, orders, settings | **Done** |
| 2 | Database, identity, live catalogue (Core API) | **Done** (branch `phase-2-core-api`) |
| 3 | Search, policy, live cart on the server | **Done** (branch `phase-3-cart-policy`) |
| 4 | Checkout, cancellation, tracking (SSE) | **Done** (branch `phase-4-checkout-orders`) |
| 5 | Remote MCP server at `/mcp`, `POST /api/eval/token` | **Done** (branch `phase-5-mcp`, see `docs/MCP.md`) |
| 6 | Genie on an LLM via the MCP tools | **Done** (branch `phase-6-genie-agent`; Gemini path tested with a scripted model, not yet with a real key) |
| 7 | Release candidate, evals on all 40 intents | **Done** (branch `phase-7-evals`; rules agent 38/40 (95.0%), 0 violations; LLM run pending a key) |
| 8 | Personalisation and bonuses | **Done** (branch `phase-8-bonus`: group orders, Hinglish, memory; voice from phase 1; weather not built) |
| – | Backend moved from Node to FastAPI (`apps/api`) | **Done** (branch `claude/project-thread-3hh73d`; no live model key or Windows run yet) |
| 10 | Google sign-in beside email sign-in | **Done** (branch `phase-10-google-sign-in`; needs an OAuth client, see `docs/GOOGLE_SIGN_IN.md`) |
| 11 | Postgres as the database, with migrations | **Done** (branch `phase-11-postgres`; setup in `docs/DATABASE.md`; needs a `DATABASE_URL`) |
| 12 | Food delivery storefront: browse, search, checkout, tracking, addresses, favourites, ratings | **Done** (branch `claude/project-thread-7zdvx6`) |
| 13 | Three-sided plan, part 1: bug fixes, sign-in required, one mode, settings check, fewer database trips | **Done** (branch `phase-13-foundation`) |
| 14 | Three-sided plan, part 2: green and mango look on every customer page, Genie docked at the right | **Done** (branch `phase-14-green-look`) |
| 15 | Three-sided plan, part 3: accounts for restaurants, riders and admin, and one engine for every order step | **Done** (branch `phase-15-order-engine`); screens follow in 16 and 17 |
| 16 | Three-sided plan, part 4: order board, menu, stock, opening switch, staff, requests | **Done** (branch `phase-16-restaurant-side`) |
| 17 | Three-sided plan, part 5: rider offers, pickup, live map, delivery code, cash | **Done** (branch `phase-17-delivery-side`) |
| 18 | Three-sided plan, part 6: Genie as a LangGraph graph, saved chats, answers about the restaurant and rider | **Done** (branch `phase-18-genie-langgraph`); the 40 intents still need a run with a real AI key |
| 19 | Three-sided plan, part 7: admin pages for stuck orders and riders, final checks, setup tried from a clean folder | **Done** (branch `phase-19-admin-final-checks`) |
| 20 | Fixes from the first run with a real Groq key: rate limits, null fields, fewer tokens, fair evals | **Done** (branch `phase-20-groq-limits`); a full AI score is still to come |
| 21 | One model request per order, used-up models are skipped, Gemini first, OpenRouter as an option | **Done** (branch `phase-21-fewer-requests`); not yet run against the real models |
| 22 | Context before each request, better and shorter answers, guardrails around the model, Gemini and Groq only | **Done** (branch `phase-22-answers-guardrails`); not yet run against the real models |
| 23 | Ordering by chat made reliable, a notice when the server is older than the website, one message at a time, press-to-talk voice | **Done** (branch `phase-23-reliable-chat-orders`); not yet run against the real models or a real microphone |
| 24 | Food by ingredient and kind in English and Hindi, exclusions that last, own eval questions, demo speed named | **Done** (branch `phase-24-food-understanding`); not yet run against the real models |
| 25 | Ready for free hosting | **Done** (branch `phase-25-put-online`); accounts still to be made, see `docs/DEPLOYMENT.md` |
| 26 | Fixes from the first long run with a real model: refused calls, wishes without a dish, pacing, which models answer | **Done** (branch `phase-26-real-model-fixes`); a new full AI run is still to come |
| 27 | New look, orange and white; Genie as a robot with a pop-up chat | **Done** (branch `claude/project-thread-dfbbmt`), waiting for review |
| 29 | Repairs from judging the project from outside, “Try as a guest”, weather suggestions, `/break`, shorter README | **Done** (branch `claude/project-thread-n5zfng`; no real AI model, Open-Meteo or live site tried yet) |
| 30 | Open wishes show choices, a limit the user can raise, fewer AI requests, guest accounts removed | **Done** (branch `claude/project-thread-n5zfng`; no real AI model tried yet) |
| 31 | Better replies: questions, complaints, “none of these”, groups, why nothing fits | **Done** (branch `claude/project-thread-n5zfng`; no real AI model tried yet) |
| 32 | Fixes from the technical audit: two approvals counted by the server, limits that outlast a refusal, lint, Python 3.11 | **Done** (branch `claude/project-thread-7d16ka`; no real AI model tried yet) |
| – | After the first live tests: replies, voice, weather, order status, hearts on dishes, prompt injection, Google sign-in | **Done** (pull requests 5 to 12). The last full AI eval run: 37/40, 0 violations. A sign-in with a real Google account and a real microphone are still to come |
| 9 | Release | **Live**: [website](https://twiggy-gin.vercel.app) and [MCP server](https://trail-twiggy-gin.onrender.com/healthz) |

## Phase 1 exit check

- Acceptance journey (preview → refused “make it two” over the cap → preview again → yes → exactly one order →
  reload keeps the order) passes in Playwright on desktop and mobile.
- ₹2,000 rule: first yes asks again, no order exists until the second.
- Injected description on R007 is stripped and flagged.
- Unit tests: 66 across contracts and the app, including all 40 official intents with no diet or allergen violation in
  any cart and no order placed without a yes.
