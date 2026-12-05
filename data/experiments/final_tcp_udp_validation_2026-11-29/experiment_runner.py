"""One authorized six-second validation campaign; production settings are unchanged."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import shlex
import signal
import socket
import subprocess
import sys
import time
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlencode
from unittest.mock import patch

ROOT=Path('/home/ikeawolf/NetDoctor-Agent')
sys.path.insert(0,str(ROOT))
from netdoctor import main
from netdoctor.collectors import throughput,interface
from netdoctor.config import load
from netdoctor.parsers.measurements import parse_iperf3_tcp_result,parse_iperf3_udp_result
from scripts import network_lab as lab

IDENTITY='549dc09b-4438-4e02-ad3b-2e70c4110b95'
BASE='http://192.168.0.3:8000'
DAY=datetime.now().astimezone().date().isoformat()
DATASET=ROOT/'data/experiments'/('final_tcp_udp_validation_'+DAY)
DURATION=6
POLICIES={'NORMAL':'NORMAL','DELAY':'DELAY','JITTER':'JITTER','LOSS':'LOSS','BANDWIDTH':'BANDWIDTH_LIMIT'}
os.umask(0o077)


def stamp():return datetime.now(timezone.utc).isoformat()
def digest(value):return sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def save(path,value):
    with Path(path).open('x') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False);stream.write('\n')
def textfile(path,value):
    with Path(path).open('x') as stream:stream.write(value)
def run(args):return subprocess.check_output(args,text=True,timeout=10)
def host_state():
    return {'links':json.loads(run(['ip','-j','-d','link','show'])),
            'routes':json.loads(run(['ip','-j','route','show'])),
            'qdisc':json.loads(run(['tc','-j','-d','qdisc','show','dev','enp1s0'])),
            'namespaces':run(['ip','netns','list']),
            'iperf3_pids':subprocess.run(['pgrep','-x','iperf3'],capture_output=True,text=True).stdout.split()}

def collect_six(host,output,scope):
    if host not in ('192.168.0.3',lab.SERVER_IP):raise ValueError('Unapproved experiment target')
    if scope=='isolated_veth' and host!=lab.SERVER_IP:raise ValueError('Expected isolated target')
    if scope=='physical_ethernet' and host!='192.168.0.3':raise ValueError('Expected SERVER-B')
    results=[];records=[]
    for protocol,rate,parser in [('tcp',5,parse_iperf3_tcp_result),('udp',2,parse_iperf3_udp_result)]:
        command=['iperf3','-4','-c',host,'-p','5201','-P','1','-J','--connect-timeout','2000',
                 '-t',str(DURATION),'-b',f'{rate}M']
        if protocol=='udp':command.append('-u')
        started=stamp();tick=time.monotonic()
        env={k:v for k,v in os.environ.items() if not k.startswith('NETDOCTOR_')}
        try:
            p=subprocess.run(command,capture_output=True,text=True,timeout=18,check=False,env=env)
            stdout,stderr,code=p.stdout,p.stderr,p.returncode
        except subprocess.TimeoutExpired as exc:
            stdout=exc.stdout or b'';stderr=exc.stderr or b''
            if isinstance(stdout,bytes):stdout=stdout.decode(errors='replace')
            if isinstance(stderr,bytes):stderr=stderr.decode(errors='replace')
            code=None
        textfile(output/(protocol+'.json'),stdout)
        textfile(output/(protocol+'.stderr.txt'),stderr)
        record={'protocol':protocol,'command':command,'started_at':started,'finished_at':stamp(),
                'elapsed_seconds':time.monotonic()-tick,'exit_code':code,'requested_duration_seconds':DURATION,
                'target_mbps':rate,'scope':scope}
        try:
            raw=json.loads(stdout);record['json_error']=raw.get('error')
        except ValueError:record['json_error']=None;record['invalid_json']=True
        if code is None:
            result=throughput.SubtestResult('error','timeout','Experiment process timed out')
        else:
            # Reuse the production error normalization and parser against the recorded, single run.
            with patch.object(throughput,'run',return_value=p):
                result=throughput._subtest(command,DURATION,parser,protocol)
        result.settings={'target_mbps':rate,'requested_duration_s':DURATION,'streams':1}
        record.update(status=result.contract_status,error_code=result.error_code,message=result.message,
                      details=result.details)
        records.append(record);save(output/(protocol+'-run.json'),record);results.append(result)
    value=throughput.ThroughputResult(*results)
    save(output/'protocols.json',records)
    return value


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def baselines(values):
    opener=build_opener(ProxyHandler({}),NoRedirect())
    key=values['NETDOCTOR_API_KEY']
    def get(path):
        with opener.open(Request(BASE+path,headers={'X-NetDoctor-Key':key},method='GET'),timeout=20) as response:
            return {'http':response.status,'body':json.load(response)}
    def rows():return get('/api/v1/measurements?'+urlencode({'agent_id':IDENTITY,'limit':200,'score_version':'health-score-v1.1'}))['body']
    before=rows();assert all(i in [r['id'] for r in before] for i in range(21,46))
    protected={str(r['id']):digest(r) for r in before}
    policy=get('/api/v1/measurements/45/performance')
    assert policy['body']['policy_version']=='iperf-lab-v1'
    save(DATASET/'server-before.json',{'recorded_at':stamp(),'measurement_count':len(before),'hashes':protected,
                                      'performance_policy':policy,'agent':get('/api/v1/agents/'+IDENTITY)})
    for number in range(1,6):
        assert subprocess.check_output(['timedatectl','show','-pNTPSynchronized','--value'],text=True).strip()=='yes'
        assert not list((ROOT/'data/pending').glob('*.json'))
        out=DATASET/'physical'/f'NORMAL-{number:02d}';out.mkdir(mode=0o700)
        config=load(ROOT/'config.iperf-current.yaml')
        config.update(server_url=BASE,api_key=key,data_dir=ROOT/'data',iperf_enabled=True,
                      iperf_tcp_duration=DURATION,iperf_udp_duration=DURATION)
        info=interface.collect(config)
        assert info['network']['default_interface']=='enp1s0' and info['network']['local_ip']=='192.168.0.4'
        registration=main.client.register(config,main.registration(config,IDENTITY,info))
        save(out/'registration.json',{'http':registration,'agent_id':IDENTITY})
        def collector(host,*args,**kwargs):return collect_six(host,out,'physical_ethernet')
        with patch.object(throughput,'collect_result',collector):
            measurement=main.diagnose(config,IDENTITY,info,output=False)
        save(out/'measurement-original.json',measurement)
        path=main.queue(config,measurement)
        post={};original=main.client.urllib.request.urlopen
        def capture(request,timeout):
            assert request.full_url==BASE+'/api/v1/measurements'
            post['started_at']=stamp();post['timeout_seconds']=timeout
            response=original(request,timeout=timeout)
            post.update(http=response.status,finished_at=stamp(),body=json.loads(response.read()))
            return response
        try:
            with patch.object(main.client.urllib.request,'urlopen',capture):main.client.upload(config,measurement)
        except (OSError,ValueError,RuntimeError) as exc:post.update(error_type=type(exc).__name__,finished_at=stamp())
        save(out/'post.json',post)
        after=rows()
        matches=[r for r in after if datetime.fromisoformat(r['timestamp'])==datetime.fromisoformat(measurement['timestamp'])]
        if len(matches)!=1:raise RuntimeError('Ambiguous POST storage. Queue retained; no retry.')
        mid=matches[0]['id'];detail=get(f'/api/v1/measurements/{mid}')
        assert detail['body']['metrics']['throughput']==measurement['metrics']['throughput']
        assert all(detail['body'][k]==measurement[k] for k in ('network','target_profile','collector_status'))
        diagnosis=get(f'/api/v1/diagnoses/{mid}')
        score=get(f'/api/v1/measurements/{mid}/health-score?score_version=health-score-v1.1')
        performance=get(f'/api/v1/measurements/{mid}/performance')
        save(out/'server.json',{'measurement_id':mid,'get':detail,'diagnosis':diagnosis,'health_score':score,
                               'lab_evaluation':performance,'post_get_throughput_equal':True})
        path.unlink()
        print(f'Physical baseline {number}/5: ID {mid}, POST {post.get("http")}, LAB {performance["body"].get("status")}, AI {diagnosis["body"]["ai_diagnosis"]["available"]}',flush=True)
        if measurement['metrics']['throughput']['test_status']!='ok':
            raise RuntimeError('Protocol failure recorded; stopping subsequent experiments.')
    after=rows()
    preserved=protected=={str(r['id']):digest(r) for r in after if str(r['id']) in protected}
    save(DATASET/'server-after-baseline.json',{'recorded_at':stamp(),'old_measurements_unchanged':preserved,
                                             'measurement_count':len(after),'ids':[r['id'] for r in after]})
    assert preserved


def lab_worker(args):
    os.umask(0o077)
    args.verify_only=False;args.bandwidth_mbps=3;args.bandwidth_delay_ms=0
    def collector(host,*unused,**kwargs):return collect_six(host,args.output,'isolated_veth')
    with patch.object(throughput,'collect_result',collector):return lab.worker(args)


def parent():
    assert os.geteuid()==0
    lock=lab.acquire_lock('/run/lock/netdoctor-network-lab.lock')
    values={}
    for line in Path('/etc/netdoctor-agent.env').read_text().splitlines():
        k,sep,v=line.partition('=')
        if sep and k.strip() in ('NETDOCTOR_SERVER_URL','NETDOCTOR_API_KEY','NETDOCTOR_DATA_DIR'):
            values[k.strip()]=shlex.split(v)[0]
    assert values['NETDOCTOR_SERVER_URL'].rstrip('/')==BASE
    assert values['NETDOCTOR_DATA_DIR']==str(ROOT/'data')
    assert (ROOT/'data/agent-id').read_text().strip()==IDENTITY
    assert subprocess.run(['systemctl','is-enabled','netdoctor-agent.timer'],capture_output=True,text=True).stdout.strip()=='disabled'
    assert subprocess.run(['systemctl','is-active','netdoctor-agent.service'],capture_output=True,text=True).stdout.strip()=='inactive'
    initial=host_state();assert initial['qdisc'][0]['kind']=='pfifo_fast' and not initial['iperf3_pids']
    assert not list((ROOT/'data/pending').glob('*.json'))
    DATASET.mkdir(mode=0o700,exist_ok=False)
    for name in ('physical','isolated'):(DATASET/name).mkdir(mode=0o700)
    user=pwd.getpwnam('ikeawolf')
    for p in (DATASET,DATASET/'physical',DATASET/'isolated'):os.chown(p,user.pw_uid,user.pw_gid)
    save(DATASET/'experiment_config.json',{'started_at':stamp(),'day':DAY,'duration_seconds':DURATION,
       'tcp_target_mbps':5,'udp_target_mbps':2,'streams':1,'direction':'agent_to_target','baseline_repeats':5,
       'isolated_repeats':5,'conditions':list(POLICIES),'bandwidth_limit_mbps':3,
       'server_protection':{'max_mbps':10,'max_duration_seconds':10},
       'production_configuration_unchanged':True,'harness_duration_configuration_only':True,
       'tool_commit':run(['git','rev-parse','HEAD']).strip(),'host_before':initial})
    error=None;completed=[]
    try:
        sys.stdout.flush();pid=os.fork()
        if pid==0:
            try:
                os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
                baselines(values)
                sys.stdout.flush();os._exit(0)
            except BaseException as exc:
                print(f'Baseline stopped: {type(exc).__name__}: {exc}',flush=True)
                os._exit(1)
        _,status=os.waitpid(pid,0)
        if os.waitstatus_to_exitcode(status)!=0:raise RuntimeError('Baseline phase failed; no lab experiments started.')
        hostns=os.readlink('/proc/self/ns/net')
        # Interleave conditions to avoid grouping all repeats of one condition together.
        for repeat in range(1,6):
            for condition,mapped in POLICIES.items():
                label=f'{condition}-{repeat:02d}';out=DATASET/'isolated'/label;out.mkdir(mode=0o700)
                command=['timeout','--signal=TERM','--kill-after=5','90','unshare','--net','--mount','--pid',
                   '--fork','--kill-child=KILL','--mount-proc','--propagation','private',sys.executable,'-B',
                   str(Path(__file__).resolve()),'--lab-worker','--condition',mapped,'--output',str(out),'--host-namespace',hostns]
                env={k:v for k,v in os.environ.items() if not k.startswith('NETDOCTOR_')}
                p=subprocess.run(command,capture_output=True,text=True,timeout=100,pass_fds=(lock,),env=env)
                save(out/'execution.json',{'command':command,'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
                result=json.loads((out/'result.json').read_text()) if (out/'result.json').exists() else {}
                completed.append({'label':label,'exit_code':p.returncode,'result':result})
                print(f'Isolated {label}: exit {p.returncode}, cleanup {result.get("cleanup_verified")}',flush=True)
                if p.returncode or not result.get('cleanup_verified'):raise RuntimeError(f'Lab failure in {label}; subsequent runs stopped.')
                assert host_state()['qdisc']==initial['qdisc']
    except BaseException as exc:
        error=f'{type(exc).__name__}: {exc}'
        print(error,flush=True)
    finally:
        final=host_state()
        preserved={k:initial[k]==final[k] for k in initial}
        save(DATASET/'execution-summary.json',{'finished_at':stamp(),'error':error,'completed_lab_sets':completed,
             'host_unchanged':preserved,'time':run(['chronyc','tracking']),
             'synchronized':run(['timedatectl','show','-pNTPSynchronized','--value']).strip(),
             'timer':run(['systemctl','show','netdoctor-agent.timer','-pActiveState','-pUnitFileState']),
             'pending':len(list((ROOT/'data/pending').glob('*.json')))})
        os.close(lock)
        testlock=lab.acquire_lock('/run/lock/netdoctor-network-lab.lock');os.close(testlock)
        for path in [DATASET,*DATASET.rglob('*')]:
            os.chown(path,user.pw_uid,user.pw_gid);path.chmod(0o700 if path.is_dir() else 0o600)
        print('Campaign finished. Host comparisons:',preserved,flush=True)
    return 1 if error else 0


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--lab-worker',action='store_true');parser.add_argument('--condition')
    parser.add_argument('--output',type=Path);parser.add_argument('--host-namespace')
    args=parser.parse_args()
    raise SystemExit(lab_worker(args) if args.lab_worker else parent())
