"""Wire tests against captured deployment schemas and the supplied cross-field contract."""
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from netdoctor import main
from netdoctor.config import DEFAULTS
from netdoctor.collectors import link_layer as core, link_layer_payload as link

FIXTURE = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/link_layer_openapi.json').read_text())


def validate_schema(value, schema):
    if '$ref' in schema:
        return validate_schema(value, FIXTURE['schemas'][schema['$ref'].rsplit('/', 1)[1]])
    if 'anyOf' in schema:
        for candidate in schema['anyOf']:
            try:
                validate_schema(value, candidate)
                return
            except AssertionError:
                pass
        raise AssertionError('no matching schema variant')
    kind = schema.get('type')
    assert {'null':value is None, 'object':isinstance(value, dict), 'string':isinstance(value, str),
            'boolean':type(value) is bool, 'integer':type(value) is int,
            'number':type(value) in (int,float)}[kind], (kind,value)
    if 'enum' in schema:
        assert value in schema['enum']
    if 'const' in schema:
        assert value == schema['const']
    if kind == 'object':
        assert set(schema.get('required', [])) <= set(value)
        if schema.get('additionalProperties') is False:
            assert set(value) <= set(schema['properties'])
        for key,item in value.items():
            if key in schema.get('properties',{}):
                validate_schema(item,schema['properties'][key])
    elif kind in ('number','integer'):
        assert math.isfinite(value)
        assert value >= schema.get('minimum',float('-inf'))
        assert value > schema.get('exclusiveMinimum',float('-inf'))
        assert value <= schema.get('maximum',float('inf'))
        if kind == 'integer':
            # The textual contract supplies the exact bound rounded in OpenAPI's float.
            assert value <= FIXTURE['documented_uint64_max']
    elif kind == 'string':
        assert schema.get('minLength',0) <= len(value) <= schema.get('maxLength',float('inf'))
        if 'pattern' in schema:
            assert re.fullmatch(schema['pattern'],value)
        if schema.get('format') == 'date-time':
            assert datetime.fromisoformat(value.replace('Z','+00:00')).utcoffset() is not None


def validate_wire(payload):
    validate_schema(payload,FIXTURE['schemas']['LinkLayerMetrics'])
    physical=('carrier','operstate','speed_mbps','duplex')
    counters=('counters_before','counters_after','counters_delta')
    if payload['status'] in ('error','skipped'):
        assert all(payload.get(k) is None for k in physical)
        assert all(payload.get(k) is None or all(v is None for v in payload[k].values()) for k in counters)
        if payload['status']=='skipped':
            assert all(payload.get(k) is None for k in ('sample_started_at','sample_finished_at','duration_seconds'))
        return
    valid=payload.get('counter_interval_valid')
    if valid is True:
        assert payload['interface'] and payload['counter_invalid_reason'] is None
        first=datetime.fromisoformat(payload['sample_started_at'].replace('Z','+00:00'))
        last=datetime.fromisoformat(payload['sample_finished_at'].replace('Z','+00:00'))
        seconds=(last-first).total_seconds()
        assert seconds>0 and abs(seconds-payload['duration_seconds'])<=0.01
        before,after=payload['counters_before'],payload['counters_after']
        pairs=[k for k in core.COUNTERS if before.get(k) is not None and after.get(k) is not None]
        assert pairs
        for key in pairs:
            assert after[key]>=before[key]
        for key,value in (payload.get('counters_delta') or {}).items():
            if value is not None:
                assert key in pairs and value==after[key]-before[key]
    else:
        assert payload.get('counters_delta') is None
        if valid is False:
            assert payload.get('counter_invalid_reason','').strip()


def snapshots():
    identity=core.Identity('eth9',7,'/sys/devices/pci/net/eth9',123,'boot-a')
    before=core.Snapshot(identity,True,'2026-11-30T00:00:00+00:00',100.,'ethernet',True,'up',100,'full',
                         dict(rx_packets=1000,tx_packets=2000,rx_errors=8,tx_errors=3,rx_dropped=10,tx_dropped=4),2,())
    after=replace(before,sampled_at='2026-11-30T00:00:10+00:00',monotonic_seconds=110.,
                  counters={**before.counters,'rx_packets':1100,'tx_packets':2090})
    return before,after


class LinkPayloadTests(unittest.TestCase):
    def test_complete_payload_matches_deployment_and_preserves_zero(self):
        payload=link.to_metrics(*snapshots())
        validate_wire(payload)
        self.assertEqual(payload['status'],'ok')
        self.assertIs(payload['counter_interval_valid'],True)
        self.assertEqual(payload['counters_delta'],dict(rx_packets=100,tx_packets=90,rx_errors=0,
                                                      tx_errors=0,rx_dropped=0,tx_dropped=0))
        self.assertEqual(payload['counters_before']['rx_errors'],8)

    def test_down_and_false_are_successful_observations(self):
        before,after=snapshots()
        payload=link.to_metrics(before,replace(after,carrier=False,operstate='down'))
        self.assertEqual(payload['status'],'ok')
        self.assertIs(payload['carrier'],False)
        validate_wire(payload)

    def test_some_missing_counters_keep_other_valid_pairs(self):
        before,after=snapshots()
        after=replace(after,counters={**after.counters,'rx_errors':None})
        payload=link.to_metrics(before,after)
        self.assertEqual(payload['status'],'partial')
        self.assertIs(payload['counter_interval_valid'],True)
        self.assertIsNone(payload['counter_invalid_reason'])
        self.assertIsNone(payload['counters_delta']['rx_errors'])
        self.assertEqual(payload['counters_delta']['tx_errors'],0)
        validate_wire(payload)

    def test_counter_decrease_keeps_endpoints_and_nulls_whole_delta(self):
        before,after=snapshots()
        after=replace(after,counters={**after.counters,'rx_packets':5})
        payload=link.to_metrics(before,after)
        self.assertFalse(payload['counter_interval_valid'])
        self.assertEqual(payload['counter_invalid_reason'],'counter_decreased')
        self.assertEqual(payload['counters_before']['rx_packets'],1000)
        self.assertEqual(payload['counters_after']['rx_packets'],5)
        self.assertIsNone(payload['counters_delta'])
        validate_wire(payload)

    def test_counter_uint64_bound_and_strict_types(self):
        before,after=snapshots()
        for invalid in (True,'100',-1,1.5,2**64):
            with self.subTest(invalid=invalid):
                payload=link.to_metrics(before,replace(after,counters={**after.counters,'rx_packets':invalid}))
                self.assertIsNone(payload['counters_after']['rx_packets'])
                self.assertTrue(payload['counter_interval_valid'])
                validate_wire(payload)
        before=replace(before,counters={**before.counters,'rx_packets':2**64-1})
        after=replace(after,counters={**after.counters,'rx_packets':2**64-1})
        payload=link.to_metrics(before,after)
        self.assertEqual(payload['counters_delta']['rx_packets'],0)
        validate_wire(payload)

    def test_clock_adjustment_does_not_rewrite_observed_duration(self):
        before,after=snapshots()
        for finished in ('2026-11-30T00:00:11Z','2026-11-29T23:59:59Z'):
            with self.subTest(finished=finished):
                payload=link.to_metrics(before,replace(after,sampled_at=finished))
                self.assertEqual(payload['duration_seconds'],10.)
                self.assertIn('invalid_timing',payload['counter_invalid_reason'])
                self.assertFalse(payload['counter_interval_valid'])
                self.assertIsNone(payload['counters_delta'])
                validate_wire(payload)

    def test_small_wall_clock_difference_within_tolerance_is_valid(self):
        before,after=snapshots()
        payload=link.to_metrics(before,replace(after,sampled_at='2026-11-30T00:00:10.009Z'))
        self.assertTrue(payload['counter_interval_valid'])
        validate_wire(payload)

    def test_missing_or_naive_utc_timestamp_invalidates_interval(self):
        before,after=snapshots()
        for value in (None,'2026-11-30T00:00:10','invalid'):
            with self.subTest(value=value):
                payload=link.to_metrics(before,replace(after,sampled_at=value))
                self.assertIsNone(payload['sample_finished_at'])
                self.assertFalse(payload['counter_interval_valid'])
                validate_wire(payload)

    def test_bad_duration_becomes_null_not_zero_or_nan(self):
        before,after=snapshots()
        for value in (100.,99.,float('nan'),float('inf')):
            with self.subTest(value=value):
                payload=link.to_metrics(before,replace(after,monotonic_seconds=value))
                self.assertIsNone(payload['duration_seconds'])
                self.assertIsNone(payload['counters_delta'])
                validate_wire(payload)

    def test_interface_change_uses_actual_end_interface_and_invalidates_interval(self):
        before,after=snapshots()
        after=replace(after,identity=replace(after.identity,name='eth10'))
        payload=link.to_metrics(before,after)
        self.assertEqual(payload['interface'],'eth10')
        self.assertIn('interface_changed',payload['counter_invalid_reason'])
        self.assertFalse(payload['counter_interval_valid'])
        validate_wire(payload)

    def test_recreated_interface_has_an_observational_reason(self):
        before,after=snapshots()
        after=replace(after,identity=replace(after.identity,inode=456))
        payload=link.to_metrics(before,after)
        self.assertIn('interface_recreated',payload['counter_invalid_reason'])
        validate_wire(payload)

    def test_all_counter_pairs_missing_never_declares_valid(self):
        before,after=snapshots()
        payload=link.to_metrics(replace(before,counters={}),replace(after,counters={}))
        self.assertFalse(payload['counter_interval_valid'])
        self.assertIn('no_counter_pair',payload['counter_invalid_reason'])
        validate_wire(payload)

    def test_missing_physical_values_remain_null(self):
        before,after=snapshots()
        after=replace(after,carrier=0,operstate='not-a-state',speed_mbps=-1,duplex=None)
        payload=link.to_metrics(before,after)
        for key in ('carrier','operstate','speed_mbps','duplex'):
            self.assertIsNone(payload[key])
        self.assertEqual(payload['status'],'partial')
        self.assertTrue(payload['counter_interval_valid'])
        validate_wire(payload)

    def test_only_one_snapshot_keeps_observations_and_omits_delta(self):
        before,after=snapshots()
        payload=link.to_metrics(before,None)
        self.assertEqual(payload['status'],'partial')
        self.assertEqual(payload['carrier'],before.carrier)
        self.assertIsNone(payload['counters_after'])
        self.assertFalse(payload['counter_interval_valid'])
        validate_wire(payload)

    def test_error_payload_has_no_observations(self):
        payload=link.to_metrics(None,None,interface='eth9')
        self.assertEqual(payload['status'],'error')
        self.assertIs(payload['counter_interval_valid'],False)
        validate_wire(payload)

    def test_skipped_payload_has_no_fake_zero_false_or_timestamps(self):
        payload=link.empty(interface='eth9')
        self.assertIsNone(payload['carrier'])
        self.assertIsNone(payload['counter_interval_valid'])
        validate_wire(payload)

    def test_unknown_fields_are_rejected_by_deployed_fixture(self):
        payload=link.to_metrics(*snapshots())
        with self.assertRaises(AssertionError):
            validate_wire({**payload,'boot_id':'not-a-wire-field'})
        payload['counters_before']['unknown']=1
        with self.assertRaises(AssertionError):
            validate_wire(payload)

    def test_legacy_omission_and_null_are_explicitly_supported(self):
        self.assertNotIn('link_layer',FIXTURE['metrics_required'])
        self.assertIn({'type':'null'},FIXTURE['metrics_link_property']['anyOf'])


class DiagnosisWindowTests(unittest.TestCase):
    def test_start_end_use_actual_interface_and_keep_debug_identity_out_of_wire(self):
        before,after=snapshots();diagnostics={}
        with patch.object(core,'snapshot_network',side_effect=[before,after]) as sample, \
             patch.object(link,'current_network',return_value={'default_interface':'eth9'}):
            window=link.begin({'default_interface':'eth9'},diagnostics=diagnostics)
            payload=link.finish(window)
        self.assertEqual(sample.call_count,2)
        self.assertEqual(diagnostics['before']['identity']['ifindex'],7)
        self.assertNotIn('identity',payload)
        self.assertNotIn('boot_id',payload)
        validate_wire(payload)

    def test_window_failure_preserves_start_and_records_error_locally(self):
        before,_=snapshots();diagnostics={}
        with patch.object(core,'snapshot_network',side_effect=[before,OSError('end unavailable')]):
            window=link.begin({'default_interface':'eth9'},diagnostics=diagnostics)
            payload=link.finish(window,network={'default_interface':'eth9'})
        self.assertEqual(payload['status'],'partial')
        self.assertEqual(diagnostics['finish_error'],'end unavailable')
        self.assertIsNone(payload['counters_delta'])
        validate_wire(payload)

    def test_all_read_failures_are_error_not_false_carrier(self):
        with patch.object(core,'snapshot_network',side_effect=OSError('read failed')):
            payload=link.finish(link.begin({'default_interface':'eth9'}),network={'default_interface':'eth9'})
        self.assertEqual(payload['status'],'error')
        self.assertIsNone(payload['carrier'])
        validate_wire(payload)

    def test_end_route_timeout_preserves_start_without_crashing_diagnosis(self):
        before,_=snapshots()
        with patch.object(core,'snapshot_network',return_value=before), \
             patch.object(link,'current_network',side_effect=subprocess.TimeoutExpired('ip',2)):
            payload=link.finish(link.begin({'default_interface':'eth9'}))
        self.assertEqual(payload['status'],'partial')
        self.assertEqual(payload['counters_before'],before.counters)
        self.assertIsNone(payload['counters_after'])
        validate_wire(payload)

    def test_no_interface_skips_without_reading_an_unrelated_interface(self):
        with patch.object(core,'snapshot_network') as sample:
            payload=link.finish(link.begin({'default_interface':None}))
        sample.assert_not_called()
        self.assertEqual(payload['status'],'skipped')
        validate_wire(payload)

    def test_full_diagnosis_brackets_all_collectors_before_queue_and_post(self):
        payload=link.to_metrics(*snapshots());order=[]
        config={**DEFAULTS,'server_url':'http://192.168.0.3:8000','tcp_probe_enabled':True,
                'iperf_enabled':True,'iperf_host':'192.168.0.3'}
        info={'network':{'default_interface':'eth9','gateway':'192.0.2.1'}}
        with ExitStack() as stack:
            stack.enter_context(patch.object(main.link_layer,'begin',side_effect=lambda *a,**kw:order.append('begin')))
            stack.enter_context(patch.object(main.link_layer,'finish',side_effect=lambda *a,**kw:order.append('finish') or payload))
            for name in ('ping','dns','traceroute','http','tcp'):
                stack.enter_context(patch.object(getattr(main,name),'collect',side_effect=lambda *a,_name=name,**kw:order.append(_name) or {}))
            stack.enter_context(patch.object(main.tcp_probe,'collect',side_effect=lambda *a,**kw:order.append('probe') or {'status':'ok'}))
            stack.enter_context(patch.object(main.throughput,'collect_result',side_effect=lambda *a,**kw:order.append('iperf') or main.throughput.skipped_result()))
            result=main.diagnose(config,'test-agent',info,output=False)
        self.assertEqual(order,['begin','ping','ping','dns','traceroute','http','tcp','probe','iperf','finish'])
        self.assertEqual(result['metrics']['link_layer'],payload)
        status=next(s for s in result['collector_status'] if s['name']=='link_layer')
        self.assertEqual(status['status'],payload['status'])
        self.assertEqual(result['collector_status'][-1]['name'],'iperf3')
        with tempfile.TemporaryDirectory() as directory:
            config.update(data_dir=Path(directory),api_key='test-key')
            queued=main.queue(config,result)
            with patch('netdoctor.api.client.urllib.request.urlopen') as request:
                request.return_value.__enter__.return_value.status=200
                main.client.upload(config,json.loads(queued.read_text()))
            sent=json.loads(request.call_args.args[0].data)
        self.assertEqual(sent['metrics']['link_layer'],payload)
        validate_wire(sent['metrics']['link_layer'])


if __name__=='__main__':
    unittest.main()
