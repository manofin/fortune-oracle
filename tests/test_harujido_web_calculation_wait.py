"""A calculation slot briefly held by abandoned work must not fail the visitor.

Switching views cancels the browser's request, but its calculation keeps running
on the server. A bounded wait turns that overlap into a slower answer; only a
wait that really runs out still reports "busy".
"""
import threading
import time

import pytest

from test_harujido_web import PROFILE, app, session

SLOTS = 4


def chart_request(client, headers, method):
    if method == "POST":
        return client.post("/api/chart", headers=headers, json={"solar_longitude": 126.98})
    return client.get("/api/chart", headers=headers)


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_chart_waits_for_a_slot_instead_of_reporting_busy(app, method):
    calculations = app.extensions["harujido_calculations"]
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    held = []
    for _ in range(SLOTS):
        assert calculations.acquire(blocking=False)
        held.append(True)
    try:
        outcome = {}
        thread = threading.Thread(
            target=lambda: outcome.setdefault("response", chart_request(client, headers, method)))
        thread.start()
        time.sleep(0.2)
        waited = thread.is_alive()
        calculations.release(); held.pop()
        thread.join(timeout=15)
        assert waited, "the request must wait instead of answering busy"
        assert not thread.is_alive()
        assert outcome["response"].status_code == 200, outcome["response"].get_json()
    finally:
        for _ in held:
            calculations.release()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_calculation_wait_stays_bounded(app, monkeypatch, method):
    calculations = app.extensions["harujido_calculations"]
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    monkeypatch.setitem(app.config, "CALCULATION_WAIT_SECONDS", 0.05)
    held = []
    for _ in range(SLOTS):
        assert calculations.acquire(blocking=False)
        held.append(True)
    try:
        response = chart_request(client, headers, method)
    finally:
        for _ in held:
            calculations.release()
    assert response.status_code == 503
    assert response.get_json()["error"] == "busy"
