"""Opt-in bounded HTTP connections; count only their owned TCP four-tuples."""
import io
import json
import socket
import subprocess
import threading
import time
from datetime import datetime, timezone

from netdoctor.collectors.tcp import FIELDS
from netdoctor.utils import executable, run

TARGET = "http://192.168.0.3:8000/health"
HOST, PORT = "192.168.0.3", 8000
MAX_CONNECTIONS = 20
MAX_SECONDS = 20
CAPTURE_SECONDS = 16
INTERVAL_SECONDS = 0.5
STAT_FIELDS = ("captured_packets", "retransmissions", "retransmission_pct",
               "duplicate_ack", "rst", "zero_window")


def empty(status="skipped", target=None, requested=None):
    return {"status": status, "target": target, "duration_seconds": None,
            "requested_connections": requested, "successful_connections": None,
            **dict.fromkeys(STAT_FIELDS)}


def flow_filter(local, ports):
    pairs = " or ".join(f"port {port}" for port in ports)
    return f"tcp and host {local} and host {HOST} and port {PORT} and ({pairs})"


def parse_packets(lines, local, ports, *, observed_ports=None):
    """Validate exact four-tuples again independently of the BPF filter."""
    ports = set(ports)
    counts = {key: 0 for key in STAT_FIELDS if key != "retransmission_pct"}
    for line in lines:
        row = line.rstrip("\r\n").split("\t")
        if len(row) != 9:
            continue
        try:
            sport, dport = int(row[2]), int(row[3])
        except ValueError:
            continue
        forward = row[0] == local and row[1] == HOST and sport in ports and dport == PORT
        reverse = row[0] == HOST and row[1] == local and sport == PORT and dport in ports
        if not (forward or reverse):
            continue
        if observed_ports is not None:
            observed_ports.add(sport if forward else dport)
        flags = [value.strip() not in ("", "0", "False") for value in row[4:]]
        counts["captured_packets"] += 1
        counts["retransmissions"] += int(flags[0] or flags[1])
        for key, flag in zip(("duplicate_ack", "rst", "zero_window"), flags[2:]):
            counts[key] += int(flag)
    total = counts["captured_packets"]
    counts["retransmission_pct"] = round(100 * counts["retransmissions"] / total, 3) if total else None
    return counts


class Capture:
    """PCAP passes through an anonymous pipe; only header flags enter Python RAM."""
    def __init__(self, interface, bpf):
        self.commands = [
            [executable("dumpcap"), "-i", interface, "-p", "-a", f"duration:{CAPTURE_SECONDS}",
             "-c", "4096", "-f", bpf, "-w", "-"],
            [executable("tshark"), "-n", "-l", "-r", "-", "-Y", "tcp", "-T", "fields",
             "-E", "separator=\t"]]
        for field in ("ip.src", "ip.dst", "tcp.srcport", "tcp.dstport", *FIELDS):
            self.commands[1].extend(["-e", field])
        self.capture = self.parser = None
        self.ready = threading.Event()
        self.lines = []
        self.errors = {"dumpcap": [], "tshark": []}
        self.threads = []

    def _drain(self, stream, name):
        try:
            for line in stream:
                if name == "fields":
                    if len(self.lines) < 4096:
                        self.lines.append(line)
                else:
                    if sum(map(len, self.errors[name])) < 8192:
                        self.errors[name].append(line)
                    if name == "dumpcap" and "File: -" in line:
                        self.ready.set()
        finally:
            stream.close()

    def start(self, deadline):
        if not all(args[0] for args in self.commands):
            raise FileNotFoundError("dumpcap and tshark are required for the controlled probe")
        self.capture = subprocess.Popen(self.commands[0], stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.parser = subprocess.Popen(self.commands[1], stdin=self.capture.stdout,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, bufsize=1)
        self.capture.stdout.close()
        streams = ((io.TextIOWrapper(self.capture.stderr, errors="replace"), "dumpcap"),
                   (self.parser.stdout, "fields"), (self.parser.stderr, "tshark"))
        for stream, name in streams:
            thread = threading.Thread(target=self._drain, args=(stream, name), daemon=True)
            thread.start()
            self.threads.append(thread)
        ready_deadline = min(deadline - 2, time.monotonic() + 2)
        while not self.ready.is_set():
            if self.capture.poll() is not None or self.parser.poll() is not None:
                raise RuntimeError("controlled capture exited before readiness")
            remaining = ready_deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("controlled capture readiness timed out")
            self.ready.wait(min(0.02, remaining))

    def finish(self, deadline):
        self.capture.wait(timeout=max(0.01, deadline - time.monotonic() - 0.5))
        self.parser.wait(timeout=max(0.01, deadline - time.monotonic() - 0.25))
        for thread in self.threads:
            thread.join(timeout=max(0, deadline - time.monotonic() - 0.1))
        if self.capture.returncode or self.parser.returncode or any(t.is_alive() for t in self.threads):
            raise RuntimeError("controlled TCP capture or field decoding failed")
        if len(self.lines) >= 4096:
            raise RuntimeError("controlled capture reached its packet limit")

    def close(self):
        for proc in (self.capture, self.parser):
            if proc is not None and proc.poll() is None:
                proc.kill()
        for proc in (self.capture, self.parser):
            if proc is not None:
                proc.wait(timeout=0.5)
        for thread in self.threads:
            thread.join(timeout=0.1)
        for proc in (self.capture, self.parser):
            if proc is not None:
                for stream in (proc.stdout, proc.stderr):
                    if stream is not None and not stream.closed:
                        stream.close()


def request_health(sock, deadline):
    """Consume a small response without persisting HTTP headers or body."""
    def remaining():
        value = deadline - time.monotonic()
        if value <= 0:
            raise TimeoutError("controlled request deadline exceeded")
        return min(1, value)
    sock.settimeout(remaining())
    sock.connect((HOST, PORT))
    sock.settimeout(remaining())
    sock.sendall(b"GET /health HTTP/1.1\r\nHost: 192.168.0.3:8000\r\nConnection: close\r\n\r\n")
    response = bytearray()
    while True:
        sock.settimeout(remaining())
        data = sock.recv(4096)
        if not data:
            break
        response.extend(data)
        if len(response) > 16384:
            raise RuntimeError("controlled health response exceeded 16 KiB")
    first = response.split(b"\r\n", 1)[0].split()
    return b"\r\n\r\n" in response and len(first) >= 2 and first[1] == b"200"


def collect(interface, target=TARGET, *, requested_connections=20, diagnostics=None):
    if target != TARGET:
        raise ValueError("controlled probe permits only SERVER-B /health")
    if (isinstance(requested_connections, bool) or not isinstance(requested_connections, int)
            or not 1 <= requested_connections <= MAX_CONNECTIONS):
        raise ValueError("controlled probe requires 1..20 connections")
    started = time.monotonic()
    deadline = started + MAX_SECONDS
    result = empty("error", target, requested_connections)
    evidence = diagnostics if diagnostics is not None else {}
    evidence.update(attempted_connections=0, connection_errors=[], capture_seconds=CAPTURE_SECONDS,
                    started_at=datetime.now(timezone.utc).isoformat())
    sockets = []
    capture = None
    try:
        route = json.loads(run(["ip", "-j", "route", "get", HOST], timeout=2).stdout)[0]
        local = route.get("prefsrc") or route.get("src")
        if not local or not interface or route.get("dev") != interface:
            raise ValueError("controlled probe route does not match the measurement interface")
        for _ in range(requested_connections):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sockets.append(sock)
            sock.bind((local, 0))
        ports = [sock.getsockname()[1] for sock in sockets]
        if len(set(ports)) != len(ports) or PORT in ports:
            raise RuntimeError("controlled probe requires distinct reserved local ports")
        bpf = flow_filter(local, ports)
        evidence.update(local_ip=local, local_ports=ports, interface=interface, capture_filter=bpf)
        capture = Capture(interface, bpf)
        evidence["capture_commands"] = capture.commands
        capture.start(deadline)
        evidence["capture_ready_at"] = datetime.now(timezone.utc).isoformat()
        result["successful_connections"] = 0
        traffic_deadline = min(deadline - 3, time.monotonic() + CAPTURE_SECONDS - 1)
        next_start = time.monotonic()
        evidence["request_start_offsets_seconds"] = []
        for index, sock in enumerate(sockets):
            wait = max(0, next_start - time.monotonic())
            if time.monotonic() + wait >= traffic_deadline or capture.capture.poll() is not None:
                break
            if wait:
                time.sleep(wait)
            request_start = time.monotonic()
            next_start = request_start + INTERVAL_SECONDS
            evidence["request_start_offsets_seconds"].append(request_start - started)
            evidence["attempted_connections"] += 1
            try:
                if request_health(sock, min(traffic_deadline, request_start + 2)):
                    result["successful_connections"] += 1
                else:
                    evidence["connection_errors"].append({"index": index + 1, "error": "HTTP status not 200"})
            except (OSError, RuntimeError, TimeoutError) as exc:
                evidence["connection_errors"].append({"index": index + 1, "error": type(exc).__name__,
                                                      "message": str(exc)})
            finally:
                sock.close()
        capture.finish(deadline - 2)  # Reserve time for killing/reaping capture processes on failure.
        observed = set()
        result.update(parse_packets(capture.lines, local, ports, observed_ports=observed))
        evidence["captured_flow_ports"] = sorted(observed)
        result["status"] = ("ok" if result["successful_connections"] == requested_connections
                            and result["captured_packets"] >= 100 else
                            "partial" if result["successful_connections"] else "error")
    except (OSError, ValueError, RuntimeError, TimeoutError, subprocess.TimeoutExpired) as exc:
        evidence["error"] = {"type": type(exc).__name__, "message": str(exc)}
        if result["successful_connections"]:
            result["status"] = "partial"
    finally:
        for sock in sockets:
            sock.close()
        if capture is not None:
            try:
                capture.close()
            except (OSError, subprocess.TimeoutExpired) as exc:
                evidence["cleanup_error"] = str(exc)
                result["status"] = "error"
            evidence["capture_errors"] = capture.errors
        result["duration_seconds"] = max(time.monotonic() - started, 0.000001)
        evidence["finished_at"] = datetime.now(timezone.utc).isoformat()
    return result
