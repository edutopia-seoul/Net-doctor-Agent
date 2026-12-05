"""Read-only Linux interface snapshots; no wire-format assumptions live here."""
from dataclasses import dataclass
from datetime import datetime, timezone
import math
from pathlib import Path
import re
import time


COUNTERS = ("rx_packets", "tx_packets", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped")
SYSFS = Path("/sys/class/net")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")


@dataclass(frozen=True)
class Identity:
    name: str
    ifindex: int | None
    device_path: str | None
    inode: int | None
    boot_id: str | None

    @property
    def complete(self):
        return (type(self.ifindex) is int and self.ifindex > 0 and bool(self.device_path)
                and type(self.inode) is int and self.inode > 0 and bool(self.boot_id))


@dataclass(frozen=True)
class Snapshot:
    identity: Identity
    stable: bool
    sampled_at: str
    monotonic_seconds: float
    kind: str
    carrier: bool | None
    operstate: str | None
    speed_mbps: int | None
    duplex: str | None
    counters: dict
    carrier_changes: int | None
    unavailable: tuple


@dataclass(frozen=True)
class Interval:
    duration_seconds: float | None
    deltas: dict
    invalid_reasons: tuple

    @property
    def complete(self):
        return not self.invalid_reasons and all(value is not None for value in self.deltas.values())


def _read(path, unavailable):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        unavailable.append(path.name)
        return None


def _integer(path, unavailable, *, minimum=0):
    text = _read(path, unavailable)
    if text is None:
        return None
    if not text.isascii() or not text.isdigit() or int(text) < minimum:
        unavailable.append(path.name)
        return None
    return int(text)


def _identity(name, base, boot_id, unavailable):
    try:
        location = str(base.resolve(strict=True))
        inode = base.stat().st_ino
    except OSError:
        location = inode = None
        unavailable.append("interface_directory")
    return Identity(name, _integer(base / "ifindex", unavailable, minimum=1),
                    location, inode, _read(boot_id, unavailable))


def snapshot(interface, *, sysfs=SYSFS, boot_id=BOOT_ID):
    """Use the selected measurement interface, never a built-in NIC name."""
    if (not isinstance(interface, str) or
            not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,14}", interface)):
        raise ValueError("invalid Linux interface name")
    base = Path(sysfs) / interface
    unavailable = []
    before = _identity(interface, base, Path(boot_id), unavailable)
    hardware_type = _read(base / "type", unavailable)
    if (base / "wireless").is_dir():
        kind = "wifi"
    elif hardware_type == "772":
        kind = "loopback"
    elif before.device_path and "/devices/virtual/" in before.device_path:
        kind = "virtual"
    else:
        kind = "ethernet" if hardware_type == "1" else "unknown"
    carrier_text = _read(base / "carrier", unavailable)
    carrier = {"0": False, "1": True}.get(carrier_text)
    if carrier is None and carrier_text is not None:
        unavailable.append("carrier")
    state = _read(base / "operstate", unavailable)
    speed = _integer(base / "speed", unavailable, minimum=1)
    duplex_text = _read(base / "duplex", unavailable)
    duplex = duplex_text if duplex_text in ("full", "half") else None
    if duplex is None and duplex_text is not None:
        unavailable.append("duplex")
    counters = {name: _integer(base / "statistics" / name, unavailable) for name in COUNTERS}
    changes = _integer(base / "carrier_changes", unavailable)
    after = _identity(interface, base, Path(boot_id), unavailable)
    # Values are sequential sysfs reads, not an atomic hardware snapshot.
    return Snapshot(after, before.complete and after.complete and before == after,
                    datetime.now(timezone.utc).isoformat(), time.monotonic(), kind,
                    carrier, state or None, speed, duplex, counters, changes,
                    tuple(sorted(set(unavailable))))


def calculate_interval(before, after):
    """Conservative reset/identity checks; retain genuine measured zero deltas."""
    reasons = []
    clocks = (before.monotonic_seconds, after.monotonic_seconds)
    valid_clocks = all(type(value) in (int, float) and math.isfinite(value) and value >= 0
                       for value in clocks)
    elapsed = clocks[1] - clocks[0] if valid_clocks else None
    if elapsed is None or not math.isfinite(elapsed) or elapsed <= 0:
        reasons.append("invalid_monotonic_interval")
        elapsed = None
    if not before.stable or not after.stable:
        reasons.append("unstable_or_missing_identity")
    if before.identity != after.identity:
        reasons.append("interface_identity_changed")
    if (before.carrier_changes is not None and after.carrier_changes is not None
            and after.carrier_changes < before.carrier_changes):
        reasons.append("carrier_counter_decreased")
    for name in COUNTERS:
        first, last = before.counters.get(name), after.counters.get(name)
        if type(first) is int and type(last) is int and first >= 0 and 0 <= last < first:
            reasons.append("counter_decreased:" + name)
    if reasons:
        return Interval(elapsed, dict.fromkeys(COUNTERS), tuple(reasons))
    deltas = {}
    for name in COUNTERS:
        first, last = before.counters.get(name), after.counters.get(name)
        if type(first) is int and type(last) is int and first >= 0 and last >= 0:
            deltas[name] = last - first
        else:
            deltas[name] = None
            reasons.append("counter_unavailable:" + name)
    return Interval(elapsed, deltas, tuple(reasons))


def snapshot_network(network, **options):
    """Reuse the existing interface Collector's actual default-interface selection."""
    return snapshot(network.get("default_interface"), **options)
