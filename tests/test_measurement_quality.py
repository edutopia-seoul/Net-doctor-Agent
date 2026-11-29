import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from netdoctor import main
from netdoctor.config import DEFAULTS
from netdoctor.collectors import dns, tcp_probe as probe

SCHEMAS = json.loads((Path(__file__).resolve().parents[1] /
                     'fixtures/measurement_quality_openapi.json').read_text())['components']['schemas']


def validate(value, schema):
    """Validate the types/constraints used by the captured deployment's quality schemas."""
    if '$ref' in schema:
        return validate(value, SCHEMAS[schema['$ref'].rsplit('/', 1)[1]])
    if 'anyOf' in schema:
        for variant in schema['anyOf']:
            try:
                validate(value, variant)
                return
            except AssertionError:
                pass
        raise AssertionError('no compatible schema variant')
    kind = schema.get('type')
    matches = {'null': value is None, 'boolean': type(value) is bool,
               'integer': type(value) is int, 'number': type(value) in (int, float),
               'string': isinstance(value, str), 'object': isinstance(value, dict)}
    assert kind is None or matches[kind], (kind, value)
    if 'enum' in schema:
        assert value in schema['enum']
    if kind == 'object':
        assert all(key in value for key in schema.get('required', []))
        if schema.get('additionalProperties') is False:
            assert set(value) <= set(schema.get('properties', {}))
        for key, child in schema.get('properties', {}).items():
            if key in value:
                validate(value[key], child)
    if kind in ('number', 'integer'):
        if 'minimum' in schema:
            assert value >= schema['minimum']
        if 'exclusiveMinimum' in schema:
            assert value > schema['exclusiveMinimum']
        if 'maximum' in schema:
            assert value <= schema['maximum']
    if kind == 'string':
        assert len(value) >= schema.get('minLength', 0)
        assert len(value) <= schema.get('maxLength', float('inf'))


def dig_output(rcode='NOERROR', answer=True, ms=0):
    return f';; ->>HEADER<<- opcode: QUERY, status: {rcode}, id: 1\n' + (
        'example.com. 60 IN A 192.0.2.10\n' if answer else '') + f';; Query time: {ms} msec\n'


class DNSQualityTests(unittest.TestCase):
    def test_dns_rcode_failures_are_not_transport_refusals(self):
        for rcode in ('REFUSED', 'SERVFAIL', 'NXDOMAIN'):
            result, _ = dns.classify(subprocess.CompletedProcess([], 0, dig_output(rcode), ''))
            self.assertEqual(result, {'status': 'dns_error', 'rcode': rcode, 'transport': 'udp'})

    def test_transport_refusal_and_timeout_and_no_answer_are_distinct(self):
        cases = [(9, 'communications error: connection refused', 'connection_refused'),
                 (9, 'communications error: timed out', 'timeout'),
                 (0, dig_output(answer=False), 'no_answer'), (1, 'unexpected tool error', 'error')]
        for code, text, expected in cases:
            with self.subTest(expected=expected):
                detail, _ = dns.classify(subprocess.CompletedProcess([], code, text, ''))
                self.assertEqual(detail['status'], expected)

    def test_real_zero_ms_preserved_and_failed_elapsed_is_null(self):
        results = [subprocess.CompletedProcess([], 0, dig_output(ms=0), ''),
                   subprocess.CompletedProcess([], 0, dig_output('REFUSED', ms=7), ''),
                   subprocess.CompletedProcess([], 0, dig_output(ms=8), '')]
        evidence = {}
        with patch.object(dns, 'run', side_effect=results) as run:
            data = dns.collect('example.com', diagnostics=evidence)
        self.assertEqual(data['system_ms'], 0)
        self.assertIsNone(data['cloudflare_ms'])
        self.assertEqual(data['query_success'], {'system': True, 'cloudflare': False, 'google': True})
        self.assertIn('REFUSED', evidence['cloudflare']['stdout'])
        self.assertTrue(all('+notcp' in c.args[0] and '+ignore' in c.args[0] for c in run.call_args_list))
        validate(data, SCHEMAS['DNSMetrics'])

    def test_all_failure_details_are_preserved(self):
        with patch.object(dns, 'run', return_value=subprocess.CompletedProcess([], 9, '', 'connection refused')):
            data = dns.collect('example.com')
        self.assertEqual(len(data['resolver_results']), 3)
        self.assertFalse(any(data['query_success'].values()))
        self.assertTrue(all(v['status'] == 'connection_refused' for v in data['resolver_results'].values()))

    def test_subprocess_timeout_retains_raw_error_locally(self):
        evidence = {}
        error = subprocess.TimeoutExpired('dig', 5, output=b'partial', stderr=b'original timeout')
        with patch.object(dns, 'run', side_effect=error):
            data = dns.collect('example.com', diagnostics=evidence)
        self.assertEqual(data['resolver_results']['system']['status'], 'timeout')
        self.assertEqual(evidence['system']['stderr'], 'original timeout')

    def test_missing_dig_is_skipped_with_unmeasured_transport(self):
        with patch.object(dns, 'run', side_effect=FileNotFoundError('dig')):
            data = dns.collect('example.com')
        self.assertEqual(data['resolver_results']['system'], {'status': 'skipped', 'rcode': None, 'transport': None})


LOCAL = '192.168.0.4'


def packet(port=10000, flags=('', '', '', '0', ''), reverse=False, host=probe.HOST):
    endpoints = (host, LOCAL, 8000, port) if reverse else (LOCAL, host, port, 8000)
    return '\t'.join(map(str, (*endpoints, *flags))) + '\n'


class ProbeTests(unittest.TestCase):
    def simulate(self, *, request=None, capture_error=None, count=20, route_iface='enp1s0'):
        clock = [100.0]
        sockets = []
        for index in range(count):
            sock = Mock()
            sock.getsockname.return_value = (LOCAL, 10000 + index)
            sockets.append(sock)
        capture = Mock(commands=[], errors={})
        capture.capture.poll.return_value = None
        capture.lines = [packet()] * 120
        capture.finish.side_effect = lambda deadline: clock.__setitem__(0, max(clock[0], 116.0))
        if capture_error:
            capture.start.side_effect = capture_error
        def health(sock, deadline):
            clock[0] += 0.1
            return request(sock, deadline, clock) if request else True
        evidence = {}
        with patch.object(probe, 'run', return_value=subprocess.CompletedProcess([], 0,
                          json.dumps([{'dev': route_iface, 'prefsrc': LOCAL}]), '')), \
             patch.object(probe.socket, 'socket', side_effect=sockets), \
             patch.object(probe, 'Capture', return_value=capture), \
             patch.object(probe, 'request_health', side_effect=health), \
             patch.object(probe.time, 'monotonic', side_effect=lambda: clock[0]), \
             patch.object(probe.time, 'sleep', side_effect=lambda n: clock.__setitem__(0, clock[0] + n)):
            result = probe.collect('enp1s0', requested_connections=count, diagnostics=evidence)
        return result, evidence, sockets, capture

    def test_twenty_distinct_sequential_connections_max_two_per_second(self):
        result, evidence, sockets, capture = self.simulate()
        self.assertEqual(result['successful_connections'], 20)
        self.assertEqual(result['status'], 'ok')
        starts = evidence['request_start_offsets_seconds']
        self.assertEqual(len(starts), 20)
        self.assertTrue(all(b - a >= 0.5 for a, b in zip(starts, starts[1:])))
        self.assertLessEqual(result['duration_seconds'], 20)
        self.assertEqual(len(set(evidence['local_ports'])), 20)
        for sock in sockets:
            sock.bind.assert_called_once_with((LOCAL, 0))
            self.assertTrue(sock.close.called)
        capture.close.assert_called_once()
        validate(result, SCHEMAS['ControlledTCPProbe'])

    def test_unauthorized_targets_and_invalid_connection_counts_never_open_socket(self):
        with patch.object(probe.socket, 'socket') as socket:
            for target in ('http://127.0.0.1/health', probe.TARGET+'?x=1', 'https://192.168.0.3:8000/health'):
                with self.assertRaises(ValueError):
                    probe.collect('enp1s0', target)
            for count in (0, 21, True, 1.5):
                with self.assertRaises(ValueError):
                    probe.collect('enp1s0', requested_connections=count)
            socket.assert_not_called()

    def test_exact_flows_both_directions_and_unrelated_traffic_excluded(self):
        lines = [packet(), packet(reverse=True), packet(port=20000), packet(host='192.168.0.9'),
                 'malformed\n', packet().replace('\t8000\t', '\t3001\t')]
        metrics = probe.parse_packets(lines, LOCAL, [10000])
        self.assertEqual(metrics['captured_packets'], 2)
        self.assertEqual(metrics['retransmissions'], 0)

    def test_retransmission_rate_uses_owned_packet_denominator_without_double_counting(self):
        lines = [packet(flags=('1', '1', '1', '1', '1')), packet(), packet(port=20000, flags=('1',)*5)]
        metrics = probe.parse_packets(lines, LOCAL, [10000])
        self.assertEqual(metrics, {'captured_packets': 2, 'retransmissions': 1, 'retransmission_pct': 50.0,
                                  'duplicate_ack': 1, 'rst': 1, 'zero_window': 1})

    def test_zero_capture_has_null_percentage(self):
        self.assertIsNone(probe.parse_packets([], LOCAL, [])['retransmission_pct'])

    def test_partial_connection_timeout_is_preserved_without_retry(self):
        counter = [0]
        def request(sock, deadline, clock):
            counter[0] += 1
            if counter[0] == 2:
                raise TimeoutError('controlled timeout')
            return True
        result, evidence, _, _ = self.simulate(request=request)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['successful_connections'], 19)
        self.assertEqual(evidence['attempted_connections'], 20)
        self.assertEqual(len(evidence['connection_errors']), 1)

    def test_slow_requests_stop_at_deadline(self):
        def request(sock, deadline, clock):
            clock[0] += 1.9
            raise TimeoutError('slow connection')
        result, evidence, _, _ = self.simulate(request=request)
        self.assertLess(evidence['attempted_connections'], 20)
        self.assertLessEqual(result['duration_seconds'], 20)

    def test_capture_start_failure_keeps_unmeasured_values_null_and_closes_sockets(self):
        result, _, sockets, capture = self.simulate(capture_error=TimeoutError('not ready'))
        self.assertEqual(result['status'], 'error')
        self.assertIsNone(result['captured_packets'])
        self.assertIsNone(result['successful_connections'])
        self.assertTrue(all(s.close.called for s in sockets))
        capture.close.assert_called_once()

    def test_wrong_route_never_starts_capture(self):
        result, evidence, sockets, capture = self.simulate(route_iface='other0')
        self.assertEqual(result['status'], 'error')
        capture.start.assert_not_called()
        self.assertFalse(any(s.bind.called for s in sockets))

    def test_request_connects_once_and_sends_no_authentication(self):
        sock = Mock()
        sock.recv.side_effect = [b'HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n{}', b'']
        self.assertTrue(probe.request_health(sock, probe.time.monotonic()+2))
        sock.connect.assert_called_once_with((probe.HOST, 8000))
        sent = sock.sendall.call_args.args[0]
        self.assertIn(b'Connection: close', sent)
        self.assertNotIn(b'Authorization', sent)
        self.assertNotIn(b'NetDoctor-Key', sent)

    def test_no_redirects_followed_and_response_size_bounded(self):
        sock = Mock()
        sock.recv.side_effect = [b'HTTP/1.1 302 Found\r\n\r\n', b'']
        self.assertFalse(probe.request_health(sock, probe.time.monotonic()+2))
        sock.recv.side_effect = [b'x'*4096]*5
        with self.assertRaisesRegex(RuntimeError, '16 KiB'):
            probe.request_health(sock, probe.time.monotonic()+2)

    def test_capture_has_no_disk_pcap_output_and_only_flag_fields(self):
        with patch.object(probe, 'executable', side_effect=lambda n:n):
            capture = probe.Capture('enp1s0', probe.flow_filter(LOCAL, [10000]))
        self.assertEqual(capture.commands[0][-2:], ['-w', '-'])
        self.assertIn('-p', capture.commands[0])
        self.assertNotIn('http', capture.commands[1])
        self.assertNotIn('tcp.payload', capture.commands[1])


class QualityIntegrationTests(unittest.TestCase):
    def test_cli_probe_opt_in_applies_to_one_diagnosis_only(self):
        with patch.object(main.interface, 'collect', return_value=None), \
             patch.object(main, 'diagnose', return_value={}) as diagnose, \
             patch.object(main, 'queue', return_value=Path('test.json')), \
             patch.object(main, 'agent_id', return_value='test'), \
             patch.object(main, 'upload_pending', return_value=(0, [])), patch('builtins.print'):
            main.main(['diagnose', '--with-tcp-probe'])
        self.assertTrue(diagnose.call_args.args[0]['tcp_probe_enabled'])
        self.assertFalse(DEFAULTS['tcp_probe_enabled'])

    def test_queue_and_upload_preserve_new_fields_and_nulls(self):
        data = {'schema_version':'1.0','timestamp':'2026-11-30T00:00:00+00:00',
                'metrics':{'tcp':{'captured_packets':30,'controlled_probe':probe.empty()},
                           'dns':{'system_ms':0,'cloudflare_ms':None,
                                  'query_success':{'system':True,'cloudflare':False},
                                  'resolver_results':{'cloudflare':{'status':'connection_refused',
                                                                    'rcode':None,'transport':'udp'}}}}}
        with tempfile.TemporaryDirectory() as directory:
            config = {'data_dir':Path(directory),'server_url':'http://127.0.0.1','api_key':'test-key'}
            path = main.queue(config, data)
            with patch('netdoctor.api.client.urllib.request.urlopen') as request:
                request.return_value.__enter__.return_value.status = 200
                main.client.upload(config, json.loads(path.read_text()))
            sent = json.loads(request.call_args.args[0].data)
        self.assertEqual(sent, data)

    def test_legacy_schema_and_new_nested_schema_coexist(self):
        validate({'captured_packets': 30, 'retransmission_pct': 0.0}, SCHEMAS['TCPMetrics'])
        data = main.empty_metrics()
        data['tcp']['controlled_probe'] = probe.empty()
        validate(data['tcp'], SCHEMAS['TCPMetrics'])
        validate(data['dns'], SCHEMAS['DNSMetrics'])
        with self.assertRaises(AssertionError):
            validate({**probe.empty(), 'status': 'unknown'}, SCHEMAS['ControlledTCPProbe'])
        with self.assertRaises(AssertionError):
            validate({**probe.empty(), 'captured_packets': True}, SCHEMAS['ControlledTCPProbe'])

    def test_probe_is_separate_and_runs_after_legacy_capture_before_iperf(self):
        config = {**DEFAULTS, 'server_url':'http://192.168.0.3:8000', 'tcp_probe_enabled':True,
                  'iperf_enabled':True,'iperf_host':'192.168.0.3'}
        info = {'network':{'default_interface':'enp1s0','gateway':None}}
        order = []
        with ExitStack() as stack:
            for name in ('ping','dns','traceroute','http'):
                stack.enter_context(patch.object(getattr(main,name), 'collect', return_value={}))
            stack.enter_context(patch.object(main.tcp,'collect',side_effect=lambda *a:order.append('legacy') or {'captured_packets':30}))
            stack.enter_context(patch.object(main.tcp_probe,'collect',side_effect=lambda *a,**kw:order.append('probe') or {**probe.empty('ok'),'captured_packets':200}))
            stack.enter_context(patch.object(main.throughput,'collect_result',side_effect=lambda *a,**kw:order.append('iperf') or main.throughput.skipped_result()))
            result = main.diagnose(config,'test-agent',info,output=False)
        self.assertEqual(order,['legacy','probe','iperf'])
        self.assertEqual(result['metrics']['tcp']['captured_packets'],30)
        self.assertEqual(result['metrics']['tcp']['controlled_probe']['captured_packets'],200)

    def test_dns_all_failure_still_reaches_measurement(self):
        info = {'network':{'default_interface':'enp1s0','gateway':None}}
        failed = {'system_ms':None,'query_success':{'system':False},
                  'resolver_results':{'system':{'status':'timeout','rcode':None,'transport':'udp'}}}
        with ExitStack() as stack:
            for mod in (main.ping,main.traceroute,main.http,main.tcp):
                stack.enter_context(patch.object(mod,'collect',return_value={}))
            stack.enter_context(patch.object(main.dns,'collect',return_value=failed))
            result=main.diagnose(DEFAULTS.copy(),'test',info,output=False)
        self.assertEqual(result['metrics']['dns'],failed)
        self.assertEqual(next(s['status'] for s in result['collector_status'] if s['name']=='dns'),'error')
        self.assertEqual(result['metrics']['tcp']['controlled_probe']['status'],'skipped')


if __name__ == '__main__':
    unittest.main()
