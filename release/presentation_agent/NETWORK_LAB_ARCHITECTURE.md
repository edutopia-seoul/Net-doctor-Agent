# 격리 실험 구조와 물리 경로 구분

실제 유선: C enp1s0(.4) → 물리 Ethernet → B(.3). 기준선 46~50 과최종 53 은이경로다.
격리: host 에서 unshare 한 private net/PID/mount → nd-client(198.18.0.1) → veth →
추가 nd-server namespace(198.18.0.2)의 iperf3. 외부 bridge/NAT/default route 가없다.

```mermaid
flowchart LR
 C[물리 C enp1s0 pfifo_fast] --> B[물리 B 192.168.0.3]
 subgraph Lab[별도 private network·PID·mount]
  V[nd-client .1] --> Q[소유 netem 또는 TBF→netem] --> S[nd-server .2 Listener]
 end
```

호스트 NIC 를대상으로받는인수가없고실제 veth/route/source/baseline/class/filter 를검증한다.
TBF root1:와 netem child10:/parent1:1, 또는 netem root10:만소유한다.
현재물리 pfifo_fast 를삭제·복원했다고주장하지않는다. 운영 NIC 에장애를주입하지않은구조다.
표본은같은커널의합성경로이며스위치/케이블/물리 100Mbps 성능을대표하지않는다.
상세조건/수명/로그/복구는최상위 NETWORK_LAB_GUIDE.md 를참조한다.
