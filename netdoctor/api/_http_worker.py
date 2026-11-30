"""One HTTP exchange. Credentials arrive through stdin, never command arguments."""
import http.client
import json
import signal
import sys
import time


def main():
    spec = json.load(sys.stdin)
    stage, sent, connection = "connect", False, None
    started = time.monotonic()

    def expired(_signum, _frame):
        raise TimeoutError("overall HTTP deadline exceeded")

    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, spec["deadline"])
    try:
        cls = http.client.HTTPSConnection if spec["scheme"] == "https" else http.client.HTTPConnection
        connection = cls(spec["host"], spec["port"], timeout=min(spec["connect_timeout"], spec["deadline"]))
        connection.connect()
        remaining = spec["deadline"] - (time.monotonic() - started)
        if remaining <= 0:
            raise TimeoutError("overall HTTP deadline exceeded")
        connection.sock.settimeout(min(spec["read_timeout"], remaining))
        stage, sent = "send", True
        connection.request(spec["method"], spec["path"], body=spec["body"], headers=spec["headers"])
        stage = "response"
        response = connection.getresponse()
        chunks, total = [], 0
        while True:
            chunk = response.read(65536)
            if not chunk:
                if response.length is not None and response.length > 0:
                    raise http.client.IncompleteRead(b"".join(chunks), response.length)
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > 4 * 1024 * 1024:
                raise RuntimeError("HTTP response exceeded 4 MiB")
        body = b"".join(chunks)
        result = {"status": response.status, "body": body.decode("utf-8", errors="replace"),
                  "may_have_been_sent": sent, "stage": stage}
    except Exception as exc:
        result = {"error": type(exc).__name__, "message": str(exc), "stage": stage,
                  "may_have_been_sent": sent}
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        if connection is not None:
            connection.close()
    print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
