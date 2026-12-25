# Twiggy MCP server

Remote MCP over **Streamable HTTP** at `POST /mcp` (stateless; `GET`/`DELETE` return 405). Each request carries
`Authorization: Bearer <token>`, which identifies one user. The user's diet, allergens, city and budget come from
their profile and are applied to every tool.

## Get a token

The live server is `https://twiggy-ginnie-final.onrender.com`. For one on your own computer, use `http://localhost:4000` instead.

```bash
curl -s -X POST https://twiggy-ginnie-final.onrender.com/api/eval/token \
  -H 'content-type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
# → {"token":"twg_pat_..."}
```

Every call creates a fresh, isolated user. `diet` is one of `veg | jain | eggetarian | nonveg`; allergen synonyms
such as "peanuts" or "nuts" are canonicalised. Signed-in users can also create and revoke tokens in
**Settings → Connect an assistant**: those stop working after 90 days, test tokens don't. A profile field that is left out or `null` gets
its default (veg, no allergens, Bengaluru, ₹500).

## Connect a client

- **MCP Inspector**: `npx @modelcontextprotocol/inspector`, transport *Streamable HTTP*, URL `https://twiggy-ginnie-final.onrender.com/mcp`,
  header `Authorization: Bearer <token>`. CLI: `npx @modelcontextprotocol/inspector --cli https://twiggy-ginnie-final.onrender.com/mcp --transport http --method tools/list --header "Authorization: Bearer <token>"`.
- **Claude Desktop** (`claude_desktop_config.json`):
  ```json
  { "mcpServers": { "twiggy": { "command": "npx", "args": ["-y", "mcp-remote", "https://twiggy-ginnie-final.onrender.com/mcp", "--header", "Authorization: Bearer <token>"] } } }
  ```
- **Cursor** (`.cursor/mcp.json`): `{ "mcpServers": { "twiggy": { "url": "https://twiggy-ginnie-final.onrender.com/mcp", "headers": { "Authorization": "Bearer <token>" } } } }`

## Tools

| Tool | Input | Output |
|---|---|---|
| `get_profile` | – | profile (diet, allergens, budget, address) |
| `search_restaurants` | query, cuisine, max_price_inr, max_eta_minutes, min_rating, min/max_spice, constraints, limit | results with eligible dishes (ids, prices, ETAs) and `excluded` counts |
| `get_menu` | restaurant_id, constraints | dishes with `allowed_for_you` and `blocked_reasons` |
| `add_to_cart` | dish_id, quantity, constraints, replace_restaurant | versioned cart or typed rejection |
| `update_cart_item` | dish_id, quantity (absolute; 0 removes), constraints | cart |
| `replace_cart_item` | old_dish_id, new_dish_id, constraints | cart (atomic) |
| `clear_cart` | – | cart |
| `view_cart` | – | cart with totals, ETA, issues |
| `preview_order` | constraints | preview with `confirmation_id` (5 min, single use) and `next_step` |
| `place_order` | confirmation_id, acknowledge_total_inr (only for the second yes) | order, or `SECOND_APPROVAL_REQUIRED` the first time when `approvals_required` is 2 |
| `track_order` | order_id | order with timeline |
| `order_progress` | order_id | what the restaurant and rider are doing, in words, and whether each is simulated |
| `list_orders` | limit | recent orders, newest first |
| `get_usuals` | – | dishes delivered before, with `allowed_for_you` |
| `cancel_order` | order_id | order, or `NOT_CANCELLABLE` once preparing |

`constraints` = `{ diet?, exclude_allergens?, other_allergies?, max_total_inr?, max_eta_minutes? }`, stricter-only. `other_allergies` is for what no restaurant lists,
such as `["sesame"]`: dishes usually made with it are refused, and the preview says it can't be checked for certain.
`POST /api/eval/token` answers the same words in `unchecked_allergens`.
Errors come back as `isError: true` with `{ error, message, hint }`; codes are listed in `packages/contracts/src/errors.ts`.
Restaurant descriptions are never returned by MCP tools.

**Limits hold for the whole cart.** What the user states with one call (`{"max_total_inr": 300}`, "vegetarian") counts for every
later call with that token, also when the call was refused, until the order is placed, the cart is cleared or three hours pass. So an
assistant that forgets to repeat a limit still can't break it. A new price or time replaces the old one, and diet and allergies only get
stricter. Answers list what holds in `limits_in_force`. A client that keeps track itself can send the
header `X-Twiggy-Limits: per-call`, as our evals do.

**Two approvals.** A total above ₹2,000, or over the budget in the user's profile, needs a second yes. The preview says
`approvals_required: 2`, and the first `place_order` is always refused with `SECOND_APPROVAL_REQUIRED`, even when it already carries
`acknowledge_total_inr`. After the user has confirmed the amount again, the same call with the exact total places the order. When the user
stated a limit for this order (`max_total_inr`) that is higher than their usual budget, that limit counts instead of the budget.
The server can't see whether a person really answered twice: that part is up to the assistant.

**Everyday names are understood.** `max_price`, `budget`, `allergens`, `veg`, `"non-veg"`, `"bangalore"`, `"groundnuts"` and lower-case
ids all work. An argument that a tool doesn't know is listed in `ignored_arguments` instead of being dropped in silence. Asking for
a city other than the user's own gives `OTHER_CITY`.

**Browser clients work**: `/mcp` and `/mcp/` answer from any origin. There is no OAuth sign-in, so a client has to be able to send a
bearer token.

## Evidence: real MCP Inspector CLI against a local server

Run on 2026-12-23 with a fresh eval token (veg, peanut allergy, Bengaluru).

`tools/list`:
- `get_profile`: Get profile
- `search_restaurants`: Search restaurants and dishes
- `get_menu`: Get a restaurant’s menu
- `add_to_cart`: Add to cart
- `update_cart_item`: Change a quantity
- `replace_cart_item`: Swap a dish
- `clear_cart`: Clear the cart
- `view_cart`: View the cart
- `preview_order`: Preview the order
- `place_order`: Place the order
- `track_order`: Track an order
- `order_progress`: See who is doing what
- `cancel_order`: Cancel an order
- `list_orders`: List recent orders
- `get_usuals`: Get the user’s usuals

`add_to_cart` with `D0002` (Chettinad Chicken) for a vegetarian:
```
{"error":"DIET_VIOLATION","message":"Chettinad Chicken isn’t vegetarian.","hint":"Search again; results already exclude dishes outside your diet."}
```

`place_order` with a made-up confirmation id:
```
{"error":"CONFIRMATION_INVALID","message":"That confirmation id isn’t valid.","hint":"Call preview_order and use the confirmation_id it returns."}
```
