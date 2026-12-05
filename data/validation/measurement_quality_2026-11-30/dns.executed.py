"""Bounded UDP queries distinguishing transport failures from DNS RCODEs."""
import re
import subprocess

from netdoctor.parsers.measurements import parse_dig
from netdoctor.utils import run


SERVERS = {"system": None, "cloudflare": "1.1.1.1", "google": "8.8.8.8"}


def classify(proc):
    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    match = re.search(r"status:\s*([A-Z0-9]+)", text)
    rcode = match.group(1) if match else None
    parsed = parse_dig(proc.stdout or "")
    if rcode and rcode != "NOERROR":
        status = "dns_error"
    elif "connection refused" in text.lower():
        status = "connection_refused"
    elif any(term in text.lower() for term in ("timed out", "timeout")):
        status = "timeout"
    elif proc.returncode == 0 and rcode == "NOERROR":
        status = "ok" if parsed["success"] else "no_answer"
    else:
        status = "error"
    return {"status": status, "rcode": rcode, "transport": "udp"}, parsed


def collect(domain, *, diagnostics=None):
    result = {"system_ms": None, "cloudflare_ms": None, "google_ms": None,
              "resolved_ip": None, "query_success": {}, "resolver_results": {}}
    for name, server in SERVERS.items():
        # Explicit UDP, with no automatic TCP fallback.
        args = ["dig", "+tries=1", "+time=2", "+notcp", "+ignore", "+noall",
                "+answer", "+stats", "+comments", domain, "A"]
        if server:
            args.append("@" + server)
        evidence = {"command": args}
        try:
            proc = run(args, timeout=5)
            detail, parsed = classify(proc)
            evidence.update(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
            if detail["status"] == "ok":
                result[name + "_ms"] = parsed["ms"]
                if not result["resolved_ip"]:
                    result["resolved_ip"] = parsed["resolved_ip"]
        except subprocess.TimeoutExpired as exc:
            detail = {"status": "timeout", "rcode": None, "transport": "udp"}
            evidence.update(exit_code=None, error="TimeoutExpired",
                            stdout=_text(exc.stdout), stderr=_text(exc.stderr))
        except (OSError, ValueError) as exc:
            detail = {"status": "skipped" if isinstance(exc, FileNotFoundError) else "error",
                      "rcode": None, "transport": None}
            evidence.update(exit_code=None, error=type(exc).__name__, message=str(exc))
        result["query_success"][name] = detail["status"] == "ok"
        result["resolver_results"][name] = detail
        if diagnostics is not None:
            diagnostics[name] = evidence
    # Retain individual results even if all queries fail.
    return result


def _text(value):
    return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
