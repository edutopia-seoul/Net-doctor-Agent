import json
import urllib.request
from urllib.parse import urlsplit
from dataclasses import dataclass
import math
from pathlib import Path
import subprocess
import sys
import time


@dataclass
class Response:
    status: int
    body: object = None
    elapsed_seconds: float = 0.0


class TransportError(OSError):
    def __init__(self, message, *, may_have_been_sent=True, stage="unknown"):
        super().__init__(message)
        self.may_have_been_sent = may_have_been_sent
        self.stage = stage


class HTTPError(RuntimeError):
    may_have_been_sent = True


def timeouts(config, *, registration=False):
    values = tuple(config.get(key, default) for key, default in (
        ("http_connect_timeout_seconds", 5), ("http_read_timeout_seconds", 180),
        ("http_deadline_seconds", 210)))
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in values):
        raise ValueError("HTTP timeouts must be finite positive numbers")
    connect, read, deadline = values
    # Registration does not invoke AI; keep its overhead inside the oneshot budget.
    return (connect, min(read, 10), min(deadline, 15)) if registration else values


def send(request, config, *, registration=False):
    """No redirect or retry. A child process gives DNS/headers/body one total deadline."""
    started = time.monotonic()
    connect, read, deadline = timeouts(config, registration=registration)
    parts = urlsplit(request.full_url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise ValueError("Backend URL must be HTTP(S) without userinfo")
    spec = {"scheme": parts.scheme, "host": parts.hostname, "port": parts.port,
            "path": (parts.path or "/") + ("?" + parts.query if parts.query else ""),
            "method": request.get_method(), "headers": dict(request.header_items()),
            "body": request.data.decode("utf-8") if request.data is not None else None,
            "connect_timeout": connect, "read_timeout": read, "deadline": deadline}
    proc = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("_http_worker.py"))],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, _stderr = proc.communicate(json.dumps(spec), timeout=max(0.001, deadline - (time.monotonic() - started)))
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.communicate()
        raise TransportError("overall HTTP deadline exceeded", stage="deadline") from exc
    except BaseException:
        proc.kill()
        proc.communicate()
        raise
    try:
        result = json.loads(stdout)
    except (ValueError, TypeError) as exc:
        raise TransportError("HTTP worker ended without a reliable response") from exc
    if "error" in result:
        raise TransportError(f"{result['error']}: {result.get('message', '')}",
                             may_have_been_sent=result.get("may_have_been_sent", True),
                             stage=result.get("stage", "unknown"))
    text = result.get("body", "")
    try:
        body = json.loads(text) if text else None
    except ValueError:
        body = text
    response = Response(result["status"], body, time.monotonic() - started)
    if not 200 <= response.status < 300:
        raise HTTPError(f"HTTP {response.status}")
    return response


def post_result(config, endpoint, payload):
    if not config["server_url"] or not config["api_key"]:
        raise ValueError("NETDOCTOR_SERVER_URL and NETDOCTOR_API_KEY are required")
    request = urllib.request.Request(
        config["server_url"] + endpoint, data=json.dumps(payload, allow_nan=False).encode(),
        headers={"Content-Type": "application/json", "X-NetDoctor-Key": config["api_key"]},
        method="POST")
    return send(request, config, registration=endpoint == "/api/v1/agents/register")


def post(config, endpoint, payload):
    return post_result(config, endpoint, payload).status


def register(config, payload):
    return post(config, "/api/v1/agents/register", payload)


def upload(config, payload, *, result_callback=None):
    response = post_result(config, "/api/v1/measurements", payload)
    if result_callback is not None:
        result_callback(response)
    return response.status


def get(config, endpoint):
    request = urllib.request.Request(config["server_url"] + endpoint,
        headers={"X-NetDoctor-Key": config["api_key"]}, method="GET")
    return send(request, config)
