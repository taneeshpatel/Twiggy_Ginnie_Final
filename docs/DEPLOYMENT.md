# Put Twiggy online, for free

Three free accounts, none of which asks for a card (checked 22 December 2026):

| Part | Host | Free limit that matters |
|---|---|---|
| Database | [Neon](https://neon.com/pricing) | 1 GB, 100 compute hours a month. Sleeps after 5 idle minutes and wakes by itself |
| Server and MCP (`apps/api`) | [Render](https://render.com/docs/free) | 750 hours a month, 512 MB (Twiggy used 227 MB). Sleeps after 15 idle minutes and takes about a minute to wake |
| Website (`apps/genie`) | [Vercel](https://vercel.com/docs/plans/hobby) | 100 GB of traffic a month, personal and non-commercial use. Doesn't sleep |

A fourth free account, [UptimeRobot](https://uptimerobot.com), keeps the server awake.

Never put a key or the database address in the repository, a chat or a screenshot. They go only into Render's form.

## 1. Database

1. In [Neon](https://console.neon.tech), create a project in **AWS Asia Pacific (Singapore)**. Make a new one for the
   website, even if you already use Neon on your computer.
2. Press **Connect** and copy the address that starts with `postgresql://`.

## 2. Server

1. In [Render](https://dashboard.render.com), choose **New > Web Service > Public Git Repository** and paste
   `https://github.com/taneeshpatel/Twiggy_Ginnie_Final`.
2. Fill in the form:

   | Field | Value |
   |---|---|
   | Language | Python 3 |
   | Branch | `main` |
   | Region | Singapore |
   | Root Directory | leave empty |
   | Build Command | `pip install -r apps/api/requirements.txt` |
   | Start Command | `cd apps/api && python -m twiggy` |
   | Instance Type | Free |
   | Health Check Path (under Advanced) | `/healthz` |

3. Add these environment variables:

   | Name | Value |
   |---|---|
   | `ENV` | `production` |
   | `HOST` | `0.0.0.0` |
   | `TRUST_PROXY` | `true` |
   | `JWT_SECRET` | press **Generate** |
   | `DATABASE_URL` | the address from Neon |
   | `PUBLIC_ORIGIN` | `https://example.com` for now; step 3 gives the real one |
   | `GOOGLE_GENERATIVE_AI_API_KEY` | your Gemini key |
   | `GROQ_API_KEY` | your Groq key |

   Don't set `PORT`: Render does.
4. Press **Deploy**. When it is live, open `https://<your server>.onrender.com/readyz`. It should answer
   `{"ok":true,"restaurants":120,"dishes":3000}`.

## 3. Website

Vercel's free plan imports a repository only for its owner, so this uploads it from your computer instead. It needs no
access to the repository. In the main folder of the project:

```
npx vercel@latest login
npx vercel@latest link
```

`link` asks a few questions: create a **new** project, name it for example `twiggy-genie`, and say no to connecting Git.
Then open the project on [vercel.com](https://vercel.com/dashboard):

1. **Settings > Build and Deployment > Root Directory**: `apps/genie`, then Save.
2. **Settings > Environment Variables**: add `CORE_URL` with the server's address, `https://<your server>.onrender.com`.

Back in the main folder:

```
npx vercel@latest deploy --prod
```

It prints the website's address. In Render, open **Environment**, set `PUBLIC_ORIGIN` to exactly that address and save.
The server restarts by itself. Until this is done, signing in works but every change is refused.

## 4. Keep the server awake

In [UptimeRobot](https://uptimerobot.com), add an HTTP monitor for `https://<your server>.onrender.com/healthz`, every
5 minutes. That address doesn't touch the database, so the database can still sleep.

A month has at most 744 hours and Render gives 750, so keep only this one free service in that Render account. Render may
still restart a free server at any time. Orders and chats are in the database, and moving orders continue where they were.

## 5. Check it

1. Open the website in a private window, sign up, and order by chat.
2. Get a test token, as the judges do, and use it in MCP Inspector or Claude Desktop ([MCP.md](MCP.md)):

   ```
   curl -X POST https://<your server>.onrender.com/api/eval/token -H "content-type: application/json" -d "{\"diet\":\"veg\",\"allergens\":[\"peanut\"],\"city\":\"Bengaluru\",\"budget\":500}"
   ```

   The MCP address is `https://<your server>.onrender.com/mcp`. **Settings > Connect an assistant** on the website shows it too.
3. To make yourself admin, put the online `DATABASE_URL` in `apps/api/.env` for a moment, run
   `python -m twiggy.make_admin YOUR_EMAIL` in `apps/api`, and put the old value back
   at once. Use the same code as the server that is online: Twiggy updates the tables of any database it opens, and an older server
   then stops at its next start with "This database was updated by a newer version of Twiggy". The cure is to deploy the newest code.

Google sign-in is optional: [GOOGLE_SIGN_IN.md](GOOGLE_SIGN_IN.md) says what to add for a site that is online.

## Later versions

**Update the server and the website together.** They compare version numbers, and the website says so when the server is older.
Table changes run by themselves when the server starts.

- Before updating, look at **Environment** in Render. If `GENIE_MODEL`, `GENIE_BACKUP_MODELS` or `GENIE_FIRST_CHUNK_S` is set there, it wins over the newer
  choice in the code. Remove it unless you chose it on purpose.
- `WEATHER_URL` can stay unset. `off` turns the weather suggestions off.

- Server: in Render, **Manual Deploy > Deploy latest commit**. To use another branch, change it in Settings.
- Website: get the new code, then run `npx vercel@latest deploy --prod` again.

## What free means in practice

- **AI runs out.** Gemini and Groq allow a limited number of requests a day, shared by everyone who uses the site and by
  whoever uses the same key on their own computer. After that the built-in rules answer, and the chat says so. MCP tools
  don't use our AI, so tests that connect to `/mcp` never use up these limits.
- **The first page after a quiet spell is slower**, because the database wakes up. Without step 4 the server sleeps too,
  and a first request can take a minute, which an automatic test may count as a failure.
- **Going over a limit pauses the service until the next month** instead of costing money, as long as no card is added.
