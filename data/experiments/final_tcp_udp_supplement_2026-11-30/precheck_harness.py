import argparse,json,os,subprocess,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,"/home/ikeawolf/NetDoctor-Agent")
from scripts import network_lab as lab
ROOT=lab.ROOT
OUT=ROOT/"data/experiments/final_tcp_udp_supplement_2026-11-30"
if "--controlled-failure" in sys.argv:
 args=SimpleNamespace(output=Path(sys.argv[2]), host_namespace=sys.argv[3],condition="JITTER_HIGH",bandwidth_mbps=3,bandwidth_delay_ms=0,verify_only=False,duration_seconds=1)
 with patch.object(lab.throughput,"run",return_value=subprocess.CompletedProcess([],1,'{"error":"controlled precheck client failure; not a historical error"}',"controlled precheck stderr")):
  raise SystemExit(lab.worker(args))
def run(name,condition,verify=False):
 cmd=[sys.executable,"-B",str(ROOT/"scripts/network_lab.py"),condition,"--output",str(OUT/"prechecks"/name),"--bandwidth-mbps","3","--duration-seconds","1"]
 if verify: cmd.append("--verify-only")
 p=subprocess.run(cmd,capture_output=True,text=True,timeout=100)
 (OUT/"prechecks"/(name+".stdout.txt")).write_text(p.stdout)
 (OUT/"prechecks"/(name+".stderr.txt")).write_text(p.stderr)
 print(name,p.returncode,p.stdout.strip(),p.stderr.strip(),flush=True)
 if p.returncode: raise SystemExit(1)
 result=json.loads((OUT/"prechecks"/name/"result.json").read_text())
 assert result["cleanup_verified"] and result["success"]
for condition in lab.CONDITIONS: run("verify-"+condition,condition,True)
run("normal-client-logging","NORMAL")
lock=lab.acquire_lock("/run/lock/netdoctor-network-lab.lock")
out=OUT/"prechecks"/"controlled-client-error";out.mkdir(mode=0o700)
cmd=["timeout","--signal=TERM","--kill-after=5","90","unshare","--net","--mount","--pid","--fork","--kill-child=KILL","--mount-proc","--propagation","private",sys.executable,"-B",__file__,"--controlled-failure",str(out),os.readlink("/proc/self/ns/net")]
try:
 p=subprocess.run(cmd,capture_output=True,text=True,timeout=100,pass_fds=(lock,))
finally: os.close(lock)
(out/"worker.stdout.txt").write_text(p.stdout);(out/"worker.stderr.txt").write_text(p.stderr)
result=json.loads((out/"result.json").read_text())
assert p.returncode==1 and not result["success"] and result["cleanup_verified"],result
assert "controlled precheck" in (out/"tcp.json").read_text()
assert (out/"tcp-listener.json").exists() and (out/"qdisc-restored.json").exists()
print("controlled-client-error: expected failure, raw logs preserved, cleanup verified",flush=True)
for name,cmd in {"links":["ip","-j","-d","link","show"],"routes":["ip","-j","route","show","table","all"],"qdisc":["tc","-j","-d","qdisc","show","dev","enp1s0"],"namespaces":["ip","netns","list"],"iperf_processes":["pgrep","-a","-x","iperf3"]}.items():
 after=subprocess.run(cmd,capture_output=True,text=True).stdout
 before=(OUT/(name+"-before.txt")).read_text()
 assert after==before,(name,before,after)
os.close(lab.acquire_lock("/run/lock/netdoctor-network-lab.lock"))
(OUT/"prechecks"/"summary.json").write_text(json.dumps({"verify_only_conditions":list(lab.CONDITIONS),"normal_client_logs":True,"controlled_error_logs":True,"controlled_error_cleanup_verified":True,"host_unchanged":True,"lock_released":True,"success":True},indent=2)+"\n")
print("ALL PRECHECKS PASS",flush=True)
