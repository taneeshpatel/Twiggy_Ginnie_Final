# Architecture

[Diagram](#diagram) · [Data model](#data-model) · [A chat turn](#a-chat-turn) · [Where rules are enforced](#where-rules-are-enforced) · [Trade-offs](#trade-offs)

## Diagram

```
 Browser ── Next.js website (apps/genie) ── /core/* proxy ──┐          Claude, Cursor, any MCP client
            screens, stores, cards                          │                        │ POST /mcp + bearer token
                                                            ▼                        ▼
 ┌─ FastAPI server (apps/api) ──────────────────────────────────────────────────────────────────┐
 │  REST + SSE (http/)          chat stream (http/chat.py)               MCP endpoint (http/mcp) │
 │        │                            │                                         │              │
 │        │                     Genie (agent/)  ── MCP client, in memory ──►  MCP tools          │
 │        │                       │       └─ approvals and fallback rules   (mcp_server.py)      │
 │        │                       └─ Gemini, Groq                                │              │
 │        └──────────────►  domain services: cart, checkout, fulfilment, groups  ◄┘              │
 │                          policy, catalogue in memory, order steps that are due (1 s tick)    │
 └────────────────────────────────────────┬─────────────────────────────────────────────────────┘
                                          ▼
                             Postgres (DATABASE_URL)
```

REST, MCP and Genie are thin layers over the same domain services, so every rule holds whichever way a request comes in.

## Data model

The tables that an order passes through. Every cart, order and chat belongs to one user.

```mermaid
erDiagram
    users ||--o{ access_tokens : "MCP tokens"
    users ||--o{ web_sessions : "signed-in browsers"
    users ||--o{ carts : "one open at a time"
    restaurants ||--o{ dishes : sells
    restaurants |o--o{ carts : "one per cart"
    carts ||--o{ cart_items : holds
    dishes ||--o{ cart_items : "is in"
    carts ||--o{ confirmations : "previewed as"
    confirmations ||--o| orders : "used once by"
    users ||--o{ orders : places
    orders ||--|{ order_items : "name and price kept"
    orders ||--o{ order_events : timeline
    orders ||--o| deliveries : "brought by"
    users ||--o{ conversations : "chats with Genie"
    conversations ||--o{ chat_turns : shows

    users {
        string id PK
        string email UK
        string diet
        json allergens
        int budget_inr
        int profile_version
    }
    dishes {
        string id PK "from the dataset"
        string veg_type
        bool jain_friendly
        json allergens
        int price "whole rupees"
        int prep_minutes
    }
    carts {
        string id PK
        string user_id FK
        int version
        string status "open or closed"
    }
    confirmations {
        string id PK
        string cart_hash
        int total_inr
        datetime expires_at
        datetime consumed_at
        int approvals_required
    }
    orders {
        string id PK
        string confirmation_id FK,UK
        string status
        datetime next_transition_at
    }
```

What the database itself guarantees, whatever the code above it does:

- **One open cart per user**, through a unique index on open carts.
- **One order per confirmation**, because `orders.confirmation_id` is unique. A repeated `place_order` can't order twice.
- **Known values only**: check constraints on diet, spice, price, quantity and order status.
- **Secrets as hashes**: passwords (argon2id), MCP tokens, website sessions and group links are never stored as they are.

The other tables hold group orders, saved addresses, hearts, ratings, tastes, Google accounts, the state of a paused chat, and the restaurant and
rider side. All are in `apps/api/twiggy/db.py`, and each change is a migration ([docs/DATABASE.md](docs/DATABASE.md)).

## Contracts with the website

1. **`twiggy()`** (`apps/genie/lib/client`) is the only way screens reach the server. Every failure is a typed
   `TwiggyError`: `UNAUTHENTICATED` sends the page to sign-in, `UNAVAILABLE` means that nothing answered.
2. **`StreamEvent`** (`packages/contracts/src/events.ts`) is what a chat turn streams, one JSON object per line: text,
   tool start and end, dishes, cart, preview, order, clarify, notice. The browser
   sends only the message and the chat's id; what Genie remembers stays on the server.
3. **Order updates** arrive over SSE (`GET /api/events`), with polling as a fallback.

## A chat turn

The turn is a LangGraph graph (`agent/graph.py`). Each box is a function, and the state is saved once per turn.

```
listen ──▶ think ⇄ act ──▶ wrap_up ─┐
   ├─────▶ rules ◀─ (no model)      ├─▶ remember ─▶ ask ─▶ end
   └─────▶ decide ──────────────────┘                └─ pauses until the user answers, then back to listen
```

1. `ask` pauses the graph while a preview or a cancellation waits. A plain yes or no goes to `decide`, the only step that
   can place or cancel an order (`agent/rules.py`). Any other message withdraws what was waiting.
2. Otherwise stated limits are parsed in code, and the model gets the conversation, the profile, the cart and 12 tools,
   without `place_order` and `cancel_order`. What it passes can only make limits stricter.
3. One `order_food` or `change_cart` call carries the whole wish. `agent/ordering.py` turns it into MCP calls: search,
   choose, add. So an order takes one model request, and `act` goes back to `think` only when the model has to read an
   answer. Tool results become cards for the user and a compact version for the model.
4. After the last cart edit, one preview is shown. Only the user's next yes places it.
5. If a model fails, the next one continues the same messages, and one at its limit is skipped until it is back. If none can and nothing has changed yet, the rules
   take the turn. Every turn ends within 55 s.
6. `agent/saver.py` keeps the latest state of each chat in `graph_states` and `graph_writes`. `conversations` and
   `chat_turns` keep what the page showed. Deleting a chat deletes all of it.

## An order after checkout

| Step | Official status | Who |
|---|---|---|
| Placed | PLACED | customer |
| Accepted with a cooking time, or turned down with a reason | ACCEPTED or CANCELLED | restaurant, within 3 minutes |
| Cooking starts, and a rider is looked for | PREPARING | restaurant, or by itself soon after accepting |
| Offer taken, arrived at the restaurant | stays PREPARING | rider, within 45 seconds per offer |
| Food ready | stays PREPARING | restaurant |
| Picked up | OUT_FOR_DELIVERY | rider, only once the food is ready |
| Code and cash checked at the door | DELIVERED | rider |

Every step is a method in `domain/fulfilment.py`, which locks the order first. The simulator takes the same steps for a
half that has nobody behind it. The admin can cancel, mark food ready, hand a delivery to someone else or finish it.

## Where rules are enforced

All on the server. The website shows the results and enforces nothing.

| Rule | Where |
|---|---|
| Signed in | `UserId` in `http/auth.py`, on every route except sign-in, test tokens and health |
| Restaurant, rider, admin | `domain/roles.py`, read from the database on every request; website sessions only |
| Diet and allergens | `assert_dish_allowed` in `domain/cart.py` on every cart write; search hides, menus label |
| Hard price cap | `assert_under_cap` on add, update, swap and preview |
| Confirmation id | Single use, 5 minutes, bound to the cart and profile, checked inside the placing transaction |
| High value | Above ₹2,000 or the usual budget, the first `place_order` is always refused. Only a later call with the exact total goes through |
| Limits said by an outside assistant | `domain/stated.py`: a price, time, diet or allergy given with a tool call holds for that cart until the order is placed or the cart is cleared. Diet and allergies only get stricter |
| Approval | The model never receives `place_order` or `cancel_order`; only code calls them, after a separate yes |
| Spoken messages | `agent/voice.py` behind `POST /api/voice`: a recording becomes text (Groq Whisper, then Gemini), which is then sent like a typed message |
| What food words mean | `twiggy/food.py`: usual recipes and English and Hindi words. Used by search and ranking, and for allergies that restaurants don't list (decision 98) |
| What Genie hears and says | `agent/guard.py`: private details removed, attacks and emergencies answered without a model, untrue sentences left out |
| What Genie keeps | `agent/memory.py`: only words the user has just written, checked before they are saved |
| Injection | Descriptions never reach a model. `scan_description` strips steering sentences from what the website shows, names that read like instructions are refused, and `Speech` leaves out what an injection would have Genie say. The raw text is kept for audit |

## Trips to the database

A hosted database is 50 to 100 ms away, so each statement counts. Reads use no transaction, a cart edit is four
statements and a commit, and `tests/test_database.py` fails when that grows.

## ETA

`max(prep_minutes) + ceil(haversine_km × 1.35 × 60 / 18)`, one function (`eta_minutes` in `twiggy/catalog.py`) for search,
cart, preview and orders. Delivery point is the user’s address; profiles without a pin use the city centre (centroid of
that city’s restaurants).

## Weather

`twiggy/weather.py` asks Open-Meteo about a city's centre at most every 30 minutes. It only helps to choose between dishes that
already fit, and only when the customer left the choice open. If it refuses, MET Norway is asked. If neither answers, nothing changes.

## Trade-offs

| Choice | What it gives | What it costs |
|---|---|---|
| The model can't place or cancel orders | A fooled model can't spend money | Every order takes one more message from the user |
| Code finds the dishes and finishes a clear wish | About one model request per order, which fits free limits, and limits that always hold | Much of Genie's skill is our own code: in 29 of the 40 eval intents it finished the wish. Unusual sentences depend on the model |
| REST, MCP and Genie in one process | A rule can't be missing on one way in, and Genie calls MCP without a network | They can't be scaled apart. Live updates go through memory, so there is one server instance; more would need Postgres `LISTEN/NOTIFY` |
| Catalogue in memory | Fast search without a trip to the database | Memory on a 512 MB host, and one more reason for a single instance |
| Stateless MCP with bearer tokens | Survives restarts, works in any client that can send a header | No OAuth sign-in, so a client that accepts only an address can't connect |
| Limits said over MCP stay with the cart | An assistant that forgets "under ₹300" still can't break it | It has to pass a new number, or clear the cart, to get rid of an old limit |
| Orders over the usual budget need two approvals, not only those above ₹2,000 | The budget in the profile means something | Stricter than the brief, and one question more |
| Free hosting and free AI plans | Costs nothing | The server can need up to a minute to wake, and when the AI limits are used up, simpler built-in rules answer |
| No emails are sent | Anyone can try Twiggy at once | Addresses aren't verified and a forgotten password can't be reset |

## Why it is built this way

- **The confirmation id lives in code** because a prompt is a request and a database check is a guarantee. The id is bound to the
  exact cart and profile, so a changed cart needs a new yes, even if the model is fooled.
- **Ask or act**: Genie acts when the message has something to go on (a dish, cuisine, limit or taste), because the preview is
  already a safe place to say no. It asks one question when there is nothing to choose by.
- **One server for REST, MCP and Genie**, so a rule can't be missing on one of the ways in.

## Visual language

Orange and white. One orange area per screen holds what matters there: search on the home page, the restaurant's name on
its menu, the amount to pay at checkout. The rest is white or peach. Dishes are cut out of their photos and sit over the
edge of a block. One typeface, Gabarito; Geist Mono for code and Genie’s steps. Green text only says that food suits you,
red only errors. The partner, rider and admin pages have a dark bar. The tokens are in `apps/genie/app/globals.css`. No
gradients. Food-type marks follow the FSSAI square/dot and triangle symbols. Genie is a robot in the corner that opens a
pop-up chat, or a bottom sheet on phones.
