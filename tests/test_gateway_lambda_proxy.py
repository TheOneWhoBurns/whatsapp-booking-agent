import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import gateway_lambda_proxy as proxy

SLOT = {"startTime": "20:00", "endTime": "20:30", "time": "20:00", "duration": 30, "employees": ["e1"]}
BOOKING = {
    "customer_name": "Ana", "customer_last_name": "Prueba", "customer_email": "ana@example.com",
    "customer_phone": "000000000", "customer_phone_code": "+593",
    "services_selected": json.dumps([{"_id": "s1", "name": "Corte", "duration": 30, "price": 10}]),
    "establishment_id": "x1", "establishment_name": "Demo",
    "schedule_selected": json.dumps({"isoDate": "2026-01-16T01:00:00.000Z"}),
    "total_duration": 30,
}


def call(tool, event):
    context = SimpleNamespace(client_context=SimpleNamespace(custom={"bedrockAgentCoreToolName": f"target___{tool}"}))
    return proxy.lambda_handler(event, context)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("BOOKING_API_BASE", "https://booking.example.com/api")
    monkeypatch.setenv("BOOKING_API_TOKEN", "test-token")
    monkeypatch.delenv("BOOKING_TIMEZONE", raising=False)
    state = SimpleNamespace(calls=[], slots=[SLOT])

    def request(method, url, **kwargs):
        state.calls.append((method, url, kwargs))
        body = {"booking": {"_id": "b1"}} if method == "POST" else {"availableTime": state.slots}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    monkeypatch.setattr(proxy.requests, "request", request)
    return state


def test_utc_date_becomes_local_date(api):
    call("getAvailableTimes", {"date": "2026-01-16T01:00:00.000Z", "establishment_id": "x1",
                               "services": '["s1"]', "total_duration": 30})
    assert api.calls[0][2]["params"]["date"] == "2026-01-15"


def test_booking_rechecks_slot_then_posts_local_time(api):
    assert call("createBooking", BOOKING) == {"booking": {"_id": "b1"}}
    assert [c[0] for c in api.calls] == ["GET", "POST"]
    schedule = api.calls[1][2]["json"]["scheduleSelected"]
    assert schedule["date"] == "2026-01-15"
    assert schedule["hour"] == SLOT


def test_booking_is_not_created_when_slot_is_gone(api):
    api.slots = []
    assert "error" in call("createBooking", BOOKING)
    assert all(c[0] == "GET" for c in api.calls)


def test_errors_do_not_leak_customer_data(api, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise RuntimeError("ana@example.com")

    monkeypatch.setattr(proxy.requests, "request", fail)
    result = call("createBooking", BOOKING)
    assert "ana@example.com" not in json.dumps(result) + capsys.readouterr().out


def test_schema_and_handler_expose_the_same_tools():
    schema = json.loads((Path(__file__).parent.parent / "lambda-tools-schema.json").read_text())
    assert {t["name"] for t in schema} == set(proxy.TOOLS)


def test_unknown_tool():
    assert call("deleteEverything", {}) == {"error": "Unknown tool: deleteEverything"}
