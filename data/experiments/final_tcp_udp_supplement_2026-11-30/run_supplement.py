"""One fixed, stop-on-error isolated supplement; never calls the NetDoctor API."""
import datetime,json,os,pwd,subprocess,sys
from pathlib import Path
sys.path.insert(0,"/home/ikeawolf/NetDoctor-Agent")
from scripts import network_lab as lab
ROOT=lab.ROOT
OUT=ROOT/"data/experiments/final_tcp_udp_supplement_2026-11-30"
config=json.loads((OUT/"experiment_config.json").read_text())
assert json.loads((OUT/"prechecks/summary.json").read_text())["success"]
planned=config["missing_sets"]+config["high_jitter_sets"]
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,value):
 with (OUT/name).open("x") as f: json.dump(value,f,indent=2,ensure_ascii=False,allow_nan=False);f.write("\n")
def check_host():
 for name,cmd in {"links":["ip","-j","-d","link","show"],"routes":["ip","-j","route","show","table","all"],"qdisc":["tc","-j","-d","qdisc","show","dev","enp1s0"],"namespaces":["ip","netns","list"],"iperf_processes":["pgrep","-a","-x","iperf3"]}.items():
  after=subprocess.run(cmd,capture_output=True,text=True,timeout=10).stdout
  assert after==(OUT/(name+"-before.txt")).read_text(),"Host state differs: "+name
 os.close(lab.acquire_lock("/run/lock/netdoctor-network-lab.lock"))
records=[];stop_reason=None;started=now()
try:
 check_host()
 for label in planned:
  condition=label.rsplit("-",1)[0]
  record={"label":label,"condition":condition,"session":"2026-11-30-supplement","scope":"isolated_veth","physical_ethernet_measurement":False,"requested_impairment":config["conditions"][condition],"started_at":now(),"relative_directory":"isolated/"+label}
  path=OUT/record["relative_directory"]
  command=[sys.executable,"-B",str(ROOT/"scripts/network_lab.py"),"BANDWIDTH_LIMIT" if condition=="BANDWIDTH" else condition,"--output",str(path),"--duration-seconds","6","--bandwidth-mbps","3","--bandwidth-delay-ms","0"]
  record["launcher_command"]=command
  p=subprocess.run(command,capture_output=True,text=True,timeout=100)
  path.mkdir(mode=0o700,exist_ok=True)
  (path/"launcher.stdout.txt").write_text(p.stdout);(path/"launcher.stderr.txt").write_text(p.stderr)
  record.update(exit_code=p.returncode,finished_at=now())
  if (path/"result.json").exists(): record["result"]=json.loads((path/"result.json").read_text())
  if (path/"throughput.json").exists(): record["throughput"]=json.loads((path/"throughput.json").read_text())
  record["success"]=p.returncode==0 and record.get("result",{}).get("success",False) and record.get("result",{}).get("cleanup_verified",False)
  records.append(record)
  print(label,"PASS" if record["success"] else "FAIL",json.dumps(record.get("throughput",{})),flush=True)
  check_host()
  if not record["success"]:
   stop_reason=record.get("result",{}).get("error") or "worker failed; inspect raw logs"
   break
except BaseException as exc:
 stop_reason=type(exc).__name__+": "+str(exc)
 print("STOP:",stop_reason,flush=True)
finally:
 for label in planned:
  if label not in {r["label"] for r in records}:
   condition=label.rsplit("-",1)[0]
   records.append({"label":label,"condition":condition,"scope":"isolated_veth","physical_ethernet_measurement":False,"requested_impairment":config["conditions"][condition],"success":False,"execution_status":"not_executed","reason":stop_reason or "session interrupted"})
 try: check_host();host_unchanged=True
 except BaseException as exc: host_unchanged=False;stop_reason=(stop_reason or "")+"; "+str(exc)
 save("execution_summary.json",{"started_at":started,"finished_at":now(),"planned":len(planned),"attempted":sum("exit_code" in r for r in records),"success":sum(r.get("success",False) for r in records),"stop_reason":stop_reason,"host_unchanged":host_unchanged,"records":records})
 account=pwd.getpwnam("ikeawolf")
 for base,dirs,files in os.walk(OUT):
  os.chown(base,account.pw_uid,account.pw_gid)
  for name in files: os.chown(Path(base)/name,account.pw_uid,account.pw_gid)
 print("SESSION FINISHED",json.dumps({"attempted":sum("exit_code" in r for r in records),"success":sum(r.get("success",False) for r in records),"stop_reason":stop_reason,"host_unchanged":host_unchanged}),flush=True)
