# Decisions

1. **Plan.** Followed `docs/planning/Implementation_Plan.md` (the combined phase-wise plan) for sequencing, and
   `IMPLEMENTATION.md` for detailed contracts. Reason: the phase plan front-loads contracts and a clickable UI and
   integrates real commerce before the model, so failures can be traced to one layer.
2. **TypeScript monorepo (pnpm).** One Zod schema set feeds the UI, mocks, tests and, later, REST and MCP.
3. **Mock runs in the browser.** No server is needed for the frontend phase, the real dataset is used, and the mock
   enforces the same rules the backend will. It is visibly labelled and selected by `NEXT_PUBLIC_TWIGGY_MODE`.
4. **Deterministic stand-in agent.** Lets the tool trace, approval gating and multi-turn edits be tested now. It will be
   replaced by the LLM controller in phase 6, keeping the `StreamEvent` contract.
5. **Approval binding.** The preview card’s buttons work only while that exact preview is pending. Any other message
   withdraws it, so a later “yes” can’t approve a different cart. A “make it two” that breaks a cap withdraws the old
   preview too, and the user previews again.
6. **Egg counts as an allergen** for egg-type dishes even when the dataset doesn’t list it.
7. **“Nuts” means both** peanut and tree nut (tighten when ambiguous).
8. **Demo-speed simulator.** The lifecycle takes about 90 s so tracking can be seen in a demo; the arrival time shown
   uses the real ETA.
9. **No invented matches.** Unknown restaurants or unavailable dishes produce an honest message and a safe alternative,
   never a silent substitute.
10. **Raw SQL over a small `Db` interface** (phase 2) instead of Drizzle. PGlite runs the same SQL in tests and local dev,
    node-postgres in production. Keeps transactions and `FOR UPDATE` locks explicit.
11. **Whole-rupee integers** for money (dataset prices are whole rupees; no taxes or fees in the simulator).
12. **Two credentials**: web session cookie (JWT, httpOnly, SameSite=Lax, Origin-checked writes) and opaque personal
    access tokens for MCP/API clients. Tokens can't mint tokens.
13. **Confirmation ids live in the database** and are checked inside the placing transaction with row locks; the
    model never decides whether an order is placed. The race test runs on PGlite, which serialises transactions; on
    Postgres the same guarantee comes from `FOR UPDATE` on the confirmation row plus `UNIQUE(orders.confirmation_id)`.
14. *(Made stricter by 119.)* **High-value orders over MCP** return HTTP 428 / `SECOND_APPROVAL_REQUIRED` until `acknowledge_total_inr` equals
    the exact total, so an external agent has to go back to its user with the amount.
15. **Simulator state is in the orders table** (`next_transition_at`), advanced by a 1 s tick with `SKIP LOCKED`, so it
    survives restarts and can run on more than one instance.
16. **MCP is stateless Streamable HTTP**: a fresh `McpServer` per request, bound to the token's user. No session store,
    so it scales horizontally and a leaked session id means nothing; the bearer token is the only credential.
17. **MCP tool outputs omit restaurant descriptions** entirely, so a third-party agent never reads seller-written text
    that could carry instructions. Errors carry a `hint` telling the agent the next safe step.
18. **The model cannot spend money.** Genie's model gets every MCP tool except `place_order` and `cancel_order`. A yes or
    no to a pending preview/cancel is routed to the deterministic controller before the model is called, so a prompt
    injection or a hallucinated "the user agreed" cannot place an order. Core still re-validates the confirmation.
19. **Genie acts as the user through a 15-minute agent token**, minted from the session cookie and bound to the `/mcp`
    audience, so the web app and outside agents go through the same MCP guardrails.
20. **Without a model key, live Genie falls back to the rule-based controller on the server over MCP**, labelled
    `agent: rules` in the stream, instead of failing or pretending to be an LLM.
21. **Group orders reuse the host's cart and checkout.** Participants own lines in `group_lines`; the cart is rebuilt as
    per-dish sums, so every participant edit bumps the version and withdraws the host's preview, and the existing
    confirmation rules (single use, idempotent place) prevent duplicate orders without new code.
22. **A group line must suit both the person adding it and the host**, because the order is placed and re-validated
    under the host's account. Host-side rejections say only "doesn't suit everyone", so no one learns another
    person's diet or allergies.
23. **The backend is Python and FastAPI** (replaces 2 for the server, and 10). REST paths, JSON shapes and stream events
    were kept, so the website did not change. The website keeps its TypeScript schemas and mock.
24. **SQLite by default, Postgres by URL**, through SQLAlchemy. A laptop needs no database, and accounts and orders now
    survive a restart. Writes take `BEGIN IMMEDIATE` on SQLite and `FOR UPDATE` on Postgres; the test suite, including
    the race tests, runs on both.
25. **Genie runs inside the API process and uses the MCP server in memory** (replaces 19). It still goes through the same
    MCP tools and guardrails as an outside agent, without the extra HTTP hop and the 15-minute token.
26. **Our own model loop instead of an agent framework.** Groq and Gemini share the chat-completions format, so one
    client serves both, and holding the message history ourselves lets another model continue a turn that failed halfway.
27. **A newer price or time limit from the user replaces the older one.** Diet and allergens only get stricter, and
    nothing the model passes can loosen any limit.
28. **Google sign-in never merges into an existing password account by email.** We don't verify emails at sign-up, so
    someone could register another person's address and wait for them to arrive through Google. The owner signs in with
    the password once and links Google in Settings.
29. **Postgres is the project's database** (replaces 24). `DATABASE_URL` points to a hosted Neon database or to the one in
    `compose.yaml`. SQLite stays only as a stand-in for a first look and quick tests, and is refused in production.
30. **Table changes are Alembic migrations, applied when the server starts.** Accounts and orders are kept across
    updates, and nobody has to remember a command. On Postgres a lock makes servers that start together take turns. A
    test fails if a table changes without a migration.
31. **The order simulator stops asking the database when no order is on its way.** Hosted databases on a free plan sleep
    when idle and count the hours they are awake.
32. **The app opens on food, not on the chat.** Home, menus and search work without an account, as in other delivery apps,
    and Genie is one tab. Browsing and Genie share the same cart, checks and checkout, so nothing can be ordered on one
    path that the other would refuse.
33. **One storefront request per city** (`GET /api/storefront`) returns all 20 restaurants with their dishes, checked
    against the profile. Search, filters and sorting then happen in the browser without waiting for the server.
34. **The checkout page keeps the preview rule.** It holds a server preview of exactly what is on screen and places the
    order with its single-use id. Above ₹2,000 the button has to be pressed twice.
35. **Nothing is invented to look busier**: no offers, review counts, riders or online payment. Ratings a customer gives
    are kept on their own order and don’t change the restaurant’s rating from the dataset.
36. **Near-white background, photos and a serif only for the logo and large headings** (replaces the warm paper look), so
    the food carries the colour. The single chilli accent and the ban on gradients stay.
37. **The website has one mode: the real server** (replaces 3). The copy of the shop that ran in the browser was the default,
    so a missing setting quietly hid the database, Google and the AI. It is gone, and an unreachable server is said
    plainly. Tests in the browser now run against the real server too.
38. **Everything needs an account** (replaces the open pages of 32), as the owner asked. The page or dish someone wanted is
    remembered through sign-in.
39. **A price or time limit belongs to one order** (narrows 27). Once something was found under it, the next request for
    food starts without it, unless the message adds to the same order. Diet and allergies last for the conversation.
40. **Green and mango, with one Indian typeface** (replaces 36), chosen by the owner from two mockups. Restaurant cards show
    three dishes with a plus each, so adding food takes one tap less and the page has no empty bands.
41. **Genie sits to the right of every page** (replaces the tab in 32), as the owner asked. Its steps are one line that opens
    to show each call, instead of a switch.
42. **The checkout page asks for its preview when the button is pressed** (changes 34). Only the newest preview counts, so
    checking as the page opened cancelled the order Genie was showing beside it. The order is placed only if that preview
    matches the cart and total on the page. Above ₹2,000 the button still has to be pressed twice.
43. **One file changes an order after checkout** (`domain/fulfilment.py`). The customer, restaurant, rider, admin and the
    simulator all call it. It locks the order, checks who is asking and which step it is at, records who acted, and tells
    everyone involved. MCP clients still see the six official statuses only.
44. **Each half of an order is real or simulated on its own.** The simulator cooks when nobody has the restaurant’s board
    open (3 minutes without a sign of life), and delivers when no rider is free or takes the offer. So the project can be
    shown by one person, and the official tests never wait for anybody.
45. **A restaurant that is there but doesn’t answer in 3 minutes loses the order**: it is cancelled and the customer is told
    why. A rider has 45 seconds, then the next nearest is asked. Nobody is offered the same delivery twice.
46. **Only the server’s one-second tick hands out offers**, so two orders can’t pick the same rider. Unique indexes in the
    database back this up: one open offer per order and per rider, and one delivery per rider.
47. **Roles are read from the database on every request and need the website’s cookie.** Removing someone works at once, and
    an access token never carries restaurant, rider or admin powers. The first admin is made on the server’s own command
    line (`python -m twiggy.make_admin`), because an email typed at sign-up proves nothing.
48. **Partners get “look again” events without data.** What they may see is then decided by one place, the request itself:
    a restaurant gets a first name and dishes, a rider gets the address only after taking the job.
49. **Partners’ changes are kept apart from the dataset**, and test-token accounts always use the dataset, with simulated
    orders. Official results can’t depend on what a partner did.
50. **Reasons for cancelling are fixed sentences.** A restaurant’s own words would also reach Genie, which must never take
    instructions from sellers.
51. **A new dish can’t be saved until its allergens are decided**: at least one, or “None of these”. An empty list that
    nobody confirmed would look safe to someone with an allergy.
52. **Names from partners are checked, descriptions are not shown to Genie.** A dish or restaurant name that reads like an
    instruction is refused, because Genie reads names.
53. **A price or stock change stops an order that was previewed before it.** The customer sees the new total and confirms
    again; they never pay a price they didn’t see.
54. **Restaurants see a first name, the dishes and the note, never the address or phone.** The kitchen doesn’t need them.
55. **A rider can simulate the ride.** Browsers share a location only over https, and a tester is rarely in the right city.
    The simulated ride uses the same requests as a real one, so everything after the browser is tested.
56. **The delivery code is on the customer’s page and never on the rider’s.** Typing it proves the two met. Five wrong
    tries stop the delivery until an admin looks at it.
57. **The customer sees a position only while that rider has their order.** The restaurant sees a name and whether the
    rider has arrived.
58. **Genie's turn is a LangGraph graph with our own steps** (replaces 26). The owner asked for LangGraph. It gives a saved
    conversation and a real pause for the user's yes. LangChain's ready-made agent wasn't used: it would hide the hand-over
    between models, the fallback to rules and the step that alone may spend money.
59. **The graph's state is kept by a small saver of our own** in Twiggy's tables. The ready-made Postgres one needs a second
    connection pool, keeps every past state, and its async version doesn't run on Windows' default event loop. Ours keeps
    the latest state only, works on both databases, and is covered by the project's migrations.
60. **The server remembers a chat, not the browser.** A chat continues on another device, and nobody can edit what Genie
    thinks was approved. The model reads back the last 12 messages as plain text, as before.
61. **Genie can say who is cooking and riding, but not the delivery code** (`order_progress`, a new MCP tool). The code
    proves a person at the door, so it is shown on the page and never sent to a model.
62. **The admin sees reasons, not just orders.** The server decides why an order is stuck, so the page, its count and the
    tests agree. The page offers only the steps that the order's status allows, and the server checks each one again.
63. **The admin never sees the delivery code.** “It was delivered” is a separate step, recorded as the admin's.
64. **Rate limits are not wrong answers.** The first run with a real Groq key counted them as failures. The evals now wait
    for the limit per minute, stop at the limit per day, and report what wasn't asked as not scored. A model that was
    reached and failed still counts as a failure.
65. **What never changes comes first in the prompt**, and facts about the user come with their message. Groq doesn't count
    a repeated beginning towards its limits. Tool results are one line per dish instead of JSON fields.
66. **Groq gets schemas that allow null for optional fields.** Its server refuses a whole reply over `"cuisine": null`,
    which models often write for "not given". Our server drops the nulls and checks the rest as before.
67. **A search whose words name nothing says so.** The search matches names, so "vegetarian dinner" finds nothing even when
    many dishes fit. Genie is told to search again instead of telling the user that nothing fits.
68. **One request per order.** The model understands the whole wish and says it in one `order_food` or `change_cart` call.
    Code searches, chooses, adds and states the facts. Before, a normal order took three requests, too many for free
    limits. The model still decides what is wanted: which dishes, how many, how they should taste and what matters most.
69. **A model at its limit rests, for every chat.** Only the first message finds out. After a limit per day it is asked again
    once an hour, because providers don't all say when the day ends.
70. **Gemini first, then Groq, then OpenRouter** (the owner's choice), in one setting, `GENIE_PROVIDERS`. OpenRouter is
    optional and last: 50 free requests a day for all its free models together, and free models may keep what is sent.
71. **Gemini's Live models are not used**, though they show no daily limit: they answer only in audio over a live connection.
72. **Only Gemini and Groq** (the owner's choice, narrows 70). A settings file that still names OpenRouter keeps working.
73. **What Genie knows is sent with the message, not fetched by the model.** Profile, cart, usual dishes, last order, tastes and
    the dishes on screen cost a few short lines. Looking them up would cost a request. Lines with nothing to say are left out.
74. **A lasting taste must be in the user's own words.** The model proposes, code checks each word against the message. So
    neither a model's guess nor text from a menu can end up in the memory.
75. **An allergy goes into the profile, not into Genie's memory**, when the user says it about themselves. There it also
    protects menus and checkout. Genie says that it did so, and it can only add, never remove.
76. **The model's text is checked sentence by sentence while it streams.** A sentence with a price or time that is in none of
    the facts is left out, not corrected: an answer may be shorter, but not wrong. Dish names are not checked this way.
77. **Only a plain yes is an approval.** Before, any message that began with "ok" or "sure" placed a waiting order, also "ok, show
    me desserts". Now every word must belong to a yes, and a named amount must be the total.
78. **Attacks are matched by patterns, which will miss some.** That is acceptable because the model has no power to spend, and
    the server checks every write. The patterns save requests and keep the answers steady.
79. **The website checks that the server has the same `API_VERSION`.** An old server that was never restarted answers normally
    but forgets the chat between messages, which looks like "Genie can't order". The page names the problem and waits.
80. **When a message plainly is an order, a question from the model is not the answer.** Code then orders with the same tools and
    checks. The user still sees the order and says yes before anything is placed.
81. **One message at a time.** The next message waits for the whole answer and the updated cart. A queue would let someone
    answer an order they haven't seen yet.
82. **Speech is recorded and written down by a model on the server, not by the browser.** The browser stops at pauses and is weak
    with Hindi mixed with English and dish names. Groq Whisper has limits of its own, so chat keeps its requests. Recordings go
    to Groq or Gemini and Twiggy doesn't keep them. Without an AI key the browser's recognition is used.
83. **The hint given to Whisper has no "yes" or "order" in it.** Whisper sometimes repeats its hint when it hears little, and
    those words could approve a waiting order.
84. **Genie knows the usual recipe of every dish.** The dataset has names and allergens but no ingredients, so "something with
    potato" can't be answered from it. The recipes are general cooking knowledge, kept in one file and checked by a test against
    the allergens and veg marks in the dataset. They choose food. For the allergens restaurants list, only the listed
    allergens decide; for other allergies see 98.
85. **The user's own food words win over the model's search.** If the message says potato and the model searches for something
    else or for nothing, code searches for potato.
86. **"Without paneer" holds until the order is placed** or the user asks for paneer. It is kept in the conversation's state, not
    left to the model to remember.
87. **A restaurant's name is not a dish.** "Dosa" no longer matches everything Dosa Co 25 sells. This cost one official eval that had
    passed for the wrong reason, and the number is reported as it is.
88. **Genie's own pick gives way without a question.** After "something without paneer" it chooses a dish; if the user then says
    "potato", that pick is replaced. A dish the user named, accepted or changed is never dropped without a yes.
89. **A sped-up demo order says so**, because "around 9:30 pm" and "Delivered" a minute later contradict each other.
90. **Free hosting on Neon, Render and Vercel** (Taneesh: everything free). The server needs a program that keeps running, for
    the order simulator, live updates and chat turns of up to 55 s, so it can't be split into short functions. A free
    monitor keeps Render's server awake.
91. **The visitor's address from a proxy is used only to share out limits**, because a caller can make it up. Password
    guessing is limited per account instead.
92. **Groq gets hints instead of lists of allowed values.** Groq refuses a whole reply when one value isn't in a list
    ("vegetarian" where we say "veg"), and refused it again on every retry. Code reads what the model writes, and a call
    that is refused anyway is taken from Groq's error and checked by our own code, without a second request.
93. **A plain wish that code understands word for word ends in an order.** When the model answers "jain food, gluten free" with
    a list, a question, "nothing fits" or a search that finds nothing, code carries out the wish. One word that code doesn't
    know, or something in the cart, leaves it to the model. The evals count these turns ("Finished by code"), so the score
    doesn't hide them.
94. **Genie asks no faster than the free plan allows.** A model that has named its limit per minute rests before the next
    request instead of being refused.
95. **An eval run continues only with the same code.** Answers of two versions don't add up to one score.
96. **Orange and white blocks, with Genie as a robot that opens a pop-up.** Replaces the green and mango look and the docked
    panel. A docked chat took a third of every page, also for people who only browse. Closing the pop-up never loses a
    message or a waiting order, and always turns the microphone off.
97. **Signing out ends the session on the server.** The cookie holds a random id that is looked up on each request, so signing
    out, changing the password and "sign out the others" work at once. It costs one small query per request.
98. **An allergy that no restaurant lists goes by the usual recipe, and says so.** Refusing "fish" or "sesame" as unknown would
    be worse than leaving out dishes that usually contain them. The preview always tells the user to ask the restaurant.
99. **Only the website can loosen a diet or remove an allergy.** An assistant's token can make them stricter.
100. **Staff are added with their email and a team code.** The server sends no emails, so an address alone doesn't show who
     owns an account. Requests to the admin say whether Google confirmed the address.
101. **The host edits the shared cart like any other**, but only their own dishes change. Emptying it ends the group order.
102. **A partner's restaurant closes at its closing time.** Opening it later for one night still works.
103. **Each person gets 100 AI messages a day**, then the built-in rules answer and Genie says why. The free AI limits are
     shared by everyone.
104. **Limits stated over MCP hold for the cart.** An assistant said "under ₹300" when searching and forgot it when adding, and
     the server let it through. The server now remembers, because a limit that depends on the model's memory isn't a limit.
     It counts even when the call that stated it was refused (corrected in phases 31 and 32, see 120).
105. **Everyday argument names are accepted, unknown ones are reported.** Dropping `max_price` in silence looked like a search
     that ignores the budget.
106. **A model that stays silent goes to the back of the line for five minutes.** Before, every message waited for it again.
107. *(Replaced by 112.)* **Guests get a real account for one day** instead of a shared demo account, so nobody sees another guest's cart, and every
     rule works as for anyone else. They can't set a password, link Google or work as a restaurant or rider.
108. **Weather only breaks ties.** It never hides a dish or changes a limit, and only counts when the user left the choice open.
     Open-Meteo needs no key, and gets the city's position only.
109. **`/break` uses the same public MCP server as everyone.** The page reads whether a trick was refused from the server's answer.
     A server that is down shows as an error, never as a refusal.
110. **An open wish shows dishes and waits.** “Something sweet under 200” used to put a rasmalai in the cart. Now Genie shows up to
     four different dishes and adds the one the user picks, by name, place, “the cheapest” or a tap. Naming a dish, or saying
     “surprise me”, still goes straight to the order check. Picking needs no AI request.
111. **The user can raise their own limit.** Two of a ₹148 dish under a ₹200 limit was refused three times in a row, with no way on.
     Genie now names the new total and asks. A yes raises the limit to exactly that total, and the order still needs its own yes.
     A model can lead to the question but can't answer it, so 104 stands.
112. **No guest accounts (replaces 107).** Everyone signs in. Migration 0011 drops the column.
113. **Messages with one meaning cost no AI request**: a pick, an amount, a yes or no, hello and thanks. The free limits are small,
     and code answers these at once. Finding food for a wish stays with the model.
114. **A reply answers first and then offers one next step.** Questions about a waiting order (“how spicy is it?”) used to be ignored
     or to drop the order. Now they are answered from the menu and the order is shown again. “None of these” brings new dishes for the
     same wish, and “under 100” after “something sweet” still means sweets.
115. **What Twiggy can't do is said plainly**: no coupons, refunds, scheduling or human agent. `agent/talk.py` holds these answers.
     Questions about paying and delivery fees have one true answer, so code gives it and no model can invent an offer.
116. **An empty search says why.** “It starts at ₹272” helps more than “nothing fits”, so the search runs once more without the price
     and time limits, only to name the price. Dishes over a limit are still never offered.
117. **Politeness and questions are no yes.** “Ok thanks”, “ha ha” and “ok is this good?” used to place the order. Now Genie says that it
     isn't ordered yet and asks again. Asking once too often costs less than an order nobody wanted.
118. **The server shares two memory pools between its threads.** Every password check borrows 19 MB, and Linux kept it apart for each
     thread: 200 sign-ups, 40 at a time, took the server to 815 MB. With two pools the same load stays at 246 MB, under the free host's 512.
119. **The server counts the approvals.** `place_order` used to accept `acknowledge_total_inr` on the very first call, so an assistant could
     give both approvals itself. Now the confirmation remembers that the user was asked again, and only a call that starts after that can
     place the order. Orders over the profile's budget need the second approval too: a budget that only produces a warning isn't kept.
     A limit stated for this order replaces the usual budget, because it is newer and more precise.
120. **A price or time limit outlasts a refused call.** It used to be forgotten, so that a slip couldn't lock the user out. But then the same
     dish went in when the assistant left the limit out. The refusal now says how to pass a new number, which is enough of a way out.
121. **`open_hours` is shown and not enforced for the dataset's restaurants.** The dataset's README says that `is_open: false` must not take
     orders, and says nothing about the hours. Closing 111 restaurants at night would make the same test pass at noon and fail at
     midnight. Restaurants run by a partner do follow the switch and hours that the partner sets.
122. **Tokens from Settings end after 90 days, test tokens don't.** A forgotten token in an assistant's settings file shouldn't work for ever.
     Tokens made before this change keep working until they are revoked.
123. **A question keeps the order waiting, also with an AI model.** Questions go to the model, and the order used to be dropped before it
     answered. Now code shows the order again, with a new confirmation, unless the answer brought other dishes.
124. **Lint looks for mistakes, not for taste.** ESLint with Next's rules and Ruff run in CI. Ruff reads the code as Python 3.11, the oldest
     version we promise: two lines had made the server fail to start on it, and tests on 3.13 couldn't see that.
125. **A dish on a card is judged like one in the cart.** The evals count a forbidden dish as a violation when Genie only shows it, and an
     alternative above the stated limit no longer passes as one.
126. **Dishes that a model makes up are replaced by a real search.** The first live test showed "Both are vegetarian" without any dish: the
     sentences with invented prices were left out, as they should be, and the rest was about nothing. When that happens before any search,
     code now looks for the food itself.
127. **A yes to a dish offered only in words adds that dish.** "I can add one for you" leaves nothing waiting, so a yes went back to the
     model, which asked again. It counts only when the offer names one dish on the screen, and the order still needs its own yes.
128. **Two weather services.** Open-Meteo counts its free limit per IP address, and free hosts share one between many apps. The live server was
     refused, so MET Norway is asked next. It gets the city's position and this site's address, which its terms ask for.
129. **One overloaded Google model sends the message to Groq.** On the live server four Google models failed one after the other, and the answer
     took 12 seconds. Now all of a provider's models go behind the next provider for two minutes. After that Gemini is first again.
130. **Genie's words under an order's card follow the order.** The card is live and the sentence was not, so a delivered order still read "will
     start cooking soon". The website knows which status a sentence was said about, and once the order moves on it shows where the order is
     now. That needs nothing new from the server and also holds for chats saved earlier.
131. **A reply is read aloud once.** Reading starts only when an answer finishes on this page, so a reload, an earlier chat or an order's news
     no longer starts it again.
132. **A heart is saved for good, or it says that it wasn't.** Two hearts tapped quickly could undo each other, a failed save was silent, and a
     reload right after a tap cancelled it. Saves of one restaurant now run one after the other and the last tap wins. The hearts got a white
     disc and a Favourites filter among the restaurants; the account menu no longer lists them, Settings still does.
133. **Genie's pop-up ends below the top bar, robot included.** It was sized for the window alone, so on a laptop the bar hid the robot.
134. **Sharing the cart has one true answer.** A model said it couldn't be done, although the cart page has "Order with friends".
135. **A silent Google model counts like an overloaded one.** On the live server all four stayed silent for 6 seconds each, and the answer took
     25. After the first silence the message now goes to Groq, and Gemini is first again after two minutes.
136. **The model is told which language to answer in.** Gemini answered an English message in Hinglish, although the rules ask for the
     user's language. Code sees that already, and says nothing when it isn't sure.
137. **Dishes have hearts too.** All sizes of a dish share one, kept under one of their ids in `favourite_dishes` (migration 0013). Saved dishes
     stand on the home page with a plus, because the reason to save one is to order it again; Settings lists them all, also those that can't
     be had now. `API_VERSION` stays 28: a website that is ahead of the server only can't save dishes yet, and its chat keeps working.
138. **What Whisper makes up is not a message.** In noise it "hears" how videos end ("Thank you for watching"), and it is sure of it. Such
     phrases are dropped, and so are pieces without speech. When a piece with speech is unclear, nothing is sent, because the unclear part may
     be "no peanuts". The user is asked to say it again. The log keeps how well a recording was heard, never its words.
139. **The model always knows the weather, and code answers who asks for it.** On an ordinary day the model was told nothing, so it said "perfect
     for this weather" without knowing it. Who names the weather now hears what it is and why the first dish goes with it, or that Genie can't
     see it. Only such a message waits for the weather service. Unasked, an ordinary day still isn't mentioned.
140. **Describing words are taken out of a model's search.** "Light sweet" and "savory" name no dish, so nothing was found, and Genie said so
     above dishes that fit. What the user ruled out is taken out as well.
141. **Dishes of several restaurants are a choice, never a set.** An order holds one restaurant. A sentence that offers a "trio" from two is left
     out, and the user is told why.
142. **A yes with a number that fits nothing is asked about.** "Yes, order 240" picks the dish on the screen that costs ₹240. When there is none,
     Genie says what the dish does cost and asks again.
143. **Google sign-in is published, not in testing.** Judges use their own Google accounts, which nobody can list beforehand. Twiggy asks only
     for name, email and profile, which needs no review by Google. Google wants a privacy page and terms from every public app, so
     `/privacy` says what is stored and who gets what; it has to change together with the code. Spaces copied along with the id or the secret
     are dropped, because Google then answers only "invalid_client".
144. **A model may only name dishes that somebody nearby sells.** Asked what a grandmother would enjoy, a model named an aloo paratha that it had
     read in the weather hint. A dish that no tool, screen, cart or user has named is held back: the model is told once to search, and
     when it still doesn't, code searches.
145. **An unclear message never drops an order that waits.** "Blorp", "done" and "fine" neither place it nor forget it: Genie says it isn't
     ordered yet and asks again. Questions about the dish, such as how spicy or oily it is, are answered first.
146. **A short correction is about the cart.** "2 dosas actually", "no vada", "reduce to 1" and "make it vada" change the line they name and
     leave the others alone. Before, they added a dish or offered new ones.
147. **What a dish is made with is no second dish.** "Dabeli with extra peanuts" matched the dabeli twice and ordered two.
148. **"Allergic" is said only to someone who is.** Who asks for a dish without peanuts hears that they asked for it.
149. **"Right now" is only for what may come back.** Nobody in Delhi has idli on a menu, and "not available right now" sounded as if waiting would
     help. When no menu in the city has a dish, Genie says it isn't available in that city and shows what is, to choose from. Closed, sold out
     or out of reach are still said as before. A model is told the same, and also when an allergy or the diet is the reason.
150. **A question that is left out is asked by code.** An invented price can sit inside the model's question. Without that sentence only "Sure!"
     was left. When nothing else in the turn leads on, Genie now asks what the user is in the mood for, with suggestions to tap, or which of
     the dishes on the screen they would like. The check on prices stays as strict as it was.
151. **A usual is offered only to someone who has one.** A model asked a new account "Would you like to go with your usual?". The facts now say that
     there are no orders yet, and such a sentence is left out, so the question of decision 150 takes its place.
152. **Comparisons and counts are made by code, not by a model.** Asked to swap a paneer dish for something less spicy, a model offered the same dish,
     as spicy, from another restaurant. A swap that asks only for less spice is now made by code: a different and milder dish of the same
     restaurant, or an honest "I couldn’t find one". "Make it two" while a new cart is offered is about the dish on offer, and "teekha" or "spicy"
     counts in the search even when the model leaves it out. Sentences use the same words for spice as the dish cards.
153. **Tapping Genie starts a new chat.** Taneesh asked for it. Before, a tap showed the last chat again (decision 96). That chat stays under
     Earlier chats, the cart stays as it is, and a chat with no message is never saved. A tap still opens the same chat while its order waits
     for a yes, while Genie is answering or has an answer nobody has seen, and while the robot is telling an order's news.
154. **"Something else" is new in the whole chat.** Genie remembers every dish it showed or named in a chat, also those a model brought, and leaves
     them out until nothing new fits. Then it says so and starts again. Code answers, however it is spelled ("sumething else").
155. **"Add idli and suggest something new" is two requests.** Code changes the cart first and then suggests, from the same restaurant if it can, since
     an order holds one restaurant's dishes. The order check comes after the choice. A yes to an order is never read out of such a message.
156. **A model reads only the dishes that are on the cards.** It used to read more of the search than the user saw, and recommended a dish that was on
     no card. One it names from further down a menu gets a card.
157. **A new message ends the reading aloud**, whoever wrote it. Only the newest reply is read.
158. **"My favourites" are the hearts.** Genie didn't know what was saved on the website and showed the order that was in the cart. Code now answers:
     it shows the saved dishes (or a saved restaurant's) that can come and fit the wish, names the ones left out and why, and "all of them" puts
     them in one order when they are from one restaurant. An open wish such as "something under 1000" looks at them first. Hearts are still
     only set on the pages. Asking twice for the usual no longer makes it two.
159. **Typing mistakes are put right before anything is read** (`spelling.py`), but only towards words Twiggy listens for, and never a real word that
     merely looks like one ("better" is no butter). No slip becomes a word that approves an order. A dish's name written as one word
     ("pavbhaji") is that dish. A model still reads what was typed.
160. **The order card shows the diet only when there is one to keep.** A green "Non-veg" under a vegetarian dish read as a label of the dish.
161. **What a message rules out is read first.** "Something apart from my favourites" brought the favourites: Genie saw the word and not what stood
     before it. `left_out` in `parse.py` now takes such parts out of the message (my favourites, my usual, this place, a dish, a restaurant), so
     nothing after it can take them for a wish. Code turns them into names and every search leaves those out, also one a model makes. They
     count again as soon as the user asks for them. "I said ..." is a correction: Genie says it got it wrong and doesn't show the same dishes
     again. "I said yes" is still no approval.
162. **A named restaurant and a named dish belong together.** "Dal makhani from Tadka Express 33" is that dish from there, and the 33 is no amount.
163. **Built-in rules answer only what they read to the last word.** One keyword used to be enough, so "my favourites are getting boring" got the favourites. `reads_all` in `parse.py`
     now says whether code knows every word, and if not, a model reads the message. A plain yes or no to a waiting order, the page's buttons and a bare amount still never go to a model, and
     code still enforces diet, allergies, budget and the yes. Cost: more messages use a model's free limit. When it is used up, the rules answer as before.
164. **What a model understood as unwanted counts.** `order_food` and `search_restaurants` take `without`, which joins what code read, and every search of that order leaves it out. An allergen
     in it becomes a limit for the chat. The model also knows the saved hearts and can show them. The instructions grew by about 160 tokens a request.
165. **"I can't have milk" is a limit, not a wish for milk.** It counts like an allergy for the rest of the chat, also as "doesn't eat nuts" and "dairy nahi khata".
166. **A fault in a model's turn still ends in an answer.** The model gets the error back and can try another way. If the turn itself breaks, the built-in rules take it from its start, as long as nothing has changed.
167. **A limit below what is already in the cart is asked about.** "Something sweet up to 200" next to a dinner of ₹818 used to refuse the checkout for good. Genie now asks whether to raise the limit for this order. The order still needs its own yes.
168. **"Show me something else" gets dishes, not a question.** In a run with a real model, gpt-oss-120b asked "What kind of flavours?" back. When someone asks to be shown or suggested something, and the model only asks back, code
     looks for dishes within what they ruled out. The model still asks its own question when the message leaves everything open. Favourites that were ruled out count again as soon as they are asked for.
169. **"Don't cancel it" is neither a no nor a yes.** It was taken for "don't place it". The order is now shown again for a clear yes. A quicker swap has to be quicker, and a vegetarian dish is not swapped for meat unless the user
     names it. "Not dosa" no longer rules out a restaurant called Dosa Cafe.
170. **A new page load ends the user's oldest live stream instead of being refused.** On the live site, the server isn't told that a tab has gone, because the website's host keeps the line open. After 20 page loads a user got no more
     live updates. Now the oldest stream makes room, and every stream ends after 30 minutes. A tab that is still open connects again within seconds.
171. **"Make it two" with an empty cart always ends in a question.** In the last eval run, gemini-3.5-flash-lite answered it twice without asking anything. A claim to have made it two is now taken out when the cart didn't change,
     and code asks what the user would like. A model that asks by itself keeps its own words.
172. **A clear wish gets dishes, whatever the model does with it.** All 40 official questions were played against 62 scripted models that say "Sure!", say that nothing fits, or pick a wrong tool. When code understands every word of a wish and the
     model's turn brought no dish, code carries the wish out. A chat that begins with "something nice" or "make it two" gives a model nothing to go by either, so the user is asked and nothing goes into the cart.
173. **A closed restaurant promises no opening time.** `is_open` decides alone whether a restaurant takes orders, so "Opens 10:00" was wrong at 1 PM. Cards say "Not taking orders" under red and white "Closed" tape, and the restaurant's page
     gives its hours only as its usual hours. That also holds for a restaurant that closed itself, because it opens again by hand.
174. **The shared test login can't be taken away.** Its password is in the README, so anyone could have changed it or deleted the account, and the next person would have been locked out. The server refuses both for that one email address.
     Its cart, chats and profile stay open to change, so that everything can be tried.
