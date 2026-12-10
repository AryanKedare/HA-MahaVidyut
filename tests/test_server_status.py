"""Verify status reflects the primary API's complete encrypted response."""

import asyncio
import base64
import json
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock, Mock

import aiohttp
import pytest

from tools import check_server_status as status


def encrypted_response(envelope):
    return status.api._b64(
        status.api._aes_encrypt(
            json.dumps(envelope).encode(),
            base64.b64decode(status.api.RESPONSE_KEY_B64),
            base64.b64decode(status.api.RESPONSE_IV_B64),
        )
    ).encode()


@pytest.mark.parametrize(
    ("http_status", "body", "length", "expected"),
    [
        (
            200,
            encrypted_response(
                {"data": None, "error": {"description": "Unauthorized"}}
            ),
            None,
            (True, "Encrypted anonymous rejection decoded"),
        ),
        (
            200,
            encrypted_response({"data": None, "error": {"description": "Rejected"}}),
            None,
            (True, "Encrypted API rejection decoded"),
        ),
        (
            200,
            encrypted_response({"data": {}, "error": None}),
            None,
            (True, "Encrypted API response decoded"),
        ),
        (
            200,
            b"<html>Portal homepage</html>",
            None,
            (False, "MahaVidyutProtocolError"),
        ),
        (200, b"truncated", 100, (False, "ClientPayloadError")),
        (503, b"Unavailable", None, (False, "HTTP 503")),
        (500, b"Server error", None, (False, "HTTP 500")),
        (302, b"Redirect", None, (False, "HTTP 302")),
    ],
)
async def test_http_probe_requires_complete_api_response(
    monkeypatch, http_status, body, length, expected
):
    requests = []

    async def respond(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            headers = dict(line.split(b": ", 1) for line in head.split(b"\r\n")[1:-2])
            payload = await reader.readexactly(int(headers[b"Content-Length"]))
            requests.append((head, payload))
            writer.write(
                f"HTTP/1.1 {http_status} Probe\r\n"
                f"Content-Length: {length or len(body)}\r\n"
                "Location: /must-not-follow\r\n"
                "Connection: close\r\n\r\n".encode()
                + body
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setattr(status, "PROBE_URL", f"http://127.0.0.1:{port}/api/probe")
    monkeypatch.setenv("MAHA_VIDYUT_CONSUMER", "PRIVATE-CA")
    monkeypatch.setenv("MAHA_VIDYUT_PASSWORD", "PRIVATE-PASSWORD")
    async with server:
        async with aiohttp.ClientSession() as session:
            assert await status.check_connection(session) == expected

    assert len(requests) == 1
    head, payload = requests[0]
    assert head.startswith(b"POST /api/probe HTTP/1.1\r\n")
    assert b"Authorization:" not in head
    assert b"Cookie:" not in head
    assert b"Channelid: Android\r\n" in head
    assert payload.count(b".") == 2
    assert b"PRIVATE" not in head + payload


@pytest.mark.parametrize("error", [TimeoutError, aiohttp.ClientConnectionError])
async def test_connection_failure_never_tries_another_host(error):
    session = Mock()
    session.post.side_effect = error("PRIVATE-ERROR")

    assert await status.check_connection(session) == (False, error.__name__)

    session.post.assert_called_once()
    assert session.post.call_args.args[0] == (
        "https://cportal.esami-mhcca.com/"
        "SmartMeterMHDashboardAPI/api/Dashboard/LatestIPData"
    )
    assert session.post.call_args.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("passed", [True, False])
async def test_exit_code_and_summary_match_result(
    monkeypatch, tmp_path, capsys, passed
):
    async def result(session):
        assert session.connector._ssl.verify_mode.name == "CERT_REQUIRED"
        assert not session.trust_env
        return passed, "Probe detail"

    monkeypatch.setattr(status, "check_connection", result)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    assert await status.main() == (0 if passed else 1)

    label = "PASSED" if passed else "FAILED"
    assert label in capsys.readouterr().out
    assert f"Primary server connection: {label}" in summary.read_text()
    assert "Probe detail" in summary.read_text()
    assert "+00:00" in summary.read_text()


def india_result(*, country="IN", code=405, authorized=True, probe_status="finished"):
    return {
        "probe": {"country": country, "city": "Mumbai"},
        "result": {
            "status": probe_status,
            "statusCode": code,
            "headers": {"allow": "POST"},
            "truncated": False,
            "tls": {"authorized": authorized},
        },
    }


def india_measurement(*results):
    return {
        "status": "finished",
        "type": "http",
        "target": "cportal.esami-mhcca.com",
        "measurementOptions": {
            "request": {
                "method": "GET",
                "path": "/SmartMeterMHDashboardAPI/api/Dashboard/LatestIPData",
            },
        },
        "results": list(results),
    }


@pytest.mark.parametrize("explicit_protocol", [True, False])
def test_india_measurement_accepts_verified_https_with_omitted_default(
    explicit_protocol,
):
    measurement = india_measurement(india_result())
    if explicit_protocol:
        measurement["measurementOptions"]["protocol"] = "HTTPS"
    passed, _ = status.evaluate_india_measurement(measurement)
    assert passed


@pytest.mark.parametrize("code", [200, 302, 401, 403, 404, 500, 503])
def test_india_probe_requires_the_api_route_response(code):
    passed, _ = status.evaluate_india_measurement(
        india_measurement(india_result(code=code))
    )
    assert not passed


@pytest.mark.parametrize(
    "result",
    [
        india_result(country="US"),
        india_result(authorized=False),
        india_result(probe_status="failed"),
        india_result(probe_status="in-progress"),
        {"probe": {"country": "IN"}, "result": {"status": "offline"}},
    ],
)
def test_india_probe_rejects_foreign_or_unverified_results(result):
    passed, _ = status.evaluate_india_measurement(india_measurement(result))
    assert not passed


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("headers", {}),
        ("headers", {"allow": "GET, HEAD"}),
        ("tls", None),
        ("truncated", True),
    ],
)
def test_india_probe_rejects_incomplete_api_evidence(field, value):
    result = india_result()
    result["result"][field] = value
    passed, _ = status.evaluate_india_measurement(india_measurement(result))
    assert not passed


@pytest.mark.parametrize("allow", ["POST", "GET, POST", ["GET", "POST"]])
def test_one_verified_india_response_establishes_reachability(allow):
    result = india_result()
    result["result"]["headers"] = {"Allow": allow}
    passed, detail = status.evaluate_india_measurement(
        india_measurement(india_result(probe_status="failed"), result)
    )
    assert passed
    assert "1/2 India probes" in detail
    assert "Mumbai" in detail


@pytest.mark.parametrize(
    "change",
    [
        {"status": "in-progress"},
        {"target": "another-host.example"},
        {"type": "ping"},
        {"measurementOptions": {"protocol": "HTTP"}},
        {"results": []},
    ],
)
def test_india_probe_cannot_accept_an_unrelated_or_empty_measurement(change):
    measurement = india_measurement(india_result())
    measurement.update(deepcopy(change))
    passed, _ = status.evaluate_india_measurement(measurement)
    assert not passed


def json_response(code, payload):
    response = MagicMock()
    response.status = code
    response.json = AsyncMock(return_value=payload)
    context = MagicMock()
    context.__aenter__.return_value = response
    return context


async def test_india_measurement_polls_only_india_without_account_credentials(
    monkeypatch,
):
    monkeypatch.setenv("MAHA_VIDYUT_CONSUMER", "PRIVATE-CA")
    monkeypatch.setenv("MAHA_VIDYUT_PASSWORD", "PRIVATE-PASSWORD")
    sleep = AsyncMock()
    monkeypatch.setattr(status.asyncio, "sleep", sleep)
    session = Mock()
    session.post.return_value = json_response(202, {"id": "test-id", "probesCount": 3})
    session.get.side_effect = [
        json_response(200, {"status": "in-progress"}),
        json_response(200, india_measurement(india_result())),
    ]

    passed, detail = await status.check_india_connection(session)

    assert passed
    assert "measurement: https://api.globalping.io/v1/measurements/test-id" in detail
    session.post.assert_called_once()
    assert session.post.call_args.args == (status.GLOBALPING_URL,)
    options = session.post.call_args.kwargs
    assert options["allow_redirects"] is False
    assert options["json"]["locations"] == [{"country": "IN"}]
    assert options["json"]["limit"] == 3
    assert options["json"]["target"] == "cportal.esami-mhcca.com"
    assert options["json"]["measurementOptions"]["protocol"] == "HTTPS"
    assert options["json"]["measurementOptions"]["request"]["method"] == "GET"
    assert "PRIVATE" not in repr(session.mock_calls)
    assert session.get.call_count == 2
    for call in session.get.call_args_list:
        assert call.args == (f"{status.GLOBALPING_URL}/test-id",)
        assert call.kwargs["allow_redirects"] is False
    sleep.assert_awaited_once_with(2)


@pytest.mark.parametrize("code", [302, 403, 422, 429, 500, 503])
async def test_india_measurement_service_failure_is_not_reported_as_reachable(code):
    session = Mock()
    session.post.return_value = json_response(code, {})
    passed, detail = await status.check_india_connection(session)
    assert not passed
    assert f"Globalping HTTP {code}" in detail
    session.get.assert_not_called()


@pytest.mark.parametrize("payload", [{}, [], {"id": "../other-host"}])
async def test_india_measurement_requires_a_valid_id(payload):
    session = Mock()
    session.post.return_value = json_response(202, payload)
    passed, _ = await status.check_india_connection(session)
    assert not passed
    session.get.assert_not_called()


async def test_india_measurement_poll_failure_is_reported():
    session = Mock()
    session.post.return_value = json_response(202, {"id": "test-id"})
    session.get.return_value = json_response(503, {})
    passed, detail = await status.check_india_connection(session)
    assert not passed
    assert "Globalping HTTP 503" in detail


@pytest.mark.parametrize(
    "error", [TimeoutError, aiohttp.ClientConnectionError, ValueError]
)
async def test_india_measurement_handles_connection_and_protocol_errors(error):
    session = Mock()
    session.post.side_effect = error("PRIVATE-ERROR")
    passed, detail = await status.check_india_connection(session)
    assert not passed
    assert error.__name__ in detail
    assert "PRIVATE" not in detail


async def test_india_measurement_cannot_poll_forever(monkeypatch):
    monkeypatch.setattr(status, "INDIA_MEASUREMENT_TIMEOUT", 0.01)
    session = Mock()
    session.post.return_value = json_response(202, {"id": "test-id"})
    session.get.return_value = json_response(200, {"status": "in-progress"})
    passed, detail = await status.check_india_connection(session)
    assert not passed
    assert "TimeoutError" in detail


@pytest.mark.parametrize("passed", [True, False])
async def test_india_mode_drives_the_badge_exit_code_and_summary(
    monkeypatch, tmp_path, capsys, passed
):
    async def result(session):
        assert session.connector._ssl.verify_mode.name == "CERT_REQUIRED"
        assert not session.trust_env
        return passed, "India probe detail"

    monkeypatch.setattr(status, "check_india_connection", result)
    direct_check = AsyncMock(side_effect=AssertionError("Must probe from India"))
    monkeypatch.setattr(status, "check_connection", direct_check)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    assert await status.main(from_india=True) == (0 if passed else 1)

    label = "PASSED" if passed else "FAILED"
    assert f"Primary server reachability from India {label}" in capsys.readouterr().out
    assert f"Primary server reachability from India: {label}" in summary.read_text()
    assert "India probe detail" in summary.read_text()
    assert "Globalping probes in India" in summary.read_text()
    direct_check.assert_not_awaited()
