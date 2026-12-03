# Deployment

The app runs on [Railway](https://railway.com) (Hobby plan) from the `Dockerfile`, at
https://readablemusic-production.up.railway.app. Railway rebuilds and redeploys on each
push to `master`. Everything it keeps lives on a volume at `/data`, which outlives a
redeploy; a job a redeploy stops starts again when the site is back (see below). Deploying
only what is pushed also keeps the AGPL promise on the upload page: the source link shows
what runs.

## Setting it up

1. Sign in at railway.com with GitHub and subscribe to Hobby. The Trial plan's 1 GB is
   too small: even a 2-page score peaks at 1.25 GB.
2. New Project, Deploy from GitHub repo, `amitrappel/ReadableMusic`. Railway finds the
   `Dockerfile` by itself.
3. In the service's Variables, add `PORT` = `8000`. Then in its Settings:
   - Source: branch `master`.
   - Networking: Generate Domain, target port 8000.
   - Deploy: health check path `/`. Leave Serverless off (see below).
   - Resource limits: memory 4 GB.
4. In the workspace's usage settings, set a hard limit of $10 (the lowest allowed). When
   usage reaches it, Railway takes the site offline instead of charging more.
5. For Claude's reading (handwriting, poor photos, lyrics and chords on scans), add
   `ANTHROPIC_API_KEY` to the Variables. Claude then reads the jobs of every account whose
   mark allows it (all, unless turned off with `readablemusic-accounts claude EMAIL off`).
   Make the key a separate one, in a workspace of its own in the Claude Console with a
   monthly spend limit, so that it can be capped and revoked alone: that limit is the brake
   on what Claude costs. Once it is reached, conversions go on without Claude.
6. Add the volume that keeps everything (step 26):
   1. Open the project, so that its canvas with the service's box shows.
   2. Press Ctrl+K (the command palette) and type `volume`, or right-click an empty part of
      the canvas, and choose to create a volume.
   3. When asked which service it is for, choose the app's service.
   4. Set its mount path to `/data`: the image already keeps its data there
      (`READABLEMUSIC_DATA=/data` in the `Dockerfile`).
   5. In the service's Variables, add `RAILWAY_RUN_UID` = `0`. The image runs as a user
      without root rights, and a volume belongs to root: without this the app cannot write
      to it ([Railway's volume reference](https://docs.railway.com/volumes/reference)).
   6. Railway asks to deploy the changes: deploy them. The volume appears beside the
      service on the canvas.

   Hobby's volume holds 5 GB, about 5,000 pages; it can be made larger while running, but
   not smaller. A volume is mounted when the app starts, never during the build, so nothing
   the `Dockerfile` writes to `/data` is on it.
7. Signing in with Google (step 27), before the code that needs it is deployed: without it
   nobody can sign in, and so nobody can upload.
   1. At https://console.cloud.google.com, signed in as the owner, make a project of its
      own (the project picker at the top, New project, `ReadableMusic`) and select it.
   2. Search for Google Auth Platform and choose Get started: app name `ReadableMusic`, the
      owner's email as the support email, Audience External, the owner's email as the
      contact; agree to the policy and Create.
   3. Branding: the home page `https://readablemusic-production.up.railway.app`, the privacy
      policy `https://readablemusic-production.up.railway.app/privacy`, and the authorized
      domain `readablemusic-production.up.railway.app`, whole: `up.railway.app` is on the
      Public Suffix List, so to Google each Railway address is a domain of its own. No logo:
      a logo needs Google's review of the app. Without that review, Google's page shows the
      site's address in place of its name.
   4. Clients, Create client: Web application, with the redirect URI
      `https://readablemusic-production.up.railway.app/auth/google` and no JavaScript
      origins. Google shows the client secret whole only now; a lost one is replaced with
      Add secret.
   5. Audience: Publish app. While it is Testing, only the test users listed there can sign
      in.
   6. In the service's Variables, add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

   Name and email are all the site asks for, so Google needs no review of the app. In August
   2025 Google refused `*.up.railway.app` addresses for a few days
   ([Railway's forum](https://station.railway.com/questions/unable-to-create-o-auth-2-0-client-id-wit-b1c0fd0b));
   if it does again, the way out is a domain of the site's own.

The image also needs everything the code loads at run time. OCR data is downloaded into
`/opt/tessdata` (`eng` and `heb`). Without `heb`, the credits reader skips Hebrew instead
of failing, so a missing download shows only as worse results.

## Running it on Railway

- **Address:** the service's Settings, Networking, Public Networking.
- **Deploys:** each push to `master` rebuilds and redeploys. The site switched over 73 s
  after a push that changed no dependencies. With a volume, the old deployment stops before
  the new one starts, so the site is down for a short while; a job page open meanwhile says
  the site is restarting and waits. Jobs waiting or running start again, in the order they
  came, using the answers Claude already gave them; five at most, and those beyond are
  marked failed with "try again".
- **Storage:** the volume's own page (click it on the canvas) shows how full it is. With
  less than 500 MB free the site turns new uploads away and logs "Storage nearly full".
- **Accounts:** `readablemusic-accounts` (`list`, `claude EMAIL on|off`, `pages EMAIL N`,
  `delete EMAIL`) runs on the server, where the database is. It needs the
  [Railway CLI](https://docs.railway.com/cli) and an SSH key added to the Railway account,
  once; then, in the project's folder, `railway link` (choose the project and service) and
  `railway ssh readablemusic-accounts list`. A request to delete an account is answered
  only from that account's own email.
- **Restart** (keeps the jobs, results and sign-ins; clears the hourly counts): open the service's Deployments,
  open the active deployment and press Ctrl+K, then choose restart. Railway shows a Restart
  button only on crashed deployments. Redeploy, in the deployment's ⋯ menu, also works.
- **Memory and cost:** the service's metrics and the workspace's usage page. Memory on
  Railway has not been checked against the sizing table yet.

## Sizing (measured in Docker with 2 CPUs and 4 GB)

| Pages | Time | Peak memory |
|---|---|---|
| 2 | 93 s | 1.25 GB |
| 4 | 189 s | 1.3 GB |
| 11 | 257 s | 1.5 GB |
| 15 | 784 s | 2.9 GB |
| 23 | 710 to 865 s | 3.0 to 3.6 GB |

Idle, the server uses about 100 MB. With 2 GB, the 23-page score runs out of memory.
At Railway's prices (2026-11) a page costs at most about $0.0015 and idling about
$1.30 a month, so the $5 included in Hobby covers roughly 2,000 pages a month.

## Decisions taken after research

- **Railway**: bills actual use, which suits a server that idles at 100 MB and works in
  bursts. Hugging Face Docker Spaces now need PRO ($9) and sleep when idle. Fly.io's shared
  CPUs are throttled to 6.25% once their burst balance runs out, and a dedicated 4 GB
  machine costs $66 a month. A Hetzner server with 2 vCPUs and 4 GB costs €19.99 and needs
  upkeep. Google Cloud Run may be free at low use, but it needs a storage bucket for results
  and has no hard spending limit.
- **Serverless stays off.** Railway sleeps a service 5 to 10 minutes after its last outbound
  traffic, which could stop a job whose user closed the tab.
- **A volume** (step 26, in place of none): everything users upload, convert and correct is
  kept (design.md, "The web app"), and a volume keeps the files where the code already
  writes them, at $0.15 a GB a month. A volume is no backup: a nightly copy to Cloudflare R2
  is step 28 of the plan.
- **No `railway.toml`.** Railway retires that format on 2026-12-01, and it finds the
  `Dockerfile` without one.

## Abuse protection

Set in `src/readablemusic/web/__init__.py`:

- Uploading needs a Google account whose email Google has verified (step 27), and each
  account converts 10 pages a day (`accounts.py`), counted from midnight in Israel. The
  owner can turn Claude off for an account, or give it another number of pages.
- 50 MB per upload, refused before the body is parsed, and 30 pages per job.
- 5 jobs queued or running, and 10 jobs an hour from one address (`X-Real-IP`, which
  Railway's edge overwrites), whatever accounts they come from: one person with many
  Google accounts is held to it, and so is a choir on one network.
- Each job runs in its own process, so running out of memory costs that job only.
- PDF pages are rendered at 100 megapixels at most, whatever size they declare.
- Nothing is deleted (step 26); with less than 500 MB free on the volume, uploads are turned
  away before a job fails for room.
- The sign-in cookie is signed with a key kept on the volume (`session.key`), lasts 30 days
  after the last visit, and is sent only over https and never with another site's forms or scripts (SameSite
  Lax). Signing out clears it in that browser; deleting the account voids it everywhere.

There is no CAPTCHA yet. Add one if the limits above turn out not to be enough.

Checked on Railway (2026-11-07): a 2-page score converted in 100 s and a lyric edit saved;
oversized, unreadable, too long and unsized uploads were refused; the 11th job in an hour
was refused even with a different forged `X-Real-IP` on each upload. The count is kept in
memory, so restarting the service clears it.

## Testing the image

```
docker build -t readablemusic .
docker run --rm --cpus=2 --memory=4g -p 8000:8000 readablemusic    # Railway's limits
uv run python -X utf8 scripts/compare_scores.py a.musicxml b.musicxml
scripts/measure_docker.sh readablemusic 2 4g score.pdf ...           # time and memory
READABLEMUSIC_COOKIE=$(uv run python scripts/signin_cookie.py work/web me@localhost) \
  scripts/try_server.sh http://127.0.0.1:8000 score.pdf out/        # a local server
```

Uploading needs an account. On a server on this computer, `scripts/signin_cookie.py` signs
in with the key in its data folder; `measure_docker.sh` does the same inside its container.
On Railway the key stays on the volume, so the site is tried by signing in in a browser.

In Git Bash, `docker` needs `MSYS_NO_PATHCONV=1` for paths inside the container, such as
`/sys/fs/cgroup`, but `curl` must not get it, or it cannot find local files.
`measure_docker.sh` sets it for `docker` only. `.gitattributes` keeps `.sh` files in Unix
line endings on checkout: with `core.autocrlf` on, Git on Windows would otherwise give them
Windows line endings, and Bash fails on those with `$'\r': command not found`.

The image was last compared with results on Windows when the site went live: see
[history.md](history.md), "Hosting on Railway".

## Open items

See "The server and the command line" in [open-issues.md](open-issues.md).
