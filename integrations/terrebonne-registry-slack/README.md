# HCOINX Operations Center — Slack + Terrebonne Registry

Repository: https://github.com/hopdot/HCOINX  
Integration path: integrations/terrebonne-registry-slack

This service adds a Slack operations bot and a static browser dashboard. The Terrebonne Parish School & Bus Registry API is the system of record.

## Verified API contract

The supplied `terrebonne_registry_api.zip` source package was inspected. Its public routes are:

| Method | Route | Use |
|---|---|---|
| GET | `/health` | API health |
| GET | `/api/v1/schools` | School directory |
| GET | `/api/v1/buses` | Approved bus fleet |
| GET | `/api/v1/route-metrics?school_year=2026-2027` | Approved aggregate route metrics |
| GET | `/api/v1/reports/summary?school_year=2026-2027` | Aggregate dashboard/digest summary |
| POST | `/api/v1/requests` | Log a public-records request |
| GET | `/api/v1/requests/{tracking_number}` | Check request status |

Public read routes and public request logging do not require a bearer token. Administrative data-entry and status-update routes require `Authorization: Bearer <ADMIN_API_KEY>`. The Slack bot uses only the public routes. `REGISTRY_API_TOKEN` is optional and should not be an admin key unless there is a specific approved reason.

The API package contains application code and tests, not current district records. An empty database will return empty lists and zero approved metrics. That is not a statement about actual district totals.

## Slack commands

- `/hcoinx help` — command guide
- `/hcoinx status` — bot and API configuration status
- `/hcoinx registry schools` — public school directory
- `/hcoinx registry buses` — approved fleet
- `/hcoinx registry routes` — approved route metrics
- `/hcoinx registry report` — aggregate summary
- `/hcoinx registry request <description>` — log a public-records request
- `/registry schools|buses|routes|report|request <description>` — shortcut

Request descriptions are limited to 10–500 characters. Do not put student names, student IDs, dates of birth, home addresses, attendance, individual bus assignments, parent/guardian contact details, disability information, or other protected personal information into Slack.

The API tracker logs a request internally; it does **not** submit a formal legal public-records request to the School Board.

## Slack app setup

1. Open https://api.slack.com/apps and choose Create New App → From an app manifest.
2. Select the HCOINX workspace and paste `slack-app-manifest.json`.
3. Review scopes: `commands`, `chat:write`, `app_mentions:read`.
4. Enable Socket Mode.
5. Create an app-level token with `connections:write`.
6. Install the app and place the bot token, app token, and signing secret in Render secret environment variables.
7. Create approved channels such as `#hcoinx-ops`, `#hcoinx-alerts`, `#hcoinx-registry`, `#hcoinx-dev`, and `#hcoinx-compliance`.
8. Invite the bot only to approved channels and set `SLACK_ALLOWED_CHANNEL_IDS` to their channel IDs.

## Environment configuration

Required for the Slack worker:
- `SLACK_BOT_TOKEN`
- `SLACK_APP_TOKEN`
- `SLACK_SIGNING_SECRET`
- `REGISTRY_API_BASE_URL` — public HTTPS URL for the registry API

Optional:
- `REGISTRY_API_TOKEN` — only if the API gateway explicitly requires a token for public routes
- `SLACK_ALLOWED_CHANNEL_IDS` — comma-separated allow-list; configure this for production
- `DIGEST_CHANNEL_ID` — approved Slack channel for the daily digest
- `DIGEST_HOUR` — local hour, 0–23 (default 8)
- `TIMEZONE` — default `America/Chicago`
- `REGISTRY_SCHOOL_YEAR` — default `2026-2027`

The verified path defaults are in `.env.example` and `render.yaml`.

## Deploy on Render

The Render blueprint in this folder defines the long-running Docker worker and static dashboard. It does not create the registry API itself.

1. Connect the `hopdot/HCOINX` GitHub repository to Render.
2. Create a Blueprint deployment using branch `HCX` and this `render.yaml`.
3. Add the Slack secrets and the public HTTPS registry API URL to the worker environment.
4. Set `SLACK_ALLOWED_CHANNEL_IDS` and `DIGEST_CHANNEL_ID` after creating the Slack channels.
5. Deploy the worker and static dashboard.
6. Set the dashboard's API base URL to the registry API's public HTTPS URL.
7. Configure the registry API's `CORS_ORIGINS` to the exact Render dashboard origin.
8. Confirm `/health` returns `{"status":"ok"}`, then test schools, buses, routes, report, and request logging.

The registry API source is supplied separately in `terrebonne_registry_api.zip`. Deploy it as a Docker web service with a persistent disk mounted at `/data`; set `DATABASE_PATH=/data/terrebonne_registry.db`, a strong random `ADMIN_API_KEY`, `APP_ENV=production`, and the exact dashboard origin in `CORS_ORIGINS`. Do not expose the SQLite database or admin key. Configure backups, monitoring, rate limiting, secret rotation, and access reviews before production use.

## Local run

Python 3.12 is recommended.

    cd integrations/terrebonne-registry-slack
    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env
    # Add real Slack credentials and the registry API HTTPS URL to .env.
    python app.py

## Privacy and operational controls

- Slack output is restricted to allow-listed aggregate/public fields.
- The API's public bus and metric routes expose only records marked approved.
- Never place student-level information or private transport assignments in Slack.
- Restrict bot membership to approved operational channels.
- Keep all credentials in the hosting provider's secret environment, never in GitHub or browser JavaScript.
- The API's admin key is for administrator operations, not for the Slack bot.
- Apply API-side rate limits, abuse protection, database backups, retention rules, and monitoring.

## Validation and production acceptance

- [ ] Registry API source tests pass.
- [ ] API is deployed with persistent storage and HTTPS.
- [ ] API CORS allows only the dashboard origin.
- [ ] Slack app is installed and Socket Mode connects.
- [ ] Approved-channel restrictions are tested.
- [ ] Schools, buses, routes, summary, and request logging are tested against the live API.
- [ ] Daily digest delivery and timezone are verified.
- [ ] District records are loaded only after source verification and publication/privacy approval.
- [ ] Log retention, backups, rate limits, and incident response owner are confirmed.

A code merge is not proof of a live Slack installation or a live Render deployment. Those require connected accounts, secrets, and a reachable API service.
