"""Synthetic, offline contract checks. Never POST the server fixture to production."""
import copy
import io
import json
import math
import subprocess
import tempfile
import unittest
import urllib.error
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from netdoctor import main
from netdoctor.collectors import throughput
from netdoctor.config import DEFAULTS
from netdoctor.parsers.measurements import parse_iperf3_tcp_result, parse_iperf3_udp_result

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = json.loads((ROOT / "throughput_full.server-reference.json").read_text())
OPENAPI = json.loads((ROOT / "fixtures/throughput_server_openapi.json").read_text())
HOST = "192.168.0.201"


def raw(protocol):
    """Build explicitly SYNTHETIC iperf inputs from the supplied contract fixture."""
    f = REFERENCE["metrics"]["throughput"]
    p = protocol.lower()
    test = {"protocol": protocol.upper(), "target_bitrate": f[p + "_target_mbps"] * 1_000_000,
            "duration": f[p + "_requested_duration_seconds"], "num_streams": f[p + "_streams"],
            "omit": 0, "reverse": 0, "bidir": 0}
    sent = {"sender": True, "bits_per_second": f[p + "_sender_mbps"] * 1_000_000,
            "seconds": 3}
    received = {"sender": protocol == "tcp", "bits_per_second": f[p + "_receiver_mbps"] * 1_000_000,
                "seconds": f[p + "_duration_seconds"]}
    if protocol == "tcp":
        sent["retransmits"] = f["tcp_retransmits"]
    else:
        test["blksize"] = f["udp_datagram_bytes"]
        sent["packets"] = f["udp_total_packets"]
        received.update(packets=f["udp_receiver_packets"], lost_packets=f["udp_lost_packets"],
                        lost_percent=f["udp_loss_pct"], jitter_ms=f["udp_jitter_ms"])
    return {"start": {"version": f["iperf_version"], "test_start": test},
            "end": {"sum_sent": sent, "sum_received": received}}


def process(payload, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(payload), "private stderr")


def result(tcp=None, udp=None):
    with patch.object(throughput, "run", side_effect=[process(tcp or raw("tcp")), process(udp or raw("udp"))]):
        return throughput.collect_result(HOST)


def assert_contract(test, fields):
    """Apply deployed OpenAPI field constraints plus the documented invariants."""
    schema = OPENAPI["throughput"]
    test.assertFalse(schema["additionalProperties"])
    test.assertFalse(set(fields) - set(schema["properties"]))
    for key, value in fields.items():
        if value is None:
            continue
        spec = next(item for item in schema["properties"][key]["anyOf"] if item["type"] != "null")
        kind = spec["type"]
        if kind == "integer":
            test.assertIs(type(value), int, key)
        elif kind == "number":
            test.assertIn(type(value), (int, float), key)
            test.assertTrue(math.isfinite(value), key)
        else:
            test.assertIs(type(value), str, key)
        if "minimum" in spec:
            test.assertGreaterEqual(value, spec["minimum"], key)
        if "exclusiveMinimum" in spec:
            test.assertGreater(value, spec["exclusiveMinimum"], key)
        if "maximum" in spec:
            test.assertLessEqual(value, spec["maximum"], key)
        if "enum" in spec:
            test.assertIn(value, spec["enum"], key)
        if "const" in spec:
            test.assertEqual(value, spec["const"], key)
        if "maxLength" in spec:
            test.assertLessEqual(len(value), spec["maxLength"], key)
            test.assertGreaterEqual(len(value), spec["minLength"], key)
    if fields.get("iperf_contract_version"):
        test.assertIsNotNone(fields.get("tcp_test_status"))
        test.assertIsNotNone(fields.get("udp_test_status"))
    statuses = []
    for p in ("tcp", "udp"):
        status = fields.get(p + "_test_status")
        statuses.append(status)
        alias, receiver = fields.get(p + "_mbps"), fields.get(p + "_receiver_mbps")
        if alias is not None and receiver is not None:
            test.assertEqual(alias, receiver)
        if status == "ok":
            test.assertIsNotNone(receiver if receiver is not None else alias)
        if status in ("error", "timeout", "skipped"):
            measured = ["mbps", "sender_mbps", "receiver_mbps", "duration_seconds"]
            measured += (["retransmits"] if p == "tcp" else
                         ["jitter_ms", "loss_pct", "lost_packets", "total_packets", "receiver_packets"])
            for suffix in measured:
                test.assertIsNone(fields.get(p + "_" + suffix))
    if statuses == ["ok", "ok"]:
        aggregate = "ok"
    elif "ok" in statuses:
        aggregate = "partial"
    elif statuses == ["skipped", "skipped"]:
        aggregate = "skipped"
    elif any(s in ("error", "timeout") for s in statuses):
        aggregate = "error"
    else:
        aggregate = "unknown"
    if any(statuses):
        test.assertEqual(fields.get("test_status"), aggregate)
    total, received, lost = (fields.get("udp_" + suffix) for suffix in
                             ("total_packets", "receiver_packets", "lost_packets"))
    pct = fields.get("udp_loss_pct")
    if total is not None:
        if lost is not None:
            test.assertLessEqual(lost, total)
        if received is not None:
            test.assertLessEqual(received, total)
        if total and lost is not None and pct is not None:
            test.assertLessEqual(abs(pct - 100 * lost / total), 0.01 + 1e-12)
    if total == 0 or received == 0:
        test.assertIsNone(pct)
        test.assertIsNone(fields.get("udp_jitter_ms"))


class DetailedParserTests(unittest.TestCase):
    def test_tcp_metadata_and_retransmits(self):
        d = parse_iperf3_tcp_result(json.dumps(raw("tcp")))
        self.assertEqual((d["target_mbps"], d["sender_mbps"], d["receiver_mbps"]), (5, 5.12, 5.1))
        self.assertEqual((d["retransmissions"], d["requested_duration_s"], d["receiver_duration_s"], d["streams"]),
                         (2, 3, 3.01, 1))

    def test_udp_metadata_and_counts(self):
        d = parse_iperf3_udp_result(json.dumps(raw("udp")))
        self.assertEqual((d["sender_mbps"], d["receiver_mbps"]), (2, 1.984))
        self.assertEqual((d["lost_packets"], d["total_packets"], d["receiver_packets"]), (5, 625, 625))
        self.assertEqual((d["datagram_bytes"], d["iperf_version"]), (1200, "iperf 3.20"))

    def test_no_precision_loss_or_sender_fallback(self):
        data = raw("tcp")
        data["end"]["sum_received"]["bits_per_second"] = 5123456.789
        d = parse_iperf3_tcp_result(json.dumps(data))
        self.assertEqual(d["receiver_mbps"], 5123456.789 / 1_000_000)

    def test_sender_denominator_not_receiver_counter(self):
        data = raw("udp")
        data["end"]["sum_sent"]["packets"] = 635
        data["end"]["sum_received"].update(packets=615, lost_packets=40, lost_percent=100*40/635)
        d = parse_iperf3_udp_result(json.dumps(data))
        self.assertEqual((d["total_packets"], d["receiver_packets"]), (635, 615))
        self.assertEqual(d["loss_pct"], 100*40/635)
        self.assertEqual(d["warnings"], [])

    def test_receiver_denominator_when_sender_missing_or_zero(self):
        for value in (None, 0):
            data = raw("udp")
            data["end"]["sum_sent"]["packets"] = value
            d = parse_iperf3_udp_result(json.dumps(data))
            self.assertEqual(d["total_packets"], 625)

    def test_unknown_counts_are_null(self):
        data = raw("udp")
        del data["end"]["sum_sent"]["packets"]
        del data["end"]["sum_received"]["packets"]
        d = parse_iperf3_udp_result(json.dumps(data))
        self.assertIsNone(d["total_packets"])
        self.assertIsNone(d["receiver_packets"])

    def test_other_version_does_not_invent_denominator(self):
        data = raw("udp")
        data["start"]["version"] = "iperf 3.19"
        self.assertIsNone(parse_iperf3_udp_result(json.dumps(data))["total_packets"])

    def test_zero_sample_suppresses_jitter_and_loss(self):
        data = raw("udp")
        data["end"]["sum_sent"]["packets"] = 0
        data["end"]["sum_received"].update(packets=0, lost_packets=0, lost_percent=0, jitter_ms=0)
        fields = result(udp=data).measurement_metrics
        self.assertIsNone(fields["udp_loss_pct"])
        self.assertIsNone(fields["udp_jitter_ms"])
        assert_contract(self, fields)

    def test_zero_receiver_even_with_positive_sender(self):
        data = raw("udp")
        data["end"]["sum_received"].update(packets=0, lost_packets=0, lost_percent=0, jitter_ms=0)
        fields = result(udp=data).measurement_metrics
        self.assertEqual(fields["udp_total_packets"], 625)
        self.assertIsNone(fields["udp_jitter_ms"])
        assert_contract(self, fields)

    def test_inconsistent_ratio_is_reported_not_rewritten(self):
        data = raw("udp")
        data["end"]["sum_received"]["lost_percent"] = 10
        r = result(udp=data)
        fields = r.measurement_metrics
        self.assertEqual(fields["udp_loss_pct"], 10)
        self.assertIsNone(fields["udp_total_packets"])
        self.assertIn("denominator inconsistent", r.message)
        self.assertIsNotNone(fields["udp_receiver_mbps"])
        assert_contract(self, fields)

    def test_count_inconsistency_preserves_receiver(self):
        for key in ("packets", "lost_packets"):
            data = raw("udp")
            data["end"]["sum_received"][key] = 626
            fields = result(udp=data).measurement_metrics
            self.assertIsNone(fields["udp_total_packets"])
            self.assertEqual(fields["udp_receiver_mbps"], 1.984)
            assert_contract(self, fields)

    def test_invalid_metadata_types_are_errors(self):
        for key, value in (("num_streams", True), ("num_streams", 1.0), ("duration", 0),
                           ("duration", "3"), ("target_bitrate", float("inf")), ("blksize", 0)):
            data = raw("udp")
            data["start"]["test_start"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_iperf3_udp_result(json.dumps(data))

    def test_unverified_profile_rejected_or_denominator_omitted(self):
        for key in ("reverse", "bidir", "omit"):
            data = raw("udp")
            data["start"]["test_start"][key] = 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_iperf3_udp_result(json.dumps(data))
        data = raw("udp")
        data["start"]["test_start"]["num_streams"] = 2
        self.assertIsNone(parse_iperf3_udp_result(json.dumps(data))["total_packets"])

    def test_missing_settings_not_fabricated(self):
        data = raw("tcp")
        del data["start"]
        d = parse_iperf3_tcp_result(json.dumps(data))
        self.assertIsNone(d["target_mbps"])
        self.assertIsNone(d["iperf_version"])
        self.assertEqual(d["receiver_mbps"], 5.1)

    def test_zero_target_means_unknown_not_zero_target(self):
        data = raw("tcp")
        data["start"]["test_start"]["target_bitrate"] = 0
        self.assertIsNone(parse_iperf3_tcp_result(json.dumps(data))["target_mbps"])


class DetailedContractTests(unittest.TestCase):
    def test_server_fixture_matches_exact_27_fields(self):
        fields = result().measurement_metrics
        self.assertEqual(len(fields), 27)
        self.assertEqual(fields, REFERENCE["metrics"]["throughput"])
        assert_contract(self, fields)

    def test_deployed_openapi_types_and_validation(self):
        assert_contract(self, result().measurement_metrics)
        for field, value in (("tcp_retransmits", 1.0), ("udp_target_mbps", True),
                             ("udp_loss_pct", 101), ("tcp_test_status", "SUCCESS"),
                             ("tcp_duration_seconds", 0), ("iperf_version", ""),
                             ("tcp_mbps", "5"), ("udp_jitter_ms", float("nan"))):
            fields = result().measurement_metrics
            fields[field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                assert_contract(self, fields)

    def test_exact_aliases_and_no_internal_fields(self):
        fields = result().measurement_metrics
        self.assertEqual(fields["tcp_mbps"], fields["tcp_receiver_mbps"])
        self.assertEqual(fields["udp_mbps"], fields["udp_receiver_mbps"])
        self.assertEqual(set(fields), set(OPENAPI["throughput"]["properties"]))
        self.assertNotIn("summary_source", fields)
        self.assertNotIn("warnings", fields)

    def test_tcp_ok_udp_error(self):
        with patch.object(throughput, "run", side_effect=[process(raw("tcp")), process({}, 1)]):
            r = throughput.collect_result(HOST)
        fields = r.measurement_metrics
        self.assertEqual((fields["tcp_test_status"], fields["udp_test_status"], fields["test_status"]),
                         ("ok", "error", "partial"))
        self.assertEqual(fields["tcp_mbps"], 5.1)
        self.assertEqual(fields["udp_target_mbps"], 2)
        assert_contract(self, fields)

    def test_tcp_error_udp_ok(self):
        with patch.object(throughput, "run", side_effect=[process({}, 1), process(raw("udp"))]):
            fields = throughput.collect_result(HOST).measurement_metrics
        self.assertEqual(fields["udp_mbps"], 1.984)
        self.assertEqual(fields["test_status"], "partial")
        assert_contract(self, fields)

    def test_timeout_enum_and_partial_preservation(self):
        for effects in ([subprocess.TimeoutExpired("iperf3", 15), process(raw("udp"))],
                        [process(raw("tcp")), subprocess.TimeoutExpired("iperf3", 15)]):
            with patch.object(throughput, "run", side_effect=effects):
                fields = throughput.collect_result(HOST).measurement_metrics
            self.assertIn("timeout", (fields["tcp_test_status"], fields["udp_test_status"]))
            self.assertEqual(fields["test_status"], "partial")
            assert_contract(self, fields)

    def test_both_failures_have_no_measured_values(self):
        for error in (FileNotFoundError(), ConnectionRefusedError(), subprocess.TimeoutExpired("iperf3", 15)):
            with patch.object(throughput, "run", side_effect=error):
                fields = throughput.collect_result(HOST).measurement_metrics
            self.assertEqual(fields["test_status"], "error")
            assert_contract(self, fields)

    def test_invalid_json_preserves_other_protocol(self):
        bad = subprocess.CompletedProcess([], 0, "{", "private")
        with patch.object(throughput, "run", side_effect=[bad, process(raw("udp"))]):
            r = throughput.collect_result(HOST)
        self.assertEqual(r.tcp.error_code, "invalid_json")
        self.assertEqual(r.measurement_metrics["udp_mbps"], 1.984)
        assert_contract(self, r.measurement_metrics)

    def test_missing_host_and_disabled_skip_without_execution(self):
        with patch.object(throughput, "run") as run:
            fields = throughput.collect_result(None).measurement_metrics
        run.assert_not_called()
        self.assertEqual(fields["test_status"], "skipped")
        assert_contract(self, fields)
        assert_contract(self, throughput.skipped_result().measurement_metrics)

    def test_optional_jitter_loss_retransmit_stay_null_and_protocol_ok(self):
        tcp, udp = raw("tcp"), raw("udp")
        del tcp["end"]["sum_sent"]["retransmits"]
        for key in ("jitter_ms", "lost_percent"):
            del udp["end"]["sum_received"][key]
        fields = result(tcp, udp).measurement_metrics
        self.assertIsNone(fields["tcp_retransmits"])
        self.assertIsNone(fields["udp_jitter_ms"])
        self.assertIsNone(fields["udp_loss_pct"])
        self.assertEqual(fields["test_status"], "ok")
        assert_contract(self, fields)

    def test_legacy_four_field_api_retained(self):
        r = result()
        self.assertEqual(set(r.metrics), set(throughput.EMPTY))
        self.assertEqual(r.metrics, {key: r.measurement_metrics[key] for key in throughput.EMPTY})
        with patch.object(throughput, "run", side_effect=[process(raw("tcp")), process(raw("udp"))]):
            self.assertEqual(throughput.collect(HOST), r.metrics)

    def test_unknown_aggregate_and_zero_measured_receiver(self):
        r = throughput.ThroughputResult(throughput.SubtestResult("unknown"), throughput.SubtestResult("skipped"))
        self.assertEqual(r.measurement_metrics["test_status"], "unknown")
        assert_contract(self, r.measurement_metrics)
        data = raw("tcp")
        data["end"]["sum_received"]["bits_per_second"] = 0
        fields = result(tcp=data).measurement_metrics
        self.assertEqual(fields["tcp_mbps"], 0)
        self.assertEqual(fields["tcp_test_status"], "ok")
        assert_contract(self, fields)

    def test_alias_aggregate_and_packet_invariants_reject_conflicts(self):
        for patch_values in ({"tcp_mbps": 5.1001}, {"test_status": "partial"},
                             {"udp_lost_packets": 626}, {"udp_receiver_packets": 626},
                             {"udp_loss_pct": 10}):
            fields = result().measurement_metrics
            fields.update(patch_values)
            with self.subTest(values=patch_values), self.assertRaises(AssertionError):
                assert_contract(self, fields)

    def test_full_measurement_payload_port_and_collector_consistency(self):
        config = DEFAULTS.copy()
        config.update(iperf_host=HOST, iperf_enabled=True)
        info = {"network": REFERENCE["network"]}
        r = result()
        with ExitStack() as stack:
            for collector in (main.ping, main.dns, main.traceroute, main.http, main.tcp):
                stack.enter_context(patch.object(collector, "collect", return_value={}))
            stack.enter_context(patch.object(main.throughput, "collect_result", return_value=r))
            payload = main.diagnose(config, "test-agent", info, output=False)
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(payload["target_profile"]["iperf_port"], 5201)
        self.assertNotIn("iperf_port", payload["metrics"]["throughput"])
        self.assertNotIn("iperf_target", payload["metrics"]["throughput"])
        self.assertEqual(payload["collector_status"][-1]["status"], r.measurement_status)
        with patch("netdoctor.api.client.urllib.request.urlopen") as request:
            request.return_value.__enter__.return_value.status = 200
            main.client.upload({"server_url": "http://127.0.0.1", "api_key": "test-key"}, payload)
        sent = json.loads(request.call_args.args[0].data)
        self.assertEqual(sent["metrics"]["throughput"], REFERENCE["metrics"]["throughput"])
        assert_contract(self, sent["metrics"]["throughput"])

    def test_http_422_retains_queue_and_original_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"server_url": "http://127.0.0.1", "api_key": "test-key", "data_dir": Path(directory)}
            path = main.queue(config, REFERENCE)
            before = path.read_bytes()
            body = io.BytesIO(b'{"detail":[{"loc":["body","metrics","throughput"],"msg":"validation error"}]}')
            error = urllib.error.HTTPError("http://127.0.0.1", 422, "Unprocessable Entity", {}, body)
            with patch("netdoctor.api.client.urllib.request.urlopen", side_effect=error):
                count, errors = main.upload_pending(config)
            self.assertEqual(count, 0)
            self.assertIn("HTTP 422", errors[0])
            self.assertEqual(path.read_bytes(), before)
            error.close()
