# AI usage log

**Claude wrote nearly all of the code, the tests and the documents in this repository, this page included. I decided what to build, chose
the design, tried the app, reported what was wrong, merged the pull requests, set up the hosting and ran the evals with real models.**

## Which AI did what

| Tool | Used for |
|---|---|
| Claude Code (Claude Opus 5.5 and 5.6) | Building Twiggy: code, tests, documents, code review and checks of the live site. |
| Gemini and Groq (`gpt-oss`, Whisper) | Inside the app, not for building it: they are the models behind Genie and its voice input |

The plans I gave it at the start are in [planning/](planning/).

## What I asked for, and what came of it

These are messages from my project chat, shortened with "…" but not reworded. Dates are in UTC. "Decision" numbers refer to
[DECISIONS.md](DECISIONS.md).

| Date | My Instructions (Paraphrased) | What Claude Did |
|---|---|---|
| 21 Dec | Evaluate the implementation plan and begin with the frontend. Design a polished, visually appealing interface that avoids generic AI-generated design patterns. | Built the website using the contest dataset and shared data contracts. |
| 21 Dec | Implement the project in phases, creating and pushing a separate branch after each phase while keeping the main branch untouched. | Built the commerce API, MCP server, agent, evaluations and bonus features across separate branches ([PROGRESS.md](PROGRESS.md)). |
| 22 Dec | Make AI the primary decision-making mechanism, retaining rule-based logic as a fallback for reliability. | Integrated AI models as Genie's primary response mechanism, with rule-based fallback support. |
| 22 Dec | Migrate the entire backend to Python using FastAPI while preserving existing functionality. | Migrated the server from Node.js to Python and FastAPI (decision 23). |
| 22 Dec | Use LangGraph for AI orchestration and evaluate alternative approaches if they offer a better architectural fit. | Rebuilt Genie's conversational workflow using LangGraph, incorporating user confirmation checkpoints (decision 58). |
| 22 Dec | I requested a potato-based dish, but Genie recommended rasmalai. Investigate and improve ingredient-aware recommendations. | Enhanced search with ingredient-level understanding of dishes (decision 84). |
| 22 Dec | Adopt an orange-and-white colour palette inspired by Swiggy. Present the proposed designs for my approval before implementation. | Designed the screens, obtained my approval and implemented the approved interface (decision 96). |
| 22 Dec | Conduct a comprehensive code review covering bugs, logical inconsistencies and unintentionally exposed endpoints. Present all findings for review. | Reviewed the codebase, documented identified issues and implemented fixes (decisions 97–103). |
| 23 Dec | When I requested something sweet under ₹200, Genie automatically added rasmalai to my cart. Present suitable options and obtain user confirmation before adding an item. | Updated open-ended requests to present relevant choices and wait for user selection (decision 110). |
| 23 Dec | Evaluate the system's resilience against prompt injection and identify potential vulnerabilities. | Tested 12 prompt injection scenarios against the live application, addressed weaknesses and documented the results in [PROMPT_INJECTION.md](PROMPT_INJECTION.md). |
| 24 Dec | Ensure Genie correctly interprets exclusion-based preferences, such as “apart from my favourite,” when generating recommendations. | Updated Genie to prioritise explicit exclusions before generating recommendations (decision 161). |

## Where I overruled it

- **The look.** I approved Claude's green and mango design, didn't like it once it was built, and had it replaced with orange and white.
- **Genie's place on the page.** I had the chat docked at the right, then asked for a robot that opens a pop-up chat (decision 96).
- **Guest entry.** Claude proposed and built "Try as a guest". I had it removed (decision 112).
- **Checking emails at sign-up.** I left it out, because it would make it hard for judges to create an account.

## What the AI got wrong, and what changed

1. **"Make it two" with an empty cart.** In my eval run on the morning of 25 December, `gemini-3.5-flash-lite` answered this without asking
   anything, twice. The score was 35/40. Now code removes a claim that the cart changed when it didn't, and asks what the user would like
   (decision 171). Together with decision 172, my next run gave 37/40. The other three ask for biryani in cities where the dataset has none.
2. **Two approvals in one call.** Claude's first version of `place_order` let an assistant confirm an expensive order twice by itself, in its
   very first call. An audit that I asked for found it. Now the server refuses the first call and counts the approvals (decision 119).
3. **Politeness counted as a yes.** "Ok thanks" and "ok is this good?" used to place the order. Now only a clear yes does (decision 117).

## How the work was checked

- Automatic tests run on every pull request: the server on Linux, Windows and Postgres, the website in a real browser, and all 40 intents with
  the built-in rules.
- I ran the evals with real models on my own computer. The results, failures included, are in [EVALS.md](EVALS.md).
- Claude replayed the chats I had complained about on the live site after each fix.
- What is still untested is listed under [Feature status](../README.md#feature-status) in the README.
