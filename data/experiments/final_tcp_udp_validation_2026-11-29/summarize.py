from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
from collections import defaultdict,Counter
import csv,io,json,math,statistics,subprocess,shutil

ROOT=Path('/home/ikeawolf/NetDoctor-Agent')
DATA=ROOT/'data/experiments/final_tcp_udp_validation_2026-11-29'
WORK=Path(__file__).parent
policy=json.loads((DATA/'server-before.json').read_text())['performance_policy']['body']
threshold=policy['policy_snapshot']


def save(name,value):
    with (DATA/name).open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')

def eligibility(t):
    tcp=(t.get('tcp_test_status')=='ok' and t.get('tcp_duration_seconds') is not None and
         t['tcp_duration_seconds']>=threshold['min_duration_seconds'])
    udp=(t.get('udp_test_status')=='ok' and t.get('udp_duration_seconds') is not None and
         t['udp_duration_seconds']>=threshold['min_duration_seconds'] and
         t.get('udp_total_packets') is not None and t['udp_total_packets']>=threshold['min_udp_packets'])
    def ratio(p):
        receiver=t.get(p+'_receiver_mbps');target=t.get(p+'_target_mbps')
        return receiver/target if receiver is not None and target else None
    tr,ur=ratio('tcp'),ratio('udp')
    return {'tcp_duration_eligible':tcp,'udp_duration_and_packets_eligible':udp,
            'tcp_receiver_target_ratio':tr,'udp_receiver_target_ratio':ur,
            'candidate_tcp_below_target':None if not tcp or tr is None else tr<threshold['receiver_target_min_ratio'],
            'candidate_udp_below_target':None if not udp or ur is None else ur<threshold['receiver_target_min_ratio'],
            'candidate_udp_loss_high':None if not udp or t.get('udp_loss_pct') is None or t.get('udp_lost_packets') is None else
                t['udp_loss_pct']>threshold['udp_loss_warning_pct'] and t['udp_lost_packets']>=threshold['min_udp_lost_packets'],
            'candidate_udp_jitter_high':None if not udp or t.get('udp_jitter_ms') is None else
                t['udp_jitter_ms']>threshold['udp_jitter_warning_ms']}

rows=[];inputs={'contract':'iperf-summary-v1','policy_version':policy['policy_version'],
                'policy_hash':policy['policy_hash'],'policy_snapshot':threshold,
                'physical_baseline':[],'isolated_lab':[],
                'notes':['Candidate comparisons on namespace data are local calculations, not SERVER-B engine execution.',
                         'Namespace records must be evaluated offline or in isolation and must not be POSTed as physical Measurements.']}
for scope,dirname in [('physical_ethernet','physical'),('isolated_veth','isolated')]:
    for directory in sorted((DATA/dirname).iterdir()):
        if not directory.is_dir():continue
        condition,index=directory.name.rsplit('-',1)
        row={'scope':scope,'condition':condition,'repeat':int(index),'record_id':directory.name}
        if scope=='physical_ethernet':
            p=directory/'measurement-original.json'
            if not p.exists():row['outcome']='not_completed';rows.append(row);continue
            m=json.loads(p.read_text());t=m['metrics']['throughput'];row['timestamp']=m['timestamp']
            target=m['target_profile']
            mapping={'gateway_rtt_ms':('gateway_ping','avg_rtt_ms'),'gateway_loss_pct':('gateway_ping','packet_loss_pct'),
                     'internet_rtt_ms':('internet_ping','avg_rtt_ms'),'internet_loss_pct':('internet_ping','packet_loss_pct'),
                     'dns_system_ms':('dns','system_ms'),'dns_cloudflare_ms':('dns','cloudflare_ms'),
                     'dns_google_ms':('dns','google_ms'),'http_ttfb_ms':('http','ttfb_ms'),
                     'tcp_sample':('tcp','captured_packets')}
            for name,(category,key) in mapping.items():row[name]=m['metrics'][category].get(key)
            server=json.loads((directory/'server.json').read_text()) if (directory/'server.json').exists() else {}
            row.update(measurement_id=server.get('measurement_id'),collector_status=json.dumps(m['collector_status']),
                       rule_severity=server.get('diagnosis',{}).get('body',{}).get('rule_diagnosis',{}).get('severity'),
                       ai_available=server.get('diagnosis',{}).get('body',{}).get('ai_diagnosis',{}).get('available'),
                       score=server.get('health_score',{}).get('body',{}).get('overall',{}).get('score'),
                       score_quality=server.get('health_score',{}).get('body',{}).get('overall',{}).get('quality'),
                       actual_lab_status=server.get('lab_evaluation',{}).get('body',{}).get('status'))
            actual=server.get('lab_evaluation',{}).get('body')
            row['actual_lab_rules']=json.dumps({r['code']:r['state'] for p in ('tcp','udp') for r in (actual or {}).get(p,{}).get('rules',[])})
        else:
            p=directory/'throughput.json'
            if not p.exists():row['outcome']='not_completed';rows.append(row);continue
            t=json.loads(p.read_text());target={'iperf_host':'198.18.0.2','iperf_port':5201};actual=None
            result=json.loads((directory/'result.json').read_text())
            row['timestamp']=result['started_at'];row['cleanup_verified']=result['cleanup_verified']
        row.update(t);row.update(eligibility(t));row['outcome']=t.get('test_status')
        row.update(target_host=target['iperf_host'],target_port=target['iperf_port'],
                   tcp_raw_json=str((directory/'tcp.json').relative_to(DATA)),
                   udp_raw_json=str((directory/'udp.json').relative_to(DATA)))
        protocols=json.loads((directory/'protocols.json').read_text())
        for r in protocols:
            name=r['protocol'];row[name+'_exit_code']=r.get('exit_code');row[name+'_elapsed_seconds']=r.get('elapsed_seconds')
            row[name+'_json_error']=r.get('json_error');row[name+'_error_code']=r.get('error_code')
            row[name+'_sender_duration_seconds']=r.get('details',{}).get('sender_duration_s')
        meta={'scope':scope,'condition':condition,'repeat':int(index),'timestamp':row['timestamp'],
              'physical_ethernet_measurement':scope=='physical_ethernet','raw_directory':str(directory.relative_to(DATA)),
              'duration_seconds_requested':6,'shaper_mbps':3 if condition=='BANDWIDTH' else None}
        entry={'record_id':directory.name,'target_profile':target,'throughput':t,'metadata':meta,
               'local_candidate_comparisons':eligibility(t)}
        if scope=='physical_ethernet':entry.update(measurement_id=row.get('measurement_id'),server_lab_evaluation=actual)
        inputs['physical_baseline' if scope=='physical_ethernet' else 'isolated_lab'].append(entry)
        rows.append(row)
recorded={(r['scope'],r['condition'],r['repeat']) for r in rows}
for condition in ('NORMAL','DELAY','JITTER','LOSS','BANDWIDTH'):
    for repeat in range(1,6):
        if ('isolated_veth',condition,repeat) not in recorded:
            rows.append({'scope':'isolated_veth','condition':condition,'repeat':repeat,
                         'record_id':f'{condition}-{repeat:02d}','outcome':'not_run_after_stop'})
inputs['planned_isolated_sets']=25
inputs['exported_isolated_sets']=len(inputs['isolated_lab'])
inputs['campaign_stopped_after']='JITTER-03'
save('measurements.json',rows);save('diagnostic_inputs.json',inputs)
fields=[]
for row in rows:
    for key in row:
        if key not in fields:fields.append(key)
with (DATA/'all_experiments.csv').open('x',newline='') as f:
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
metrics=['gateway_rtt_ms','gateway_loss_pct','internet_rtt_ms','internet_loss_pct','dns_system_ms','dns_cloudflare_ms',
         'dns_google_ms','http_ttfb_ms','tcp_sample','tcp_sender_mbps','tcp_receiver_mbps','tcp_retransmits',
         'tcp_duration_seconds','tcp_sender_duration_seconds','tcp_receiver_target_ratio','udp_sender_mbps','udp_receiver_mbps','udp_jitter_ms',
         'udp_loss_pct','udp_lost_packets','udp_total_packets','udp_receiver_packets','udp_duration_seconds','udp_sender_duration_seconds','udp_receiver_target_ratio']
groups=defaultdict(list)
for row in rows:groups[(row['scope'],row['condition'])].append(row)
stats=[]
for (scope,condition),group in sorted(groups.items()):
    for metric in metrics:
        # Unmeasured gateway/DNS/HTTP fields have no namespace statistic rows.
        if scope=='isolated_veth' and metric in metrics[:9]:continue
        attempted=[r for r in group if r.get('outcome')!='not_run_after_stop']
        values=[r[metric] for r in attempted if isinstance(r.get(metric),(int,float)) and not isinstance(r[metric],bool) and math.isfinite(r[metric])]
        stats.append({'scope':scope,'condition':condition,'metric':metric,'sets_planned':len(group),'sets_attempted':len(attempted),'not_executed_n':len(group)-len(attempted),'valid_n':len(values),
                      'missing_n':len(attempted)-len(values),'mean':statistics.mean(values) if values else None,
                      'sample_sd':statistics.stdev(values) if len(values)>=2 else None,
                      'min':min(values) if values else None,'max':max(values) if values else None})
save('condition_statistics.json',stats)
with (DATA/'condition_statistics.csv').open('x',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(stats[0]));w.writeheader();w.writerows(stats)
summary=[]
for (scope,condition),group in sorted(groups.items()):
    summary.append({'scope':scope,'condition':condition,'sets':len(group),'attempted':sum(r.get('outcome')!='not_run_after_stop' for r in group),'not_executed':sum(r.get('outcome')=='not_run_after_stop' for r in group),'success':sum(r.get('outcome')=='ok' for r in group),
                    'tcp_eligible':sum(r.get('tcp_duration_eligible') is True for r in group),
                    'udp_eligible':sum(r.get('udp_duration_and_packets_eligible') is True for r in group),
                    'candidates':{k:sum(r.get(k) is True for r in group) for k in
                       ('candidate_tcp_below_target','candidate_udp_below_target','candidate_udp_loss_high','candidate_udp_jitter_high')},
                    'measurement_ids':[r['measurement_id'] for r in group if r.get('measurement_id') is not None]})
save('evaluation_summary.json',summary)
print(json.dumps(summary,ensure_ascii=False,indent=2))
for row in stats:
    if row['metric'] in ('tcp_receiver_mbps','tcp_retransmits','udp_receiver_mbps','udp_jitter_ms','udp_loss_pct'):
        print(row['scope'],row['condition'],row['metric'],row['mean'],row['sample_sd'],row['min'],row['max'],row['valid_n'])
