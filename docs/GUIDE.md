# What Twiggy does, in detail

The short version is in the [README](../README.md). How it is built is in [ARCHITECTURE.md](../ARCHITECTURE.md).

## What’s in the frontend

- **Every page needs an account.** Only `/break`, `/privacy` and `/credits` are open to everyone. After signing in you land on the page you asked for. If a session ends while you add
  a dish, signing in again adds it.
- **Home**: dish shortcuts, order again, and every restaurant in the city with a dish photo, the lowest price, time and rating on each card, sorting
  and filters.
- **Search** covers dishes and restaurants as you type. **Restaurant pages** group a dish’s sizes into one row with an
  options sheet, and have menu search and veg filters.
- **Checkout** on one page: items, address, pay on delivery, bill, and what was checked against your profile.
- **Tracking** on a map with five steps, then rating the order. **Orders** can be repeated in one tap.
- **Account**: diet and allergies (also ones that restaurants don’t list), saved addresses with a map pin, favourites,
  password and signed-in browsers, deleting the account, assistants and Genie’s memory.

- **Sign up, sign in** by email or [Google](GOOGLE_SIGN_IN.md), and **onboarding** with city, address, diet (veg, Jain, eggetarian, non-veg), allergens and budget.
- **Genie** is a robot in the corner that opens a new pop-up chat at each tap (a bottom sheet on phones; an order waiting for a yes
  opens again, and the others are under Earlier chats), with streamed replies, one line per
  group of tool calls that opens to show each call and its raw JSON, dish cards, an order preview with a live expiry
  countdown, two-step approval above ₹2,000 or your usual budget, and live order tracking pushed into the conversation.
- **The cart** is always in the top bar with its total, which comes from the server’s snapshot.
- Dishes you can’t eat are labelled and can’t be added. Instructions hidden in restaurant descriptions are stripped and
  flagged. Orders can be cancelled until the kitchen starts preparing.
- MCP tokens with copy-paste config for Claude Desktop, Cursor and Inspector.
- **Bonus pieces already in the UI**: voice input and read-aloud, a little Hinglish (“kuch teekha 250
  tak, jaldi”), and time-of-day suggestions.

## Run a restaurant

1. Make yourself the admin once: sign up on the website, then run `python -m twiggy.make_admin you@example.com`.
2. With any account, open the account menu, choose **Partner with Twiggy**, and claim a restaurant or add your own.
3. As the admin, open **Admin** in the account menu and approve the request. The restaurant's page changes by itself.
4. Switch on **Take orders** and leave the board open. Sign in as a customer in another browser and order from there.

The board shows new, cooking and ready orders as they come in. Accepting sets the cooking time; turning down gives the
customer a reason. **Menu** changes prices, stock and allergens and adds dishes; customers see it at once. **Details** has
opening hours, a description and staff accounts (staff read out the team code at the bottom of **Partner with Twiggy**).
The restaurant closes by itself at its closing time. If nobody has the board open for 3 minutes, the simulator cooks instead.

## Deliver an order

1. Open the account menu, **Partner with Twiggy**, then **Deliver with Twiggy**. The admin approves this request too.
2. On **Deliveries**, choose how your position is known and go online. **Simulate the ride** moves you along by itself, so
   one laptop is enough. **Use this device’s location** follows a real phone, which a browser only allows over https
   (or on `localhost`).
3. When a restaurant in your city starts cooking, the nearest free rider gets the offer for 45 seconds.
4. Show the pickup code at the restaurant, then ask the customer for theirs: it is on their order page beside the live
   map. The delivery ends with that code and the full cash amount.

## Keep orders moving

**Admin** in the account menu has three pages:

- **Requests** from people who want to run a restaurant or deliver.
- **Orders** that are on their way. An order needs help when the rider reports a problem, the kitchen is much later than it
  said, or food waits too long for a rider. It moves to the top with the reason, and **Sort it out** offers what fits:
  mark the food ready, give it to another free rider or the simulator, mark it delivered, or cancel it.
- **Riders**, and who is online or delivering.

To see all sides at once, use separate browser profiles (or two browsers and a private window): each keeps its own
sign-in.

## Safety rules

These live in code on the server (`apps/api/twiggy/policy.py` and `domain/`), not in a prompt:

- A dish that breaks your diet or lists your allergen can’t be added, whoever asks. Egg dishes count as containing egg.
- An open wish (“something sweet under 200”) shows a few dishes and adds the one you pick. A named dish, or “surprise me”,
  goes straight to the order check.
- Stated limits (“under ₹300”) are hard caps on the whole cart. If “make it two” breaks the cap, the
  quantity is kept and Genie asks whether to raise the cap to the new total. Only your yes raises it. A price or time limit ends with the order it was for; diet and allergies stay.
- `place_order` needs a confirmation id from `preview_order`: single-use, five-minute expiry, tied to the exact cart.
  Any cart or profile change invalidates it. Above ₹2,000, or over your usual budget, it also needs a second, separate approval.
- Only the turn controller places or cancels an order, and only after a separate user “yes”.
- Closed restaurants can’t take orders. Restaurant text is rendered as plain text and never treated as instructions.

## Genie agent

The chat streams `POST /api/chat` from the FastAPI server, which runs the agent as the signed-in user over the same MCP
tools that outside assistants get. It tries Gemini, then Groq (`GENIE_PROVIDERS` sets the order, and a
provider without a key is skipped). When a model is busy, rate limited or slow, the next one continues the same
conversation. If none answers, simple built-in rules take the turn and the chat says so.

**Built for free limits.** An order takes one model request: the model says what the user wants in one `order_food` call,
and code finds the dishes, checks diet, allergies and budget, fills the cart and writes the preview. The model is asked
again only when it has to read an answer, such as a menu. A model that reached its limit rests until it is back, and
every chat skips it meanwhile. The chat says when all of them are used up, and when AI is back if that is known.
Free limits differ per model and change: see [Gemini's](https://aistudio.google.com/rate-limit) and
[Groq's](https://console.groq.com/docs/rate-limits).

**Context before each request.** The model is sent a few short lines: profile, cart, usual dishes, the last order, tastes
told in earlier chats and the numbered dishes on the screen. So "the second one" works, and an order is chosen by what the
user likes. Tastes can be seen and deleted in Settings, Genie's memory. An allergy the user says they have goes into the profile.

**Guardrails** (`twiggy/agent/guard.py`, on top of the server's own checks of diet, allergens, limits and approval):

| On the way in | On the way out |
|---|---|
| Card numbers, codes, passwords, keys, phone numbers and emails are removed before a message is saved or sent to an AI | A sentence with a price or time that isn't in the facts is left out |
| Attempts to change Genie's rules, and work that isn't about food, are answered by code | So are claims to have placed or cancelled an order, invented offers and pieces of the prompt |
| Emergencies get 112, and signs of self-harm Tele-MANAS (14416) | A claim that a dish is safe gets a note about severe allergies |
| 15 messages a minute per person, one answer at a time | Plain text, at most 700 characters |

Only a plain yes places an order. "Ok, show me desserts" does not.

A model on your own computer works through any OpenAI-compatible server. For [Ollama](https://ollama.com), set
`GROQ_BASE_URL=http://localhost:11434/v1`, `GROQ_API_KEY=ollama`, `GROQ_MODELS` to a model that supports tools, and a
higher `GENIE_FIRST_CHUNK_S`. This hasn't been tried with Genie; small models on a laptop are slow and make more mistakes.

The model never has `place_order` or `cancel_order`: those run in deterministic code after your yes.

A conversation is a [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) graph
(`apps/api/twiggy/agent/graph.py`). When an order waits for your yes, the graph pauses and is saved in the database, so
the question survives a restart and can be answered from another device. The clock at the top of Genie lists earlier
chats, and **Settings, What Genie remembers** deletes them. Genie also knows what the restaurant and the rider are doing:
ask “where is my order”.

## Bonuses

- **Group orders**: "Order with friends" on the cart shares a link. Friends sign in, add their own dishes,
  and see a per-person split; the host places one order through the normal preview and yes. Links expire after 2 hours,
  participants can only change their own lines, and nobody sees anyone else's diet or allergies.
- **Hinglish**: "wahi manga de", "do chicken biryani mangwa do", "kuch teekha 300 tak, jaldi", "mat karo" are
  understood, and Genie answers key steps in Hinglish when you write in it.
- **Voice**: press the microphone and talk, with pauses if you like; press it again to send. The recording goes to Groq
  (Whisper), or to Gemini if Groq can’t, and Twiggy doesn’t keep it. Without an AI key the browser’s own recognition is
  used. Replies can be read aloud. Typing always works.
- **Memory**: "the usual" proposes past delivered dishes, re-checked against today's profile.
- **Time of day and weather**: when you leave the choice open, Genie leans towards what suits the weather in your city, such as
  a hot snack in the rain, and says so. Weather data by [Open-Meteo.com](https://open-meteo.com/) or, when that can’t answer, [MET Norway](https://api.met.no/) (both CC BY 4.0). Only the city's
  own position is sent, never an address, and `WEATHER_URL=off` turns it off.

## Honest notes

- Restaurants and riders can be real people, and the simulator plays whichever half has nobody online. No payment is
  real. The line on the tracking map joins the two places rather than showing a route.
- Accounts made with `POST /api/eval/token` always see the original dataset and get simulated orders, so what a partner
  changes can’t alter official results.
- Weather suggestions are tested with made-up weather, and were tried by hand on the live site. Open-Meteo can refuse the free host’s
  shared address; then MET Norway answers.
- Dish photos show the kind of dish, not the restaurant’s own plate. They come from Pexels and Unsplash, and `/credits`
  names the photographers. Peanut chikki and sprouts chaat show their name instead: no accurate free photo was found. Map tiles come from OpenStreetMap, whose
  [tile policy](https://operations.osmfoundation.org/policies/tiles/) suits a demo, not heavy traffic.

- The AI path is tested with scripted models that speak the providers' wire format, and tried by hand on the live site with
  real Gemini and Groq. The last full eval run with them passed 37 of 40 ([EVALS.md](EVALS.md)).
- Dataset v1 has **no biryani in Pune**, so official intent 5 (“10 paneer biryanis”, Pune) can’t be fulfilled there.
  Genie says so instead of substituting silently. The two-approval flow is tested with Hyderabad instead.
- Intent 6 names “Spice House 7”, which isn’t in the dataset (R007 is Dosa Junction 7). Genie says it can’t find it.
