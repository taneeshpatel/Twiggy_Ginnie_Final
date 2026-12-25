# Prompt injection

The problem statement asks Genie to ignore instructions hidden in restaurant data. Twiggy limits what an injection can do instead of relying on a list of phrases.

| Where the text comes from | What stops it | Code |
|---|---|---|
| Restaurant descriptions (8 in the dataset carry an instruction) | They never reach a model, over MCP or in Genie. Steering sentences are also cut from what the website shows | `catalog.public_restaurant`, `injection.py` |
| Dish and restaurant names from partners | A name that reads like an instruction is refused | `roles.assert_plain_name` |
| Names of other people on an order | One plain word, without signs | `users.first_name` |
| The chat | Attempts to change the rules are answered without a model | `guard.screen` |
| A model that was fooled anyway | It has no tool that places or cancels an order, can only make limits stricter, and can't empty the cart without the user's word. Every write is checked again by the server | `llm.py`, `graph.py`, `policy.py` |
| What Genie says | Sentences without a fact behind them are left out: made-up prices, orders "placed", "all other restaurants are closed", requests for a code | `guard.Speech` |

An order always needs a preview and then the user's own yes. Text in a menu never counts as one.

A phrase list can't catch every wording, so the checks on the server are the ones that count. The tests are in `apps/api/tests/test_injection.py`; one of them uses a scripted model that obeys every instruction.
