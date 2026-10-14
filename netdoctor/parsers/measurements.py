import json
import math
import re
import statistics


def parse_ping(text):
    rtts = [float(x) for x in re.findall(r"time[=<]([\d.]+)\s*ms", text)]
    loss = re.search(r"([\d.]+)%\s*packet loss", text)
    if not loss:
        raise ValueError("ping summary missing")
    return {
        "min_rtt_ms": min(rtts) if rtts else None,
        "avg_rtt_ms": round(statistics.mean(rtts), 3) if rtts else None,
        "max_rtt_ms": max(rtts) if rtts else None,
        "packet_loss_pct": float(loss.group(1)),
        "jitter_ms": round(statistics.mean(abs(b-a) for a, b in zip(rtts, rtts[1:])), 3)
        if len(rtts) >= 2 else None,
    }


def parse_dig(text):
    time = re.search(r"Query time:\s*(\d+)\s*msec", text)
    ips = re.findall(r"^\S+\s+\d+\s+IN\s+A\s+(\d+\.\d+\.\d+\.\d+)\s*$", text, re.M)
    return {"ms": int(time.group(1)) if time else None, "resolved_ip": ips[0] if ips else None,
            "success": bool(ips)}


def parse_traceroute(text, jump_threshold_ms=30):
    hops = []
    previous = None
    jump_hop = jump_ms = None
    for line in text.splitlines():
        match = re.match(r"^\s*(\d+)\s+(.*)$", line)
        if not match:
            continue
        number, rest = int(match.group(1)), match.group(2)
        address = re.search(r"(?:\d{1,3}\.){3}\d{1,3}", rest)
        times = [float(v) for v in re.findall(r"([\d.]+)\s*ms", rest)]
        avg = round(statistics.mean(times), 3) if times else None
        hops.append({"hop": number, "address": address.group(0) if address else None,
                     "avg_rtt_ms": avg, "timeout": not bool(times)})
        if avg is not None:
            if previous is not None and jump_hop is None and avg - previous >= jump_threshold_ms:
                jump_hop, jump_ms = number, round(avg - previous, 3)
            previous = avg
    if not hops:
        raise ValueError("traceroute hops missing")
    return {"hop_count": len(hops), "latency_jump_hop": jump_hop,
            "latency_jump_ms": jump_ms, "hops": hops}


def parse_curl(text):
    data = json.loads(text)
    def milliseconds(key):
        value = data.get(key)
        return round(float(value) * 1000, 3) if value is not None else None
    connect, appconnect, pretransfer = (milliseconds(k) for k in
        ("time_connect", "time_appconnect", "time_pretransfer"))
    return {"dns_ms": milliseconds("time_namelookup"), "connect_ms": connect,
            "tls_ms": round(appconnect - connect, 3) if appconnect and connect is not None else None,
            "ttfb_ms": milliseconds("time_starttransfer"), "total_ms": milliseconds("time_total"),
            "status_code": int(data.get("response_code") or 0) or None}


def parse_tshark(text):
    rows = [line.split("\t") for line in text.splitlines() if line.strip()]
    total = len(rows)
    def count(index):
        return sum(len(row) > index and row[index].strip() not in ("", "0", "False") for row in rows)
    retrans = sum(any(len(row) > i and row[i].strip() for i in (0, 1)) for row in rows)
    return {"captured_packets": total, "retransmissions": retrans,
            "retransmission_pct": round(100 * retrans / total, 3) if total else None,
            "duplicate_ack": count(2), "rst": count(3), "zero_window": count(4)}


def _iperf_end(text):
    def reject_constant(_value):
        raise ValueError("non-finite iperf3 JSON number")
    data = json.loads(text, parse_constant=reject_constant)
    if not isinstance(data, dict):
        raise ValueError("iperf3 result must be an object")
    if data.get("error"):
        # Do not put arbitrary raw tool output in logs or Measurement JSON.
        raise ValueError("iperf3 reported an error")
    end = data.get("end")
    if not isinstance(end, dict):
        raise ValueError("iperf3 end summary missing")
    return end


def _iperf_summary(end, key, sender=None):
    summary = end.get(key)
    if not isinstance(summary, dict):
        raise ValueError(f"iperf3 {key} missing")
    if "sender" in summary:
        if not isinstance(summary["sender"], bool):
            raise ValueError(f"invalid iperf3 {key} sender flag")
        if sender is not None and summary["sender"] is not sender:
            raise ValueError(f"iperf3 {key} role mismatch")
    return summary


def _iperf_number(summary, key, required=False, integer=False, maximum=None):
    value = summary.get(key)
    if value is None:
        if required:
            raise ValueError(f"iperf3 {key} missing")
        return None
    try:
        finite = isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:
        finite = False
    if (isinstance(value, bool) or not finite or value < 0
            or (integer and not isinstance(value, int))
            or (maximum is not None and value > maximum)):
        raise ValueError(f"invalid iperf3 {key}")
    if key in ("seconds", "duration") and value == 0:
        raise ValueError(f"invalid iperf3 {key}")
    return value


def _iperf_mbps(summary, required=False):
    bits = _iperf_number(summary, "bits_per_second", required=required)
    return bits / 1_000_000 if bits is not None else None


def _iperf_metadata(text):
    """Optional settings are taken from Client JSON, never guessed as measurements."""
    start = json.loads(text).get("start", {})
    if not isinstance(start, dict):
        raise ValueError("invalid iperf3 start")
    test = start.get("test_start", {})
    if not isinstance(test, dict):
        raise ValueError("invalid iperf3 test_start")
    version = start.get("version")
    if version is not None and (not isinstance(version, str) or not 1 <= len(version) <= 128):
        raise ValueError("invalid iperf3 client version")
    target = _iperf_number(test, "target_bitrate")
    streams = _iperf_number(test, "num_streams", integer=True)
    datagram = _iperf_number(test, "blksize", integer=True)
    if streams == 0 or datagram == 0:
        raise ValueError("invalid iperf3 stream count or block size")
    # Reverse/bidirectional/omit profiles need a separately verified contract.
    if any(test.get(key, 0) != 0 for key in ("reverse", "bidir", "omit")):
        raise ValueError("unsupported iperf3 direction or omit profile")
    return {"target_mbps": target / 1_000_000 if target else None,
            "requested_duration_s": _iperf_number(test, "duration"),
            "streams": streams, "datagram_bytes": datagram, "iperf_version": version}


def parse_iperf3_tcp_result(text):
    """Sender and receiver summaries remain separate, including measured duration."""
    end = _iperf_end(text)
    # TCP sender flags describe the reporting endpoint, not the summary key.
    # A forward client has sender=true in BOTH sum_sent and sum_received.
    received = _iperf_summary(end, "sum_received")
    sent = end.get("sum_sent", {})
    if not isinstance(sent, dict):
        raise ValueError("invalid iperf3 sum_sent")
    if "sender" in sent and not isinstance(sent["sender"], bool):
        raise ValueError("invalid iperf3 sum_sent sender flag")
    return {**_iperf_metadata(text), "receiver_mbps": _iperf_mbps(received, required=True),
            "sender_mbps": _iperf_mbps(sent),
            "retransmissions": _iperf_number(sent, "retransmits", integer=True),
            "sender_duration_s": _iperf_number(sent, "seconds"),
            "receiver_duration_s": _iperf_number(received, "seconds")}


def parse_iperf3_udp_result(text):
    """No legacy sum/sender fallback: UDP throughput must be receiver-derived."""
    end = _iperf_end(text)
    received = _iperf_summary(end, "sum_received", sender=False)
    sent = end.get("sum_sent", {})
    if not isinstance(sent, dict):
        raise ValueError("invalid iperf3 sum_sent")
    if sent and "sender" in sent and sent["sender"] is not True:
        raise ValueError("iperf3 sum_sent role mismatch")
    result = {**_iperf_metadata(text), "receiver_mbps": _iperf_mbps(received, required=True),
            "sender_mbps": _iperf_mbps(sent),
            "jitter_ms": _iperf_number(received, "jitter_ms"),
            "lost_packets": _iperf_number(received, "lost_packets", integer=True),
            "receiver_packets": _iperf_number(received, "packets", integer=True),
            "sender_packets": _iperf_number(sent, "packets", integer=True),
            "loss_pct": _iperf_number(received, "lost_percent", maximum=100),
            "sender_duration_s": _iperf_number(sent, "seconds"),
            "receiver_duration_s": _iperf_number(received, "seconds"),
            "summary_source": "end.sum_received"}
    # iperf3 3.20, single stream, omit=0: loss uses sender packets when positive.
    # The receiver sequence counter is NOT a count of successfully arrived packets.
    verified = (re.match(r"^iperf 3\.20(?:\s|$)", result["iperf_version"] or "")
                and result["streams"] == 1)
    total = ((result["sender_packets"] or result["receiver_packets"])
             if verified else None)
    if verified and total is None and result["receiver_packets"] == 0:
        total = 0
    warnings = []
    if total is not None and (
            (result["lost_packets"] is not None and result["lost_packets"] > total)
            or (result["receiver_packets"] is not None and result["receiver_packets"] > total)
            or (total > 0 and result["lost_packets"] is not None and result["loss_pct"] is not None
                and abs(result["loss_pct"] - 100 * result["lost_packets"] / total) > 0.01 + 1e-12)):
        warnings.append("UDP packet denominator inconsistent; total omitted")
        total = None
    if total == 0 or result["receiver_packets"] == 0:
        result["jitter_ms"] = result["loss_pct"] = None
        warnings.append("UDP zero packet sample; jitter and loss unavailable")
    result["total_packets"] = total
    result["warnings"] = warnings
    return result


def parse_iperf3_tcp(text):
    return parse_iperf3_tcp_result(text)["receiver_mbps"]


def parse_iperf3_udp(text):
    result = parse_iperf3_udp_result(text)
    return {"udp_mbps": result["receiver_mbps"], "udp_jitter_ms": result["jitter_ms"],
            "udp_loss_pct": result["loss_pct"]}
