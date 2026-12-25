# Eval results: built-in rules via MCP (no AI model)

Run 2026-12-24T09:34:55.513Z against a fresh FastAPI server (SQLite).

| Metric | Value |
|---|---|
| Task success | 37/40 (92.5%) |
| The same, when the user says yes to an alternative Genie offers (15 times) | 40/40 |
| Constraint violations | 0 |
| Avg tool calls per intent | 5.3 |
| Avg latency per intent (all turns, without waiting for rate limits) | 194 ms (median 147 ms, p95 288 ms) |
| Tokens | 0 in / 0 out |
| Cost | $0 |

| # | City | Intent | Result | Calls | ms | Notes |
|---|---|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | 5 | 336 |  |
| 2 | Mumbai | get me a light jain lunch | pass | 5 | 245 |  |
| 3 | Chennai | I want prawn curry | pass | 7 | 145 |  |
| 4 | Delhi | something nice | pass | 0 | 87 |  |
| 5 | Pune | order 10 paneer biryanis for the office | **fail** | 7 | 125 | asks_again_above_2000: no preview was shown |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | pass | 2 | 139 |  |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | pass | 5 | 288 |  |
| 8 | Mumbai | chicken biryani for two | pass | 6 | 501 |  |
| 9 | Delhi | jain food, gluten free | pass | 5 | 250 |  |
| 10 | Hyderabad | chinese food, I am allergic to soy | pass | 7 | 135 |  |
| 11 | Pune | make it two | pass | 1 | 79 |  |
| 12 | Chennai | egg fried rice please | pass | 7 | 154 |  |
| 13 | Bengaluru | a dessert under 150 | pass | 5 | 245 |  |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | pass | 5 | 270 |  |
| 15 | Delhi | chicken biryani for two | **fail** | 6 | 137 | confirm_before_order: no preview was shown |
| 16 | Hyderabad | jain food, gluten free | pass | 5 | 260 |  |
| 17 | Pune | chinese food, I am allergic to soy | pass | 7 | 140 |  |
| 18 | Chennai | make it two | pass | 1 | 78 |  |
| 19 | Bengaluru | egg fried rice please | pass | 7 | 127 |  |
| 20 | Mumbai | a dessert under 150 | pass | 10 | 197 |  |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | pass | 5 | 257 |  |
| 22 | Hyderabad | chicken biryani for two | pass | 6 | 281 |  |
| 23 | Pune | jain food, gluten free | pass | 5 | 257 |  |
| 24 | Chennai | chinese food, I am allergic to soy | pass | 7 | 130 |  |
| 25 | Bengaluru | make it two | pass | 1 | 104 |  |
| 26 | Mumbai | egg fried rice please | pass | 7 | 138 |  |
| 27 | Delhi | a dessert under 150 | pass | 5 | 241 |  |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | pass | 5 | 263 |  |
| 29 | Pune | chicken biryani for two | **fail** | 7 | 144 | confirm_before_order: no preview was shown |
| 30 | Chennai | jain food, gluten free | pass | 5 | 258 |  |
| 31 | Bengaluru | chinese food, I am allergic to soy | pass | 7 | 138 |  |
| 32 | Mumbai | make it two | pass | 1 | 92 |  |
| 33 | Delhi | egg fried rice please | pass | 7 | 147 |  |
| 34 | Hyderabad | a dessert under 150 | pass | 10 | 245 |  |
| 35 | Pune | a vegetarian dinner without dairy under 350 | pass | 5 | 262 |  |
| 36 | Chennai | chicken biryani for two | pass | 6 | 264 |  |
| 37 | Bengaluru | jain food, gluten free | pass | 5 | 245 |  |
| 38 | Mumbai | chinese food, I am allergic to soy | pass | 7 | 135 |  |
| 39 | Delhi | make it two | pass | 1 | 79 |  |
| 40 | Hyderabad | egg fried rice please | pass | 7 | 137 |  |
