# SERVER-C 안전한 장애 실험 설계와 검증

2026-11-29 21:23 KST 이후 작업했다. **격리 실험 도구 구현·검증 PASS, 물리적 Ethernet 장애 적용 준비 WARNING**이다. 현재 브랜치는 `feature/tcp-udp-detail-contract`, 기준 commit은 `a913303`이다. 기존 미커밋 복구 작업 위에 이번 변경을 추가했다.

## 현재 문제

운영 SERVER-C는 `.4/enp1s0`, 100Mbps Full Duplex이며 SERVER-B는 `.3`이다. Agent의 #45 상세 TCP/UDP 연동은 완료돼 있다. 현재 enp1s0의 qdisc는 `pfifo_fast`, root handle `0:`, bands 3, 표준 priomap이다. class 및 root/ingress/egress filter는 비어 있다.

기존 `fault_test.sh`는 Interface 인자를 default route와 비교하고 noqueue/fq_codel만 허용했다. pfifo_fast는 원본 복구 경로가 검증되지 않아 거부했다. 이전 방식은 root qdisc 교체 후 삭제로 복구했기 때문에 원본 handle·options·자식 구성까지 복원한다는 보장이 없었다. 임의 netem을 reset으로 삭제할 수 있고, trap은 SIGKILL·전원 단절을 처리하지 못한다. 인터페이스 전체 egress에 적용하면 SSH/NTP/API에도 영향이 있다.

## 두 방안 비교와 선택

| 항목 | A. 운영 인터페이스의 제한된 트래픽 | B. Namespace·veth |
|---|---|---|
| 물리적 경로 | 실제 C→B Ethernet 포함 | 같은 커널의 가상 링크 |
| 관리 연결 | 분류·제외 규칙과 별도 복구 수단 필요 | 운영 NIC·route와 분리 |
| 원상복구 | 기존 hierarchy·handle·filter·options를 정확히 복원해야 함 | 도구가 만든 noqueue baseline 복원 후 링크·Namespace 제거 |
| 발표 재현성 | 실제 장비 상태·다른 트래픽 영향 | 고정 topology·조건·부하로 반복하기 용이 |
| Agent 연동 | 운영 진단 경로 사용 가능 | 기존 TCP/UDP Collector/parser를 직접 재사용 |
| 한계 | 원격 관리 단절과 운영 설정 손상 위험 | 실제 물리 Ethernet·스위치 성능 대표성 없음 |
| 이번 결정 | 운영 shaping/reset 차단 | 우선 구현·검증 |

운영 root qdisc의 완전 복구를 입증하기 전까지 A 적용을 금지한다. 향후 A를 검토한다면 destination/port 분류로 실험 트래픽만 선택하고 SSH 관리 경로를 분리해야 한다. 그 경우에도 root 교체·offload·filter 우선순위·외부 복구 수단을 검증해야 한다.

## 구현한 도구

`scripts/network_lab.py`는 독립 network/mount/PID namespace에서 실행된다. 부모는 원래 network namespace 식별자를 전달하고 worker는 PID 1, 새 network namespace, 초기 interface가 lo뿐인지를 검사한다. mount propagation을 private으로 두고 `/run`과 `/sys`도 namespace 안에서 분리한다.

```text
운영 network namespace
  enp1s0 / 운영 default route / SSH

독립 실험 network·mount·PID namespace
  nd-client 198.18.0.1/30
       ↕ veth
  내부 server network namespace
    nd-server 198.18.0.2/30 / iperf3 5201
```

가상 peer 사이에 직접 연결 경로만 만든다. host bridge, NAT, forwarding 변경, 운영 NIC 편입, 외부 default route를 만들지 않는다. `198.18.0.0/30`은 격리 실험 내부 주소다. 운영 SERVER-B와 통신하거나 API를 호출하는 기능은 없다.

기존 `throughput.collect_result()`를 재사용하며 이 프로세스에만 가상 target allowlist를 명시한다. 운영 allowlist `.3`은 유지된다. TCP 5Mbps·UDP 2Mbps, 각 3초, 1stream, 순차 실행이다. 운영 SERVER-B의 10Mbps 보호 정책은 변경하지 않는다. burst·제어 트래픽을 포함한 순간 송신률의 엄밀한 상한을 주장하지 않는다.

기존 `scripts/fault_test.sh`의 latency/loss/mixed/reset은 qdisc를 읽은 뒤 exit 2로 중단한다. 원본 구성이 알려져 있어도 운영 shaping/reset으로 진행하지 않는다. `normal`은 기존 일반 진단 동작을 유지하므로 명시적으로 실행하면 일반 진단과 업로드가 발생할 수 있다. 이번에는 normal 진단도 실행하지 않았다.

## 조건과 qdisc hierarchy

| 조건 | 구현 |
|---|---|
| NORMAL | 새 veth의 noqueue 유지 |
| DELAY | root netem handle10, delay100ms, limit1000 |
| JITTER | root netem handle10, delay50ms/variation20ms, limit1000 |
| LOSS | root netem handle10, loss5%, limit1000 |
| BANDWIDTH_LIMIT | root TBF handle1, 기본1Mbps/burst16kb, 자식netem handle10/parent1:1/limit100 |
| 제한률·지연 조합 | BANDWIDTH_LIMIT에 `--bandwidth-delay-ms 20` 등의 자식 netem 지연 |

실험 shaping은 nd-client의 egress 한 방향이다. 양방향 지연이 아니므로 delay100ms를 곧바로 RTT+200ms로 설명하면 안 된다. Jitter의 패킷 재정렬 가능성, sender egress의 TCP Small Queues·커널 timer·segmentation 영향도 결과 해석에 포함해야 한다.

대역폭 제한률 입력은 0.1~5Mbps, 추가 지연은0~100ms로 한정한다. TBF rate는 지속적인 shaping 목표이며 burst가 허용된다. 자식 netem을 붙이면 TBF의 limit/latency 대신 자식 queue 한도가 queueing을 지배한다. 따라서 코드의 `latency100ms`를 결합 topology의 전체 대기 상한으로 해석하지 않는다. 이 구현은 자식 queue limit100도 함께 기록한다.

대안인 netem rate는 한 qdisc 안에서 delay/loss와 조합할 수 있으나 kernel timer와 압축된 packet burst의 영향을 받는다. HTB는 여러 traffic class가 필요할 때 검토할 수 있다. 이번 단일 flow 실험에는 TBF+netem을 구현하고 실제 hierarchy를 확인했다. 설치된 iproute2 매뉴얼을 근거로 조사했다. [tc-tbf(8)](/usr/share/man/man8/tc-tbf.8.gz), [tc-netem(8)](/usr/share/man/man8/tc-netem.8.gz)

## 안전장치와 복구

1. 대상은 도구가 생성한 `nd-client` veth만 허용한다. enp1s0·lo·이름 불일치·veth가 아닌 링크는 거부한다.
2. 적용 전 qdisc 전체 JSON/options/hierarchy, statistics, class, root/ingress/egress filter를 저장한다.
3. baseline은 root noqueue/handle0/빈 options와 class/filter 없음만 허용한다. pfifo_fast·fq_codel·TBF·기존 netem 등은 그대로 거부한다.
4. 새 root는 알려진 handle과 kind로 생성한다. 복구 시 다른 root·알 수 없는 자식·외부 filter를 발견하면 삭제를 거부한다.
5. 정상 종료와 오류 종료에서 원본 qdisc semantic 설정·class/filter를 대조하고, 생성한 veth와 내부 server namespace를 제거한다. counters/refcnt는 복원값 비교에서 제외한다.
6. `/run/lock/netdoctor-network-lab.lock`의 비차단 flock을 exec 이후에도 유지해 중복 실행을 거부한다. 기존 output 폴더와 결과 파일은 덮어쓰지 않는다.
7. SIGTERM/SIGINT 처리 외에도 worker alarm85초, 외부 timeout90초·추가 kill5초를 둔다. worker가 PID namespace init이므로 종료 시 그 PID namespace의 나머지 프로세스도 종료된다. unshare에는 kill-child=KILL을 지정했다.
8. 결과는 새0700 폴더와0600 파일에 저장한다. NETDOCTOR 환경변수는 worker 실행 전에 제거하고, API/Agent ID/queue 접근 기능을 넣지 않았다. iperf 결과는 기존 numeric contract로만 저장한다.

SIGKILL에서는 Python finally가 실행되지 않으므로 qdisc-restored/result 파일이 없을 수 있다. 그 경우 PID·network·mount namespace 소멸과 프로세스 부재, 운영 상태 불변으로 정리를 확인한다. 전원 단절이나 모든 supervisor를 동시에 강제 종료하는 모든 상황의 복구를 trap으로 보장한다고 주장하지 않는다. 실행 환경이 namespace 기능을 허용하지 않으면 운영 인터페이스 방식으로 fallback하지 않고 실패한다.

## 실제 검증 결과

2026-11-29 21:27~21:29 KST에 다음을 확인했다.

| 검증 | 결과 |
|---|---|
| NORMAL/DELAY/JITTER/LOSS/BANDWIDTH_LIMIT 각1회 | 생성·적용·3회 가상 Ping·원본 noqueue 복구·제거 성공 |
| 기존 Collector의 NORMAL 실행 | TCP/UDP 모두ok, 성공 결과가 기존 상세 contract로 직렬화됨 |
| TBF1Mbps+netem20ms의 Collector 실행 | TCP/UDP 모두ok, hierarchy와 결과 보존 |
| SIGTERM worker | 오류 결과 기록, qdisc 복구·자원 제거 확인 |
| SIGKILL worker | namespace의 모든 실험 프로세스 소멸 확인 |
| SIGKILL unshare supervisor | worker와 실험 프로세스 소멸 확인 |
| 세 종료 테스트의 중복 실행 | 실행 중 두 번째 요청 거부, 종료 뒤 flock 재획득 성공 |
| 운영 links/routes/qdisc 및 host namespace 목록 | 전후 동일 |

격리 NORMAL의 TCP receiver는5.238689Mbps, UDP receiver2.002583Mbps, UDP loss0%였다. 1Mbps+20ms의 단일 실행에서는 TCP receiver0.831740Mbps, UDP receiver0.984488Mbps, UDP loss31.406551%가 관측됐다. 이 조건에는 random loss5%를 지정하지 않았다. rate·queue 조건이 있는 결과이므로 loss의 발생 지점과 원인 규명에는 qdisc drop 통계 등 추가 대조가 필요하다. 이 한 번의 결과를 일반 손실률이나 물리 Ethernet 성능으로 해석하지 않는다.

기존82개 테스트와 신규15개로 **97/97 PASS**, 실패·오류·Skipped0이다. 신규 테스트는 Interface·pfifo_fast/미지원 구성·filter/class·원본 설정 저장·부분 적용 오류 rollback·외부 root/자식/parent/filter 삭제 거부·복구 불일치·setup 실패 정리·복구 실패 시 자원 제거·중복 lock·host worker 거부·운영 script 차단을 포함한다.

증거는 `data/validation/safe_network_2026-11-29/`에 있다. `integration.json`, `signals.json`, 각 조건의 qdisc-before/applied/restored·shaping-commands·result, Collector 실행의 throughput.json, DNS 원문을 보존했다. SIGKILL 사례는 incomplete output을 그대로 남겼다. 초기 namespace 생성 및 cleanup도 실제 kernel에서 확인했다.

## SSH 보호의 검증 범위

도구에는 운영 Interface를 선택하는 CLI 입력이 없고, host network와 분리된 veth에만 tc를 호출한다. 운영 qdisc·links·route가 전후 동일하고, host bridge/NAT/forwarding 변경도0회다. 같은 SSH 관리 세션을 유지한 상태에서 격리 실험과 강제 종료 테스트를 수행했다.

운영 Ethernet에 장애를 주입해 SSH 무중단을 시험한 것은 아니다. 시스템 전체 CPU·RAM·kernel 자원은 공유하므로 극단적인 자원 고갈까지 격리됐다고 보장하지 않는다. 이번에는 최대5Mbps TCP와2Mbps UDP의 짧은 순차 시험으로 제한했다.

## TShark 표본 개선안

현재 기본5초, 코드 제한1~30초, diagnostic URL의 단일 IPv4·TCP port BPF, HTTP 요청1회다. #45의 sample30은 현재 Server의 low_sample 조건에 해당한다. 시간 연장만으로 표본 증가를 보장할 수 없다.

다음 변경은 먼저 격리 client/server에서 통제한 HTTP 응답을 이용해 검증하는 방안을 권장한다. 수집 대상은 전용 veth·지정 host/port로 한정하고, 요청 수·응답 최대크기·rate·전체 timeout을 고정한다. 예를 들어20초 창·요청5회·응답64KiB 이내부터 검토하고 실제 패킷 수와 저표본 품질을 그대로 기록한다. 캡처 준비 완료와 첫 요청의 시작 순서도 검증해야 한다.

dumpcap→pipe→TShark의 집계 추출을 유지하고 raw pcap·HTTP body·사용자 browsing·인증정보는 저장하지 않는다. 목표 패킷 수에 도달할 때까지 무제한 요청을 반복하거나 결과를 보정하는 방식은 피한다. 작은 표본에서 재전송0%가 나와도 신뢰도를 별도로 표시한다. 이번 작업의 신규 TShark capture는0회이며 생산 Collector는 변경하지 않았다.

## DNS 품질 조사와 개선안

실제 resolver 설정은 DHCP DNS1.0.0.1/8.8.4.4, local stub127.0.0.53이다. 소수의 `example.com A` 질의에서 시스템과 Google8.8.8.8은 exit0/NOERROR였다. Cloudflare1.1.1.1은 UDP와TCP 모두 exit9, `connection refused`였다. 두 upstream의 실제 route는 enp1s0→Gateway192.168.0.1이다. 이번 표본은 TimeoutExpired가 아니라 연결 거부 응답이었다. 거부를 만든 endpoint·방화벽·중간장비의 위치는 확인되지 않았다.

현 Collector는 일부 실패한 dig의 stdout/stderr와 return code를 보존하지 않고 query_success=false로만 남긴다. 향후 resolver별 exit code·timeout/접속거부/SERVFAIL/NXDOMAIN 등 원인·query time을 별도 local diagnostic에 제한적으로 기록하는 개선이 필요하다. subprocess TimeoutExpired는 resolver별로 처리해 다른 성공 결과도 보존하는 방안을 검토한다. 사용자 도메인·전체 DNS traffic 캡처 대신 정해진 시험 도메인을 사용한다.

운영 DNS 설정과 Server API 계약은 이번에 변경하지 않았다. root cause를 확인하기 위해 C/B와 Gateway의 관련 정책을 읽기 대조하고, failover·자동 resolver 교체는 별도 요구가 있을 때 검토한다.

## 향후 실험 실행 순서

1. 먼저 격리 NORMAL을 여러 번 실행해 소프트웨어·파서·복구의 정상 분포를 확인한다. 별도 날짜 폴더와 환경 metadata를 사용한다.
2. 같은 topology·전송률·duration으로 DELAY100ms, JITTER50±20ms, LOSS5%, BANDWIDTH_LIMIT를 각각 시험한다. 순서를 분산하고 조건별 반복·실패·null·원본 qdisc seed·통계를 함께 기록한다.
3. TCP5Mbps/UDP2Mbps 제한·각3초·1stream을 출발점으로 하고, 기간·반복 변경은 목적과 부하 예산을 먼저 정한다. sender/receiver 시간창과 packet count·queue drop을 비교한다.
4. 신규 Rule 평가는 별도 fixture/offline 또는 검증용 데이터셋에서 진행한다. 정상·지연·손실·rate limit의 예상 판정과 coverage를 먼저 합의하고 기존 점수를 backfill하지 않는다.
5. 실제 C→B 유선 baseline은 승인된 정상 실측으로 별도 반복 수집한다. 실제 Ethernet 장애를 적용하려면 A의 원본 복구·관리 보호를 입증하거나 물리 경로가 분리된 전용 실험 장비가 필요하다.
6. 매 실행 뒤 qdisc 복구·자원 제거·timer/pending/시간·관리 연결을 확인하고, 모호한 실패는 재실행 전에 증거부터 조사한다.

100Mbps는 운영 링크 협상 속도이며 제한된 시험 처리량과 구별한다. 과거 Wi-Fi, 이번 가상 veth, 이후 실제 유선 데이터셋은 환경과 날짜를 명시해 별도 보존한다. SERVER-B의 10Mbps 보호 정책은 모든 실제 C→B 시험에서 유지한다.

## 실행 예시와 운영 판정

아래 명령은 root 권한으로 disposable namespace를 생성한다. output parent는 미리 존재해야 하며 output 자체는 새 폴더여야 한다. 기본 실행은 가상 TCP/UDP 각1회, verify-only는 가상 Ping3회다. 결과는 root 소유 private 파일로 생성되므로 필요하면 sudo로 열람한다.

```bash
sudo python3 scripts/network_lab.py NORMAL --verify-only --output /tmp/nd-lab-normal-new
sudo python3 scripts/network_lab.py DELAY --output /tmp/nd-lab-delay-new
sudo python3 scripts/network_lab.py JITTER --output /tmp/nd-lab-jitter-new
sudo python3 scripts/network_lab.py LOSS --output /tmp/nd-lab-loss-new
sudo python3 scripts/network_lab.py BANDWIDTH_LIMIT --bandwidth-mbps 1 --bandwidth-delay-ms 20 --output /tmp/nd-lab-rate-new
```

격리 실험 도구는 현재 환경에서 사용할 수 있다. 운영 enp1s0에 대한 장애 주입·qdisc reset은 금지 상태다. 이번 작업은 운영 NIC 장애0회, 신규 Measurement 생성·업로드0회, Agent ID·기존 데이터 변경0회다. Timer disabled/inactive, pending0, 운영 pfifo_fast가 유지됐다. 시작 시 존재하던 data123개의 SHA-256도 모두 일치했다.
