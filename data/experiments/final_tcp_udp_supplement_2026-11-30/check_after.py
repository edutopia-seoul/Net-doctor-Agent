import hashlib,json,os,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,"/home/ikeawolf/NetDoctor-Agent")
from scripts import network_lab as lab
OUT=lab.ROOT/"data/experiments/final_tcp_udp_supplement_2026-11-30"
result={"checked_at":datetime.now(timezone.utc).isoformat(),"host_comparisons":{}}
for name,cmd in {"links":["ip","-j","-d","link","show"],"routes":["ip","-j","route","show","table","all"],"qdisc":["tc","-j","-d","qdisc","show","dev","enp1s0"],"namespaces":["ip","netns","list"],"iperf_processes":["pgrep","-a","-x","iperf3"]}.items():
 after=subprocess.run(cmd,capture_output=True,text=True,timeout=10).stdout
 (OUT/(name+"-after.txt")).write_text(after)
 result["host_comparisons"][name]=after==(OUT/(name+"-before.txt")).read_text()
os.close(lab.acquire_lock("/run/lock/netdoctor-network-lab.lock"));result["lock_reacquired"]=True
for name,cmd in {"timer_enabled":["systemctl","is-enabled","netdoctor-agent.timer"],"timer_active":["systemctl","is-active","netdoctor-agent.timer"],"time_sync":["timedatectl","show","-p","NTPSynchronized","--value"],"chrony_tracking":["chronyc","tracking"]}.items():
 result[name]=subprocess.run(cmd,capture_output=True,text=True,timeout=10).stdout.strip()
result["pending_count"]=len(list((lab.ROOT/"data/pending").glob("*.json")))
result["all_host_comparisons_pass"]=all(result["host_comparisons"].values())
(OUT/"recovery_verification.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result,indent=2))
assert result["all_host_comparisons_pass"] and result["timer_enabled"]=="disabled" and result["pending_count"]==0 and result["time_sync"]=="yes"
