"""Local one-attempt ledger, not server-wide idempotency or permission to replay."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path

from netdoctor.api import client


def canonical_time(text):
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return value.astimezone(timezone.utc).isoformat() if value.utcoffset() is not None else text
    except (ValueError, TypeError, AttributeError):
        return text


def same_value(first, second, key=""):
    if key in ("timestamp", "sample_started_at", "sample_finished_at"):
        return canonical_time(first) == canonical_time(second)
    if isinstance(first, dict) and isinstance(second, dict):
        return set(first) == set(second) and all(same_value(v, second[k], k) for k, v in first.items())
    if isinstance(first, list) and isinstance(second, list):
        return len(first) == len(second) and all(same_value(a, b) for a, b in zip(first, second))
    if type(first) is bool or type(second) is bool:
        return type(first) is type(second) and first == second
    return first == second


def matches_measurement(payload, stored):
    return all(k in stored and same_value(payload[k], stored[k], k) for k in
               ("agent_id", "timestamp", "target_profile", "network", "metrics", "collector_status"))


def _paths(config, payload):
    state = Path(config["data_dir"]) / "upload_state"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    logical = [payload.get("agent_id"), canonical_time(payload.get("timestamp"))]
    digest = hashlib.sha256(json.dumps(logical, sort_keys=True).encode()).hexdigest()
    return state, state / (digest + ".json")


def _write(path, value):
    temporary = path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def upload_one(config, path):
    path = Path(path)
    payload = json.loads(path.read_text())
    directory, ledger = _paths(config, payload)
    fd = os.open(directory / "upload.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if ledger.exists():
            existing = json.loads(ledger.read_text())
            if existing["state"] != "not_sent":
                raise RuntimeError("POST replay blocked; reconcile stored Measurement before any further action")
        record = {"state": "sending", "timestamp": payload.get("timestamp"),
                  "payload_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                  "started_at": datetime.now(timezone.utc).isoformat()}
        _write(ledger, record)  # Durable before the worker can transmit bytes.
        responses = []
        try:
            status = client.upload(config, payload, result_callback=responses.append)
        except BaseException as exc:
            record.update(state="uncertain" if getattr(exc, "may_have_been_sent", True) else "not_sent",
                          error=type(exc).__name__, message=str(exc)[:240])
            _write(ledger, record)
            raise
        response = responses[0] if responses else client.Response(status)
        if not isinstance(response.body, dict) or type(response.body.get("id")) is not int:
            record.update(state="uncertain", http_status=status, error="response_missing_measurement_id")
            _write(ledger, record)
            raise RuntimeError("HTTP success without a Measurement ID; queue retained for reconciliation")
        record.update(state="acknowledged", http_status=status, measurement_id=response.body["id"],
                      finished_at=datetime.now(timezone.utc).isoformat())
        _write(ledger, record)
        path.unlink()
        return response
    finally:
        os.close(fd)


def confirm_saved(config, path, stored):
    """Only a caller's authenticated, exact GET match can clear an uncertain queue item."""
    path = Path(path)
    payload = json.loads(path.read_text())
    if type(stored.get("id")) is not int or not matches_measurement(payload, stored):
        raise ValueError("Stored Measurement is not an exact match; queue and attempt record preserved")
    directory, ledger = _paths(config, payload)
    fd = os.open(directory / "upload.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        record = json.loads(ledger.read_text())
        record.update(state="verified_saved", measurement_id=stored["id"],
                      confirmed_at=datetime.now(timezone.utc).isoformat())
        _write(ledger, record)
        path.unlink()
    finally:
        os.close(fd)
