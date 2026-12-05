import os
from pathlib import Path

from netdoctor.collectors.throughput import ALLOWED_HOSTS, validate_settings
from netdoctor.api.client import timeouts

ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "internet_host": "1.1.1.1", "dns_domain": "example.com",
    "http_url": "https://example.com", "iperf_host": None,
    "iperf_port": 5201, "ping_count": 10, "traceroute_max_hops": 12,
    "tshark_duration_seconds": 5, "timeout_seconds": 15,
    "iperf_enabled": False, "iperf_allowed_hosts": ALLOWED_HOSTS,
    "iperf_tcp_duration": 3, "iperf_tcp_bitrate_mbps": 5.0,
    "iperf_udp_duration": 3, "iperf_udp_bitrate_mbps": 2.0,
    "tcp_probe_enabled": False,
    "http_connect_timeout_seconds": 5.0, "http_read_timeout_seconds": 180.0,
    "http_deadline_seconds": 210.0,
}


def load(path=None):
    """Read the intentionally flat YAML subset used by config.yaml."""
    result = DEFAULTS.copy()
    file = Path(path) if path else ROOT / "config.yaml"
    if file.exists():
        for raw in file.read_text().splitlines():
            line = raw.split(" #", 1)[0].strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                raise ValueError(f"Invalid config line: {raw}")
            key, value = (part.strip() for part in line.split(":", 1))
            if key not in DEFAULTS:
                raise ValueError(f"Unknown config key: {key}")
            if value.lower() in ("null", "none", ""):
                result[key] = None
            elif isinstance(DEFAULTS[key], bool):
                if value.lower() not in ("true", "false"):
                    raise ValueError(f"{key} must be true or false")
                result[key] = value.lower() == "true"
            elif isinstance(DEFAULTS[key], int):
                result[key] = int(value)
            elif isinstance(DEFAULTS[key], float):
                result[key] = float(value)
            else:
                result[key] = value.strip("\"'")
    if not isinstance(result["iperf_enabled"], bool):
        raise ValueError("iperf_enabled must be true or false")
    if not isinstance(result["tcp_probe_enabled"], bool):
        raise ValueError("tcp_probe_enabled must be true or false")
    validate_settings(result["iperf_host"], result["iperf_port"], result["iperf_tcp_duration"],
                      result["iperf_tcp_bitrate_mbps"], result["iperf_udp_duration"],
                      result["iperf_udp_bitrate_mbps"], result["iperf_allowed_hosts"])
    timeouts(result)
    result["server_url"] = os.environ.get("NETDOCTOR_SERVER_URL", "").rstrip("/")
    result["api_key"] = os.environ.get("NETDOCTOR_API_KEY", "")
    result["data_dir"] = Path(os.environ.get("NETDOCTOR_DATA_DIR", ROOT / "data"))
    return result
