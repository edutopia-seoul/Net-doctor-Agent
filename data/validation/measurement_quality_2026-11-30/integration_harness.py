"""One authorized diagnosis/upload; never retries a Measurement POST."""
import datetime,hashlib,json,os,pwd,shlex,subprocess,sys,time,urllib.request,urllib.error
from pathlib import Path
ROOT=Path('/home/ikeawolf/NetDoctor-Agent');OUT=ROOT/'data/validation/measurement_quality_2026-11-30'
# Read credentials without displaying them; run all measurements as the ordinary Agent user.
for line in Path('/etc/netdoctor-agent.env').read_text().splitlines():
 if line.strip() and not line.lstrip().startswith('#') and '=' in line:
  name,value=line.split('=',1)
  parts=shlex.split(value);os.environ[name.strip()]=parts[0] if parts else ''
account=pwd.getpwnam('ikeawolf');os.setgroups(os.getgrouplist(account.pw_name,account.pw_gid));os.setgid(account.pw_gid);os.setuid(account.pw_uid)
os.umask(0o077);sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from netdoctor import main
from netdoctor.config import load
from test_measurement_quality import validate,SCHEMAS
config=load();assert config['server_url']=='http://192.168.0.3:8000'
config['tcp_probe_enabled']=True;config['iperf_enabled']=False
identity=main.agent_id(config);assert identity=='549dc09b-4438-4e02-ad3b-2e70c4110b95'
assert not list((config['data_dir']/'pending').glob('*.json'))
def save(name,value):
 with (OUT/name).open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
def get(endpoint):
 request=urllib.request.Request(config['server_url']+endpoint,headers={'X-NetDoctor-Key':config['api_key']})
 with urllib.request.urlopen(request,timeout=15) as response:return json.load(response)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
previous=get('/api/v1/measurements?agent_id='+identity+'&limit=200')
save('server-before.json',previous)
old={r['id']:digest(r) for r in previous if 21<=r['id']<=50};assert len(old)==30
info=main.interface.collect(config);assert info['network']['default_interface']=='enp1s0'
print('Starting the single full diagnosis; controlled Probe enabled, iperf3 disabled.',flush=True)
diagnostics={};measurement=main.diagnose(config,identity,info,output=True,diagnostics=diagnostics)
save('collector_diagnostics.json',diagnostics);save('measurement.json',measurement)
validate(measurement['metrics']['dns'],SCHEMAS['DNSMetrics']);validate(measurement['metrics']['tcp'],SCHEMAS['TCPMetrics'])
save('contract_validation.json',{'deployed_openapi_snapshot':'openapi.json','dns_valid':True,'tcp_valid':True,'probe_valid':True,'schema_version':measurement['schema_version']})
path=main.queue(config,measurement);post_info={'attempts':1,'pending_filename':path.name,'started_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
request=urllib.request.Request(config['server_url']+'/api/v1/measurements',data=json.dumps(measurement).encode(),headers={'Content-Type':'application/json','X-NetDoctor-Key':config['api_key']},method='POST')
response_body=None
try:
 with urllib.request.urlopen(request,timeout=120) as response:
  post_info['http_status']=response.status;response_body=json.load(response)
except urllib.error.HTTPError as exc:
 post_info.update(http_status=exc.code,error=exc.reason,response_body=exc.read().decode(errors='replace'))
except (OSError,TimeoutError) as exc:
 post_info.update(http_status=None,error=type(exc).__name__,message=str(exc))
post_info['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat();save('post_result.json',post_info)
if response_body is not None:save('post_response.json',response_body)
# Reconcile by timestamp/Agent ID regardless of POST outcome; no repeated POST or queue flush.
confirmed=None;deadline=time.monotonic()+60
while time.monotonic()<deadline:
 records=get('/api/v1/measurements?agent_id='+identity+'&limit=200')
 candidates=[r for r in records if datetime.datetime.fromisoformat(r['timestamp'])==datetime.datetime.fromisoformat(measurement['timestamp'])]
 if len(candidates)>1:raise RuntimeError('Duplicate timestamp exists; no retry performed')
 if candidates:
  confirmed=get('/api/v1/measurements/'+str(candidates[0]['id']));break
 if post_info.get('http_status') in (400,401,403,422):break
 time.sleep(2)
if confirmed is None:raise RuntimeError('Upload not confirmed; pending retained, do not replay without reconciliation')
mid=confirmed['id'];save('get_measurement.json',confirmed)
# Storage confirmation prevents later replay even if subsequent quality/diagnosis checks fail.
assert json.loads(path.read_text())['timestamp']==measurement['timestamp'];path.unlink()
match={'dns_query_success':confirmed['metrics']['dns']['query_success']==measurement['metrics']['dns']['query_success'],'dns_resolver_results':confirmed['metrics']['dns']['resolver_results']==measurement['metrics']['dns']['resolver_results'],'tcp_controlled_probe':confirmed['metrics']['tcp']['controlled_probe']==measurement['metrics']['tcp']['controlled_probe'],'legacy_tcp':all(confirmed['metrics']['tcp'][k]==v for k,v in measurement['metrics']['tcp'].items() if k!='controlled_probe')}
save('post_get_comparison.json',match);assert all(match.values()),match
saved={}
for name,endpoint in {'diagnosis':f'/api/v1/diagnoses/{mid}','health_score':f'/api/v1/measurements/{mid}/health-score?score_version=v1.1','history':f'/api/v1/agents/{identity}/history?limit=100&score_version=v1.1'}.items():
 try:saved[name]=get(endpoint);save(name+'.json',saved[name])
 except (OSError,urllib.error.HTTPError) as exc:saved[name]={'error':str(exc)};save(name+'.json',saved[name])
after=get('/api/v1/measurements?agent_id='+identity+'&limit=200');save('server-after.json',after)
new_old={r['id']:digest(r) for r in after if r['id'] in old};assert old==new_old
save('integration_summary.json',{'measurement_id':mid,'post_http_status':post_info.get('http_status'),'post_attempts':1,'post_get_fields_match':match,'old_measurements_21_to_50_hashes_unchanged':old==new_old,'old_measurement_count':len(old),'pending_count':len(list((config['data_dir']/'pending').glob('*.json'))),'legacy_tcp':{k:v for k,v in measurement['metrics']['tcp'].items() if k!='controlled_probe'},'controlled_probe':measurement['metrics']['tcp']['controlled_probe'],'dns':measurement['metrics']['dns'],'history_contains_new_id':any(r.get('id')==mid for r in saved.get('history',[]) if isinstance(r,dict))})
print('INTEGRATION COMPLETE',json.dumps({'measurement_id':mid,'POST':post_info.get('http_status'),'fields_match':all(match.values()),'legacy_packets':measurement['metrics']['tcp']['captured_packets'],'controlled_probe':measurement['metrics']['tcp']['controlled_probe'],'dns':measurement['metrics']['dns']}),flush=True)
