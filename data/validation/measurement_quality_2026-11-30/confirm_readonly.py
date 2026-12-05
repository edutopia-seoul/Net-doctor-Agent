import json,os,pwd,shlex,urllib.request
from pathlib import Path
root=Path('/home/ikeawolf/NetDoctor-Agent');out=root/'data/validation/measurement_quality_2026-11-30'
env={}
for line in Path('/etc/netdoctor-agent.env').read_text().splitlines():
 if '=' in line and not line.lstrip().startswith('#'):
  key,value=line.split('=',1);parts=shlex.split(value);env[key.strip()]=parts[0] if parts else ''
account=pwd.getpwnam('ikeawolf');os.setgroups(os.getgrouplist(account.pw_name,account.pw_gid));os.setgid(account.pw_gid);os.setuid(account.pw_uid);os.umask(0o077)
measurement=json.loads((out/'get_measurement.json').read_text());version=measurement['health_score']['score_version'];mid=measurement['id'];identity=measurement['agent_id']
for name,endpoint in [('health_score_confirmed.json',f'/api/v1/measurements/{mid}/health-score?score_version={version}'),('history_confirmed.json',f'/api/v1/agents/{identity}/history?limit=100&score_version={version}')]:
 request=urllib.request.Request(env['NETDOCTOR_SERVER_URL'].rstrip('/')+endpoint,headers={'X-NetDoctor-Key':env['NETDOCTOR_API_KEY']})
 with urllib.request.urlopen(request,timeout=15) as response:data=json.load(response);code=response.status
 with (out/name).open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')
 print(name,'HTTP',code)
# Audit only this task's new artifacts against the actual configured secret, without printing it.
secret=env['NETDOCTOR_API_KEY'].encode();hits=[]
for p in out.rglob('*'):
 if p.is_file() and secret in p.read_bytes():hits.append(str(p.relative_to(out)))
with (out/'privacy_scan.json').open('x') as f:json.dump({'configured_api_key_found':bool(hits),'files':hits,'pcap_files':list(map(str,out.rglob('*.pcap*'))),'http_payload_files_stored':False},f,indent=2);f.write('\n')
assert not hits
