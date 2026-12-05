"""link-layer-v1 mapping and diagnosis window around the existing sysfs core."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import json
import math
import re
import subprocess
import time

from netdoctor.collectors import link_layer as core
from netdoctor.utils import required_output

UINT64_MAX = 18446744073709551615
OPERSTATES = {"up", "down", "dormant", "unknown", "notpresent", "lowerlayerdown", "testing"}


def empty(status="skipped", interface=None, reason=None):
    if not isinstance(interface, str) or not re.fullmatch(r"\S{1,64}", interface):
        interface = None
    return {"contract_version": "link-layer-v1", "interface": interface, "status": status,
            "sample_started_at": None, "sample_finished_at": None, "duration_seconds": None,
            "carrier": None, "operstate": None, "speed_mbps": None, "duplex": None,
            "counters_before": None, "counters_after": None, "counters_delta": None,
            "counter_interval_valid": False if status == "error" else None,
            "counter_invalid_reason": reason or ("collector_error" if status == "error" else
                                                 "skipped" if status == "skipped" else None)}


def _counter_values(sample):
    if sample is None:
        return None
    return {key: value if type(value := sample.counters.get(key)) is int
            and 0 <= value <= UINT64_MAX else None for key in core.COUNTERS}


def _utc(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.utcoffset() is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def _duration(first, last):
    if not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in (first, last)):
        return None
    value = last - first
    return value if math.isfinite(value) and value > 0 else None


def to_metrics(before, after, *, interface=None, attempt_started_at=None,
               attempt_finished_at=None, attempt_started_mono=None, attempt_finished_mono=None):
    """Preserve endpoint counters; withhold the entire delta object for invalid intervals."""
    latest = after or before
    result = empty("error", latest.identity.name if latest else interface)
    started = _utc(before.sampled_at if before else attempt_started_at)
    finished = _utc(after.sampled_at if after else attempt_finished_at)
    duration = _duration(before.monotonic_seconds if before else attempt_started_mono,
                         after.monotonic_seconds if after else attempt_finished_mono)
    result.update(sample_started_at=started.isoformat() if started else None,
                  sample_finished_at=finished.isoformat() if finished else None,
                  duration_seconds=duration)
    if latest is None:
        return result
    counters_before, counters_after = _counter_values(before), _counter_values(after)
    result.update(status="partial", counters_before=counters_before, counters_after=counters_after)
    state = latest.operstate.lower() if isinstance(latest.operstate, str) else None
    speed = latest.speed_mbps
    result.update(carrier=latest.carrier if type(latest.carrier) is bool else None,
                  operstate=state if state in OPERSTATES else None,
                  speed_mbps=speed if type(speed) in (int, float) and math.isfinite(speed) and speed > 0 else None,
                  duplex=latest.duplex if latest.duplex in ("full", "half", "unknown") else None)
    reasons = []
    interval = None
    if before is not None and after is not None:
        # Apply strict uint64 wire bounds before reusing the existing interval logic.
        interval = core.calculate_interval(replace(before, counters=counters_before),
                                           replace(after, counters=counters_after))
        for reason in interval.invalid_reasons:
            if reason.startswith("counter_unavailable:"):
                continue  # Other valid pairs remain eligible under the server contract.
            if reason.startswith("counter_decreased:"):
                reason = "counter_decreased"
            elif reason == "interface_identity_changed":
                reason = ("interface_changed" if before.identity.name != after.identity.name
                          else "interface_recreated")
            elif reason == "invalid_monotonic_interval":
                reason = "invalid_timing"
            reasons.append(reason)
    else:
        reasons.append("incomplete_interval")
    if not result["interface"]:
        reasons.append("interface_unidentified")
    if started is None or finished is None or duration is None:
        reasons.append("incomplete_interval")
    elif (finished - started).total_seconds() <= 0 or abs(
            (finished - started).total_seconds() - duration) > 0.01:
        reasons.append("invalid_timing")
    pairs = [key for key in core.COUNTERS if counters_before and counters_after
             and counters_before[key] is not None and counters_after[key] is not None]
    if not pairs:
        reasons.append("no_counter_pair")
    valid = not reasons
    result.update(counter_interval_valid=valid,
                  counter_invalid_reason=";".join(dict.fromkeys(reasons))[:256] if reasons else None,
                  counters_delta=interval.deltas if valid else None)
    all_physical = all(result[key] is not None for key in ("carrier", "operstate", "speed_mbps", "duplex"))
    if valid and all_physical and len(pairs) == len(core.COUNTERS):
        result["status"] = "ok"
    return result


@dataclass
class Observation:
    interface: str | None
    before: core.Snapshot | None
    started_at: str
    started_mono: float
    diagnostics: dict


def begin(network, *, diagnostics=None):
    """Call after interface discovery and before the first active Collector."""
    window = Observation(network.get("default_interface"), None,
                         datetime.now(timezone.utc).isoformat(), time.monotonic(),
                         diagnostics if diagnostics is not None else {})
    window.diagnostics["scope"] = "whole_interface; includes background and management traffic"
    if window.interface:
        try:
            window.before = core.snapshot_network(network)
            window.diagnostics["before"] = asdict(window.before)
        except (OSError, ValueError, RuntimeError) as exc:
            window.diagnostics["start_error"] = str(exc)
    return window


def current_network():
    # Match existing interface.collect's first-default-route selection; read only.
    routes = json.loads(required_output(["ip", "-j", "route", "show", "default"], timeout=2))
    return {"default_interface": routes[0].get("dev") if routes else None}


def finish(window, *, network=None):
    """Call after all active Collectors and before queueing or uploading."""
    if not window.interface:
        return empty(interface=None, reason="interface_unidentified")
    after = None
    try:
        after = core.snapshot_network(current_network() if network is None else network)
        window.diagnostics["after"] = asdict(after)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        window.diagnostics["finish_error"] = str(exc)
    return to_metrics(window.before, after, interface=window.interface,
                      attempt_started_at=window.started_at,
                      attempt_finished_at=datetime.now(timezone.utc).isoformat(),
                      attempt_started_mono=window.started_mono, attempt_finished_mono=time.monotonic())
