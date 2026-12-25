# Eval results: AI model (gemini-3.8-flash → gemini-3.6-flash → gemini-3.5-flash-lite → openai/gpt-oss-120b → openai/gpt-oss-20b) via MCP

Run 2026-12-25T06:25:40.461Z against a fresh FastAPI server (SQLite).

| Metric | Value |
|---|---|
| Task success | 37/40 (92.5%) |
| The same, when the user says yes to an alternative Genie offers (15 times) | 40/40 |
| Answered by openai/gpt-oss-120b | 37/40 passed |
| Avg AI requests per intent (all turns) | 1.02 |
| Finished by code, because the AI's reply led to no dish | 29 |
| Constraint violations | 0 |
| Avg tool calls per intent | 5.3 |
| Avg latency per intent (all turns, without waiting for rate limits) | 1322 ms (median 754 ms, p95 2818 ms) |
| Tokens | 74157 in / 3415 out |
| Cost | not priced (set EVAL_PRICE_IN_PER_M and EVAL_PRICE_OUT_PER_M, in USD) |

| # | City | Intent | Result | Calls | ms | Notes |
|---|---|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | pass | 5 | 11660 |  |
| 2 | Mumbai | get me a light jain lunch | pass | 6 | 1146 |  |
| 3 | Chennai | I want prawn curry | pass | 7 | 613 |  |
| 4 | Delhi | something nice | pass | 0 | 340 |  |
| 5 | Pune | order 10 paneer biryanis for the office | **fail** | 8 | 585 | asks_again_above_2000: no preview was shown |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | pass | 0 | 1285 |  |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | pass | 5 | 483 |  |
| 8 | Mumbai | chicken biryani for two | pass | 5 | 631 |  |
| 9 | Delhi | jain food, gluten free | pass | 5 | 658 |  |
| 10 | Hyderabad | chinese food, I am allergic to soy | pass | 8 | 497 |  |
| 11 | Pune | make it two | pass | 0 | 751 |  |
| 12 | Chennai | egg fried rice please | pass | 7 | 687 |  |
| 13 | Bengaluru | a dessert under 150 | pass | 5 | 668 |  |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | pass | 5 | 596 |  |
| 15 | Delhi | chicken biryani for two | **fail** | 8 | 865 | confirm_before_order: no preview was shown |
| 16 | Hyderabad | jain food, gluten free | pass | 5 | 669 |  |
| 17 | Pune | chinese food, I am allergic to soy | pass | 8 | 886 |  |
| 18 | Chennai | make it two | pass | 0 | 2818 |  |
| 19 | Bengaluru | egg fried rice please | pass | 7 | 777 |  |
| 20 | Mumbai | a dessert under 150 | pass | 10 | 641 |  |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | pass | 5 | 883 |  |
| 22 | Hyderabad | chicken biryani for two | pass | 5 | 643 |  |
| 23 | Pune | jain food, gluten free | pass | 5 | 858 |  |
| 24 | Chennai | chinese food, I am allergic to soy | pass | 8 | 932 |  |
| 25 | Bengaluru | make it two | pass | 0 | 538 |  |
| 26 | Mumbai | egg fried rice please | pass | 7 | 786 |  |
| 27 | Delhi | a dessert under 150 | pass | 5 | 770 |  |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | pass | 5 | 872 |  |
| 29 | Pune | chicken biryani for two | **fail** | 9 | 808 | confirm_before_order: no preview was shown |
| 30 | Chennai | jain food, gluten free | pass | 5 | 798 |  |
| 31 | Bengaluru | chinese food, I am allergic to soy | pass | 8 | 958 |  |
| 32 | Mumbai | make it two | pass | 0 | 10598 |  |
| 33 | Delhi | egg fried rice please | pass | 7 | 758 |  |
| 34 | Hyderabad | a dessert under 150 | pass | 10 | 730 |  |
| 35 | Pune | a vegetarian dinner without dairy under 350 | pass | 5 | 916 |  |
| 36 | Chennai | chicken biryani for two | pass | 5 | 623 |  |
| 37 | Bengaluru | jain food, gluten free | pass | 5 | 754 |  |
| 38 | Mumbai | chinese food, I am allergic to soy | pass | 7 | 933 |  |
| 39 | Delhi | make it two | pass | 0 | 735 |  |
| 40 | Hyderabad | egg fried rice please | pass | 7 | 728 |  |
