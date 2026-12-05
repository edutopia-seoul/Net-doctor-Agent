"""Single-shot final verification. No registration/AI-regeneration/batch replay POST."""
from pathlib import Path
import datetime,json,hashlib,os,subprocess,sys,time,traceback
ROOT=Path('/home/ikeawolf/NetDoctor-Agent')
OUT=ROOT/'data/validation/final_end_to_end_2026-11-30'
HEAD=json.loads((OUT/'head_reproduction.json').read_text())
SOURCE=Path(HEAD['checkout'])
sys.path.insert(0,str(SOURCE))
from netdoctor import main
from netdoctor.config import load
from netdoctor.api import client,upload_guard
assert Path(main.__file__).resolve().is_relative_to(SOURCE)
os.umask(0o077)

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,value):
 with (OUT/name).open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
def state(**fields):
 p=OUT/'execution_state.json';old=json.loads(p.read_text()) if p.exists() else {}
 old.update(fields,updated_at=now());tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(old,indent=2)+'\n');os.replace(tmp,p)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
config=load(SOURCE/'config.final-e2e.yaml')
assert config['server_url']=='http://192.168.0.3:8000'
assert config['data_dir'].resolve()==ROOT/'data'
identity=(config['data_dir']/'agent-id').read_text().strip()
assert identity=='549dc09b-4438-4e02-ad3b-2e70c4110b95'
assert not list((config['data_dir']/'pending').glob('*.json'))
assert subprocess.run(['systemctl','is-enabled','netdoctor-agent.timer'],capture_output=True,text=True).stdout.strip()=='disabled'
assert subprocess.check_output(['timedatectl','show','-p','NTPSynchronized','--value'],text=True).strip()=='yes'
assert client.timeouts(config)==(5.,180.,210.)
config.update(iperf_enabled=True,tcp_probe_enabled=True)
assert config['iperf_host']=='192.168.0.3' and config['iperf_allowed_hosts']=='192.168.0.3'
assert (config['iperf_tcp_duration'],config['iperf_udp_duration'])==(6,6)
assert (config['iperf_tcp_bitrate_mbps'],config['iperf_udp_bitrate_mbps'])==(5,2)

def get(path):return client.get(config,path).body
# The exclusive claim survives process/terminal interruption and forbids a second collection.
with (OUT/'one_run_claim.json').open('x') as f:json.dump({'claimed_at':now(),'runtime_head':HEAD['runtime_commit']},f)
state(phase='preflight',measurement_posts=0,diagnoses=0)
try:
 agent=get('/api/v1/agents/'+identity);assert agent['agent_id']==identity
 before=get('/api/v1/measurements?agent_id='+identity+'&limit=200');save('server_before_run.json',before)
 old={r['id']:digest(r) for r in before if 21<=r['id']<=52};assert len(old)==32
 old_diagnosis=get('/api/v1/diagnoses/52');save('old_52_diagnosis_before_run.json',old_diagnosis)
 print('Latest server Measurement:',max(r['id'] for r in before),'Pending: 0; guarded single POST only.',flush=True)
 info=main.interface.collect(config)
 assert info['network']['default_interface']=='enp1s0' and info['network']['local_ip']=='192.168.0.4'
 save('network_information.json',{'network':info['network'],'interfaces':[{k:i.get(k) for k in ('name','state','kind','link_speed_mbps')} for i in info['interfaces']]})
 state(phase='collecting',diagnoses=1)
 started=time.monotonic();started_utc=now();diagnostics={}
 measurement=main.diagnose(config,identity,info,output=True,diagnostics=diagnostics)
 collected=time.monotonic();collector_seconds=collected-started
 save('measurement.json',measurement);save('collector_diagnostics.json',diagnostics)
 save('collection_timing.json',{'started_at':started_utc,'finished_at':now(),'collector_seconds':collector_seconds})
 pending=main.queue(config,measurement)
 state(phase='collected',timestamp=measurement['timestamp'],pending_filename=pending.name,collector_seconds=collector_seconds)
 if collector_seconds>360:raise RuntimeError('Collector execution exceeded360seconds; raw data retained and POST not sent')
 state(phase='posting',measurement_posts=1,post_started_at=now())
 post_started=time.monotonic();response=None;post_error=None
 try:response=upload_guard.upload_one(config,pending)
 except (OSError,RuntimeError,ValueError) as exc:post_error={'type':type(exc).__name__,'message':str(exc),'stage':getattr(exc,'stage',None)}
 post_finished=time.monotonic();http_seconds=post_finished-post_started
 save('post_result.json',{'http_status':response.status if response else None,'response_body':response.body if response else None,'error':post_error,'attempts':1,'http_call_seconds':http_seconds,'transport_seconds':response.elapsed_seconds if response else None,'diagnosis_to_post_outcome_seconds':post_finished-started})
 state(phase='querying_storage',post_finished_at=now(),http_seconds=http_seconds)
 confirmed=None
 if response and isinstance(response.body,dict) and type(response.body.get('id')) is int:
  confirmed=get('/api/v1/measurements/'+str(response.body['id']))
 else:
  # No POST retry. Authenticated GETs alone may reconcile first-commit storage.
  records=get('/api/v1/measurements?agent_id='+identity+'&limit=200')
  candidates=[r for r in records if upload_guard.canonical_time(r['timestamp'])==upload_guard.canonical_time(measurement['timestamp'])]
  if len(candidates)!=1:raise RuntimeError('Storage outcome uncertain; original/queue/ledger preserved; SERVER-B cross-check required')
  candidate=get('/api/v1/measurements/'+str(candidates[0]['id']))
  if not upload_guard.matches_measurement(measurement,candidate):raise RuntimeError('Timestamp candidate metrics mismatch; stop without any repeat POST')
  upload_guard.confirm_saved(config,pending,candidate);confirmed=candidate
 assert upload_guard.matches_measurement(measurement,confirmed),'Independent GET does not exactly match original metrics'
 mid=confirmed['id'];save('get_measurement.json',confirmed)
 state(phase='stored',measurement_id=mid)
 diagnosis=get(f'/api/v1/diagnoses/{mid}');save('diagnosis.json',diagnosis)
 score=get(f'/api/v1/measurements/{mid}/health-score?score_version=health-score-v1.1');save('health_score.json',score)
 lab=get(f'/api/v1/measurements/{mid}/performance');save('performance.json',lab)
 layers=get(f'/api/v1/measurements/{mid}/network-layers?policy_version=network-layer-v1.1');save('network_layers_v1_1.json',layers)
 history=get(f'/api/v1/agents/{identity}/history?limit=100&score_version=health-score-v1.1');save('history.json',history)
 after=get('/api/v1/measurements?agent_id='+identity+'&limit=200');save('server_after_run.json',after)
 old_after={r['id']:digest(r) for r in after if r['id'] in old};assert old==old_after,'Old Measurement response changed'
 saved_old_diagnosis=get('/api/v1/diagnoses/52');save('old_52_diagnosis_after_run.json',saved_old_diagnosis)
 assert digest(old_diagnosis)==digest(saved_old_diagnosis),'Old #52 diagnosis changed'
 created=[r['id'] for r in after if r['id'] not in {r['id'] for r in before}]
 matching=[r for r in after if upload_guard.canonical_time(r['timestamp'])==upload_guard.canonical_time(measurement['timestamp'])]
 assert created==[mid] and len(matching)==1,'Unexpected creation count or duplicate timestamp'
 ai=diagnosis['ai_diagnosis'];explanation=ai.get('explanation')
 ai_v2=bool(explanation and explanation.get('policy_version')=='ai-diagnosis-v2')
 generation=explanation.get('generation',{}) if explanation else {}
 save('ai_evidence.json',{'measurement_id':mid,'source':'stored GET diagnosis after new Measurement POST; no AI-analysis POST used','available':ai['available'],'new_stored_v2':ai_v2,'explanation_source':explanation.get('source') if explanation else None,'measured_facts':ai.get('measured_facts',[]),'observed_findings':explanation.get('observed_findings',[]) if explanation else [],'hypotheses':ai.get('hypotheses',[]),'possible_causes':explanation.get('possible_causes',[]) if explanation else [],'generation':generation})
 save('upload_ledger_final.json',[json.loads(p.read_text()) for p in (config['data_dir']/'upload_state').glob('*.json')])
 summary={'measurement_id':mid,'created_measurement_count':len(created),'post_attempts':1,'post_http_status':response.status if response else None,'post_error':post_error,'independent_get_exact_match':True,'duplicate_timestamp_count':len(matching),'collector_status':measurement['collector_status'],'metrics':measurement['metrics'],'rule':diagnosis['rule_diagnosis'],'health_score':score,'lab_policy':lab.get('policy_version'),'lab_status':lab.get('status'),'network_layer_policy':layers.get('policy_version'),'layer_statuses':[{k:l.get(k) for k in ('layer_number','assessment_status','data_quality')} for l in layers['layers']],'ai_v2_stored':ai_v2,'ai_available':ai['available'],'ai_explanation_source':explanation.get('source') if explanation else None,'ai_generation_metadata':generation,'collector_seconds':collector_seconds,'http_seconds':http_seconds,'diagnosis_to_post_outcome_seconds':post_finished-started,'end_to_end_including_verification_seconds':time.monotonic()-started,'old_21_to_52_hashes_preserved':True,'old_52_diagnosis_preserved':True,'pending_count':len(list((config['data_dir']/'pending').glob('*.json'))),'history_contains_new_id':any(r['id']==mid for r in history),'runtime_commit':HEAD['runtime_commit']}
 save('integration_summary.json',summary);state(phase='complete',measurement_id=mid,created_measurement_count=len(created))
 print('FINAL INTEGRATION COMPLETE',json.dumps({k:summary[k] for k in ('measurement_id','created_measurement_count','post_http_status','independent_get_exact_match','ai_v2_stored','ai_explanation_source','collector_seconds','http_seconds','pending_count')}),flush=True)
except BaseException as exc:
 state(phase='stopped',error=type(exc).__name__,message=str(exc),automatic_retry=False)
 save('stopped.json',{'error':type(exc).__name__,'message':str(exc),'traceback':traceback.format_exc(),'retry_performed':False})
 raise
