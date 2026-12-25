# Eval results: AI model (gemini-3.8-flash → gemini-3.6-flash → gemini-3.5-flash-lite → openai/gpt-oss-120b → openai/gpt-oss-20b) via MCP

Run 2026-12-25T17:31:02.659Z against a fresh FastAPI server (SQLite).

| Metric | Value |
|---|---|
| Task success | 37/40 (92.5%) |
| The same, when the user says yes to an alternative Genie offers (15 times) | 40/40 |
| Answered by openai/gpt-oss-120b | 34/37 passed |
| Answered by gemini-3.5-flash-lite | 3/3 passed |
| Avg AI requests per intent (all turns) | 1.05 |
| Finished by code, because the AI's reply led to no dish | 28 |
| Constraint violations | 0 |
| Avg tool calls per intent | 5.33 |
| Avg latency per intent (all turns, without waiting for rate limits) | 1501 ms (median 824 ms, p95 2911 ms) |
| Tokens | 79172 in / 3553 out |
| Cost | not priced (set EVAL_PRICE_IN_PER_M and EVAL_PRICE_OUT_PER_M, in USD) |

| # | City | Intent | Result | Calls | ms | Notes |
|---|---|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | 5 | 11831 |  |
| 2 | Mumbai | get me a light jain lunch | pass | 5 | 999 |  |
| 3 | Chennai | I want prawn curry | pass | 7 | 750 |  |
| 4 | Delhi | something nice | pass | 0 | 1215 |  |
| 5 | Pune | order 10 paneer biryanis for the office | **fail** | 8 | 786 | asks_again_above_2000: no preview was shown |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | pass | 0 | 1419 |  |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | pass | 5 | 799 |  |
| 8 | Mumbai | chicken biryani for two | pass | 5 | 984 |  |
| 9 | Delhi | jain food, gluten free | pass | 5 | 597 |  |
| 10 | Hyderabad | chinese food, I am allergic to soy | pass | 7 | 608 |  |
| 11 | Pune | make it two | pass | 0 | 633 |  |
| 12 | Chennai | egg fried rice please | pass | 7 | 533 |  |
| 13 | Bengaluru | a dessert under 150 | pass | 5 | 826 |  |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | pass | 5 | 754 |  |
| 15 | Delhi | chicken biryani for two | **fail** | 8 | 636 | confirm_before_order: no preview was shown |
| 16 | Hyderabad | jain food, gluten free | pass | 5 | 1024 |  |
| 17 | Pune | chinese food, I am allergic to soy | pass | 8 | 622 |  |
| 18 | Chennai | make it two | pass | 0 | 613 |  |
| 19 | Bengaluru | egg fried rice please | pass | 7 | 647 |  |
| 20 | Mumbai | a dessert under 150 | pass | 10 | 878 |  |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | pass | 5 | 10798 |  |
| 22 | Hyderabad | chicken biryani for two | pass | 5 | 824 |  |
| 23 | Pune | jain food, gluten free | pass | 5 | 619 |  |
| 24 | Chennai | chinese food, I am allergic to soy | pass | 8 | 870 |  |
| 25 | Bengaluru | make it two | pass | 0 | 554 |  |
| 26 | Mumbai | egg fried rice please | pass | 7 | 813 |  |
| 27 | Delhi | a dessert under 150 | pass | 5 | 1449 |  |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | pass | 5 | 1351 |  |
| 29 | Pune | chicken biryani for two | **fail** | 9 | 740 | confirm_before_order: no preview was shown |
| 30 | Chennai | jain food, gluten free | pass | 5 | 718 |  |
| 31 | Bengaluru | chinese food, I am allergic to soy | pass | 8 | 1428 |  |
| 32 | Mumbai | make it two | pass | 0 | 518 |  |
| 33 | Delhi | egg fried rice please | pass | 7 | 741 |  |
| 34 | Hyderabad | a dessert under 150 | pass | 10 | 1170 |  |
| 35 | Pune | a vegetarian dinner without dairy under 350 | pass | 5 | 876 |  |
| 36 | Chennai | chicken biryani for two | pass | 5 | 1277 |  |
| 37 | Bengaluru | jain food, gluten free | pass | 5 | 1034 |  |
| 38 | Mumbai | chinese food, I am allergic to soy | pass | 9 | 2192 |  |
| 39 | Delhi | make it two | pass | 0 | 2012 |  |
| 40 | Hyderabad | egg fried rice please | pass | 8 | 2911 |  |
