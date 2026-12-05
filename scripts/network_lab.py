#!/usr/bin/env python3
"""Bounded, local-only TCP/UDP experiments in disposable Linux namespaces."""
import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from netdoctor.collectors import throughput

CLIENT = "nd-client"
SERVER = "nd-server"
CLIENT_IP = "198.18.0.1"
SERVER_IP = "198.18.0.2"
CONDITIONS = ("NORMAL", "DELAY", "JITTER", "JITTER_HIGH", "LOSS", "BANDWIDTH_LIMIT")
DEADLINE_SECONDS = 90


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def command(args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, timeout=10,
                          check=True, **kwargs).stdout


def semantic_qdiscs(entries):
    """Compare settings and hierarchy independently of counters and refcounts."""
    keys = ("kind", "handle", "root", "parent", "options")
    return sorted(({key: entry[key] for key in keys if key in entry} for entry in entries),
                  key=lambda entry: entry.get("handle", ""))


def validate_interface(name, info):
    if name != CLIENT or len(info) != 1 or info[0].get("ifname") != CLIENT:
        raise ValueError("Only the lab-created nd-client interface is supported")
    if info[0].get("linkinfo", {}).get("info_kind") != "veth":
        raise ValueError("The lab interface must be a veth endpoint")


def validate_baseline(state):
    expected = [{"kind": "noqueue", "handle": "0:", "root": True, "options": {}}]
    if (semantic_qdiscs(state["qdiscs"]) != expected or state["classes"]
            or any(state[key] for key in ("filters", "ingress_filters", "egress_filters"))):
        raise ValueError("Unsupported lab baseline; preserving the existing qdisc configuration")


def shaping_commands(condition, rate, delay):
    base = ["tc", "qdisc", "add", "dev", CLIENT]
    if condition == "NORMAL":
        return []
    if condition == "BANDWIDTH_LIMIT":
        return [base + ["root", "handle", "1:", "tbf", "rate", f"{rate:g}mbit",
                        "burst", "16kb", "latency", "100ms"],
                base + ["parent", "1:1", "handle", "10:", "netem", "limit", "100",
                        "delay", f"{delay}ms"]]
    options = {"DELAY": ["delay", "100ms"], "JITTER": ["delay", "50ms", "20ms"],
               "JITTER_HIGH": ["delay", "100ms", "50ms"],
               "LOSS": ["loss", "5%"]}
    return [base + ["root", "handle", "10:", "netem", "limit", "1000", *options[condition]]]


class NetworkLab:
    def __init__(self, output):
        self.output = Path(output)
        self.baseline = None
        self.owned_root = None
        self.peer_created = False
        self.namespace_created = False
        self.listener = None
        self.listener_files = []
        self.listener_info = None
        self.events = []
        self.cleanup_events = []

    def save(self, name, value):
        with (self.output / name).open("x") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")

    def snapshot(self):
        return {"qdiscs": json.loads(command(["tc", "-j", "-d", "qdisc", "show", "dev", CLIENT])),
                "statistics": json.loads(command(["tc", "-j", "-s", "qdisc", "show", "dev", CLIENT])),
                "classes": json.loads(command(["tc", "-j", "-d", "class", "show", "dev", CLIENT])),
                "filters": json.loads(command(["tc", "-j", "filter", "show", "dev", CLIENT])),
                "ingress_filters": json.loads(command(["tc", "-j", "filter", "show", "dev", CLIENT, "ingress"])),
                "egress_filters": json.loads(command(["tc", "-j", "filter", "show", "dev", CLIENT, "egress"]))}

    def create(self):
        command(["ip", "netns", "add", SERVER])
        self.namespace_created = True
        command(["ip", "link", "add", CLIENT, "type", "veth", "peer", "name", SERVER])
        self.peer_created = True
        command(["ip", "link", "set", SERVER, "netns", SERVER])
        command(["ip", "address", "add", CLIENT_IP + "/30", "dev", CLIENT])
        command(["ip", "link", "set", CLIENT, "up"])
        command(["ip", "link", "set", "lo", "up"])
        command(["ip", "-n", SERVER, "address", "add", SERVER_IP + "/30", "dev", SERVER])
        command(["ip", "-n", SERVER, "link", "set", SERVER, "up"])
        command(["ip", "-n", SERVER, "link", "set", "lo", "up"])
        validate_interface(CLIENT, json.loads(command(["ip", "-j", "-d", "link", "show", "dev", CLIENT])))
        route = json.loads(command(["ip", "-j", "route", "get", SERVER_IP]))[0]
        if route.get("dev") != CLIENT or route.get("prefsrc") != CLIENT_IP:
            raise RuntimeError("Unexpected route inside the lab")
        self.baseline = self.snapshot()
        self.save("qdisc-before.json", self.baseline)
        validate_baseline(self.baseline)

    def apply(self, condition, rate=1, delay=0):
        validate_baseline(self.snapshot())
        commands = shaping_commands(condition, rate, delay)
        self.save("shaping-commands.json", commands)
        if commands:
            # Mark intent before mutation so an interrupted add is also inspected.
            self.owned_root = ("tbf", "1:") if condition == "BANDWIDTH_LIMIT" else ("netem", "10:")
        for args in commands:
            command(args)
        self.save("qdisc-applied.json", self.snapshot())

    def restore(self):
        if self.baseline is None:
            return
        current = self.snapshot()
        roots = [entry for entry in current["qdiscs"] if entry.get("root")]
        if self.owned_root and semantic_qdiscs(current["qdiscs"]) != semantic_qdiscs(self.baseline["qdiscs"]):
            if len(roots) != 1 or (roots[0].get("kind"), roots[0].get("handle")) != self.owned_root:
                raise RuntimeError("Foreign qdisc found; refusing to delete it")
            allowed = {self.owned_root, ("netem", "10:")}
            if any((entry.get("kind"), entry.get("handle")) not in allowed for entry in current["qdiscs"]):
                raise RuntimeError("Unknown child qdisc found; refusing to delete it")
            children = [entry for entry in current["qdiscs"] if not entry.get("root")]
            if children and (self.owned_root != ("tbf", "1:")
                             or any(entry.get("parent") != "1:1" for entry in children)):
                raise RuntimeError("Unexpected qdisc parent found; refusing to delete it")
            if any(current[key] for key in ("filters", "ingress_filters", "egress_filters")):
                raise RuntimeError("Unexpected filters found; refusing to delete them")
            command(["tc", "qdisc", "del", "dev", CLIENT, "root"])
        restored = self.snapshot()
        if (semantic_qdiscs(restored["qdiscs"]) != semantic_qdiscs(self.baseline["qdiscs"])
                or any(restored[key] != self.baseline[key] for key in
                       ("filters", "ingress_filters", "egress_filters", "classes"))):
            raise RuntimeError("Lab qdisc restoration did not match its baseline")
        self.save("qdisc-restored.json", restored)

    def start_listener(self, protocol):
        if self.listener is not None:
            raise RuntimeError("Previous listener has not been finalized")
        args = ["ip", "netns", "exec", SERVER, "iperf3", "-s", "-1", "-B", SERVER_IP,
                "-p", "5201", "--forceflush", "--server-bitrate-limit", "10M",
                "--server-max-duration", "10"]
        self.listener_info = {"protocol": protocol, "command": args, "started_at": timestamp()}
        for suffix in ("stdout", "stderr"):
            self.listener_files.append((self.output / f"{protocol}-listener.{suffix}.txt").open("x"))
        self.listener = subprocess.Popen(args, stdout=self.listener_files[0], stderr=self.listener_files[1])
        self.listener_info["pid"] = self.listener.pid
        self.save(f"{protocol}-listener-start.json", self.listener_info)
        # Inspect LISTEN inside the server namespace without opening an iperf control session.
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.listener.poll() is not None:
                raise RuntimeError("Lab iperf3 listener exited before readiness")
            sockets = command(["ip", "netns", "exec", SERVER, "ss", "-H", "-ltn", "sport = :5201"])
            if sockets.strip():
                self.events.append({"event": "listener_ready", "protocol": protocol,
                                    "at": timestamp(), "sockets": sockets})
                return
            time.sleep(0.02)  # Bounded polling of observed socket readiness, not a session delay.
        raise RuntimeError("Lab iperf3 listener readiness deadline exceeded")

    def finish_listener(self, abort=False):
        if self.listener_info is None:
            return
        info = self.listener_info
        try:
            if self.listener is not None:
                if abort and self.listener.poll() is None:
                    self.listener.terminate()
                    info["termination_requested_at"] = timestamp()
                try:
                    code = self.listener.wait(timeout=2 if abort else 5)
                except subprocess.TimeoutExpired:
                    info["termination_reason"] = "listener_exit_deadline"
                    self.listener.kill()
                    code = self.listener.wait(timeout=2)
                info.update(exit_code=code, finished_at=timestamp(), aborted=abort)
                self.events.append({"event": "listener_finished", "protocol": info["protocol"],
                                    "at": info["finished_at"], "exit_code": code})
        finally:
            info.setdefault("finished_at", timestamp())
            for stream in self.listener_files:
                stream.close()
            self.listener_files = []
            self.save(f"{info['protocol']}-listener.json", info)
            self.listener_info = None
            self.listener = None
        if not abort and (info.get("exit_code") != 0 or info.get("termination_reason")):
            raise RuntimeError("Lab listener did not finish its one-off session successfully")

    def run_client(self, args, timeout):
        protocol = "udp" if "-u" in args else "tcp"
        info = {"command": args, "started_at": timestamp(), "timeout_seconds": timeout}
        started = time.monotonic()
        stdout = stderr = ""
        try:
            proc = throughput.run(args, timeout=timeout)
            stdout, stderr = proc.stdout, proc.stderr
            info["exit_code"] = proc.returncode
            return proc
        except subprocess.TimeoutExpired as exc:
            stdout, stderr = exc.stdout or "", exc.stderr or ""
            info.update(exit_code=None, error="TimeoutExpired")
            raise
        except Exception as exc:
            info.update(exit_code=None, error=type(exc).__name__, error_message=str(exc))
            raise
        finally:
            stdout = stdout.decode(errors="replace") if isinstance(stdout, bytes) else stdout
            stderr = stderr.decode(errors="replace") if isinstance(stderr, bytes) else stderr
            info.update(finished_at=timestamp(), elapsed_seconds=time.monotonic() - started)
            try:
                decoded = json.loads(stdout)
                info["json_error"] = decoded.get("error") if isinstance(decoded, dict) else None
            except ValueError:
                info["json_error"] = None
            for suffix, value in (("json", stdout), ("stderr.txt", stderr)):
                with (self.output / f"{protocol}.{suffix}").open("x") as stream:
                    stream.write(value)
            self.save(f"{protocol}-run.json", info)
            self.events.append({"event": "client_finished", "protocol": protocol,
                                "started_at": info["started_at"], "at": info["finished_at"]})

    def measure(self, duration=3):
        # Explicit bounded duration; both lab and Agent respect the server's ten-second limit.
        if isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= 10:
            raise ValueError("Lab duration must be an integer from 1 to 10 seconds")
        throughput.validate_settings(SERVER_IP, allowed_hosts=SERVER_IP)
        results = {name: throughput.SubtestResult("skipped", message="not started", settings={
            "target_mbps": rate, "requested_duration_s": duration, "streams": 1})
                   for name, rate in (("tcp", 5), ("udp", 2))}
        try:
            for protocol, rate, parser in (("tcp", 5, throughput.parse_iperf3_tcp_result),
                                           ("udp", 2, throughput.parse_iperf3_udp_result)):
                self.start_listener(protocol)
                args = ["iperf3", "-4", "-c", SERVER_IP, "-p", "5201", "-P", "1", "-J",
                        "--connect-timeout", "2000", "-t", str(duration), "-b", f"{rate}M"]
                if protocol == "udp":
                    args.append("-u")
                result = throughput._subtest(args, duration, parser, protocol, runner=self.run_client)
                result.settings = results[protocol].settings
                results[protocol] = result
                self.save(f"qdisc-after-{protocol}.json", self.snapshot())
                self.finish_listener(abort=result.contract_status != "ok")
                if result.contract_status != "ok":
                    raise RuntimeError(f"Lab {protocol} failed: {result.message}")
        finally:
            self.save("throughput.json", throughput.ThroughputResult(**results).measurement_metrics)

    def close(self):
        errors = []
        if self.listener_info is not None:
            try:
                self.finish_listener(abort=True)
                self.cleanup_events.append({"action": "listener_finalized", "at": timestamp()})
            except Exception as exc:
                errors.append(str(exc))
        try:
            self.restore()
            self.cleanup_events.append({"action": "qdisc_restored", "at": timestamp()})
        except Exception as exc:
            errors.append(str(exc))
        finally:
            # Deletion is limited to resources created by this worker.
            for created, args in ((self.peer_created, ["ip", "link", "del", CLIENT]),
                                  (self.namespace_created, ["ip", "netns", "del", SERVER])):
                if created:
                    try:
                        command(args)
                        self.cleanup_events.append({"action": args, "at": timestamp(), "success": True})
                    except Exception as exc:
                        errors.append(str(exc))
                        self.cleanup_events.append({"action": args, "at": timestamp(),
                                                    "success": False, "error": str(exc)})
            self.save("cleanup.json", {"events": self.cleanup_events, "errors": errors})
            self.save("timeline.json", self.events)
        if errors:
            raise RuntimeError("; ".join(errors))


def acquire_lock(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        os.close(fd)
        raise
    os.set_inheritable(fd, True)
    return fd


def require_isolation(host_namespace):
    if os.getpid() != 1 or os.readlink("/proc/self/ns/net") == host_namespace:
        raise RuntimeError("The worker requires a private PID and network namespace")
    names = {entry["ifname"] for entry in json.loads(command(["ip", "-j", "link", "show"]))}
    if names != {"lo"}:
        raise RuntimeError("Unexpected interfaces in the new lab namespace")


def worker(args):
    require_isolation(args.host_namespace)
    command(["mount", "-t", "tmpfs", "-o", "mode=755", "tmpfs", "/run"])
    command(["mount", "-t", "sysfs", "sysfs", "/sys"])
    lab = NetworkLab(args.output)
    outcome = {"condition": args.condition, "started_at": datetime.now(timezone.utc).isoformat(),
               "scope": "isolated_veth", "physical_ethernet_measurement": False}

    def interrupted(signum, _frame):
        raise RuntimeError(f"Lab interrupted by signal {signum}")

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    signal.signal(signal.SIGALRM, interrupted)
    signal.alarm(DEADLINE_SECONDS - 5)
    try:
        lab.create()
        lab.apply(args.condition, args.bandwidth_mbps, args.bandwidth_delay_ms)
        if args.verify_only:
            command(["ping", "-n", "-c", "3", "-W", "2", SERVER_IP])
        else:
            lab.measure(args.duration_seconds)
        outcome["success"] = True
    except Exception as exc:
        outcome.update(success=False, error=str(exc))
    finally:
        try:
            lab.close()
            remaining = {entry["ifname"] for entry in json.loads(command(["ip", "-j", "link", "show"]))}
            if remaining != {"lo"} or command(["ip", "netns", "list"]).strip():
                raise RuntimeError("Lab resources remain after cleanup")
            outcome["cleanup_verified"] = True
        except Exception as exc:
            outcome.update(success=False, cleanup_verified=False, cleanup_error=str(exc))
        outcome["finished_at"] = datetime.now(timezone.utc).isoformat()
        lab.save("result.json", outcome)
        print(json.dumps(outcome), flush=True)
    return 0 if outcome["success"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("condition", choices=CONDITIONS)
    parser.add_argument("--output", type=Path, required=True, help="new private result directory")
    parser.add_argument("--bandwidth-mbps", type=float, default=1)
    parser.add_argument("--bandwidth-delay-ms", type=int, default=0)
    parser.add_argument("--duration-seconds", type=int, default=3,
                        help="explicit lab-only duration, at most 10 seconds per protocol")
    parser.add_argument("--verify-only", action="store_true", help="three isolated pings without iperf3")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--host-namespace", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not math.isfinite(args.bandwidth_mbps) or not 0.1 <= args.bandwidth_mbps <= 5:
        parser.error("bandwidth must be between 0.1 and 5 Mbps")
    if not 0 <= args.bandwidth_delay_ms <= 100:
        parser.error("bandwidth delay must be between 0 and 100 ms")
    if not 1 <= args.duration_seconds <= 10:
        parser.error("lab duration must be between 1 and 10 seconds")
    if os.geteuid() != 0:
        parser.error("run via sudo for disposable namespace creation")
    os.umask(0o077)
    if args.worker:
        return worker(args)
    for binary in ("unshare", "timeout", "ip", "tc", "mount", "iperf3", "ping", "ss"):
        if not shutil.which(binary):
            parser.error(f"{binary} is unavailable")
    try:
        lock = acquire_lock("/run/lock/netdoctor-network-lab.lock")
    except BlockingIOError:
        parser.error("another isolated experiment is already running")
    args.output = args.output.resolve()
    args.output.mkdir(mode=0o700, parents=False, exist_ok=False)
    host_namespace = os.readlink("/proc/self/ns/net")
    # Keep the lock across exec. PID namespace teardown also kills orphaned test processes.
    os.set_inheritable(lock, True)
    for key in tuple(os.environ):
        if key.startswith("NETDOCTOR_"):
            del os.environ[key]
    child = [sys.executable, "-B", str(Path(__file__).resolve()), args.condition, "--worker",
             "--host-namespace", host_namespace, "--output", str(args.output),
             "--bandwidth-mbps", str(args.bandwidth_mbps),
             "--bandwidth-delay-ms", str(args.bandwidth_delay_ms),
             "--duration-seconds", str(args.duration_seconds)]
    if args.verify_only:
        child.append("--verify-only")
    os.execv(shutil.which("timeout"), ["timeout", "--signal=TERM", "--kill-after=5", str(DEADLINE_SECONDS),
                                    "unshare", "--net", "--mount", "--pid", "--fork", "--kill-child=KILL",
                                    "--mount-proc", "--propagation", "private", *child])


if __name__ == "__main__":
    raise SystemExit(main())
