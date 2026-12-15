# IdeationMax website

Redesigned static version of https://ideationmax.com, served by an unprivileged nginx container. No build step, no Node runtime, no third-party requests at page load (fonts are self-hosted).

```
ideationmax/
├── .env                      # your settings: port, offer, AI assistant keys (from .env.example)
├── .env.example              # template for .env
├── docker-compose.yml        # the only way the site is run
├── Dockerfile
├── docker/40-site-config.sh  # start-up: offer settings in .env -> /assets/config.js
├── nginx/default.conf        # container's nginx: caching, security headers, /api and /twilio to the assistant
├── assistant/                # AI assistant service: chat, voice, booking, Twilio phone line
│   ├── config/               # prompt.md (instructions) and knowledge.md (facts): edit these
│   ├── secrets/              # google-service-account.json goes here (not committed)
│   ├── app/                  # FastAPI app, AI provider calls, booking store
│   └── tests/                # pytest suite
├── deploy/
│   ├── ideationmax.com.conf  # host nginx server block (HTTPS proxy)
│   └── setup-host.sh         # one-time server setup + certificate
└── site/
    ├── index.html            # home page: offer + countdown, services, PolyDial, our work, about, contact
    ├── work/                 # case study pages (polydial, prompt-to-app, pharma-data-platform)
    ├── 404.html
    ├── robots.txt, sitemap.xml
    └── assets/
        ├── styles.css        # design tokens at the top (:root)
        ├── case-study.css    # case study pages and company home page components
        ├── media/            # self-hosted video
        ├── main.js           # mobile menu, active nav, offer countdown
        ├── assistant.js      # "Ask our AI assistant" widget: chat, talk, book, call
        ├── config.js         # offer settings (replaced from .env in the container)
        ├── favicon.svg, og.png
        └── fonts/            # Schibsted Grotesk + Newsreader (SIL OFL)
```

## Configuration: `.env`

The site runs with Docker Compose, which automatically reads `.env` from the project folder. It has one setting:

```dotenv
PORT=8081
```

`PORT` is the port on `127.0.0.1` that the site is published on. Inside the container nginx always listens on 8080; compose maps `127.0.0.1:PORT` to it. Because it's bound to localhost, the site isn't reachable from outside the server directly, only through the host's nginx.

If `.env` is missing, `docker compose` stops with `required variable PORT is missing a value`. Recreate it with `cp .env.example .env`.

**Changing the port** (for example, if 8081 is taken on the server):

1. Edit `.env`: `PORT=8082`
2. Run `sudo ./deploy/setup-host.sh` again. It recreates the container on the new port and points the host nginx at it.

Running only `docker compose up -d` after changing the port moves the container but leaves nginx pointing at the old port, so the site returns `502 Bad Gateway`.

## Running with Docker Compose

Run these from the `ideationmax` folder (prefix with `sudo` if your user isn't in the `docker` group).

| Task | Command |
|------|---------|
| Build and start (or apply changes) | `docker compose up -d --build` |
| Status and health | `docker compose ps` |
| Follow logs | `docker compose logs -f` |
| Restart | `docker compose restart` |
| Stop and remove the container | `docker compose down` |
| Show the resolved config (checks `.env`) | `docker compose config` |

The container restarts on its own after crashes and server reboots (`restart: unless-stopped`).

Check it's serving, using the port from `.env`:

```bash
curl http://127.0.0.1:8081/healthz      # prints: ok
```

Compose also runs this health check every 30 seconds; `docker compose ps` shows `healthy`.

To try it on your own machine before deploying, run `docker compose up -d --build` and open `http://127.0.0.1:8081`.

## Preview without Docker

```bash
cd site && python3 -m http.server 8000
```

## Editing content

All text lives in `site/index.html`, grouped by section (`#about`, `#polydial`, `#experience`, `#projects`, `#publications`, `#contact`). Colours and type sizes are variables at the top of `site/assets/styles.css`. After editing, rebuild: `docker compose up -d --build`.

To show the real book cover instead of the typographic one, put the image in `site/assets/` and replace the `.book-cover` div with an `<img>`.

To add an email address to the contact section, add a `mailto:` button next to the LinkedIn one.

## Deploying on the PolyDial server (host nginx + certbot)

The container listens on `127.0.0.1:PORT` only (8081 by default, set in `.env`). The server's existing nginx terminates HTTPS and proxies to it, in its own server block, so PolyDial's config is never touched.

```
internet ──443──> host nginx ─┬─ polydial.com    ──> PolyDial (unchanged)
                              └─ ideationmax.com ──> 127.0.0.1:PORT ──> ideationmax-web container ──> ideationmax-assistant (/api, /twilio)
```

### 1. Point DNS at the server

At your domain registrar / DNS provider:

| Type | Name  | Value                    |
|------|-------|--------------------------|
| A    | `@`   | PolyDial server's public IP |
| A    | `www` | PolyDial server's public IP |

Remove any old A, AAAA or CNAME records for `@` and `www` that point at Replit. Then remove the custom domain from your Replit deployment so Replit stops claiming it. If the domain is on Cloudflare, set these records to "DNS only" (grey cloud) until the certificate is issued.

Check propagation from your laptop: `dig +short ideationmax.com` should return the server IP.

### 2. Copy the project to the server and run the setup script

```bash
scp ideationmax.zip ubuntu@<server-ip>:~
ssh ubuntu@<server-ip>
unzip ideationmax.zip && cd ideationmax
cat .env                      # check PORT; change it if that port is in use on the server
sudo ./deploy/setup-host.sh
```

`ls -a` shows `.env`; `unzip` keeps hidden files, but some upload tools skip them. If it's missing, `cp .env.example .env`.

The script:
1. Reads `PORT` from `.env` and runs `docker compose up -d --build` (stops if that port is taken by something else; set another port in `.env` and re-run)
2. Installs `deploy/ideationmax.com.conf` into nginx (`sites-available` on Ubuntu/Debian, `conf.d` on Amazon Linux)
3. Runs `nginx -t` before reloading, so a bad config can never take PolyDial down
4. Verifies DNS points at this server, then runs `certbot --nginx` for `ideationmax.com` and `www.ideationmax.com` with an HTTP→HTTPS redirect

### How the HTTPS certificate is renewed

Nothing extra needs setting up. ideationmax.com renews through the same mechanism that already keeps polydial.com's certificate valid.

**What happens automatically**

1. **A scheduler runs `certbot renew` twice a day.** Which one depends on how certbot was installed:
   - apt/dnf package: a systemd timer, `certbot.timer`, or on older systems a cron job in `/etc/cron.d/certbot`
   - snap: a systemd timer, `snap.certbot.renew.timer`
2. **certbot checks every certificate it manages**, polydial.com and ideationmax.com alike. Each has its own settings file in `/etc/letsencrypt/renewal/`. A certificate that isn't close to expiry is skipped, so most runs do nothing.
3. **When a certificate is due**, certbot proves to Let's Encrypt that it controls the domain. It uses the nginx plugin, which briefly serves a challenge file on port 80. Port 80 must stay open in the EC2 security group, and the HTTP→HTTPS redirect doesn't get in the way.
4. **certbot reloads nginx** so the new certificate is used. This is a graceful reload, so PolyDial and the site container keep running with no downtime.

The site container is never involved: nginx on the host holds the certificate, and traffic to the container stays plain HTTP on localhost.

**Certificate lifetimes are getting shorter.** Let's Encrypt certificates are currently valid for 90 days. They become 64 days from 10 February 2027 and 45 days in 2028. Automatic renewal handles this without changes, but keep certbot updated (`sudo apt upgrade certbot python3-certbot-nginx`, or `sudo snap refresh certbot`). Older versions renew at a fixed 30 days before expiry, which leaves little margin on short certificates.

**Checking that renewal works**

```bash
# Is the scheduler active, and when does it next run?
systemctl list-timers | grep -i certbot        # no output? check: cat /etc/cron.d/certbot

# Which certificates exist and when do they expire?
sudo certbot certificates

# Rehearse a renewal against Let's Encrypt's test servers (changes nothing)
sudo certbot renew --dry-run

# What happened on recent runs?
sudo tail -n 50 /var/log/letsencrypt/letsencrypt.log
```

Run `sudo certbot renew --dry-run` once after the first deploy. If it says both certificates renewed successfully, renewal is working.

**If renewal fails**, Let's Encrypt doesn't email expiry warnings any more, so failures are silent until the site shows a certificate error. Common causes:

- **Port 80 closed** in the security group or a firewall. Reopen it to `0.0.0.0/0`.
- **DNS moved away** from this server, or Cloudflare set to proxied (orange cloud). Point the A records back at the server, or set them to "DNS only".
- **nginx config error** from an unrelated change. Run `sudo nginx -t`, fix the error, then `sudo certbot renew`.

For an early warning, add an external uptime monitor that checks certificate expiry, such as UptimeRobot or Better Stack.

### Updating the site later

```bash
cd ~/ideationmax   # after copying in the new files; keep your existing .env
sudo docker compose up -d --build
```

No nginx changes are needed for content updates. If you unzip a new copy over the old folder, check `.env` still has the port you're using (`cat .env`).

### Optional: HSTS

Once HTTPS has worked for a few days, add this inside the `listen 443` server block certbot created in the ideationmax.com nginx file, then `sudo nginx -t && sudo systemctl reload nginx`:

```
add_header Strict-Transport-Security "max-age=31536000" always;
```

### Troubleshooting

- `sudo docker compose ps` and `curl http://127.0.0.1:<PORT>/healthz` (port from `.env`) tell you whether the container is up.
- `sudo docker compose logs -f` for the container's own logs.
- **502 Bad Gateway**: the container is down, or `.env` and the host nginx disagree on the port. Compare `grep PORT .env` with `grep 127.0.0.1 /etc/nginx/sites-available/ideationmax.com` (or `/etc/nginx/conf.d/ideationmax.com.conf`), then re-run `sudo ./deploy/setup-host.sh`.
- `sudo tail -f /var/log/nginx/ideationmax.error.log` for proxy errors.
- certbot fails with a challenge error: DNS isn't pointing at the server yet, or port 80 is closed in the EC2 security group (it's already open if PolyDial's certificate renews).

Social-share images and canonical URLs already use `https://ideationmax.com`, so link previews stop referencing the Replit URL once DNS moves.

## Security defaults

- Runs as non-root (`nginx-unprivileged`), all Linux capabilities dropped, read-only filesystem, `no-new-privileges`
- Content-Security-Policy allows only same-origin scripts, styles, fonts and images
- `X-Frame-Options: DENY`, `nosniff`, strict referrer policy, server version hidden
- HTML is revalidated on every request; CSS/JS cached for a week; fonts for a year

## The AI proof of concept offer (set in `.env`)

The discount and end date live in `.env`, next to `PORT`:

```dotenv
OFFER_DISCOUNT=50          # percent off; 0 hides the offer everywhere
OFFER_END_DATE=2027-03-21  # last day, YYYY-MM-DD
OFFER_END_TIME=23:59       # time it ends that day
OFFER_UTC_OFFSET=-04:00    # Toronto: -05:00 in winter, -04:00 from mid-March
```

After changing them, run `docker compose up -d` (no rebuild needed). At start-up the container writes these into `/assets/config.js`, which the pages read to fill in the discount, the end date and the live countdowns. When the end time passes, the offer disappears from the site on its own. A wrong value is logged (`docker compose logs`) and the default is used, so the site never goes down because of it.

If a value is missing from `.env`, the default shown above is used. `site/assets/config.js` holds the same defaults for previews without Docker.

## AI assistant (PolyDial showcase)

The `assistant` service (folder `assistant/`, Python + FastAPI, using Claude, OpenAI, Gemini or DeepSeek) runs next to the website in the same `docker compose`. It shows visitors what PolyDial does for a business:

- **Chat**: the "Ask our AI assistant" button on every page opens a chat that knows the company, the founder, our delivered work, the AI POC offer and how to reach us (see "Changing what the assistant says" below).
- **Talk**: the "Talk" button lets visitors ask out loud and hear the answer, in 11 languages (Chrome, Edge and Safari; Firefox users can type).
- **Book**: visitors book an intro call, a demo or a POC kickoff, either by asking the assistant or with the "Book a call" form. Free times follow the `BOOKING_*` settings, double bookings are refused, each booking gets a calendar (.ics) file, and optional e-mails go to you and to the visitor.
- **Phone**: with Twilio set up, callers to your Twilio number talk to the same assistant, which can also book for them.

Each part switches on from `.env` (see `.env.example`):

| Setting | Needed for |
|---|---|
| `LLM_PROVIDER` | Which AI provider answers: `claude` (default), `openai`, `gemini` or `deepseek` |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` | The key for the provider you picked. Chat, talk and phone need it; without it only the booking form shows |
| `ASSISTANT_MODEL` | Leave empty for the provider's default: `claude-opus-5-5`, `gpt-6-luna`, `gemini-3.8-flash` or `deepseek-flash`. A model name from another provider is ignored |
| `ASSISTANT_EFFORT` | Claude only: effort (default `low`, for quick replies) |
| `LLM_BASE_URL` | Optional, `openai` provider only: another OpenAI-compatible endpoint, such as Azure OpenAI or OpenRouter |
| `BOOKING_*` | Booking hours, days, slot length, notice and how far ahead |
| `GOOGLE_CALENDAR_ID`, `GOOGLE_BUSY_CALENDARS` | Google Calendar link: busy times aren't offered and each booking is added as an event (setup below) |
| `ADMIN_TOKEN` | Listing bookings: `curl -H "Authorization: Bearer $ADMIN_TOKEN" https://ideationmax.com/api/admin/bookings` |
| `SMTP_*`, `NOTIFY_EMAIL` | Booking confirmation e-mails (optional) |
| `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `PUBLIC_BASE_URL` | Phone line. In Twilio, set the number's "A call comes in" webhook to `https://ideationmax.com/twilio/voice` (HTTP POST) |

Bookings are stored in the `assistant-data` Docker volume. The website keeps working if the assistant is stopped: the button simply does not appear. The browser only talks to ideationmax.com (`/api/...`, `/twilio/...`), nginx rate-limits the chat to 12 messages a minute per visitor, and Twilio requests are checked with Twilio's signature. The API key never reaches the browser.

To switch provider, change `LLM_PROVIDER` and its key in `.env`, then run `docker compose up -d`. Claude uses the Claude Messages API; OpenAI, Gemini and DeepSeek use each provider's OpenAI-compatible Chat Completions API. The knowledge, booking tools and phone line work the same on all four.

### Google Calendar

With the link on, the assistant only offers times when you're free in Google Calendar, checks again at the moment of booking, and adds every booking to your calendar with the visitor's name, email, phone and notes.

1. In [Google Cloud Console](https://console.cloud.google.com), create a project and enable the **Google Calendar API**.
2. Under IAM & Admin > Service accounts, create a service account, then Keys > Add key > JSON. Save the file on the server as `assistant/secrets/google-service-account.json`. That folder is never committed.
3. In Google Calendar, open your calendar's Settings and sharing > Share with specific people, and add the service account's email (it ends in `.iam.gserviceaccount.com`) with "Make changes to events".
4. Set `GOOGLE_CALENDAR_ID` in `.env` (for your main calendar it's your Google account's email address) and run `docker compose up -d`.
5. Check it: `curl -H "Authorization: Bearer $ADMIN_TOKEN" https://ideationmax.com/api/admin/calendar` should say `ok`.

To also block times from other calendars, list them in `GOOGLE_BUSY_CALENDARS` and share each with the service account ("See only free/busy" is enough). If Google can't be reached, bookings keep working on the assistant's own list and the error shows in `docker compose logs assistant`.

### Changing what the assistant says

Two plain text files in `assistant/config/` make up its system prompt:

- `prompt.md`: who the assistant is and the rules it follows (stay on topic, never invent numbers, how to book).
- `knowledge.md`: the facts it answers from (company, services, offer, PolyDial, our work, the founder, contact details).

Edit either file on the server, then run `docker compose restart assistant`. No rebuild is needed, because compose mounts that folder into the container. Today's date, the offer from `.env` and the reply style for chat, voice or phone are added automatically on each request, so they don't belong in these files.

Run the assistant's tests with:

```
cd assistant && pip install -r requirements.txt pytest httpx && python -m pytest -q tests
```

## Deploying an update

On the server, in this folder:

```
git checkout master && git pull
docker compose up -d --build
```
