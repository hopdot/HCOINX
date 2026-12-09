import logging
import os
from datetime import datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests
from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from apscheduler.schedulers.background import BackgroundScheduler

load_dotenv()
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("hcoinx.operations")


def csv_set(key):
    return {value.strip() for value in os.getenv(key, "").split(",") if value.strip()}


REQUIRED = ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_SIGNING_SECRET")
missing = [key for key in REQUIRED if not os.getenv(key)]
if missing:
    raise RuntimeError("Missing required environment variables: " + ", ".join(missing))

BASE = os.getenv("REGISTRY_API_BASE_URL", "").rstrip("/")
TOKEN = os.getenv("REGISTRY_API_TOKEN", "").strip()
ALLOWED_CHANNELS = csv_set("SLACK_ALLOWED_CHANNEL_IDS")
DIGEST_CHANNEL = os.getenv("DIGEST_CHANNEL_ID", "").strip()
TIMEZONE = os.getenv("TIMEZONE", "America/Chicago")
DIGEST_HOUR = int(os.getenv("DIGEST_HOUR", "8"))
SCHOOL_YEAR = os.getenv("REGISTRY_SCHOOL_YEAR", "2026-2027")
PATHS = {
    "schools": os.getenv("REGISTRY_SCHOOLS_PATH", "/api/v1/schools"),
    "buses": os.getenv("REGISTRY_BUSES_PATH", "/api/v1/buses"),
    "routes": os.getenv("REGISTRY_ROUTES_PATH", "/api/v1/route-metrics"),
    "summary": os.getenv("REGISTRY_SUMMARY_PATH", "/api/v1/reports/summary"),
    "requests": os.getenv("REGISTRY_REQUESTS_PATH", "/api/v1/requests"),
}
SAFE_FIELDS = {
    "schools": ("id", "school_name", "school_type", "grade_span", "status"),
    "buses": ("id", "fleet_code", "vehicle_type", "capacity", "status"),
    "routes": (
        "route_code", "school_name", "metric_name", "metric_value",
        "school_year", "reporting_period",
    ),
}
app = App(token=os.environ["SLACK_BOT_TOKEN"], signing_secret=os.environ["SLACK_SIGNING_SECRET"])


def audit(event, **fields):
    safe = {key: value for key, value in fields.items()
            if key not in {"text", "description", "scope", "token", "requester_contact"}}
    log.info("audit event=%s details=%s", event, safe)


def allowed(body):
    return not ALLOWED_CHANNELS or body.get("channel_id", "") in ALLOWED_CHANNELS


def api(method, path, payload=None):
    if not BASE:
        raise RuntimeError("Registry API base URL is not configured")
    if not BASE.startswith("https://"):
        raise RuntimeError("Registry API URL must use HTTPS")
    headers = {"Accept": "application/json"}
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    if payload is not None:
        headers["Content-Type"] = "application/json"
    response = requests.request(
        method, BASE + "/" + path.lstrip("/"),
        headers=headers, json=payload, timeout=15,
    )
    response.raise_for_status()
    return response.json() if response.content else {}


def rows(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("items", "results", "data"):
            if isinstance(data.get(key), list):
                return data[key]
    return []


def safe_rows(kind, data):
    return [
        {key: row.get(key) for key in SAFE_FIELDS[kind] if row.get(key) is not None}
        for row in rows(data) if isinstance(row, dict)
    ]


def render_rows(kind, records):
    if not records:
        return "No approved public " + kind + " records returned."
    lines = [
        "• " + " | ".join(f"{key}: {value}" for key, value in record.items())
        for record in records[:12]
    ]
    if len(records) > 12:
        lines.append(f"Showing 12 of {len(records)} records.")
    return "\n".join(lines)


def registry(action, argument=""):
    if action in ("schools", "buses"):
        records = safe_rows(action, api("GET", PATHS[action]))
        return f"*Public {action.title()} Register*\n{render_rows(action, records)}"
    if action == "routes":
        path = PATHS["routes"] + "?" + urlencode({"school_year": SCHOOL_YEAR})
        records = safe_rows("routes", api("GET", path))
        return f"*Approved Route Metrics — {SCHOOL_YEAR}*\n{render_rows('routes', records)}"
    if action == "report":
        summary_path = PATHS["summary"] + "?" + urlencode({"school_year": SCHOOL_YEAR})
        result = api("GET", summary_path)
        if not isinstance(result, dict):
            raise RuntimeError("Registry summary response has an unexpected format")
        stamp = datetime.now(ZoneInfo(TIMEZONE)).strftime("%Y-%m-%d %H:%M %Z")
        return (
            f"*Terrebonne Registry Summary — {result.get('school_year', SCHOOL_YEAR)}*\n"
            f"Open schools: *{result.get('open_school_count', '—')}* | "
            f"Approved enrollment total: *{result.get('published_enrollment_total', '—')}*\n"
            f"Active approved buses: *{result.get('active_published_bus_count', '—')}* | "
            f"Published route metric total: *{result.get('published_route_count_metric_sum', '—')}*\n"
            f"Open records requests: *{result.get('open_records_requests', '—')}*\n"
            f"Checked: {stamp}\n"
            "_A zero may mean no approved data has been loaded; it is not a district-wide zero claim._"
        )
    if action == "request":
        description = argument.strip()
        if not 10 <= len(description) <= 500:
            return (
                "Usage: /registry request <10–500 character description>. "
                "Do not include student or sensitive personal information."
            )
        payload = {
            "subject": description[:180],
            "scope": description,
        }
        result = api("POST", PATHS["requests"], payload)
        tracking = result.get("tracking_number") if isinstance(result, dict) else None
        return (
            "Request logged in the registry tracker. Tracking reference: "
            + str(tracking or "submitted; check request portal")
            + "\n_This tracker does not itself submit a formal legal public-records request to the School Board._"
        )
    return "Use: schools, buses, routes, report, or request <description>."


def response(action, argument=""):
    if action == "help":
        return (
            "*HCOINX Operations*\n"
            "/hcoinx status — service status\n"
            "/hcoinx registry schools|buses|routes|report — registry lookups\n"
            "/hcoinx registry request <description> — log a public-records request\n"
            "/registry schools|buses|routes|report|request — registry shortcut"
        )
    if action == "status":
        api_state = "configured" if BASE else "not configured"
        digest_state = "configured" if DIGEST_CHANNEL else "not configured"
        return (
            f"*HCOINX Status*\nSlack bot: online\n"
            f"Registry API base URL: {api_state}\nDaily digest: {digest_state}"
        )
    if action == "registry":
        parts = argument.split(maxsplit=1)
        return registry(parts[0].lower(), parts[1] if len(parts) > 1 else "") if parts else registry("help")
    return "Unknown command. Use /hcoinx help."


def handle(ack, body, respond, command, name):
    ack()
    if not allowed(body):
        respond("This command is not enabled in this channel.")
        audit("denied", channel=body.get("channel_id"))
        return
    parts = (command.get("text") or "").strip().split(maxsplit=1)
    action = parts[0].lower() if parts else "help"
    argument = parts[1] if len(parts) > 1 else ""
    try:
        result = registry(action, argument) if name == "/registry" else response(action, argument)
        respond(result)
        audit(
            "command", command=name, action=action,
            channel=body.get("channel_id"), user=body.get("user_id"),
        )
    except requests.RequestException as exc:
        log.exception("Registry API failure")
        respond("Registry service unavailable; failure logged.")
        audit("api_error", error=type(exc).__name__)
    except Exception as exc:
        log.exception("Command failure")
        respond("Command could not be completed; check service configuration and logs.")
        audit("command_error", error=type(exc).__name__)


@app.command("/hcoinx")
def hcoinx(ack, body, respond, command):
    handle(ack, body, respond, command, "/hcoinx")


@app.command("/registry")
def registry_command(ack, body, respond, command):
    handle(ack, body, respond, command, "/registry")


@app.event("app_mention")
def mention(event, say):
    if allowed({"channel_id": event.get("channel", "")}):
        say("HCOINX Operations is online. Use /hcoinx help for commands.")


def daily_digest():
    try:
        summary = registry("report")
        app.client.chat_postMessage(
            channel=DIGEST_CHANNEL,
            text="*Daily HCOINX Registry Digest*\n" + summary,
        )
        audit("daily_digest_sent", channel=DIGEST_CHANNEL)
    except Exception as exc:
        log.exception("Daily digest failed")
        audit("daily_digest_failed", error=type(exc).__name__)


if __name__ == "__main__":
    scheduler = BackgroundScheduler(timezone=TIMEZONE)
    if DIGEST_CHANNEL and BASE:
        scheduler.add_job(
            daily_digest, "cron", hour=DIGEST_HOUR, minute=0,
            id="registry-digest", replace_existing=True,
        )
        scheduler.start()
        log.info("Daily digest scheduled at %02d:00 %s", DIGEST_HOUR, TIMEZONE)
    else:
        log.info("Daily digest disabled until registry API and digest channel are configured.")
    SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"]).start()
