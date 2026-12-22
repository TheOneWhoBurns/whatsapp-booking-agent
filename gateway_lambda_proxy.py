"""Lambda target for AgentCore Gateway: turns MCP tool calls into booking API requests.

The agent sends UTC ISO dates, while the booking API works in local time. Dates are
converted before every call so that a slot never moves to the previous or next day.
"""
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

DELIMITER = "___"
TIMEOUT = 10


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def _to_local(iso_date):
    tz = ZoneInfo(os.environ.get("BOOKING_TIMEZONE", "America/Guayaquil"))
    return datetime.fromisoformat(iso_date.replace("Z", "+00:00")).astimezone(tz)


def _request(method, path, **kwargs):
    response = requests.request(
        method,
        os.environ["BOOKING_API_BASE"].rstrip("/") + path,
        headers={"Authorization": f"Bearer {os.environ['BOOKING_API_TOKEN']}"},
        timeout=TIMEOUT,
        **kwargs,
    )
    response.raise_for_status()
    return response.json()


def _available_times(date, establishment_id, duration, service_ids):
    return _request("GET", "/bookings/availableTime", params={
        "date": date,
        "establishmentId": establishment_id,
        "duration": duration,
        "services": json.dumps(service_ids),
    })


def get_services(_):
    return _request("GET", "/services")


def get_establishments_by_services(params):
    ids = params.get("service_ids", [])
    ids = ",".join(ids) if isinstance(ids, list) else ids
    return _request("GET", "/establishments/establishments-by-services", params={"services": ids})


def get_available_times(params):
    date = params["date"]
    if "T" in date:
        date = _to_local(date).strftime("%Y-%m-%d")
    return _available_times(
        date, params["establishment_id"], params.get("total_duration", 0), _json(params.get("services", []))
    )


def create_booking(params):
    services = _json(params["services_selected"])
    local = _to_local(_json(params["schedule_selected"])["isoDate"])
    date, time = local.strftime("%Y-%m-%d"), local.strftime("%H:%M")
    duration = int(params.get("total_duration", 0))

    # Check the slot again: it may have been taken since the agent offered it.
    available = _available_times(
        date, params["establishment_id"], duration, [s.get("_id", s.get("id")) for s in services]
    )
    slot = next((s for s in available.get("availableTime", []) if s.get("startTime") == time), None)
    if slot is None:
        return {"error": f"No available time slot found for {time}"}

    return _request("POST", "/bookings/", json={
        "customerInfo": {
            "email": params.get("customer_email"),
            "name": params.get("customer_name"),
            "lastName": params.get("customer_last_name"),
            "phoneNumber": params.get("customer_phone"),
            "phoneCode": params.get("customer_phone_code"),
            "source": {"type": "whatsapp", "detail": "AI Agent"},
        },
        "duration": duration,
        "servicesSelected": services,
        "scheduleSelected": {
            "establishment": {"_id": params["establishment_id"], "name": params.get("establishment_name")},
            "date": date,
            "hour": {k: slot.get(k) for k in ("startTime", "endTime", "time", "duration")}
            | {"employees": slot.get("employees", [])},
        },
    })


TOOLS = {
    "getServices": get_services,
    "getEstablishmentsByServices": get_establishments_by_services,
    "getAvailableTimes": get_available_times,
    "createBooking": create_booking,
}


def lambda_handler(event, context):
    # Gateway prefixes the tool name with the target name.
    tool_name = context.client_context.custom["bedrockAgentCoreToolName"].split(DELIMITER, 1)[-1]
    tool = TOOLS.get(tool_name)
    if tool is None:
        return {"error": f"Unknown tool: {tool_name}"}
    try:
        return tool(event)
    except Exception as e:
        # Log the type only: the event and API errors can contain customer data.
        print(f"Error executing {tool_name}: {type(e).__name__}")
        return {"error": f"{tool_name} failed"}
