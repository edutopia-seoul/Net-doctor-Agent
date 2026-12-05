"""One authorized measurement; POST is never retried without reconciliation."""
import datetime,hashlib,json,os,pwd,shlex,sys,time,urllib.request,urllib.error
from pathlib import Path
root=Path('/home/ikeawolf/NetDoctor-Agent');out=root/'data/validation/link_layer_integration_2026-11-30'
for line in Path('/etc/netdoctor-agent.env').read_text().splitlines():
 if line.strip() and not line.lstrip().startswith('#') and '=' in line:
  k,v=line.split('=',1);parts=shlex.split(v);os.environ[k.strip()]=parts[0] if parts else ''
account=pwd.getpwnam('ikeawolf');os.setgroups(os.getgrouplist(account.pw_name,account.pw_gid));os.setgid(account.pw_gid);os.setuid(account.pw_uid);os.umask(0o077)
sys.path.insert(0,str(root));sys.path.insert(0,str(root/'tests'))
from netdoctor import main
from netdoctor.config import load
from test_link_layer_contract import validate_wire
config=load();assert config['server_url']=='http://192.168.0.3:8000'
config['iperf_enabled']=False;config['tcp_probe_enabled']=True
identity=main.agent_id(config);assert identity=='549dc09b-4438-4e02-ad3b-2e70c4110b95'
assert not list((config['data_dir']/'pending').glob('*.json'))
def save(name,value):
 with (out/name).open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
def get(path):
 request=urllib.request.Request(config['server_url']+path,headers={'X-NetDoctor-Key':config['api_key']})
 with urllib.request.urlopen(request,timeout=20) as response:return json.load(response)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
previous=get('/api/v1/measurements?agent_id='+identity+'&limit=200');save('server_before.json',previous)
old={r['id']:digest(r) for r in previous if 21<=r['id']<=51};assert len(old)==31
info=main.interface.collect(config);assert info['network']['default_interface']=='enp1s0'
print('Running the single diagnosis: link_layer and controlled Probe enabled; iperf3 disabled.',flush=True)
diag={};measurement=main.diagnose(config,identity,info,output=True,diagnostics=diag)
save('collector_diagnostics.json',diag);save('measurement.json',measurement)
link=measurement['metrics']['link_layer'];validate_wire(link)
assert next(s for s in measurement['collector_status'] if s['name']=='link_layer')['status']==link['status']
save('contract_validation.json',{'link_layer_valid':True,'schema_version':measurement['schema_version'],'counter_interval_valid':link['counter_interval_valid'],'counter_invalid_reason':link['counter_invalid_reason'],'post_will_follow_counter_end':True})
print('Link sample completed:',json.dumps(link),flush=True)
pending=main.queue(config,measurement)
post={'attempts':1,'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pending_filename':pending.name}
request=urllib.request.Request(config['server_url']+'/api/v1/measurements',data=json.dumps(measurement,allow_nan=False).encode(),headers={'Content-Type':'application/json','X-NetDoctor-Key':config['api_key']},method='POST')
body=None
try:
 with urllib.request.urlopen(request,timeout=120) as response:post['http_status']=response.status;body=json.load(response)
except urllib.error.HTTPError as exc:post.update(http_status=exc.code,error=exc.reason,response_body=exc.read().decode(errors='replace'))
except (OSError,TimeoutError) as exc:post.update(http_status=None,error=type(exc).__name__,message=str(exc))
post['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();save('post_result.json',post)
if body is not None:save('post_response.json',body)
# Normal path takes the actual ID in POST response; timeout path reconciles timestamp instead.
confirmed=None;deadline=time.monotonic()+60
if body and isinstance(body.get('id'),int):confirmed=get('/api/v1/measurements/'+str(body['id']))
while confirmed is None and time.monotonic()<deadline:
 records=get('/api/v1/measurements?agent_id='+identity+'&limit=200')
 matches=[r for r in records if datetime.datetime.fromisoformat(r['timestamp'])==datetime.datetime.fromisoformat(measurement['timestamp'])]
 if len(matches)>1:raise RuntimeError('Duplicate timestamp observed; no additional POST sent')
 if matches:confirmed=get('/api/v1/measurements/'+str(matches[0]['id']));break
 if post.get('http_status') in (400,401,403,422):break
 time.sleep(2)
if confirmed is None:raise RuntimeError('Storage unconfirmed; pending retained and no retry performed')
mid=confirmed['id'];assert confirmed['agent_id']==identity
assert datetime.datetime.fromisoformat(confirmed['timestamp'])==datetime.datetime.fromisoformat(measurement['timestamp'])
save('get_measurement.json',confirmed)
assert json.loads(pending.read_text())['timestamp']==measurement['timestamp'];pending.unlink()
def canonical_link(value):
 value=dict(value)
 for field in ('sample_started_at','sample_finished_at'):
  if value.get(field) is not None:value[field]=datetime.datetime.fromisoformat(value[field].replace('Z','+00:00'))
 return value
stored=confirmed['metrics']['link_layer'];validate_wire(stored)
comparison={'link_layer':canonical_link(link)==canonical_link(stored),'other_collectors':all(confirmed['metrics'][k]==v for k,v in measurement['metrics'].items() if k!='link_layer'),'collector_status':confirmed['collector_status']==measurement['collector_status']}
save('post_get_comparison.json',comparison);assert all(comparison.values()),comparison
layers=get(f'/api/v1/measurements/{mid}/network-layers?policy_version=network-layer-v1.1');save('network_layers_v1_1.json',layers);assert layers['policy_version']=='network-layer-v1.1'
diagnosis=get(f'/api/v1/diagnoses/{mid}');save('diagnosis.json',diagnosis)
version=confirmed['health_score']['score_version'];score=get(f'/api/v1/measurements/{mid}/health-score?score_version={version}');save('health_score.json',score)
history=get(f'/api/v1/agents/{identity}/history?limit=100&score_version={version}');save('history.json',history);assert any(r['id']==mid for r in history)
after=get('/api/v1/measurements?agent_id='+identity+'&limit=200');save('server_after.json',after)
assert old=={r['id']:digest(r) for r in after if r['id'] in old}
summary={'measurement_id':mid,'post_http_status':post.get('http_status'),'post_attempts':1,'fields_match':comparison,'link_layer':link,'network_layer_policy':layers['policy_version'],'layer_results':[{k:l.get(k) for k in ('layer_number','assessment_status','data_quality','assessment_basis')} for l in layers['layers'] if l['layer_number'] in (1,2)],'rule_severity':diagnosis['rule_diagnosis']['severity'],'ai_available':diagnosis['ai_diagnosis']['available'],'health_score':confirmed['health_score']['overall'],'history_confirmed':True,'old_ids_21_to_51_hashes_unchanged':True,'pending_count':len(list((config['data_dir']/'pending').glob('*.json'))),'additional_iperf_tests':0}
save('integration_summary.json',summary)
print('INTEGRATION COMPLETE',json.dumps(summary,ensure_ascii=False),flush=True)
