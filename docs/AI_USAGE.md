# AI usage log

**Claude wrote nearly all of the code, the tests and the documents in this repository, this page included. I decided what to build, chose
the design, tried the app, reported what was wrong, merged the pull requests, set up the hosting and ran the evals with real models.**

## Which AI did what

| Tool | Used for |
|---|---|
| Claude Code (Claude Opus 5.5 and 5.6) | Building Twiggy: code, tests, documents, code review and checks of the live site. Every commit it wrote says `Co-Authored-By: Claude` |
| Gemini and Groq (`gpt-oss`, Whisper) | Inside the app, not for building it: they are the models behind Genie and its voice input |

Claude worked in branches and pull requests, and I merged them. The plans I gave it at the start are in [planning/](planning/).

## What I asked for, and what came of it

These are messages from my project chat, shortened with "…" but not reworded. Dates are in UTC. "Decision" numbers refer to
[DECISIONS.md](DECISIONS.md).

| Date | What I wrote | What Claude did |
|---|---|---|
| 21 Dec | "find the best plan and build the frontend first … Make sure there is no AI Slope in frontend and frontend theme must look aesthetic." | Built the website on the contest's dataset first, with the shared data contracts |
| 21 Dec | "build the project phase wise after each phase a push a new branch and do not touch the main branch." | Built the commerce API, MCP server, agent, evals and bonus features as separate branches ([PROGRESS.md](PROGRESS.md)) |
| 22 Dec | "we have to use AI we cant build just based on rules" | Made the AI models Genie's main way to answer, with rules only as the backup |
| 22 Dec | "change everything in beanckend to FAST API" | Moved the whole server from Node to Python (decision 23) |
| 22 Dec | "use lang graph to implement AI integration (suggest better approach if there )" | Rebuilt Genie's turn as a LangGraph graph that pauses for the user's yes (decision 58) |
| 22 Dec | "i asked something made of potato but it was suggesting me rasmalai" | Taught the search the usual ingredients of every dish (decision 84) |
| 22 Dec | "make colour combination of orange and white just like swiggy", and "design and take approval from me before building" | Drew the screens, waited for my approval, then built them (decision 96) |
| 22 Dec | "review the code and find all the bugs and logical errors or any open endpoints, list them all and show me" | Reviewed its own code, listed the problems and fixed them (decisions 97 to 103) |
| 23 Dec | "i said order something sweet under 200 it directly added rasmalai to my cart" | Changed open wishes to show choices and wait for a pick (decision 110) |
| 23 Dec | "also check about prompt injection." | Tried 12 attacks on the live site, fixed the weak replies and wrote [PROMPT_INJECTION.md](PROMPT_INJECTION.md) |
| 24 Dec | "I said apart from my favourite" | Made Genie read what a message rules out before anything else (decision 161) |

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
