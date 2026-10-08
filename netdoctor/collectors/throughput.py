"""Sequential, bounded iperf3 tests with independent protocol results."""
import ipaddress
import json
import math
import subprocess
from dataclasses import dataclass, field

from netdoctor.parsers.measurements import parse_iperf3_tcp_result, parse_iperf3_udp_result
from netdoctor.utils import run


EMPTY = {"tcp_mbps": None, "udp_mbps": None, "udp_jitter_ms": None, "udp_loss_pct": None}
ALLOWED_HOSTS = "192.168.0.201"


def validate_settings(host, port=5201, tcp_duration=3, tcp_bitrate_mbps=5,
                      udp_duration=3, udp_bitrate_mbps=2, allowed_hosts=ALLOWED_HOSTS):
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("iperf_port must be an integer from 1 to 65535")
    for name, duration in (("tcp", tcp_duration), ("udp", udp_duration)):
        if isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= 5:
            raise ValueError(f"iperf_{name}_duration must be an integer from 1 to 5")
    for name, rate, limit in (("tcp", tcp_bitrate_mbps, 5), ("udp", udp_bitrate_mbps, 2)):
        if (isinstance(rate, bool) or not isinstance(rate, (int, float))
                or not 0 < rate <= limit or not math.isfinite(rate)):
            raise ValueError(f"iperf_{name}_bitrate_mbps must be greater than 0 and at most {limit}")
    if not isinstance(allowed_hosts, str) or not allowed_hosts.strip():
        raise ValueError("iperf_allowed_hosts must be an explicit comma-separated IPv4 list")
    try:
        allowed = {str(ipaddress.IPv4Address(item.strip())) for item in allowed_hosts.split(",")}
        if host is not None and str(ipaddress.IPv4Address(host)) not in allowed:
            raise ValueError("iperf_host is not explicitly allowed")
    except (ipaddress.AddressValueError, TypeError) as exc:
        raise ValueError("iperf hosts must be literal IPv4 addresses") from exc


@dataclass
class SubtestResult:
    status: str
    error_code: str = ""
    message: str = ""
    exit_code: int | None = None
    details: dict = field(default_factory=dict)


@dataclass
class ThroughputResult:
    tcp: SubtestResult
    udp: SubtestResult

    @property
    def metrics(self):
        return {"tcp_mbps": self.tcp.details.get("receiver_mbps"),
                "udp_mbps": self.udp.details.get("receiver_mbps"),
                "udp_jitter_ms": self.udp.details.get("jitter_ms"),
                "udp_loss_pct": self.udp.details.get("loss_pct")}

    @property
    def status(self):
        statuses = (self.tcp.status, self.udp.status)
        if statuses == ("skipped", "skipped"):
            return "skipped"
        if statuses == ("ok", "ok"):
            return "ok"
        if statuses == ("error", "error"):
            return "error"
        return "partial"

    @property
    def message(self):
        return "; ".join(f"{name}: {result.message or result.status}"
                         for name, result in (("tcp", self.tcp), ("udp", self.udp))
                         if result.status != "ok")[:240]


def _subtest(command, duration, parser, protocol):
    exit_code = None
    try:
        proc = run(command, timeout=duration + 12)
        exit_code = proc.returncode
        if exit_code:
            # Neither stderr nor stdout may be blindly copied into upload/logs.
            error_code = "process_failed"
            try:
                output = json.loads(proc.stdout)
                error = output.get("error", "") if isinstance(output, dict) else ""
            except (ValueError, TypeError):
                error = ""
            if isinstance(error, str) and any(word in error.lower() for word in
                                             ("connect", "refused", "unreachable")):
                error_code = "connection_failed"
            elif isinstance(error, str) and "busy" in error.lower():
                error_code = "server_busy"
            return SubtestResult("error", error_code,
                                 f"iperf3 {protocol} {error_code} (exit {exit_code})", exit_code)
        details = parser(proc.stdout)
        required = ("receiver_mbps",) if protocol == "tcp" else ("receiver_mbps", "jitter_ms", "loss_pct")
        missing = [key for key in required if details.get(key) is None]
        return SubtestResult("partial" if missing else "ok", "missing_fields" if missing else "",
                             "missing " + ", ".join(missing) if missing else "", exit_code, details)
    except subprocess.TimeoutExpired:
        return SubtestResult("error", "timeout", f"iperf3 {protocol} timed out after {duration + 12}s")
    except FileNotFoundError:
        return SubtestResult("error", "not_installed", "iperf3 executable unavailable")
    except json.JSONDecodeError:
        return SubtestResult("error", "invalid_json", "iperf3 returned invalid JSON", exit_code)
    except ValueError as exc:
        return SubtestResult("error", "invalid_result", str(exc)[:160], exit_code)
    except OSError:
        return SubtestResult("error", "execution_failed", f"iperf3 {protocol} execution failed", exit_code)


def collect_result(host, port=5201, *, tcp_duration=3, tcp_bitrate_mbps=5,
                   udp_duration=3, udp_bitrate_mbps=2, allowed_hosts=ALLOWED_HOSTS):
    validate_settings(host, port, tcp_duration, tcp_bitrate_mbps,
                      udp_duration, udp_bitrate_mbps, allowed_hosts)
    if host is None:
        return ThroughputResult(SubtestResult("skipped", message="host not configured"),
                                SubtestResult("skipped", message="host not configured"))
    base = ["iperf3", "-4", "-c", str(host), "-p", str(port), "-P", "1", "-J",
            "--connect-timeout", "2000"]
    tcp_command = base + ["-t", str(tcp_duration), "-b", f"{tcp_bitrate_mbps:g}M"]
    udp_command = base + ["-u", "-t", str(udp_duration), "-b", f"{udp_bitrate_mbps:g}M"]
    tcp = _subtest(tcp_command, tcp_duration, parse_iperf3_tcp_result, "tcp")
    udp = _subtest(udp_command, udp_duration, parse_iperf3_udp_result, "udp")
    return ThroughputResult(tcp, udp)


def collect(host, port=5201, **settings):
    """Backward-compatible four-field projection; detailed result stays internal."""
    return collect_result(host, port, **settings).metrics
