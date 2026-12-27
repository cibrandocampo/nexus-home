# Sign in with a Synology NAS

The platform can let people in with the account they already have on a Synology NAS, through OpenID Connect (OIDC) and
Synology's **SSO Server** package. Their NAS password never reaches the platform.

Each account signs in **one way only**: with the NAS, with a code by email, or with a password. An account of the NAS has no
other way in, so while the NAS is down that person waits.

Made for DSM 7. Another OIDC provider should work too: see [Other providers](#other-providers).

- [Before you start](#before-you-start)
- [1. Set up SSO Server](#1-set-up-sso-server)
- [2. Configure the platform](#2-configure-the-platform)
- [3. Try it](#3-try-it)
- [Who can open an account](#who-can-open-an-account)
- [People who already have an account](#people-who-already-have-an-account)
- [Day to day](#day-to-day)
- [If something fails](#if-something-fails)

## Before you start

- **The platform and the NAS both need a domain with valid HTTPS** ([deployment.md, HTTPS](deployment.md#5-https)). The app must
  also reach the NAS at its public address from inside its container.
- **Each person needs an email on the NAS** (DSM: Control Panel → User & Group).
- **Keep one administrator that signs in with a password.** When the platform runs on that same NAS, a broken SSO Server would
  otherwise lock everybody out.

## 1. Set up SSO Server

In DSM, install **SSO Server** from Package Center and open it:

1. **General Settings**: set the **Server URL** to the public address of the NAS, for example `https://nas.example.com`. Use the
   same address in `OIDC_DISCOVERY_URL` below.
2. **Service → OIDC**: tick **Enable OIDC server**.
3. **Application**: add an OIDC application called `nexusHome`, with this redirect URI (the platform's address, with **no** final
   slash):

   ```
   https://home.example.com/api/auth/oidc/callback
   ```

4. Copy its **Application ID** and **Application Secret**. To see them again, select the application and choose **Edit**.

## 2. Configure the platform

In `.env`:

```env
SITE_URL=https://home.example.com
OIDC_DISCOVERY_URL=https://nas.example.com/webman/sso/.well-known/openid-configuration
OIDC_CLIENT_ID=<Application ID>
OIDC_CLIENT_SECRET=<Application Secret>
```

Then apply it with `docker compose up -d`. The variables are described in
[configuration.md](configuration.md#signing-in-with-the-nas-oidc).

## 3. Try it

1. Open the sign-in page signed out: there is a **Sign in with Synology** button.
2. Sign in on the NAS with an account whose email is not on the platform yet. The platform says that an administrator has to
   approve it.
3. As the administrator, open **Settings → Users** and approve it.
4. Press the button again: that person is in.

## Who can open an account

An administrator decides it in **Settings → Ways to sign in**, under **SSO**:

| Ticked | A person of the NAS without an account here |
|---|---|
| Nothing | Nobody signs in with the NAS |
| *Sign in* | Is refused |
| *Self-registration* (as it comes) | Registers and waits for an administrator |
| *Self-registration and access* | Comes in at once, **and can open the doors** |

The platform trusts the emails the NAS gives. With *Self-registration and access*, whoever gets an account on the NAS gets the
garage door with it.

**Settings** shows administrators how many people wait. Approving sends the person an email; rejecting deletes the request, and
they may ask again. An account that signs in with the NAS begins when its person presses the button: an administrator cannot create
it beforehand.

## People who already have an account

**Before turning it on, check that everyone has the same email here and on the NAS.** Correct it in **Settings → Users** or in DSM.

The first time they press the button, the platform finds the account with that email and asks for its password, or for a code sent
there. That links the two: the account keeps everything it had and, from then on, signs in only with the NAS. There is no approval
to give, and it works even with codes and passwords turned off. An administrator cannot undo it.

If the emails differ, the platform takes the person for somebody new. Should that happen, delete the new account in **Users**, make the
emails match and have them press the button again.

## Day to day

- **When the NAS is down**, the button says so. People with a code or a password sign in as always.
- **The door PIN** of these accounts is changed with a code by email, so it needs the mail server.
- **Taking access away**: disabling the NAS account does not end a session that is already open here. Turn off the account's access in
  **Users**: that closes its sessions.
- **If somebody's email changes on the NAS**, they cannot come in until an administrator writes the new one in **Users**. Synology
  identifies people by their username, which can be given to somebody else later; the email tells them apart.
- **Before you give a NAS username to somebody else**, turn off or delete the account here of the person who had it.
- **Logging out of the platform does not sign out of the NAS.** On a shared device, sign out of DSM too.

## If something fails

| What you see | What to check |
|---|---|
| No button | `OIDC_DISCOVERY_URL`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` must all be set, the container recreated (`docker compose up -d`), and *Sign in* ticked for SSO in **Ways to sign in** |
| The app does not start | Its log names the variable: `SITE_URL` is missing, or `OIDC_DISCOVERY_URL` is not `https` |
| "Not available right now" | `docker compose logs app` has the reason. "… belongs to another issuer": the Server URL in SSO Server and the address in `OIDC_DISCOVERY_URL` are not the same. Otherwise the app may not reach the NAS: this must print 200: `docker compose exec app python -c "import requests; print(requests.get('<OIDC_DISCOVERY_URL>', timeout=5).status_code)"` |
| The NAS refuses the request | The redirect URI must match exactly, with no final slash |
| "There is no account here for that Synology account" | Self-registration is off for SSO: turn it on in **Ways to sign in** so that they can register |
| The email belongs to an account that signs in another way | That account cannot be linked now: its access is off, it waits for approval, it has not finished its first sign-in, or it belongs to another account of the NAS. See it in **Users** |
| Linking the account took too long | There are 10 minutes to enter the password or the code. Press the button again |
| The email of the Synology account has changed | Write the new one in **Users** |
| "That Synology account cannot use this platform" | The account's access is off |
| "We could not sign you in" | The person cancelled or took over 10 minutes. If the log says "SSO answer refused", the reason follows: a wrong ID or secret, for example |
| The NAS account has no valid email | Add it in DSM |
| No administrator can sign in | Let one back in from the server with a password: `docker compose exec app python -m app.users.restore_access <email>` ([configuration.md, Signing in](configuration.md#signing-in)) |

## Other providers

Any OpenID Connect provider that offers a discovery document, the authorization code flow, PKCE (`S256`), signed ID tokens (RSA or
elliptic curve) and an `email` claim should work. Set `OIDC_PROVIDER_NAME` to the name for the button.
