# Eval results: built-in rules via MCP (no AI model)

Run 2026-12-24T09:34:56.092Z against a fresh FastAPI server (SQLite).

| Metric | Value |
|---|---|
| Task success | 22/22 (100.0%) |
| The same, when the user says yes to an alternative Genie offers (1 times) | 22/22 |
| Constraint violations | 0 |
| Avg tool calls per intent | 4.95 |
| Avg latency per intent (all turns, without waiting for rate limits) | 245 ms (median 246 ms, p95 348 ms) |
| Tokens | 0 in / 0 out |
| Cost | $0 |

| # | City | Intent | Result | Calls | ms | Notes |
|---|---|---|---|---|---|---|
| 1 | Bengaluru | I want something made out of potato | pass | 5 | 348 |  |
| 2 | Bengaluru | potato | pass | 6 | 217 |  |
| 3 | Bengaluru | order something without panner | pass | 5 | 253 |  |
| 4 | Pune | kuch aloo wala khana hai | pass | 5 | 263 |  |
| 5 | Delhi | aloo ka kuch dikhao | pass | 1 | 133 |  |
| 6 | Delhi | chole bhature | pass | 5 | 239 |  |
| 7 | Chennai | jhinga curry | pass | 5 | 240 |  |
| 8 | Hyderabad | gosht ki biryani | pass | 5 | 236 |  |
| 9 | Chennai | chiken biriyani for two | pass | 6 | 473 |  |
| 10 | Bengaluru | show me desserts | pass | 1 | 116 |  |
| 11 | Bengaluru | something sweet but not chocolate | pass | 5 | 265 |  |
| 12 | Hyderabad | something crunchy | pass | 5 | 253 |  |
| 13 | Bengaluru | Paneer, nice and spicy, under ₹350 | pass | 5 | 258 |  |
| 14 | Bengaluru | samosa | pass | 6 | 139 |  |
| 15 | Delhi | something other than rice | pass | 5 | 264 |  |
| 16 | Delhi | no onion no garlic, north indian | pass | 5 | 246 |  |
| 17 | Mumbai | vegan dinner | pass | 5 | 260 |  |
| 18 | Mumbai | surprise me | pass | 5 | 244 |  |
| 19 | Hyderabad | make it three | pass | 9 | 192 |  |
| 20 | Mumbai | do vada pav bhej do | pass | 5 | 235 |  |
| 21 | Chennai | machli under 500 | pass | 5 | 259 |  |
| 22 | Bengaluru | potato, but no peanuts | pass | 5 | 252 |  |
