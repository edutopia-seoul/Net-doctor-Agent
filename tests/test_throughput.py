import copy
import json
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from netdoctor import main
from netdoctor.collectors import throughput
from netdoctor.config import DEFAULTS, load
from netdoctor.parsers.measurements import parse_iperf3_tcp_result, parse_iperf3_udp_result


FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
TCP = json.loads((FIXTURES / "iperf_tcp.json").read_text())
UDP = json.loads((FIXTURES / "iperf_udp.json").read_text())
HOST = "192.168.0.3"


def process(payload, code=0):
    return subprocess.CompletedProcess([], code, json.dumps(payload), "do not log raw stderr")


class IperfParserTests(unittest.TestCase):
    def test_tcp_sender_flag_is_reporting_context(self):
        for flag in (True, False):
            data = copy.deepcopy(TCP)
            data["end"]["sum_sent"]["sender"] = flag
            data["end"]["sum_received"]["sender"] = flag
            result = parse_iperf3_tcp_result(json.dumps(data))
            self.assertEqual(result["receiver_mbps"], 98.765432)
            self.assertEqual(result["sender_mbps"], 100)

    def test_tcp_sender_receiver_and_retransmission(self):
        result = parse_iperf3_tcp_result(json.dumps(TCP))
        self.assertEqual(result["sender_mbps"], 100)
        self.assertEqual(result["receiver_mbps"], 98.765432)
        self.assertEqual(result["retransmissions"], 2)
        self.assertEqual(result["receiver_duration_s"], 3.02)

    def test_udp_receiver_not_sender_or_legacy_sum(self):
        result = parse_iperf3_udp_result(json.dumps(UDP))
        self.assertEqual(result["receiver_mbps"], 9.5)
        self.assertEqual(result["sender_mbps"], 10)
        self.assertEqual(result["jitter_ms"], 1.2)
        self.assertEqual(result["loss_pct"], 0.5)
        self.assertEqual(result["lost_packets"], 10)
        self.assertEqual(result["receiver_packets"], 1980)
        self.assertEqual(result["sender_packets"], 2000)
        # Reported percentage is NOT recomputed with the receiver counter.
        self.assertNotEqual(result["loss_pct"], 100 * 10 / 1980)

    def test_missing_receiver_does_not_fallback(self):
        data = copy.deepcopy(UDP)
        del data["end"]["sum_received"]
        with self.assertRaises(ValueError):
            parse_iperf3_udp_result(json.dumps(data))

    def test_missing_receiver_bitrate_is_error(self):
        data = copy.deepcopy(UDP)
        del data["end"]["sum_received"]["bits_per_second"]
        with self.assertRaises(ValueError):
            parse_iperf3_udp_result(json.dumps(data))

    def test_missing_jitter_stays_null(self):
        data = copy.deepcopy(UDP)
        del data["end"]["sum_received"]["jitter_ms"]
        self.assertIsNone(parse_iperf3_udp_result(json.dumps(data))["jitter_ms"])

    def test_missing_loss_stays_null(self):
        data = copy.deepcopy(UDP)
        del data["end"]["sum_received"]["lost_percent"]
        self.assertIsNone(parse_iperf3_udp_result(json.dumps(data))["loss_pct"])

    def test_missing_tcp_retransmission_stays_null(self):
        data = copy.deepcopy(TCP)
        del data["end"]["sum_sent"]["retransmits"]
        self.assertIsNone(parse_iperf3_tcp_result(json.dumps(data))["retransmissions"])

    def test_malformed_json_and_shapes(self):
        for data in ("{", "[]", '{"end":null}', '{"error":"secret raw output"}'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_iperf3_udp_result(data)

    def test_invalid_numbers_are_rejected(self):
        for key, value in (("bits_per_second", "2M"), ("bits_per_second", True),
                           ("bits_per_second", float("nan")), ("bits_per_second", -1),
                           ("bits_per_second", 10 ** 1000),
                           ("lost_percent", 101), ("jitter_ms", -1), ("packets", 1.2),
                           ("seconds", 0)):
            data = copy.deepcopy(UDP)
            data["end"]["sum_received"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                parse_iperf3_udp_result(json.dumps(data))

    def test_receiver_role_mismatch_is_rejected(self):
        data = copy.deepcopy(UDP)
        data["end"]["sum_received"]["sender"] = True
        with self.assertRaises(ValueError):
            parse_iperf3_udp_result(json.dumps(data))


class IperfCollectorTests(unittest.TestCase):
    def test_bounded_sequential_commands(self):
        with patch.object(throughput, "run", side_effect=[process(TCP), process(UDP)]) as run:
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "ok")
        tcp_call, udp_call = run.call_args_list
        tcp_command, udp_command = tcp_call.args[0], udp_call.args[0]
        self.assertNotIn("-u", tcp_command)
        self.assertIn("-u", udp_command)
        self.assertEqual(tcp_command[tcp_command.index("-b") + 1], "5M")
        self.assertEqual(udp_command[udp_command.index("-b") + 1], "2M")
        for call in run.call_args_list:
            self.assertEqual(call.kwargs["timeout"], 15)
            self.assertEqual(call.args[0][call.args[0].index("-P") + 1], "1")
            self.assertEqual(call.args[0][call.args[0].index("-t") + 1], "3")
        self.assertEqual(set(result.metrics), set(throughput.EMPTY))

    def test_tcp_success_udp_failure(self):
        with patch.object(throughput, "run", side_effect=[process(TCP), process({}, 1)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.metrics["tcp_mbps"], 98.765432)
        self.assertIsNone(result.metrics["udp_mbps"])
        self.assertIsNone(result.metrics["udp_jitter_ms"])
        self.assertIsNone(result.metrics["udp_loss_pct"])
        self.assertNotIn("raw stderr", result.message)

    def test_tcp_failure_udp_success(self):
        with patch.object(throughput, "run", side_effect=[process({}, 1), process(UDP)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "partial")
        self.assertIsNone(result.metrics["tcp_mbps"])
        self.assertEqual(result.metrics["udp_mbps"], 9.5)

    def test_both_failed(self):
        with patch.object(throughput, "run", side_effect=[process({}, 1), process({}, 1)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.metrics, throughput.EMPTY)

    def test_timeout_isolated_each_direction(self):
        error = subprocess.TimeoutExpired("iperf3", 15)
        for effects, failed_protocol in (([error, process(UDP)], "tcp"), ([process(TCP), error], "udp")):
            with self.subTest(protocol=failed_protocol), patch.object(throughput, "run", side_effect=effects):
                result = throughput.collect_result(HOST)
            self.assertEqual(result.status, "partial")
            self.assertEqual(getattr(result, failed_protocol).error_code, "timeout")

    def test_bad_json_does_not_skip_other_protocol(self):
        bad = subprocess.CompletedProcess([], 0, "{", "")
        with patch.object(throughput, "run", side_effect=[bad, process(UDP)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.tcp.error_code, "invalid_json")
        self.assertEqual(result.udp.status, "ok")

    def test_json_internal_error(self):
        with patch.object(throughput, "run", side_effect=[process({"error": "secret"}), process(UDP)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.tcp.status, "error")
        self.assertNotIn("secret", result.message)

    def test_missing_executable(self):
        with patch.object(throughput, "run", side_effect=FileNotFoundError("not found")):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.tcp.error_code, "not_installed")

    def test_connection_failure(self):
        with patch.object(throughput, "run", side_effect=ConnectionRefusedError("refused")):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.udp.error_code, "execution_failed")

    def test_nonzero_json_connection_error_is_classified(self):
        with patch.object(throughput, "run", side_effect=[
                process({"error": "unable to connect: Connection refused"}, 1), process(UDP)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.tcp.error_code, "connection_failed")
        self.assertEqual(result.udp.status, "ok")

    def test_missing_host_skips_process(self):
        with patch.object(throughput, "run") as run:
            result = throughput.collect_result(None)
            self.assertEqual(throughput.collect(None), throughput.EMPTY)
        self.assertEqual(result.status, "skipped")
        run.assert_not_called()

    def test_missing_optional_udp_metric_is_partial(self):
        data = copy.deepcopy(UDP)
        del data["end"]["sum_received"]["jitter_ms"]
        with patch.object(throughput, "run", side_effect=[process(TCP), process(data)]):
            result = throughput.collect_result(HOST)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.metrics["udp_mbps"], 9.5)
        self.assertIsNone(result.metrics["udp_jitter_ms"])


class IperfConfigurationTests(unittest.TestCase):
    def test_defaults_are_disabled_and_bounded(self):
        config = load()
        self.assertFalse(config["iperf_enabled"])
        self.assertIsNone(config["iperf_host"])
        self.assertEqual(config["iperf_tcp_bitrate_mbps"], 5)
        self.assertEqual(config["iperf_udp_bitrate_mbps"], 2)

    def test_smoke_profile_stays_disabled_without_opt_in(self):
        config = load(FIXTURES.parent / "config.iperf-smoke.yaml")
        self.assertEqual(config["iperf_host"], "192.168.0.201")
        self.assertFalse(config["iperf_enabled"])

    def test_invalid_settings_rejected_before_execution(self):
        cases = ({"port": 0}, {"port": 65536}, {"port": True},
                 {"tcp_duration": -1}, {"udp_duration": 0}, {"tcp_duration": 11},
                 {"tcp_bitrate_mbps": 0}, {"tcp_bitrate_mbps": 6},
                 {"udp_bitrate_mbps": 3}, {"udp_bitrate_mbps": float("inf")},
                 {"udp_bitrate_mbps": True}, {"allowed_hosts": ""})
        for setting in cases:
            with self.subTest(setting=setting), patch.object(throughput, "run") as run:
                with self.assertRaises(ValueError):
                    throughput.collect_result(HOST, **setting)
                run.assert_not_called()

    def test_unapproved_host_rejected_without_dns_lookup(self):
        for host in ("1.1.1.1", "example.com", "192.168.0.202", "--help"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                throughput.collect_result(host)

    def test_legacy_flat_config_retains_defaults(self):
        # No config file still loads the backward-compatible optional defaults.
        with tempfile.TemporaryDirectory() as directory:
            config = load(Path(directory) / "absent.yaml")
        self.assertEqual(config["iperf_tcp_duration"], 3)
        self.assertFalse(config["iperf_enabled"])

    def test_flat_yaml_boolean_and_float_settings(self):
        text = ("iperf_host: 192.168.0.3\niperf_enabled: false\n"
                "iperf_tcp_duration: 5\niperf_tcp_bitrate_mbps: 4.5\n"
                "iperf_udp_duration: 3\niperf_udp_bitrate_mbps: 1.5\n")
        with patch("netdoctor.config.Path.exists", return_value=True), \
                patch("netdoctor.config.Path.read_text", return_value=text):
            config = load("test.yaml")
        self.assertFalse(config["iperf_enabled"])
        self.assertEqual(config["iperf_tcp_bitrate_mbps"], 4.5)
        self.assertEqual(config["iperf_tcp_duration"], 5)

    def test_invalid_flat_yaml_values(self):
        for text in ("iperf_enabled: null", "iperf_enabled: yes", "iperf_port: 0",
                     "iperf_tcp_duration: -1", "iperf_udp_bitrate_mbps: nan",
                     "iperf_tcp_bitrate_mbps: 0", "iperf_host: example.com"):
            with self.subTest(text=text), patch("netdoctor.config.Path.exists", return_value=True), \
                    patch("netdoctor.config.Path.read_text", return_value=text), self.assertRaises(ValueError):
                load("test.yaml")

    def test_current_defaults_restrict_tests_to_server_b(self):
        with tempfile.TemporaryDirectory() as directory:
            config = load(Path(directory) / "absent.yaml")
        self.assertEqual(config["iperf_allowed_hosts"], HOST)
        self.assertEqual(throughput.ALLOWED_HOSTS, HOST)
        throughput.validate_settings(HOST)
        for host in ("192.168.0.201", "192.168.0.202", "192.168.0.4", "1.1.1.1"):
            with self.subTest(host=host), patch.object(throughput, "run") as run:
                with self.assertRaises(ValueError):
                    throughput.collect_result(host)
                run.assert_not_called()

    def test_current_profile_remains_disabled_and_bounded(self):
        config = load(FIXTURES.parent / "config.iperf-current.yaml")
        self.assertEqual(config["iperf_host"], HOST)
        self.assertEqual(config["iperf_allowed_hosts"], HOST)
        self.assertFalse(config["iperf_enabled"])
        self.assertEqual(config["iperf_port"], 5201)
        self.assertEqual(config["iperf_tcp_bitrate_mbps"], 5)
        self.assertEqual(config["iperf_udp_bitrate_mbps"], 2)
        self.assertEqual(config["iperf_tcp_duration"], 3)
        self.assertEqual(config["iperf_udp_duration"], 3)


class IperfMeasurementTests(unittest.TestCase):
    def diagnose(self, result, enabled=True):
        config = DEFAULTS.copy()
        config.update(iperf_host=HOST, iperf_enabled=enabled)
        info = {"network": {"default_interface": "test0", "local_ip": "192.0.2.20",
                            "gateway": "192.0.2.1", "dns_servers": []}}
        with ExitStack() as stack:
            for collector in (main.ping, main.dns, main.traceroute, main.http, main.tcp):
                stack.enter_context(patch.object(collector, "collect", return_value={}))
            call = stack.enter_context(patch.object(main.throughput, "collect_result", return_value=result))
            measurement = main.diagnose(config, "test-agent", info, output=False)
        return measurement, call

    def test_existing_schema_projection_with_optional_contract(self):
        with patch.object(throughput, "run", side_effect=[process(TCP), process(UDP)]):
            result = throughput.collect_result(HOST)
        measurement, _ = self.diagnose(result)
        self.assertEqual(measurement["schema_version"], "1.0")
        self.assertEqual(set(measurement["metrics"]["throughput"]), set(result.measurement_metrics))
        self.assertEqual({key: measurement["metrics"]["throughput"][key] for key in throughput.EMPTY}, result.metrics)
        self.assertNotIn("retransmissions", measurement["metrics"]["throughput"])
        self.assertNotIn("tcp", measurement["metrics"]["throughput"])
        self.assertEqual(measurement["collector_status"][-1]["status"], "ok")

    def test_partial_status_and_successful_metric_preserved(self):
        with patch.object(throughput, "run", side_effect=[process(TCP), process({}, 1)]):
            result = throughput.collect_result(HOST)
        measurement, _ = self.diagnose(result)
        self.assertEqual(measurement["metrics"]["throughput"]["tcp_mbps"], 98.765432)
        self.assertEqual(measurement["collector_status"][-1]["status"], "partial")

    def test_default_disabled_even_with_host(self):
        measurement, call = self.diagnose(None, enabled=False)
        call.assert_not_called()
        self.assertEqual(measurement["metrics"]["throughput"], throughput.skipped_result().measurement_metrics)
        self.assertEqual(measurement["collector_status"][-1]["status"], "skipped")

    def test_general_collector_timeout_no_longer_crashes_diagnose(self):
        config = DEFAULTS.copy()
        info = {"network": {"default_interface": "test0", "local_ip": "192.0.2.20",
                            "gateway": None, "dns_servers": []}}
        with ExitStack() as stack:
            stack.enter_context(patch.object(main.ping, "collect", side_effect=subprocess.TimeoutExpired("ping", 1)))
            for collector in (main.dns, main.traceroute, main.http, main.tcp):
                stack.enter_context(patch.object(collector, "collect", return_value={}))
            measurement = main.diagnose(config, "test", info, output=False)
        self.assertIn({"name": "internet_ping", "status": "error", "message": "collector process timed out"},
                      measurement["collector_status"])
        self.assertEqual(measurement["metrics"]["throughput"], throughput.skipped_result().measurement_metrics)

    def test_actual_upload_json_preserves_four_legacy_throughput_fields(self):
        with patch.object(throughput, "run", side_effect=[process(TCP), process(UDP)]):
            result = throughput.collect_result(HOST)
        measurement, _ = self.diagnose(result)
        config = {"server_url": "http://127.0.0.1:8000", "api_key": "test-key"}
        with patch("netdoctor.api.client.send") as request:
            request.return_value.status = 200
            self.assertEqual(main.client.upload(config, measurement), 200)
        sent = json.loads(request.call_args.args[0].data)
        self.assertEqual(sent["metrics"]["throughput"], result.measurement_metrics)
        self.assertEqual({key: sent["metrics"]["throughput"][key] for key in throughput.EMPTY}, result.metrics)

    def test_all_regular_collectors_finish_before_iperf(self):
        order = []
        config = DEFAULTS.copy()
        config.update(iperf_host=HOST, iperf_enabled=True)
        info = {"network": {"default_interface": "test0", "local_ip": "192.0.2.20",
                            "gateway": "192.0.2.1", "dns_servers": []}}
        with ExitStack() as stack:
            for name, collector in (("ping", main.ping), ("dns", main.dns),
                                    ("traceroute", main.traceroute), ("http", main.http), ("tshark", main.tcp)):
                def fake(*args, _name=name, **kwargs):
                    order.append(_name)
                    return {}
                stack.enter_context(patch.object(collector, "collect", side_effect=fake))
            def fake_iperf(*args, **kwargs):
                order.append("iperf3")
                return throughput.ThroughputResult(throughput.SubtestResult("error"),
                                                   throughput.SubtestResult("error"))
            stack.enter_context(patch.object(main.throughput, "collect_result", side_effect=fake_iperf))
            main.diagnose(config, "test", info, output=False)
        self.assertEqual(order, ["ping", "ping", "dns", "traceroute", "http", "tshark", "iperf3"])

    def test_cli_flag_is_one_run_only(self):
        with patch.object(main.interface, "collect", return_value=None), \
                patch.object(main, "diagnose", return_value={}) as diagnose, \
                patch.object(main, "queue", return_value=Path("test.json")), \
                patch.object(main, "agent_id", return_value="test"), \
                patch.object(main, "upload_pending", return_value=(0, [])), \
                patch("builtins.print"):
            main.main(["diagnose", "--with-throughput"])
        self.assertTrue(diagnose.call_args.args[0]["iperf_enabled"])
        self.assertFalse(load()["iperf_enabled"])


if __name__ == "__main__":
    unittest.main()
