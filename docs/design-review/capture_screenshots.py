"""Capture before/after design review screenshots using mocked/simulated API data.
All bus positions, arrivals, and timestamps are synthetic fixtures.
"""
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.async_api import async_playwright

SITE_URL = os.environ.get("SHUTTLE_SITE_URL", "http://127.0.0.1:9000/")
OUT_DIR = Path(os.environ.get("OUT_DIR", "apps/web/design-review"))
PREFIX = sys.argv[1] if len(sys.argv) > 1 else "before"

# Fixed clock: regular weekday class day (Tue Oct 20, 2026 10:15 AM EDT = 14:15 UTC)
FIXTURE_WEEKDAY = datetime(2026, 10, 20, 14, 15, 0, tzinfo=timezone.utc)
# Fixed clock: Thanksgiving Recess (Thu Nov 26, 2026 10:15 AM EST = 15:15 UTC)
FIXTURE_HOLIDAY = datetime(2026, 11, 26, 15, 15, 0, tzinfo=timezone.utc)

fmt = lambda dt: dt.isoformat().replace("+00:00", "Z")


def live_payload(now):
    return {
        "source": "student_public",
        "sourceLabel": "Student shuttle tracker (third-party GPS relay)",
        "generatedAt": fmt(now),
        "sourceState": "live",
        "transportState": "healthy",
        "lastSuccessfulPoll": fmt(now),
        "vehicles": [
            {
                "vehicleId": "synthetic-bus-88",
                "busName": "88",
                "latitude": 40.8199,
                "longitude": -73.94968,
                "observedAt": fmt(now - timedelta(seconds=12)),
                "receivedAt": fmt(now),
                "gpsAgeSeconds": 12,
                "freshness": "fresh",
                "reportedStatus": "moving",
                "reportedDirection": "SB",
                "reportedNextStopId": "125",
                "headingDegrees": 214,
                "locationKind": "third_party_observed",
            },
            {
                "vehicleId": "synthetic-bus-89",
                "busName": "89",
                "latitude": 40.8172,
                "longitude": -73.9518,
                "observedAt": fmt(now - timedelta(seconds=18)),
                "receivedAt": fmt(now),
                "gpsAgeSeconds": 18,
                "freshness": "fresh",
                "reportedStatus": "standing",
                "reportedDirection": "NB",
                "reportedNextStopId": "marshak",
                "locationKind": "third_party_observed",
            },
        ],
        "sourceArrivalEstimates": {
            "source": "student_public",
            "experimental": True,
            "calibrated": False,
            "generatedAt": fmt(now - timedelta(seconds=10)),
            "stops": {
                "125": [
                    {
                        "vehicleId": "synthetic-bus-88",
                        "busName": "88",
                        "direction": "SB",
                        "arrivalAt": fmt(now + timedelta(minutes=4)),
                        "earliestAt": fmt(now + timedelta(minutes=3)),
                        "latestAt": fmt(now + timedelta(minutes=6)),
                        "providerPredictionsEnabled": False,
                    },
                    {
                        "vehicleId": "synthetic-bus-89",
                        "busName": "89",
                        "direction": "SB",
                        "arrivalAt": fmt(now + timedelta(minutes=13)),
                        "earliestAt": fmt(now + timedelta(minutes=11)),
                        "latestAt": fmt(now + timedelta(minutes=16)),
                        "providerPredictionsEnabled": False,
                    },
                    {
                        "vehicleId": "synthetic-bus-88",
                        "busName": "88",
                        "direction": "SB",
                        "arrivalAt": fmt(now + timedelta(minutes=24)),
                        "earliestAt": fmt(now + timedelta(minutes=21)),
                        "latestAt": fmt(now + timedelta(minutes=28)),
                        "providerPredictionsEnabled": False,
                    },
                ]
            },
        },
    }


def delayed_payload(now):
    return {
        "source": "student_public",
        "sourceLabel": "Student shuttle tracker (third-party GPS relay)",
        "generatedAt": fmt(now),
        "sourceState": "stale",
        "transportState": "healthy",
        "lastSuccessfulPoll": fmt(now),
        "vehicles": [
            {
                "vehicleId": "synthetic-bus-88",
                "busName": "88",
                "latitude": 40.82001,
                "longitude": -73.949679,
                "observedAt": fmt(now - timedelta(minutes=3)),
                "receivedAt": fmt(now),
                "gpsAgeSeconds": 180,
                "freshness": "stale",
                "reportedStatus": "moving",
                "locationKind": "third_party_observed",
            },
            {
                "vehicleId": "synthetic-bus-89",
                "busName": "89",
                "latitude": 40.819926,
                "longitude": -73.949855,
                "observedAt": fmt(now - timedelta(minutes=14)),
                "receivedAt": fmt(now),
                "gpsAgeSeconds": 840,
                "freshness": "stale",
                "reportedStatus": "standing_at_stop",
                "locationKind": "third_party_observed",
            },
        ],
        "sourceArrivalEstimates": None,
        "sourceUnverifiedProjections": {
            "source": "student_public",
            "experimental": True,
            "calibrated": False,
            "mode": "projection_without_fresh_gps",
            "liveGPSConfirmed": False,
            "generatedAt": fmt(now - timedelta(seconds=6)),
            "stops": {
                "125": [
                    {
                        "vehicleId": "synthetic-bus-88",
                        "busName": "88",
                        "direction": "SB",
                        "arrivalAt": fmt(now + timedelta(minutes=7)),
                        "earliestAt": fmt(now + timedelta(minutes=5)),
                        "latestAt": fmt(now + timedelta(minutes=11)),
                        "gpsAgeSeconds": 180,
                        "providerPredictionsEnabled": False,
                    }
                ],
                "135": [],
                "marshak": [],
                "145": [],
            },
        },
    }


def advisory_payload(now):
    return {
        "source": "student_public",
        "generatedAt": fmt(now),
        "sourceState": "stale",
        "transportState": "healthy",
        "lastSuccessfulPoll": fmt(now),
        "vehicles": [],
    }


async def capture_state(browser, state_name, width, height):
    mobile = width < 760
    ctx = await browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        is_mobile=mobile,
        has_touch=mobile,
        service_workers="block",
    )
    page = await ctx.new_page()
    clock_time = FIXTURE_HOLIDAY if state_name == "advisory" else FIXTURE_WEEKDAY
    await page.clock.install(time=clock_time)

    if state_name == "unavailable":
        await page.route("**/api/v1/vehicles", lambda r: r.fulfill(status=503, body="Service Unavailable"))
    elif state_name == "live":
        body = json.dumps(live_payload(clock_time))
        await page.route("**/api/v1/vehicles", lambda r: r.fulfill(status=200, content_type="application/json", body=body))
    elif state_name == "delayed":
        body = json.dumps(delayed_payload(clock_time))
        await page.route("**/api/v1/vehicles", lambda r: r.fulfill(status=200, content_type="application/json", body=body))
    elif state_name == "advisory":
        body = json.dumps(advisory_payload(clock_time))
        await page.route("**/api/v1/vehicles", lambda r: r.fulfill(status=200, content_type="application/json", body=body))

    await page.goto(SITE_URL, wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_selector(".leaflet-container", timeout=15000)
    await page.wait_for_timeout(1400)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{PREFIX}-{state_name}-{width}.png"
    await page.screenshot(path=str(out_path), full_page=True)
    print(f"Captured {out_path}", flush=True)
    await ctx.close()


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            for state in ("live", "delayed", "advisory", "unavailable"):
                await capture_state(browser, state, 390, 844)
                await capture_state(browser, state, 1280, 800)
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
