# Set up sign in with Google

Google sign-in works beside email and password. Until these steps are done, the sign-in page shows the button
switched off with a note (and hides it in production). It takes about
five minutes and costs nothing.

1. Open the [Google Cloud console](https://console.cloud.google.com/projectcreate) and create a project, for example
   "Twiggy".
2. Open [Google Auth Platform → Branding](https://console.cloud.google.com/auth/branding) and press **Get started**. Enter
   an app name and your email address, choose **External** as the audience, and finish.
3. Open [Audience](https://console.cloud.google.com/auth/audience) and press **Publish app**, so that anyone with a Google
   account can sign in. While the app is in testing, Google may let in only the people listed under **Test users**.
   Twiggy asks only for a name, an email address and a profile, so Google doesn't have to review it first. Don't upload a
   logo: that does start a review.
4. Open [Clients](https://console.cloud.google.com/auth/clients) and press **Create client**:
   - Application type: **Web application**
   - Authorized redirect URIs: `http://localhost:3000/core/api/auth/google/callback`
   - Leave "Authorized JavaScript origins" empty.
5. Copy the client ID and client secret into `apps/api/.env`. Copy the secret straight away, as Google may not show it
   again. Never commit it or paste it into a chat.

   ```
   GOOGLE_CLIENT_ID=....apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=...
   ```

6. Restart the server and open http://localhost:3000/login. Use `localhost`, not `127.0.0.1`: the address must be the one
   given to Google.

## For a site that is online

1. Add `<website address>/core/api/auth/google/callback` to the client's redirect URIs. It is the website's address, not the
   server's. One client can list this and the localhost address.
2. In [Branding](https://console.cloud.google.com/auth/branding), Google wants three links from a published app: the home page
   `<website address>`, the privacy policy `<website address>/privacy` and the terms `<website address>/privacy#terms`.
3. In the server's settings (Render: **Environment**), add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and check that
   `PUBLIC_ORIGIN` is the website's address. Save and deploy.
4. `<website address>/core/api/auth/google` should now say `"enabled":true`, and the sign-in page shows the button.

Google's page then says "to continue to" and the site's address instead of "Twiggy". That is normal without a brand review.

## If it doesn't work

`python -m twiggy.check` in `apps/api` asks Google whether it accepts your id and secret.

| What you see | What to do |
|---|---|
| The button is switched off | One of the two values is missing in `apps/api/.env`, or the server wasn't restarted |
| `Error 400: redirect_uri_mismatch` | The redirect URI in step 4 differs. It must match exactly, including `http` and no `/` at the end |
| `Error 403: access_denied` | The app is still in testing: publish it, or add the address to the test users (step 3) |
| "Google sign-in didn't work" | The server's terminal names the reason. `invalid_client` means the secret is wrong |
| "That email already has a Twiggy account" | Sign in with the password, then press **Connect Google** in Settings |

## How it works

`apps/api/twiggy/http/google.py` runs the OpenID Connect code flow with PKCE, a state and a nonce. The website never sees
the client secret. People are recognised by Google's permanent account id, not their email. A password account with the
same email is never taken over, because its email was not verified.
