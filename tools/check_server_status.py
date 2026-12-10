"""Check the primary API directly or measure its reachability from India."""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import ssl
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
import certifi

from tools import maha_vidyut_test as api

PROBE_URL = f"{api.BASE_URL}/{api.DASHBOARD_SERVICE}/api/Dashboard/LatestIPData"
GLOBALPING_URL = "https://api.globalping.io/v1/measurements"
GLOBALPING_HEADERS = {
    "User-Agent": "HA-MahaVidyut-server-status/1.0 "
    "(https://github.com/AryanKedare/HA-MahaVidyut)",
}
INDIA_MEASUREMENT_TIMEOUT = 90
INDIA_PROBE_COUNT = 3


def evaluate_india_measurement(measurement: dict) -> tuple[bool, str]:
    """Accept only the expected HTTPS API response measured inside India."""
    options = measurement.get("measurementOptions") or {}
    request = options.get("request") or {}
    if (
        measurement.get("status") != "finished"
        or measurement.get("type") != "http"
        or measurement.get("target") != urlsplit(PROBE_URL).hostname
        # Globalping omits the default HTTPS protocol from completed results.
        or options.get("protocol", "HTTPS") != "HTTPS"
        or request.get("method") != "GET"
        or request.get("path") != urlsplit(PROBE_URL).path
    ):
        return False, (
            "Unexpected India measurement response "
            f"(status={measurement.get('status')}, type={measurement.get('type')}, "
            f"target={measurement.get('target')}, protocol={options.get('protocol')}, "
            f"method={request.get('method')}, path={request.get('path')})"
        )

    outcomes = []
    passed = 0
    for entry in measurement.get("results") or []:
        probe = entry.get("probe") or {}
        if probe.get("country") != "IN":
            continue
        result = entry.get("result") or {}
        headers = result.get("headers") or {}
        allowed = []
        for key, value in headers.items():
            if key.lower() == "allow":
                allowed.extend(value if isinstance(value, list) else [value])
        allows_post = any(
            "POST" in [method.strip().upper() for method in value.split(",")]
            for value in allowed
            if isinstance(value, str)
        )
        reached = (
            result.get("status") == "finished"
            and result.get("statusCode") == 405
            and allows_post
            and result.get("truncated") is False
            and (result.get("tls") or {}).get("authorized") is True
        )
        passed += reached
        city = probe.get("city") or "India"
        outcome = (
            "API reached, TLS verified"
            if reached
            else f"{result.get('status', 'unknown')}, "
            f"HTTP {result.get('statusCode', 'unavailable')}"
        )
        outcomes.append(f"{city}: {outcome}")
    if not outcomes:
        return False, "No India probe results available"
    return passed > 0, (
        f"{passed}/{len(outcomes)} India probes reached the API "
        f"(GET: HTTP 405 with Allow: POST); " + "; ".join(outcomes)
    )


async def check_india_connection(session: aiohttp.ClientSession) -> tuple[bool, str]:
    """Use public India probes because hosted runners cannot reach this API."""
    target = urlsplit(PROBE_URL)
    try:
        async with asyncio.timeout(INDIA_MEASUREMENT_TIMEOUT):
            async with session.post(
                GLOBALPING_URL,
                json={
                    "type": "http",
                    "target": target.hostname,
                    "limit": INDIA_PROBE_COUNT,
                    "locations": [{"country": "IN"}],
                    "measurementOptions": {
                        "protocol": "HTTPS",
                        "request": {
                            "method": "GET",
                            "path": target.path,
                            "headers": {"Channelid": "Android"},
                        },
                    },
                },
                headers=GLOBALPING_HEADERS,
                timeout=aiohttp.ClientTimeout(total=20),
                allow_redirects=False,
            ) as response:
                if response.status != 202:
                    return (
                        False,
                        f"India probe unavailable: Globalping HTTP {response.status}",
                    )
                created = await response.json()
            if not isinstance(created, dict):
                return False, "Invalid India measurement response"
            measurement_id = created.get("id")
            if not isinstance(measurement_id, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]+", measurement_id
            ):
                return False, "Invalid India measurement ID"
            measurement_url = f"{GLOBALPING_URL}/{measurement_id}"
            while True:
                async with session.get(
                    measurement_url,
                    headers=GLOBALPING_HEADERS,
                    timeout=aiohttp.ClientTimeout(total=20),
                    allow_redirects=False,
                ) as response:
                    if response.status != 200:
                        return False, (
                            f"India probe unavailable: Globalping HTTP {response.status}"
                        )
                    measurement = await response.json()
                if not isinstance(measurement, dict):
                    return False, "Invalid India measurement response"
                if measurement.get("status") != "in-progress":
                    passed, detail = evaluate_india_measurement(measurement)
                    return passed, f"{detail}; measurement: {measurement_url}"
                await asyncio.sleep(2)
    except (aiohttp.ClientError, TimeoutError, ValueError, TypeError) as exc:
        return False, f"India probe unavailable: {type(exc).__name__}"


async def check_connection(session: aiohttp.ClientSession) -> tuple[bool, str]:
    """Require a complete, decryptable API reply from this specific host."""
    try:
        async with session.post(
            PROBE_URL,
            data=api.encrypt_request({}, api.REQUEST_PUBLIC_KEY),
            headers={
                "Accept": "*/*",
                "Channelid": "Android",
                "Content-Type": "text/plain",
            },
            timeout=aiohttp.ClientTimeout(total=20),
            allow_redirects=False,
        ) as response:
            if response.status != 200:
                return False, f"HTTP {response.status}"
            raw = await response.text()
        try:
            api.unwrap_response(raw)
        except api.MahaVidyutAuthenticationError:
            return True, "Encrypted anonymous rejection decoded"
        except api.MahaVidyutApiError:
            return True, "Encrypted API rejection decoded"
        return True, "Encrypted API response decoded"
    except (aiohttp.ClientError, TimeoutError, api.MahaVidyutProtocolError) as exc:
        return False, type(exc).__name__


async def main(*, from_india: bool = False) -> int:
    context = ssl.create_default_context(cafile=certifi.where())
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=context), trust_env=False
    ) as session:
        check = check_india_connection if from_india else check_connection
        passed, detail = await check(session)
    status = "PASSED" if passed else "FAILED"
    label = (
        "Primary server reachability from India"
        if from_india
        else "Primary server connection"
    )
    checked_at = datetime.now(UTC).isoformat(timespec="seconds")
    print(f"{label} {status}: {api.BASE_URL} — {detail}")
    print(f"Checked at {checked_at}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(
                f"## {label}: {status}\n\n"
                f"- Server: {api.BASE_URL}\n"
                f"- Result: {detail}\n"
                f"- Checked at: {checked_at}\n\n"
                + (
                    "This credential-free HTTPS GET uses Globalping probes in India. "
                    "The API's HTTP 405 response with Allow: POST confirms route "
                    "reachability and verified TLS. Encrypted POST responses, account "
                    "sign-in and live-meter data are not tested.\n"
                    if from_india
                    else "This anonymous API probe checks connectivity and encrypted "
                    "responses. Account sign-in and live-meter data availability "
                    "are checked separately.\n"
                )
            )
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from-india",
        action="store_true",
        help="Measure HTTPS API reachability using public Globalping probes in India",
    )
    raise SystemExit(asyncio.run(main(from_india=parser.parse_args().from_india)))
