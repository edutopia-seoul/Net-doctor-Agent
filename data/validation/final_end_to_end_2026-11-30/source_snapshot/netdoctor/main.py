import argparse
import json
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from netdoctor import __version__
from netdoctor.api import client
from netdoctor.api.upload_guard import upload_one
from netdoctor.collectors import dns, http, interface, ping, tcp, tcp_probe, throughput, traceroute
from netdoctor.collectors import link_layer_payload as link_layer
from netdoctor.config import load
from netdoctor.utils import executable


def agent_id(config):
    path = config["data_dir"] / "agent-id"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return path.read_text().strip()
    value = str(uuid.uuid4())
    try:
        with path.open("x") as file:
            file.write(value + "\n")
        path.chmod(0o600)
        return value
    except FileExistsError:
        return path.read_text().strip()


def registration(config, identity, info):
    return {"agent_id": identity, "hostname": info["hostname"], "os": info["os"],
            "agent_version": __version__,
            "interfaces": [{**{key: item.get(key) for key in ("name", "mac", "ipv4")},
                            "link_speed_mbps": round(item["link_speed_mbps"])
                            if item.get("link_speed_mbps") is not None else None}
                           for item in info["interfaces"]],
            "capabilities": [name for name in
                             ("ping", "traceroute", "dns", "http", "tshark", "iperf3", "ethtool")
                             if executable({"dns": "dig", "http": "curl"}.get(name, name))]}


def empty_metrics():
    ping_fields = dict.fromkeys(("min_rtt_ms", "avg_rtt_ms", "max_rtt_ms", "packet_loss_pct", "jitter_ms"))
    return {"link_layer": None, "gateway_ping": ping_fields.copy(), "internet_ping": ping_fields.copy(),
            "dns": {"system_ms": None, "cloudflare_ms": None, "google_ms": None,
                    "resolved_ip": None, "query_success": {}, "resolver_results": {}},
            "traceroute": {"hop_count": None, "latency_jump_hop": None,
                           "latency_jump_ms": None, "hops": []},
            "http": dict.fromkeys(("dns_ms", "connect_ms", "tls_ms", "ttfb_ms", "total_ms", "status_code")),
            "tcp": dict.fromkeys(("captured_packets", "retransmissions", "retransmission_pct",
                                  "duplicate_ack", "rst", "zero_window")),
            "throughput": throughput.EMPTY.copy()}


def diagnose(config, identity, info=None, output=True, *, diagnostics=None):
    measurement = {
        "schema_version": "1.0", "agent_id": identity,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target_profile": {key: config[key] for key in
                           ("internet_host", "dns_domain", "http_url", "iperf_host")},
        "network": {"default_interface": None, "local_ip": None, "gateway": None, "dns_servers": []},
        "metrics": empty_metrics(), "collector_status": []}
    measurement["target_profile"]["iperf_port"] = config["iperf_port"]

    def attempt(name, callback, field=None, skipped=False):
        try:
            if skipped:
                if name == "iperf3":
                    measurement["metrics"][field] = throughput.skipped_result().measurement_metrics
                measurement["collector_status"].append({"name": name, "status": "skipped", "message": "not configured"})
                return
            value = callback()
            if name == "tcp_controlled_probe":
                measurement["metrics"]["tcp"]["controlled_probe"] = value
                message = "" if value["status"] == "ok" else "controlled probe incomplete; see local diagnostics"
                measurement["collector_status"].append(
                    {"name": name, "status": value["status"], "message": message})
                if output:
                    print(f"{name}: {value['status'].upper()}", flush=True)
                return value
            if name == "iperf3":
                measurement["metrics"][field] = value.measurement_metrics
                measurement["collector_status"].append(
                    {"name": name, "status": value.measurement_status, "message": value.message})
                if output:
                    detail = f" ({value.message})" if value.message else ""
                    print(f"{name}: {value.measurement_status.upper()}{detail}", flush=True)
                return value
            if field:
                measurement["metrics"][field] = value
            partial = name == "dns" and not all(value.get("query_success", {}).values())
            failed = partial and not any(value.get("query_success", {}).values())
            status = "error" if failed else "partial" if partial else "ok"
            measurement["collector_status"].append({"name": name, "status": status,
                                                    "message": "all resolver queries failed" if failed else
                                                    "some resolver queries failed" if partial else ""})
            if output:
                print(f"{name}: {status.upper()}", flush=True)
            return value
        except subprocess.TimeoutExpired:
            message = "collector process timed out"
            measurement["collector_status"].append({"name": name, "status": "error", "message": message})
            if output:
                print(f"{name}: ERROR ({message})", flush=True)
            return None
        except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
            message = str(exc)[:240]
            measurement["collector_status"].append({"name": name, "status": "error", "message": message})
            if output:
                print(f"{name}: ERROR ({message})", flush=True)
            return None

    info = info or attempt("interface", lambda: interface.collect(config))
    if info:
        measurement["network"] = info["network"]
        if not any(s["name"] == "interface" for s in measurement["collector_status"]):
            measurement["collector_status"].append({"name": "interface", "status": "ok", "message": ""})
    link_options = {"diagnostics": diagnostics.setdefault("link_layer", {})} if diagnostics is not None else {}
    link_window = link_layer.begin(measurement["network"], **link_options)
    gateway = measurement["network"]["gateway"]
    attempt("gateway_ping", lambda: ping.collect(gateway, config["ping_count"]), "gateway_ping",
            skipped=not bool(gateway))
    attempt("internet_ping", lambda: ping.collect(config["internet_host"], config["ping_count"]), "internet_ping")
    dns_options = {"diagnostics": diagnostics.setdefault("dns", {})} if diagnostics is not None else {}
    attempt("dns", lambda: dns.collect(config["dns_domain"], **dns_options), "dns")
    attempt("traceroute", lambda: traceroute.collect(config["internet_host"], config["traceroute_max_hops"]), "traceroute")
    attempt("http", lambda: http.collect(config["http_url"], config["timeout_seconds"]), "http")
    attempt("tshark", lambda: tcp.collect(measurement["network"]["default_interface"],
                                          config["http_url"], config["tshark_duration_seconds"]), "tcp")
    measurement["metrics"]["tcp"]["controlled_probe"] = tcp_probe.empty(
        "error" if config.get("tcp_probe_enabled", False) else "skipped")
    probe_options = {"diagnostics": diagnostics.setdefault("tcp_controlled_probe", {})} if diagnostics is not None else {}
    attempt("tcp_controlled_probe", lambda: tcp_probe.collect(
        measurement["network"]["default_interface"], config.get("server_url", "") + "/health", **probe_options),
        skipped=not config.get("tcp_probe_enabled", False))
    attempt("iperf3", lambda: throughput.collect_result(
        config["iperf_host"], config["iperf_port"],
        tcp_duration=config.get("iperf_tcp_duration", 3),
        tcp_bitrate_mbps=config.get("iperf_tcp_bitrate_mbps", 5),
        udp_duration=config.get("iperf_udp_duration", 3),
        udp_bitrate_mbps=config.get("iperf_udp_bitrate_mbps", 2),
        allowed_hosts=config.get("iperf_allowed_hosts", throughput.ALLOWED_HOSTS)),
        "throughput", skipped=not config.get("iperf_enabled", False) or not config["iperf_host"])
    link_metrics = link_layer.finish(link_window)
    measurement["metrics"]["link_layer"] = link_metrics
    # Group link context next to interface; retain the relative order of existing statuses.
    measurement["collector_status"].insert(1 if measurement["collector_status"][0]["name"] == "interface" else 0,
        {"name": "link_layer", "status": link_metrics["status"],
         "message": link_metrics["counter_invalid_reason"] or
                    ("some link fields unavailable" if link_metrics["status"] == "partial" else "")})
    if output:
        print(f"link_layer: {link_metrics['status'].upper()}", flush=True)
    return measurement


def queue(config, measurement):
    directory = config["data_dir"] / "pending"
    directory.mkdir(parents=True, exist_ok=True)
    name = f'{measurement["timestamp"].replace(":", "-")}-{uuid.uuid4().hex}.json'
    path = directory / name
    with path.open("x") as file:
        json.dump(measurement, file, ensure_ascii=False, indent=2)
        file.write("\n")
    path.chmod(0o600)
    return path


def upload_pending(config):
    directory = config["data_dir"] / "pending"
    if not config["server_url"] or not config["api_key"]:
        return 0, ["NETDOCTOR_SERVER_URL and NETDOCTOR_API_KEY are required"]
    paths = sorted(directory.glob("*.json")) if directory.exists() else []
    if len(paths) > 1:
        return 0, ["Unattended batch replay disabled; preserve and reconcile queued Measurements"]
    sent = 0
    errors = []
    for path in paths:
        try:
            upload_one(config, path)
            sent += 1
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
            errors.append(f"{path.name}: {str(exc)[:180]}")
    return sent, errors


def main(argv=None):
    parser = argparse.ArgumentParser(prog="netdoctor-agent")
    parser.add_argument("command", choices=("info", "diagnose", "upload", "status"))
    parser.add_argument("--config", help="flat YAML config path")
    parser.add_argument("--with-throughput", action="store_true",
                        help="opt in to bounded TCP/UDP tests for this diagnosis only")
    parser.add_argument("--with-tcp-probe", action="store_true",
                        help="opt in to at most 20 sequential SERVER-B health connections")
    args = parser.parse_args(argv)
    if args.with_throughput and args.command != "diagnose":
        parser.error("--with-throughput requires diagnose")
    if args.with_tcp_probe and args.command != "diagnose":
        parser.error("--with-tcp-probe requires diagnose")
    config = load(args.config)
    if args.with_throughput:
        config["iperf_enabled"] = True
    if args.with_tcp_probe:
        config["tcp_probe_enabled"] = True
    identity = agent_id(config)
    if args.command == "status":
        pending = len(list((config["data_dir"] / "pending").glob("*.json")))
        print(json.dumps({"agent_id": identity, "pending": pending,
                          "server_configured": bool(config["server_url"] and config["api_key"])}, indent=2))
        return 0
    if args.command == "upload":
        sent, errors = upload_pending(config)
        print(f"Uploaded: {sent}; pending errors: {len(errors)}")
        for error in errors:
            print(error, file=sys.stderr)
        return 1 if errors else 0
    if args.command == "diagnose" and list((config["data_dir"] / "pending").glob("*.json")):
        print("Diagnosis blocked: pending data needs storage reconciliation; no automatic queue replay", file=sys.stderr)
        return 1
    try:
        info = interface.collect(config)
    except (OSError, ValueError, RuntimeError) as exc:
        info = None
        print(f"Interface discovery failed: {exc}", file=sys.stderr)
    if args.command == "info":
        print(json.dumps({"agent_id": identity, "info": info}, indent=2, ensure_ascii=False))
        return 0 if info else 1
    if info:
        try:
            print(f"Registration HTTP {client.register(config, registration(config, identity, info))}")
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"Registration deferred: {exc}")
    measurement = diagnose(config, identity, info)
    path = queue(config, measurement)
    print(f"Measurement saved: {path}")
    sent, errors = upload_pending(config)
    print(f"Upload: {sent} sent, {len(errors)} pending")
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
