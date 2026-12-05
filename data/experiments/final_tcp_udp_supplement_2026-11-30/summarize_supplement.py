"""Summarize saved results only. Does not generate network traffic."""
import csv,hashlib,json,math,statistics,subprocess,sys
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path("/home/ikeawolf/NetDoctor-Agent")
OUT=ROOT/"data/experiments/final_tcp_udp_supplement_2026-11-30"
OLD=ROOT/"data/experiments/final_tcp_udp_validation_2026-11-29"
def save(name,value):
 with (OUT/name).open("x") as f: json.dump(value,f,indent=2,ensure_ascii=False,allow_nan=False);f.write("\n")
summary=json.loads((OUT/"execution_summary.json").read_text());config=json.loads((OUT/"experiment_config.json").read_text())
old_inputs=json.loads((OLD/"diagnostic_inputs.json").read_text())
records=summary["records"];exports=[];failures=[];validations=[]
for r in records:
 metrics=r.get("throughput")
 if metrics is None:
  failures.append({"label":r["label"],"status":r.get("execution_status","failed"),"reason":r.get("reason") or r.get("result",{}).get("error")});continue
 path=OUT/r["relative_directory"]
 eligibility={"tcp_duration_eligible":metrics["tcp_duration_seconds"] is not None and metrics["tcp_duration_seconds"]>=5,"udp_duration_and_packets_eligible":metrics["udp_duration_seconds"] is not None and metrics["udp_duration_seconds"]>=5 and metrics["udp_total_packets"] is not None and metrics["udp_total_packets"]>=500}
 eligibility["udp_jitter_over_20ms"]=metrics["udp_jitter_ms"] is not None and metrics["udp_jitter_ms"]>20
 tcp_ratio=metrics["tcp_receiver_mbps"]/metrics["tcp_target_mbps"] if metrics["tcp_receiver_mbps"] is not None else None
 udp_ratio=metrics["udp_receiver_mbps"]/metrics["udp_target_mbps"] if metrics["udp_receiver_mbps"] is not None else None
 eligibility.update(tcp_receiver_target_ratio=tcp_ratio,udp_receiver_target_ratio=udp_ratio)
 entry={"record_id":r["label"],"target_profile":{"iperf_host":"198.18.0.2","iperf_port":5201},"throughput":metrics,"metadata":{"session":"2026-11-30-supplement","scope":"isolated_veth","condition":r["condition"],"timestamp":r["started_at"],"finished_at":r.get("finished_at"),"physical_ethernet_measurement":False,"raw_directory":r["relative_directory"],"requested_impairment":r["requested_impairment"],"actual_shaping_commands":json.loads((path/"shaping-commands.json").read_text()),"actual_qdisc_applied":json.loads((path/"qdisc-applied.json").read_text()),"duration_seconds_requested":6,"listener_mode":"one-off per protocol; exit checked before next session","server_rule_evaluation_performed":False},"local_reference_comparisons":eligibility}
 exports.append(entry)
 if not r["success"]: failures.append({"label":r["label"],"status":metrics["test_status"],"error":r.get("result",{}).get("error"),"log_directory":r["relative_directory"]})
 expected_keys=set(old_inputs["isolated_lab"][0]["throughput"])
 checks={"label":r["label"],"contract_keys_exact":set(metrics)==expected_keys,"aliases_match":metrics["tcp_mbps"]==metrics["tcp_receiver_mbps"] and metrics["udp_mbps"]==metrics["udp_receiver_mbps"],"cleanup_verified":r["result"]["cleanup_verified"],**eligibility}
 if r["success"]:
  tcp_client=json.loads((path/"tcp-run.json").read_text());tcp_listener=json.loads((path/"tcp-listener.json").read_text())
  udp_listener=json.loads((path/"udp-listener-start.json").read_text());udp_client=json.loads((path/"udp-run.json").read_text())
  checks["session_order_verified"]=tcp_client["finished_at"]<=tcp_listener["finished_at"]<=udp_listener["started_at"]<=udp_client["started_at"]
  checks["tcp_to_udp_client_gap_seconds"]=(datetime.fromisoformat(udp_client["started_at"])-datetime.fromisoformat(tcp_client["finished_at"])).total_seconds()
 validations.append(checks)
save("diagnostic_inputs.json",{"dataset_version":"netdoctor-tcp-udp-supplement-v1","contract":"iperf-summary-v1","reference_policy_version":old_inputs["policy_version"],"reference_policy_hash":old_inputs["policy_hash"],"reference_policy_snapshot":old_inputs["policy_snapshot"],"reference_policy_source":"prior dataset; no server rule engine invoked in this session","environment":config,"isolated_lab":exports,"failures":failures,"not_uploaded_to_production":True,"historical_failures_preserved":{"Measurement_43":"root cause unconfirmed","JITTER-03":"partial in original dataset, unchanged; root cause unconfirmed"}})
save("data_validation.json",validations)
columns=["label","condition","scope","started_at","finished_at","success","execution_status","error","requested_impairment"]+list(old_inputs["isolated_lab"][0]["throughput"])+["tcp_duration_eligible","udp_duration_and_packets_eligible","udp_jitter_over_20ms"]
with (OUT/"all_experiments.csv").open("x",newline="") as f:
 w=csv.DictWriter(f,fieldnames=columns);w.writeheader()
 for r in records:
  row={k:r.get(k) for k in columns[:9]};row["execution_status"]=r.get("execution_status","completed" if r.get("success") else "failed");row["error"]=r.get("reason") or r.get("result",{}).get("error");row["requested_impairment"]=json.dumps(r["requested_impairment"],ensure_ascii=False)
  row.update(r.get("throughput",{}));entry=next((e for e in exports if e["record_id"]==r["label"]),None)
  if entry:
   for k in columns[-3:]: row[k]=entry["local_reference_comparisons"][k]
  w.writerow(row)
metrics=["tcp_sender_mbps","tcp_receiver_mbps","tcp_retransmits","tcp_duration_seconds","udp_sender_mbps","udp_receiver_mbps","udp_jitter_ms","udp_loss_pct","udp_lost_packets","udp_total_packets","udp_receiver_packets","udp_duration_seconds"]
def stats(entries):
 result=[]
 for condition in ("NORMAL","DELAY","JITTER","LOSS","BANDWIDTH","JITTER_HIGH"):
  group=[r for r in entries if r["condition"]==condition]
  for metric in metrics:
   values=[r.get("throughput",{}).get(metric) for r in group];values=[v for v in values if v is not None]
   result.append({"condition":condition,"metric":metric,"planned_n":len(group),"attempted_n":sum("throughput" in r for r in group),"valid_n":len(values),"missing_n":len(group)-len(values),"mean":statistics.mean(values) if values else None,"sample_stddev":statistics.stdev(values) if len(values)>1 else None,"min":min(values) if values else None,"max":max(values) if values else None})
 return result
statistics_rows=stats(records);save("condition_statistics.json",statistics_rows)
with (OUT/"condition_statistics.csv").open("x",newline="") as f:
 w=csv.DictWriter(f,fieldnames=list(statistics_rows[0]));w.writeheader();w.writerows(statistics_rows)
old_records=[{"label":e["record_id"],"condition":e["metadata"]["condition"],"throughput":e["throughput"],"session":"2026-11-29-original"} for e in old_inputs["isolated_lab"]]
campaign=old_records+[{"label":r["label"],"condition":r["condition"],"throughput":r["throughput"],"session":"2026-11-30-supplement"} for r in records if "throughput" in r]
save("campaign_statistics.json",{"notes":"Original 13 sets + executed supplements. Historical JITTER-03 partial is retained. JITTER_HIGH remains separate; physical baselines are excluded.","source_records":[{"label":r["label"],"session":r["session"]} for r in campaign],"statistics":stats(campaign)})
preserved=json.loads((OUT/"preserved-files-before.json").read_text());changed=[];missing=[]
for rel,digest in preserved.items():
 path=ROOT/rel
 if not path.is_file(): missing.append(rel)
 elif hashlib.sha256(path.read_bytes()).hexdigest()!=digest: changed.append(rel)
original_verify=subprocess.run(["sha256sum","-c","SHA256SUMS"],cwd=OLD,capture_output=True,text=True)
(OUT/"original-checksum-verification.txt").write_text(original_verify.stdout+original_verify.stderr)
save("preservation.json",{"checked_original_data_files":len(preserved),"changed":changed,"missing":missing,"original_sha256sums_return_code":original_verify.returncode,"original_verified_entries":len(original_verify.stdout.splitlines()),"agent_id_sha256":hashlib.sha256((ROOT/"data/agent-id").read_bytes()).hexdigest(),"agent_id_unchanged":hashlib.sha256((ROOT/"data/agent-id").read_bytes()).hexdigest()==preserved["data/agent-id"],"production_uploads_this_session":0,"measurement_ids_21_to_50_not_modified":"No mutating NetDoctor API call performed"})
assert not changed and not missing and original_verify.returncode==0
print(json.dumps({"records":len(records),"exported":len(exports),"failures":failures,"eligibility":validations,"old_data_files_preserved":len(preserved)},indent=2))
