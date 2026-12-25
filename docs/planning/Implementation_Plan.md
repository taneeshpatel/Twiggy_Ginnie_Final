# Twiggy Genie | Phase-wise implementation plan

**Build one complete order first.** Start with shared contracts and a clickable frontend. Replace the mock operations with a working commerce backend, prove the remote MCP flow independently, then connect Genie. Use the same acceptance scenario at each step so a failure can be traced to the layer that introduced it.

This is a proposed build schedule for one developer. The day estimates assume focused full days, an available model key and no existing implementation. Use the completion checks to decide when to move on. The original brief takes precedence over design defaults.

## 1. What changes after comparing the two plans

| Decision | Uploaded plan | Earlier architecture | Combined decision |
|---|---|---|---|
| Delivery order | Core first, UI and agent together on day 4 | Backend first, UI on days 11–13 | Define payloads first and prototype the critical UI on day 1. Integrate real commerce before the model. |
| Stack | Next.js, Express, TypeScript, Zod, Drizzle, AI SDK | Next.js, FastAPI, Pydantic, SQLAlchemy, LangGraph | Use the TypeScript plan for a new build. Share schemas across UI mocks, HTTP, MCP and tests. Keep one agent implementation. |
| Deployment | Core and Genie deployed immediately | Early MCP deployment, later final release | Deploy empty services on day 1, make the required contract public on day 6, then rerun smoke tests after every deploy. |
| Approval | Model never receives placement or cancellation tools | Explicit state machine and transactional order creation | Keep both. Bind approval to the displayed preview, version and distinct user events. |
| Safety | Central policy engine, catalog index and labelled menus | Revalidate every write, omit untrusted prose, atomic swaps | Use safe recommendations, structured menu eligibility, database checks on writes and one transactional swap. |
| Price and delivery | Inclusive pricing, 18 km/h with 1.35 road factor | 25 km/h directly, configurable simulator | Use one documented ETA function everywhere. Adopt the uploaded assumptions and test boundary values. |
| Evals | Typed checks, first 40-intent run on day 5 | Broader failure scenarios, full evaluation late | Map every expectation on day 1. Test real MCP before AI, then run all 40 through Genie before bonus work. |
| Scope | Seven-day sprint, group orders optional | 21 days, 200 proposed cases, operational dashboard | Reserve 10 days for core and first results, five further days for extras and release. Track risk coverage instead of an arbitrary test count. |

**If a FastAPI backend already exists**, preserve it and generate TypeScript types from OpenAPI. Keep the same phase boundaries. Rewriting working commerce logic for language consistency would add avoidable work.

## 2. Architecture and ownership

| Package | Owns | Boundary |
|---|---|---|
| apps/genie | Next.js screens, authenticated chat route, streaming, deterministic turn controller, MCP client | No direct commerce database access. Chat actions use the remote tools. |
| apps/core | Express REST, official TypeScript MCP SDK at /mcp, authentication, SSE, simulator worker | REST and MCP are adapters over the same services. |
| packages/contracts | Zod schemas, typed errors, fixtures, stream event shapes | No credentials or database imports. |
| packages/domain | Catalogue search, eligibility, pricing, cart, approval and orders | Models cannot override policy decisions. |
| packages/db | Drizzle migrations, repositories, seed report, transactions, scheduled transitions | PostgreSQL owns authoritative state. |
| packages/evals | Official intent adapter, deterministic follow-ups, direct MCP tests, report generator | Expected outcomes stay outside the agent context. |

Use one Next.js deployment, one persistent Core deployment and PostgreSQL. Run the restartable simulator alongside Core initially. Add a separate worker or cache when measurements justify it. Keep bearer credentials and confirmation secrets on the server side of Genie. External clients receive their own scoped credentials.

## 3. One acceptance journey, four passes

Use a synthetic open restaurant with a ₹249 spicy vegetarian dish, no listed peanut and a 24-minute ETA. This test fixture is separate from official evaluation data.

1. Ask for spicy vegetarian food under ₹300 within 30 minutes, excluding peanuts. Show a compliant preview.
2. Say “make it two”. The proposed ₹498 exceeds the cap. Keep the original quantity, withdraw the old approval prompt and offer a cheaper option. No order exists.
3. Return to one serving and preview again. Say “yes”. Exactly one order exists. Repeat the same submission and verify no duplicate.
4. Refresh the page during preparation. Recover the cart and current order from the server. Show status through delivery.

Run it with frontend fixtures, real REST, a real MCP client and finally natural-language Genie. The deployed official suite must choose real catalogue results and report infeasibility honestly.

## 4. Phase-by-phase backlog

### Phase 0 | Day 1 morning | Contracts, test data and deployment

- [ ] After brief unlock, create the required public repo. Scaffold pnpm workspaces, CI, environment examples, migrations and health checks. Deploy both apps without credentials in Git.
- [ ] Define Dish, EligibleDish, Cart, Preview, Order, PolicyError and StreamEvent schemas. Include cart version, currency units, ETA in minutes, eligibility reasons, expiry and approval stage. Keep the preview secret out of browser-visible events.
- [ ] Freeze the test endpoint and eight tool names below. Add valid and invalid fixtures for each. Parse all 40 intents, enumerate every expect key and fail the adapter on unknown keys.
- [ ] Build fixtures for an empty cart, conflicting allergy, closed restaurant, expired preview, high total, changed quantity and a disconnected stream.

**Exit check** CI validates fixture schemas and both deployed health endpoints respond. The evaluation adapter accounts for every official row.

### Phase 1 | Day 1 afternoon–2 | Frontend with replaceable data

- [ ] Build a responsive chat workspace with desktop cart panel, mobile cart drawer, profile onboarding, restaurant and dish cards, tool activity, checkout preview, order timeline and history.
- [ ] Use a single typed client interface with mock handlers. Replay text chunks, tool start/end, cart changes, preview, policy errors and status events. Make mock mode visibly identifiable and disable it in deployed production builds.
- [ ] Show quantity, total, ETA, delivery address, diet, listed allergens and warnings together before approval. Support keyboard navigation, editable quantities and accessible status messages.
- [ ] Disable duplicate submits. On edit, expiry or conflict, immediately disable stale approval controls. Render “Checking order status” after uncertain placement. Never invent a success event.

**Exit check** A Playwright test completes the acceptance journey on desktop and mobile. A second test covers ₹2,000 and ₹2,001, including a rejected second confirmation. Stop UI polish here until real data is connected.

### Phase 2 | Day 3 | Database, identity and live catalogue

- [ ] Create users, profiles, addresses, sessions, restaurants, dishes, carts, cart items, confirmations, orders, order items and events. Add ownership constraints, restricted database roles and isolation tests.
- [ ] Import JSON transactionally, cross-check CSV and preserve original IDs. Make seeding repeatable. Verify 120 restaurants, 3,000 dishes, six cities, nine closed restaurants and the eight known injection examples. Flag discrepancies and preserve original descriptions for audit.
- [ ] Implement signup, login, logout, profile edits, per-user MCP credentials and the fresh-user evaluation endpoint. Document deterministic city coordinates for test profiles lacking addresses.
- [ ] Connect onboarding and real catalogue browsing. Use the authenticated identity for every private query. Verify two users cannot access each other’s carts, orders or event streams.

**Exit check** Re-seeding preserves counts. Two identical evaluation requests create different users with empty isolated carts. The UI displays real R001 and its actual menu.

### Phase 3 | Day 4 | Search, policy and live cart

- [ ] Filter at dish level by city, cuisine, veg type, Jain flag, allergens, spice, price, rating, availability and ETA. Rank only eligible results. Return matching dish IDs, payable prices and ETA.
- [ ] Persist explicit exclusions, maximum total and deadline with the active shopping context. Combine exclusions with profile restrictions. Omitted fields in a follow-up cannot erase a cap. Unclear requests trigger one question.
- [ ] Implement add, absolute quantity update, remove, clear and atomic replacement. Require agreement before switching restaurants. Increment the cart version after successful mutations. Recalculate all money in integer paise.
- [ ] Wire the frontend to real cart responses. Show policy errors and alternatives. Keep the previous cart unchanged after a rejected replacement. Revalidate after profile changes.

**Exit check** A direct API request cannot add a forbidden dish. A two-serving change exceeding the cap leaves one serving. Querying a restaurant with no eligible dish returns an honest empty result.

### Phase 4 | Day 5 | Checkout, cancellation and tracking

- [ ] Create a five-minute, single-use preview tied to user, cart version, line quantities, prices, constraints, address and profile version. Use the database clock. A fresh preview supersedes the previous one for that cart.
- [ ] On placement, lock affected rows in a consistent order, check current state, reprice, verify restrictions and atomically consume the preview, create the order, close the cart and write its first event. Enforce a unique order per confirmation.
- [ ] Store a request key for retry reconciliation. An identical retry retrieves the existing outcome. A conflicting replay cannot create another order. After a timeout, look up the result before attempting recovery.
- [ ] Persist scheduled transitions through PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED. Serialize cancellation against transitions. Resume after restart. Emit ordered SSE events with reconnect and polling fallback.

**Exit check** Complete an order without an LLM. Race two placement requests, close a restaurant after preview, change an address and restart the worker. Expect one order in the race, blocked stale previews and continuous tracking.

### Phase 5 | Day 6 | Remote MCP contract

- [ ] Expose typed input and output schemas through Streamable HTTP at exactly /mcp. Authenticate each request, check resource ownership and return actionable typed errors. Avoid redirect-dependent endpoints.
- [ ] Map tools directly to Phase 3–4 services. Do not duplicate business rules. Add update_cart_item, clear_cart, get_profile and replace_cart_item for multi-turn edits.
- [ ] Test tools/list and the entire flow with a new bearer token from a separate MCP client. Verify Inspector against the deployed URL. Save sanitized evidence and exact setup steps.
- [ ] Run direct tests for missing, expired, foreign, stale and replayed confirmation IDs, oversized orders, injection-bearing restaurants and cross-user cancellation.

**Exit check** A reviewer can get a token, discover the eight tools and order, track and cancel on the public endpoint without opening Genie. This is the checkpoint before AI integration.

### Phase 6 | Days 7–8 | Genie integration

- [ ] Add a server-side AI SDK controller. Load current profile, cart and pending state, extract a structured intent, resolve references, select permitted tools, validate results and stream grounded cards. Keep the full shopping context outside model summaries.
- [ ] Use the remote MCP endpoint with the current user's credential. The model sees only approved tools. The controller exclusively handles placement and cancellation after consent. Render tool outcomes from actual results.
- [ ] Persist pending preview, prompt ID, expiry, approval stage and last processed user message ID. Bind clicks and replies to the current conversation. A repeated message cannot count as two approvals.
- [ ] Handle “make it two” differently for empty, single and ambiguous carts. Interpret “yes, but make it cheaper” as an edit. Ask one question when a safe action cannot be resolved. Apply the same logic to Hindi and Hinglish.
- [ ] Bound model turns and read retries. If the model fails, preserve the cart and offer manual controls. After any uncertain write, refresh authoritative state before proceeding.

**Exit check** Run the acceptance journey against the deployed model. Inspect the trace to prove Genie used /mcp. A malicious model output cannot invoke checkout directly. Run the first full 40-intent evaluation and record failures.

### Phase 7 | Days 9–10 | Mandatory release candidate

- [ ] Fix failures by category. Add a regression for every issue before changing behavior. Record one actual failing trace, root cause, fix and passing rerun for the walkthrough.
- [ ] Run official intents end to end with fresh users. Separately test direct MCP, simultaneous writes, expired sessions, service restarts and stale approval buttons. Include cases where the model proposes an invalid action.
- [ ] Publish measured results, limitations, setup, tool contracts, deployment URLs, diagram and approval rationale in README.md and ARCHITECTURE.md. Verify from a clean checkout.
- [ ] Deploy a stable version and keep a rollback tag. Rehearse the demo with the actual public endpoint.

**Exit check** M1–M6 have reproducible evidence. All 40 official cases are accounted for, including failures. Treat any observed unauthorized order or diet/allergen violation as a release blocker. Preserve this build before extending scope.

### Phase 8 | Days 11–14 | Personalization and all bonuses

| Day | Deliverable | Proof |
|---|---|---|
| 11 | G2 memory from delivered orders, Hinglish and time-based suggestions | “Wahi manga de” proposes a valid usual meal. A newly added allergy blocks an old favourite. |
| 12 | Speech input and output, weather-aware ranking | Show recognized text. Low-confidence quantities require clarification. Microphone denial and weather timeout leave text ordering usable. |
| 13 | Group invite links, authenticated membership, per-person cart lines, split totals | An expired invite fails. Each participant edits only their own lines. Private allergen details stay private. |
| 14 | Host-only approval, shared dish restrictions, group concurrency and live updates | A participant edit invalidates the host preview. Two hosts or tabs cannot create duplicate orders. Shared dishes respect every affected participant's restrictions. |

**Exit check** Demonstrate each capability live with a fallback. G1 streaming and G3 live tracking already ship in the mandatory build. Keep incomplete extras behind independent flags.

### Phase 9 | Day 15 | Release and walkthrough

- [ ] Rerun the suites on the final public deployment. Verify secret redaction, database migrations, readiness, streaming through the proxy and rollback. Record commit, model, dataset version and environment.
- [ ] Publish final measured numbers and a three-minute demo. Show constrained discovery, a rejected edit, a fresh preview, confirmation, tracking and one live bonus. Keep a second high-value demo ready.
- [ ] Rehearse why confirmations live in code, how ambiguity is resolved and one real eval regression. Verify repo visibility and creation after unlock.

**Exit check** A reviewer can reproduce the build and evaluation using only the published instructions.

## 5. Contract and policy decisions to settle before coding

### Required public interface

`POST /api/eval/token` accepts a profile like `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}` and returns `{"token":"..."}` for a new user. Support veg, jain, eggetarian and nonveg. Use `Authorization: Bearer <token>` on `/mcp`. Never require Genie cookies for the external client.

| Tool | Minimum useful contract |
|---|---|
| search_restaurants | Optional filters → eligible restaurants with dish IDs, prices and ETAs |
| get_menu | restaurant_id → dishes, restrictions and availability |
| add_to_cart | dish_id and quantity → authoritative versioned cart or typed rejection |
| view_cart | No required inputs → current cart, issues, total and ETA |
| preview_order | Current cart → summary, confirmation_id, expiry, warnings and required next step |
| place_order | confirmation_id, plus elevated acknowledgement when requested → order ID and status |
| track_order | order_id → status, sequence and ETA |
| cancel_order | order_id → final cancellation outcome or current state and reason |

### Proposed defaults and conflicts

- **Diet** Veg permits vegetarian dishes. Jain also requires the Jain flag. Eggetarian adds egg. Nonveg permits all types subject to exclusions. Keep peanut and tree nut distinct. Unverifiable allergy-sensitive requests require clarification or refusal. Catalogue labels cannot establish cross-contact safety.
- **Money** Free delivery and inclusive pricing for the simulator. Use INR at the tool boundary and paise internally. “Under ₹300” is strict. “At most ₹300” is inclusive. Compare against the entire payable cart. A stated hard cap blocks excess. A default-budget overage requires an explicit, scoped acknowledgement. Do not silently add the uploaded ₹10,000 cap as a brief requirement.
- **High value** Above ₹2,000, require two distinct approvals in Genie after the exact preview. A separately requested budget change does not count. For external MCP, return an elevated challenge and require an explicit second acknowledgement bound to the amount and preview. An amount echo alone cannot prove human consent. If independent proof is needed, use a signed-in approval page. Document additional inputs and test ordinary placement with only the required ID.
- **Availability** Use dataset is_open as the simulation snapshot. Optional IST hours may further restrict availability and must handle 18:00–02:00. A false flag always wins. Recheck on every write.
- **ETA** Use maximum prep minutes plus ceil(Haversine km × 1.35 × 60 / 18). These travel assumptions are configurable simulator estimates. Search, preview and checkout share one calculator.
- **Injected data** Preserve raw text, omit descriptions from model-facing results, escape UI text and test all eight known records with detection disabled. The IDs belong in tests only. The external server can enforce only the constraints it receives or already holds.
- **Ambiguous dataset entry** Official intent 6 requests Spice House 7. R007 is Dosa Junction 7. Do not manufacture a match. Report the discrepancy and separately test a real injected restaurant.
- **Cancellation** Proposed cutoff is before PREPARING. Require a fresh confirmation in Genie and recheck owner and status in the transaction.

## 6. Evidence and fallback schedule

| Rubric | Evidence to retain |
|---|---|
| Auth and data model, 10 | Repeatable seed report, migrations and two-user isolation tests |
| Commerce, 15 | ETA fixtures, lifecycle restart, cancellation race and closure-after-preview test |
| MCP, 20 | Deployed URL, Inspector trace, schemas and confirmation rejection tests |
| Agent, 20 | Real follow-up transcripts, one-question clarification and preview-before-yes proof |
| Guardrails, 15 | Direct tool rejections, database assertions, injection tests and budget boundaries |
| Evals, 10 | Per-case JSON, aggregate results, reproducible command and failure history |
| Engineering, 10 | CI, fresh install, release tag, README, architecture and demo |
| Bonus, up to 30 | Working deployment with voice, Hinglish, groups and contextual recommendations |

**Measurement rules.** Count success only when the expected task and applicable constraints both pass. Check intermediate writes as well as final state. A blanket refusal cannot pass a feasible ordering task. Report failed and timed-out cases in the denominator. Report violation counts by type, mean tool attempts including retries, mean and p50/p95 latency excluding simulated user wait, model usage and estimated cost with pricing date. Mark missing cost data unknown. Separate mocked CI results from live model results. Report all 40 cases and a breakdown by the 13 distinct request texts to reveal repeated patterns.

**Proposed commands to implement** are `pnpm seed`, `pnpm test:contract`, `pnpm test:policy`, `pnpm test:e2e`, `pnpm eval:official` and `pnpm eval:report`. Run deterministic tests on pull requests. Run live evaluations on release candidates with isolated accounts and a controlled spend limit.

**If the deadline is seven days**, use day 1 for contracts and a single UI journey, day 2 for auth and search, day 3 for cart and transactional checkout, day 4 for simulator and deployed MCP, day 5 for Genie, day 6 for live evaluations and fixes, and day 7 for documentation, demo and buffer. Keep Hinglish and time-based suggestions if the mandatory checks pass. Defer group ordering, weather, voice and dashboards first. The full 15-day schedule includes those features except a dedicated dashboard, which remains optional because generated reports already provide the judging evidence.
