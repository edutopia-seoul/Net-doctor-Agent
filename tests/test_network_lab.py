import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import Mock

from scripts import network_lab as lab

BASELINE = {"qdiscs": [{"kind": "noqueue", "handle": "0:", "root": True, "options": {}}],
            "statistics": [], "classes": [], "filters": [], "ingress_filters": [], "egress_filters": []}


class NetworkLabTests(unittest.TestCase):
    def test_interface_requires_owned_veth_name(self):
        good = [{"ifname": lab.CLIENT, "linkinfo": {"info_kind": "veth"}}]
        lab.validate_interface(lab.CLIENT, good)
        for name, info in (("enp1s0", good), ("lo", good), (lab.CLIENT, []),
                           (lab.CLIENT, [{"ifname": lab.CLIENT, "linkinfo": {"info_kind": "ether"}}])):
            with self.subTest(name=name, info=info), self.assertRaises(ValueError):
                lab.validate_interface(name, info)

    def test_pfifo_fast_and_unknown_qdisc_are_preserved(self):
        for kind in ("pfifo_fast", "fq_codel", "tbf", "netem"):
            state = copy.deepcopy(BASELINE)
            state["qdiscs"][0]["kind"] = kind
            original = copy.deepcopy(state)
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                lab.validate_baseline(state)
            self.assertEqual(state, original)

    def test_filters_and_classes_prevent_mutation(self):
        for field in ("classes", "filters", "ingress_filters", "egress_filters"):
            state = copy.deepcopy(BASELINE)
            state[field] = [{"handle": "1:"}]
            with self.subTest(field=field), self.assertRaises(ValueError):
                lab.validate_baseline(state)

    def test_only_transient_counters_are_ignored_in_comparison(self):
        changed = copy.deepcopy(BASELINE["qdiscs"])
        changed[0].update(refcnt=5, bytes=1234, packets=10)
        self.assertEqual(lab.semantic_qdiscs(changed), lab.semantic_qdiscs(BASELINE["qdiscs"]))
        changed[0]["handle"] = "1:"
        self.assertNotEqual(lab.semantic_qdiscs(changed), lab.semantic_qdiscs(BASELINE["qdiscs"]))

    def test_conditions_use_only_lab_interface_and_fixed_parameters(self):
        expected = {"DELAY": ["delay", "100ms"], "JITTER": ["delay", "50ms", "20ms"],
                    "LOSS": ["loss", "5%"]}
        self.assertEqual(lab.shaping_commands("NORMAL", 1, 0), [])
        for condition, tail in expected.items():
            args = lab.shaping_commands(condition, 1, 0)[0]
            self.assertEqual(args[args.index("dev") + 1], lab.CLIENT)
            self.assertEqual(args[-len(tail):], tail)
        commands = lab.shaping_commands("BANDWIDTH_LIMIT", 1, 20)
        self.assertIn("1mbit", commands[0])
        self.assertIn("1:1", commands[1])
        self.assertEqual(commands[1][-2:], ["delay", "20ms"])

    def test_partial_shaping_error_can_restore_owned_root(self):
        shaped = copy.deepcopy(BASELINE)
        shaped["qdiscs"] = [{"kind": "tbf", "handle": "1:", "root": True, "options": {}}]
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.baseline = copy.deepcopy(BASELINE)
            with patch.object(instance, "snapshot", side_effect=[BASELINE, shaped, BASELINE]), \
                 patch.object(lab, "command", side_effect=["", RuntimeError("child add failed"), ""]) as run:
                with self.assertRaisesRegex(RuntimeError, "child add failed"):
                    instance.apply("BANDWIDTH_LIMIT")
                instance.restore()
                self.assertEqual(run.call_args.args[0], ["tc", "qdisc", "del", "dev", lab.CLIENT, "root"])
            self.assertTrue((Path(directory) / "qdisc-restored.json").exists())

    def test_foreign_root_is_never_deleted(self):
        shaped = copy.deepcopy(BASELINE)
        shaped["qdiscs"] = [{"kind": "fq_codel", "handle": "99:", "root": True}]
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.baseline = BASELINE
            instance.owned_root = ("netem", "10:")
            with patch.object(instance, "snapshot", return_value=shaped), patch.object(lab, "command") as run:
                with self.assertRaisesRegex(RuntimeError, "Foreign qdisc"):
                    instance.restore()
                run.assert_not_called()

    def test_restoration_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.baseline = BASELINE
            bad = copy.deepcopy(BASELINE)
            bad["qdiscs"][0]["handle"] = "2:"
            with patch.object(instance, "snapshot", return_value=bad), self.assertRaises(RuntimeError):
                instance.restore()

    def test_unknown_children_parents_and_filters_are_preserved(self):
        shaped = copy.deepcopy(BASELINE)
        shaped["qdiscs"] = [{"kind": "tbf", "handle": "1:", "root": True},
                            {"kind": "netem", "handle": "10:", "parent": "1:1"}]
        states = []
        unknown = copy.deepcopy(shaped)
        unknown["qdiscs"][1]["kind"] = "fq_codel"
        states.append(unknown)
        parent = copy.deepcopy(shaped)
        parent["qdiscs"][1]["parent"] = "99:1"
        states.append(parent)
        filtered = copy.deepcopy(shaped)
        filtered["egress_filters"] = [{"kind": "flower"}]
        states.append(filtered)
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.baseline = BASELINE
            instance.owned_root = ("tbf", "1:")
            for state in states:
                with self.subTest(state=state), patch.object(instance, "snapshot", return_value=state), \
                     patch.object(lab, "command") as run:
                    with self.assertRaises(RuntimeError):
                        instance.restore()
                    run.assert_not_called()

    def test_creation_failure_removes_only_created_namespace(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            with patch.object(lab, "command", side_effect=["", RuntimeError("veth failed"), ""]) as run:
                with self.assertRaisesRegex(RuntimeError, "veth failed"):
                    instance.create()
                instance.close()
            self.assertEqual(run.call_args.args[0], ["ip", "netns", "del", lab.SERVER])
            self.assertFalse(instance.peer_created)

    def test_failed_restore_still_deletes_owned_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.peer_created = instance.namespace_created = True
            with patch.object(instance, "restore", side_effect=RuntimeError("restore failed")), \
                 patch.object(lab, "command", return_value="") as run:
                with self.assertRaisesRegex(RuntimeError, "restore failed"):
                    instance.close()
            self.assertEqual([call.args[0] for call in run.call_args_list],
                             [["ip", "link", "del", lab.CLIENT], ["ip", "netns", "del", lab.SERVER]])

    def test_duplicate_run_is_rejected_until_lock_is_released(self):
        with tempfile.TemporaryDirectory() as directory:
            lock = Path(directory) / "lock"
            first = lab.acquire_lock(lock)
            try:
                with self.assertRaises(BlockingIOError):
                    lab.acquire_lock(lock)
            finally:
                os.close(first)
            os.close(lab.acquire_lock(lock))

    def test_worker_refuses_host_namespace_before_any_network_mutation(self):
        with patch.object(lab.os, "getpid", return_value=123), patch.object(lab, "command") as run:
            with self.assertRaises(RuntimeError):
                lab.require_isolation("net:[1]")
            run.assert_not_called()

    def test_original_snapshot_is_saved_before_baseline_rejection(self):
        bad = copy.deepcopy(BASELINE)
        bad["qdiscs"][0]["kind"] = "pfifo_fast"
        outputs = [""] * 9 + [json.dumps([{"ifname": lab.CLIENT, "linkinfo": {"info_kind": "veth"}}]),
                                 json.dumps([{"dev": lab.CLIENT, "prefsrc": lab.CLIENT_IP}])]
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            with patch.object(lab, "command", side_effect=outputs), patch.object(instance, "snapshot", return_value=bad):
                with self.assertRaises(ValueError):
                    instance.create()
            self.assertEqual(json.loads((Path(directory) / "qdisc-before.json").read_text()), bad)


class NetworkLabLoggingTests(unittest.TestCase):
    def test_high_jitter_is_a_separate_fixed_condition(self):
        self.assertEqual(lab.shaping_commands("JITTER_HIGH", 3, 0)[0][-3:],
                         ["delay", "100ms", "50ms"])
        self.assertEqual(lab.shaping_commands("JITTER", 3, 0)[0][-3:],
                         ["delay", "50ms", "20ms"])

    def test_listener_readiness_inspects_sockets_and_does_not_open_control_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            listener = Mock(pid=42)
            listener.poll.return_value = None
            listener.wait.return_value = 0
            with patch.object(lab.subprocess, "Popen", return_value=listener), \
                 patch.object(lab, "command", return_value="LISTEN 0 4096 198.18.0.2:5201 *:*\n") as run:
                instance.start_listener("tcp")
                self.assertEqual(run.call_args.args[0][-1], "sport = :5201")
                self.assertIn("-ltn", run.call_args.args[0])
                self.assertIn("-1", listener_command := json.loads(
                    (Path(directory)/"tcp-listener-start.json").read_text())["command"])
                self.assertIn("10M", listener_command)
                instance.finish_listener()
            self.assertIsNone(instance.listener)
            metadata = json.loads((Path(directory)/"tcp-listener.json").read_text())
            self.assertEqual(metadata["exit_code"], 0)
            self.assertIn("finished_at", metadata)

    def test_active_listener_prevents_new_session(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.listener = Mock()
            with self.assertRaisesRegex(RuntimeError, "Previous listener"), \
                 patch.object(lab.subprocess, "Popen") as start:
                instance.start_listener("udp")
            start.assert_not_called()

    def test_early_listener_exit_preserves_logs_and_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            listener = Mock(pid=42)
            listener.poll.return_value = listener.wait.return_value = 1
            with patch.object(lab.subprocess, "Popen", return_value=listener), \
                 patch.object(lab, "command") as run:
                with self.assertRaisesRegex(RuntimeError, "before readiness"):
                    instance.start_listener("tcp")
                instance.close()
            run.assert_not_called()
            self.assertTrue((Path(directory)/"tcp-listener.stderr.txt").exists())
            self.assertEqual(json.loads((Path(directory)/"tcp-listener.json").read_text())["exit_code"], 1)
            self.assertEqual(json.loads((Path(directory)/"cleanup.json").read_text())["errors"], [])

    def test_listener_exit_deadline_kills_and_prevents_following_session(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            listener = Mock()
            listener.wait.side_effect = [subprocess.TimeoutExpired("iperf3", 5), -9]
            instance.listener = listener
            instance.listener_info = {"protocol": "tcp", "started_at": "start"}
            with self.assertRaisesRegex(RuntimeError, "one-off session"):
                instance.finish_listener()
            listener.kill.assert_called_once()
            metadata = json.loads((Path(directory)/"tcp-listener.json").read_text())
            self.assertEqual(metadata["termination_reason"], "listener_exit_deadline")

    def test_client_failure_keeps_raw_error_command_and_times(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            args = ["iperf3", "-u"]
            proc = subprocess.CompletedProcess(args, 1, '{"error":"connection reset"}', "original stderr")
            with patch.object(lab.throughput, "run", return_value=proc):
                self.assertIs(instance.run_client(args, 18), proc)
            root = Path(directory)
            self.assertEqual((root/"udp.json").read_text(), proc.stdout)
            self.assertEqual((root/"udp.stderr.txt").read_text(), proc.stderr)
            info = json.loads((root/"udp-run.json").read_text())
            self.assertEqual((info["command"], info["exit_code"], info["json_error"]),
                             (args, 1, "connection reset"))
            self.assertLessEqual(info["started_at"], info["finished_at"])

    def test_timeout_keeps_partial_output_without_inventing_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            error = subprocess.TimeoutExpired("iperf3", 18, output=b'{"partial":1}', stderr=b"timed out")
            with patch.object(lab.throughput, "run", side_effect=error), self.assertRaises(subprocess.TimeoutExpired):
                instance.run_client(["iperf3"], 18)
            root = Path(directory)
            self.assertEqual((root/"tcp.json").read_text(), '{"partial":1}')
            self.assertEqual((root/"tcp.stderr.txt").read_text(), "timed out")
            self.assertIsNone(json.loads((root/"tcp-run.json").read_text())["exit_code"])

    def test_tcp_is_preserved_when_udp_fails_and_sessions_are_sequential(self):
        tcp = lab.throughput.SubtestResult("ok", details={"receiver_mbps": 4.5, "sender_mbps": 5,
            "target_mbps": 5, "receiver_duration_s": 6, "requested_duration_s": 6, "streams": 1})
        udp = lab.throughput.SubtestResult("error", "connection_failed", "controlled test failure", 1)
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            events = []
            with patch.object(instance, "start_listener", side_effect=lambda p: events.append("start-"+p)), \
                 patch.object(instance, "finish_listener", side_effect=lambda abort=False: events.append("finish")), \
                 patch.object(instance, "snapshot", return_value=BASELINE), \
                 patch.object(lab.throughput, "_subtest", side_effect=[tcp, udp]) as subtest:
                with self.assertRaisesRegex(RuntimeError, "udp failed"):
                    instance.measure(6)
            self.assertEqual(events, ["start-tcp", "finish", "start-udp", "finish"])
            self.assertEqual(subtest.call_count, 2)
            metrics = json.loads((Path(directory)/"throughput.json").read_text())
            self.assertEqual(metrics["test_status"], "partial")
            self.assertEqual(metrics["tcp_mbps"], 4.5)
            self.assertIsNone(metrics["udp_mbps"])
            self.assertEqual(metrics["udp_requested_duration_seconds"], 6)

    def test_tcp_error_stops_without_starting_udp(self):
        failure = lab.throughput.SubtestResult("error", "timeout", "controlled timeout")
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            with patch.object(instance, "start_listener") as start, \
                 patch.object(instance, "finish_listener"), \
                 patch.object(instance, "snapshot", return_value=BASELINE), \
                 patch.object(lab.throughput, "_subtest", return_value=failure):
                with self.assertRaises(RuntimeError):
                    instance.measure(6)
            start.assert_called_once_with("tcp")
            metrics = json.loads((Path(directory)/"throughput.json").read_text())
            self.assertEqual(metrics["udp_test_status"], "skipped")

    def test_listener_cleanup_error_does_not_prevent_owned_resource_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            instance.listener_info = {"protocol": "tcp"}
            instance.peer_created = instance.namespace_created = True
            with patch.object(instance, "finish_listener", side_effect=RuntimeError("listener cleanup failed")), \
                 patch.object(instance, "restore"), patch.object(lab, "command", return_value="") as run:
                with self.assertRaisesRegex(RuntimeError, "listener cleanup failed"):
                    instance.close()
            self.assertEqual(run.call_count, 2)
            self.assertIn("listener cleanup failed", json.loads((Path(directory)/"cleanup.json").read_text())["errors"])

    def test_private_six_second_profile_does_not_relax_production_duration_limit(self):
        with self.assertRaises(ValueError):
            lab.throughput.validate_settings(lab.SERVER_IP, tcp_duration=6, allowed_hosts=lab.SERVER_IP)
        with tempfile.TemporaryDirectory() as directory:
            instance = lab.NetworkLab(directory)
            for duration in (0, 11, True, 6.0):
                with self.subTest(duration=duration), self.assertRaises(ValueError):
                    instance.measure(duration)

    def test_existing_raw_logs_are_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"tcp.json").write_text("original")
            instance = lab.NetworkLab(directory)
            with patch.object(lab.throughput, "run", return_value=subprocess.CompletedProcess([], 1, "new", "")), \
                 self.assertRaises(FileExistsError):
                instance.run_client(["iperf3"], 18)
            self.assertEqual((root/"tcp.json").read_text(), "original")


class LegacyFaultScriptTests(unittest.TestCase):
    def test_live_shaping_and_reset_never_call_tc_mutation(self):
        names = [p.name for p in Path("/sys/class/net").iterdir() if p.name != "lo"]
        if not names:
            self.skipTest("No physical interface available for read-only validation")
        iface = names[0]
        script = lab.ROOT / "scripts/fault_test.sh"
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            (directory / "ip").write_text('#!/bin/sh\nprintf \'[{"dev":"' + iface + '"}]\\n\'\n')
            (directory / "tc").write_text('#!/bin/sh\n[ "$1" = qdisc ] && [ "$2" = show ] || exit 99\nprintf "qdisc pfifo_fast 0: root\\n"\n')
            for p in directory.iterdir():
                p.chmod(0o700)
            for scenario in ("latency", "loss", "mixed", "reset"):
                env = {**os.environ, "PATH": str(directory) + os.pathsep + os.environ["PATH"]}
                result = subprocess.run(["bash", str(script), scenario, iface, "--yes"], env=env,
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("shaping and reset are disabled", result.stderr)


if __name__ == "__main__":
    unittest.main()
