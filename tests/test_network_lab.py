import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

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
