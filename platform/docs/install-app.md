# Install the app

nexusHome installs on a phone or a computer as an app: its own icon, its own window without the browser's bars,
and it updates itself. It is the same web app, served by the platform; nothing comes from a store.

The platform must be served over HTTPS (as at `SITE_URL`): browsers only install apps, and only run their service
worker, from a secure address.

## On Android (Chrome)

1. Open the platform's address in Chrome and sign in.
2. Chrome's menu (⋮) → **Install app** (on some versions **Add to Home screen** → **Install**).
3. Open **nexusHome** from the home screen: it starts in its own window.

## On iPhone or iPad (Safari)

1. Open the platform's address in Safari.
2. **Share** → **Add to Home Screen** → **Add**.
3. Open **nexusHome** from the home screen and sign in.

The installed app keeps its own session, separate from Safari's: sign in once inside the app. A session lasts
30 days without using the app (`REFRESH_TOKEN_DAYS`); using it keeps it going.

## The install banner

On a phone or tablet, in the browser, every page starts with a banner: **Install nexusHome**.

- **Install** on Android opens Chrome's own install dialog once Chrome offers it: after a tap on the page and
  about 30 seconds on the site. Before that, and in Firefox, it shows the browser menu's steps.
- **Install** on an iPhone or iPad shows the steps (Safari or any other browser, iOS 26): **Share** (in Safari it
  may be under **⋯**) → **Add to Home Screen** (scroll or **View More** if it is not there) → keep **Open as Web
  App** on → **Add**.
- **Not now** (×) hides it on that device for 7 days.
- It never shows in the installed app, nor on a computer. Chrome on Android also hides it once the app is
  installed.

## On a computer (Chrome or Edge)

The install icon at the end of the address bar, or the browser's menu → **Install nexusHome**.

## Without connection

When the platform cannot be reached (the phone off the home network without a way in, the NAS off, the
platform restarting), the app says so instead of showing old data as current:

- A grey layer covers the app: **No connection to nexusHome**, with a hint to check the network or the NAS.
  Nothing underneath can be touched, so no command is sent blind. What was on screen stays as it was, including
  anything half typed.
- The app keeps asking the platform every 2 seconds, and at once when the phone gets its network back. As soon as
  the platform answers, the layer goes and the data reloads. There is nothing to press.
- A failed request alone does not decide: the app first asks the platform whether it is there. A short drop that
  only cut one request reloads the data and shows nothing else; a door or light command cut by it says
  **Connection lost** and is never sent again by itself (when opening the door, also that it may be moving): look at
  the door's state and decide.
- A board that does not answer (the platform is fine, the board is not) is shown as before: the board offline,
  or "The device did not answer", never the grey layer.
- Opening the app with the platform out of reach shows the layer, never the sign-in page; it signs in by itself
  when the platform is back.

## Updates

A new release of the platform reaches the installed app by itself: an open app checks every hour and whenever it
comes back to the screen, and reloads into the new version as soon as it finds one (a form half filled at that
moment is lost: releases are rare). Nothing to reinstall.

## The icons

The app icons, the favicon and the header logo come from one drawing, `frontend/public/icons/source.svg`. After
changing it, `make icons` regenerates every size (the files are committed).
