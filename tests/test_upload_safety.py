import copy
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock, patch

from netdoctor import main
from netdoctor.api import client, upload_guard, _http_worker
from netdoctor.config import load


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.saved.append(payload)
        mode=self.server.mode
        if mode=='lost':
            self.connection.shutdown(socket.SHUT_RDWR)
            self.connection.close()
            return
        if mode=='wait':
            time.sleep(0.4)
        self.send_response(200)
        body=b'{"id":901}'
        self.send_header('Content-Length', str(100 if mode=='truncated' else len(body)))
        self.end_headers()
        try:
            if mode=='truncated':
                self.wfile.write(b'{')
                self.wfile.flush()
                self.close_connection=True
            elif mode=='drip':
                for byte in body:
                    self.wfile.write(bytes([byte]));self.wfile.flush();time.sleep(0.07)
            else:
                self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def log_message(self,*args):
        pass


class UploadSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.server.saved=[];self.server.mode='ok'
        self.thread=threading.Thread(target=lambda:self.server.serve_forever(poll_interval=0.01),daemon=True)
        self.thread.start();self.addCleanup(self.cleanup_server)
        self.config={'server_url':f'http://127.0.0.1:{self.server.server_port}','api_key':'unit-key',
                     'data_dir':Path(self.temp.name),'http_connect_timeout_seconds':0.1,
                     'http_read_timeout_seconds':0.1,'http_deadline_seconds':1.}
        self.payload={'schema_version':'1.0','agent_id':'unit-agent','timestamp':'2026-11-30T00:00:00+00:00',
                      'target_profile':{},'network':{},'metrics':{'tcp':{'captured_packets':0}},'collector_status':[]}

    def cleanup_server(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=1)

    def queued(self):
        return main.queue(self.config,self.payload)

    def record(self):
        return json.loads(next((self.config['data_dir']/'upload_state').glob('*.json')).read_text())

    def test_normal_post_acknowledges_one_id_and_removes_only_own_queue(self):
        path=self.queued();response=upload_guard.upload_one(self.config,path)
        self.assertEqual((response.status,response.body['id']),(200,901))
        self.assertEqual(len(self.server.saved),1)
        self.assertFalse(path.exists())
        self.assertEqual(self.record()['state'],'acknowledged')

    def test_lost_response_after_storage_blocks_every_repeat_and_keeps_original(self):
        self.server.mode='lost';path=self.queued();original=path.read_bytes()
        with self.assertRaises(client.TransportError):upload_guard.upload_one(self.config,path)
        self.assertEqual(self.record()['state'],'uncertain')
        self.assertEqual(path.read_bytes(),original)
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError,'replay blocked'):
                upload_guard.upload_one(self.config,path)
        self.assertEqual(len(self.server.saved),1)

    def test_read_timeout_after_storage_keeps_queue_and_prevents_replay(self):
        self.server.mode='wait';path=self.queued()
        with self.assertRaises(client.TransportError) as error:upload_guard.upload_one(self.config,path)
        self.assertTrue(error.exception.may_have_been_sent)
        self.assertEqual(self.record()['state'],'uncertain')
        self.assertTrue(path.exists())
        count,errors=main.upload_pending(self.config)
        self.assertEqual(count,0);self.assertTrue(errors)
        self.assertEqual(len(self.server.saved),1)

    def test_overall_deadline_interrupts_body_despite_continuous_small_reads(self):
        self.server.mode='drip';path=self.queued()
        self.config.update(http_read_timeout_seconds=0.2,http_deadline_seconds=0.3)
        started=time.monotonic()
        with self.assertRaises(client.TransportError):upload_guard.upload_one(self.config,path)
        self.assertLess(time.monotonic()-started,1.5)
        self.assertEqual(self.record()['state'],'uncertain')
        self.assertEqual(len(self.server.saved),1)

    def test_truncated_success_response_is_uncertain_not_an_ack(self):
        self.server.mode='truncated';path=self.queued()
        with self.assertRaises(client.TransportError):upload_guard.upload_one(self.config,path)
        self.assertTrue(path.exists())
        self.assertEqual(self.record()['state'],'uncertain')

    def test_http_success_without_id_is_not_sufficient_to_delete_queue(self):
        path=self.queued()
        with patch.object(client,'send',return_value=client.Response(200,{})):
            with self.assertRaisesRegex(RuntimeError,'without a Measurement ID'):
                upload_guard.upload_one(self.config,path)
        self.assertTrue(path.exists())
        self.assertEqual(self.record()['state'],'uncertain')

    def test_renamed_duplicate_payload_is_also_blocked_after_success(self):
        upload_guard.upload_one(self.config,self.queued())
        other=self.queued()
        with self.assertRaisesRegex(RuntimeError,'replay blocked'):upload_guard.upload_one(self.config,other)
        self.assertEqual(len(self.server.saved),1)

    def test_only_exact_authenticated_get_data_can_clear_uncertainty(self):
        self.server.mode='lost';path=self.queued()
        with self.assertRaises(client.TransportError):upload_guard.upload_one(self.config,path)
        bad=copy.deepcopy(self.payload);bad.update(id=901);bad['metrics']['tcp']['captured_packets']=1
        with self.assertRaises(ValueError):upload_guard.confirm_saved(self.config,path,bad)
        self.assertTrue(path.exists())
        stored={**self.payload,'id':901,'timestamp':'2026-11-30T00:00:00Z'}
        upload_guard.confirm_saved(self.config,path,stored)
        self.assertFalse(path.exists())
        self.assertEqual(self.record()['state'],'verified_saved')
        self.assertEqual(len(self.server.saved),1)

    def test_boolean_is_not_a_matching_numeric_zero(self):
        bad=copy.deepcopy(self.payload);bad['metrics']['tcp']['captured_packets']=False
        self.assertFalse(upload_guard.matches_measurement(self.payload,bad))

    def test_unknown_sending_state_is_not_replayed_after_restart(self):
        path=self.queued();_directory,ledger=upload_guard._paths(self.config,self.payload)
        upload_guard._write(ledger,{'state':'sending'})
        with self.assertRaisesRegex(RuntimeError,'replay blocked'):upload_guard.upload_one(self.config,path)
        self.assertEqual(len(self.server.saved),0)

    def test_unattended_batch_and_new_diagnosis_are_blocked_with_pending(self):
        self.queued();self.queued()
        self.assertEqual(main.upload_pending(self.config)[0],0)
        with patch.object(main,'load',return_value=self.config),patch.object(main,'agent_id',return_value='unit-agent'), \
             patch.object(main,'diagnose') as diagnose,patch('sys.stderr',new=io.StringIO()):
            self.assertEqual(main.main(['diagnose']),1)
        diagnose.assert_not_called()
        self.assertEqual(len(self.server.saved),0)

    def test_connect_failure_is_known_not_sent_but_never_loops(self):
        path=self.queued()
        with patch.object(client,'send',side_effect=client.TransportError('refused',may_have_been_sent=False)) as send:
            with self.assertRaises(client.TransportError):upload_guard.upload_one(self.config,path)
        self.assertEqual(send.call_count,1)
        self.assertEqual(self.record()['state'],'not_sent')
        self.assertTrue(path.exists())


class TransportAndProfileTests(unittest.TestCase):
    def test_worker_uses_separate_connect_and_read_limits_once(self):
        spec={'scheme':'http','host':'127.0.0.1','port':8000,'method':'POST','path':'/x',
              'headers':{},'body':'{}','connect_timeout':5,'read_timeout':180,'deadline':210}
        connection=Mock();response=connection.getresponse.return_value
        response.status=200;response.length=0;response.read.side_effect=[b'{}',b'']
        output=io.StringIO()
        with patch.object(_http_worker.sys,'stdin',io.StringIO(json.dumps(spec))), \
             patch.object(_http_worker.sys,'stdout',output), \
             patch.object(_http_worker.signal,'signal'),patch.object(_http_worker.signal,'setitimer'), \
             patch.object(_http_worker.http.client,'HTTPConnection',return_value=connection) as cls:
            _http_worker.main()
        self.assertEqual(cls.call_args.kwargs['timeout'],5)
        connection.sock.settimeout.assert_called_once_with(180)
        connection.request.assert_called_once()
        self.assertEqual(json.loads(output.getvalue())['status'],200)

    def test_timeouts_are_validated_and_registration_has_smaller_budget(self):
        self.assertEqual(client.timeouts({}),(5,180,210))
        self.assertEqual(client.timeouts({},registration=True),(5,10,15))
        for bad in (0,-1,True,float('nan'),float('inf'),'180'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                client.timeouts({'http_read_timeout_seconds':bad})

    def test_final_profile_is_opt_in_six_seconds_and_server_b_only(self):
        config=load(Path(__file__).resolve().parents[1]/'config.final-e2e.yaml')
        self.assertEqual(config['iperf_host'],'192.168.0.3')
        self.assertEqual(config['iperf_allowed_hosts'],'192.168.0.3')
        self.assertEqual((config['iperf_tcp_duration'],config['iperf_udp_duration']),(6,6))
        self.assertEqual((config['iperf_tcp_bitrate_mbps'],config['iperf_udp_bitrate_mbps']),(5,2))
        self.assertFalse(config['iperf_enabled']);self.assertFalse(config['tcp_probe_enabled'])
        self.assertEqual(client.timeouts(config),(5,180,210))

    def test_committed_unit_matches_six_hundred_second_recommendation(self):
        text=(Path(__file__).resolve().parents[1]/'systemd/netdoctor-agent.service').read_text()
        self.assertIn('Type=oneshot',text)
        self.assertIn('TimeoutStartSec=600',text)


if __name__=='__main__':
    unittest.main()
