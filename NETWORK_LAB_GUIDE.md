# 격리 Network Lab 실행·안전·복구 가이드

운영 enp1s0 의 pfifo_fast 를 그대로 둔다. `scripts/fault_test.sh`의 live shaping/reset 은 차단 상태다.
이전 noqueue 전용 운영 실험을 pfifo_fast 에 그대로 적용하지 않는다. 여기의 명령은 향후 별도 승인된 실험용이며 이번에는 실행하지 않았다.

## 구조와 실제 범위

호스트에서 flock 을 획득한 뒤 unshare 로 private network/mount/PID namespace 를 만든다.
private /run(tmpfs), /sys(sysfs), /proc 을 준비하고, 그 안의 nd-client veth 와 추가 nd-server namespace 의 peer 를 연결한다.
주소는 198.18.0.1/30→198.18.0.2/30:5201, 외부 bridge/NAT/default route 는 없다.
호스트 namespace 와 다르고 PID1 이며 초기 interface 가 lo 뿐인지 검증한다.
실제 물리 NIC 나 외부 SERVER-B 를 shaping 하지 않는다. 같은 커널·가상 queue·TCP timer 의 영향을 받는다.

```mermaid
flowchart LR
  H[호스트 enp1s0·pfifo_fast 유지]
  subgraph Private[private net·PID·mount]
    C[nd-client 198.18.0.1]
    Q[소유 qdisc: netem 또는 TBF→netem]
    subgraph ServerNS[nd-server namespace]
      S[198.18.0.2 iperf3 one-off Listener]
    end
    C --> Q --> S
  end
```

## 지원 조건

| CLI condition | 실제 sender-egress 설정 | 비교 캠페인 |
|---|---|---|
| NORMAL | 기본 noqueue | 5 세트 |
| DELAY | netem handle10: limit1000 delay100ms | 5 세트 |
| JITTER | netem delay50ms20ms | 5 세트(UDP 실패 1 포함) |
| LOSS | netem loss5% | 5 세트 |
| BANDWIDTH_LIMIT | root TBF1: → netem10: parent1:1 limit100 | 3Mbps 로 5 세트 |
| JITTER_HIGH | netem delay100ms50ms | 별도 3 세트 |

TBF 기본 rate 는 1Mbps 다. 과거 BANDWIDTH 결과를 재현할 때는 반드시 3Mbps 를 명시한다.
TBF burst16kb/latency100ms 이며 자식 netem 을 결합한 전체 queue 지연 상한을 100ms 로 보장하지 않는다.
TCP 목표 5Mbps 는 3Mbps 제한보다 높고 UDP 목표 2Mbps 는 낮다. netem variation 과 iperf receiver jitter 는 서로 다른 통계다.

## 향후 실행 예

새 부모 디렉터리를 먼저 준비한다. --output 은 존재하면 거부하며 /run/lock 의 전역 flock 으로 중복 실행을 차단한다.
verify-only 도 namespace 를 만들고 3 회 격리 ping 을 발생시키므로 이번 릴리스 작업에서는 실행하지 않았다.

```bash
mkdir -p data/experiments/approved_new_lab
sudo .venv/bin/python scripts/network_lab.py NORMAL \
  --verify-only --output data/experiments/approved_new_lab/preflight
sudo .venv/bin/python scripts/network_lab.py BANDWIDTH_LIMIT \
  --bandwidth-mbps 3 --duration-seconds 6 \
  --output data/experiments/approved_new_lab/BANDWIDTH-01
```

조건별 1 회씩 점검하고 복구 결과가 확인된 뒤 다음 세트로 진행한다. 6 초 TCP→6 초 UDP, 1stream,
각 rate5/2Mbps, Listener --server-bitrate-limit10M/--server-max-duration10 을 유지한다.
도구 duration 은 1..10 초, TBF rate 는 0.1..5Mbps 다. Host allowlist 를 제거하거나 운영 DB 에 격리 결과를 올리지 않는다.

## 안전장치와 복구 검증

nd-client 라는 이름뿐 아니라 veth 종류·단일 대상·route/sourceIP·기본 noqueue·class/filter 부재를 확인한다.
원래 qdisc 전체 설정/통계/class/filter 를 기록하고 지원되지 않는 구성에서 중단한다.
삭제 전 소유 root handle·자식 handle·parent 를 검증하고 모르는 qdisc 는 삭제하지 않는다.
복구 후 설정의 의미상 동등성을 비교하며 namespace/veth 삭제·Listener 종료·최종 lo 만 남음을 검증한다.

Listener 는 protocol 마다 one-off 로 생성한다. ss LISTEN 으로 준비를 확인하고 TCP 종료 후 이전 Listener 종료를 wait 로 확인한다.
준비 제한 3 초/종료 제한 5 초의 상태 polling 이 있으며 근거 없는 TCP→UDP 고정 sleep 은 없다.
각 Client/Listener 원문·시각·exit·JSONerror·qdisc 통계·timeline·cleanup 을 저장한다.
실패 시 성공한 TCP 를 유지하고 UDP 는 null, 후속 세트는 중단한다.

외부 timeout90 초/TERM 후 5 초 KILL, worker alarm85 초, private PIDnamespace 와 --kill-child 를 사용한다.
SIGINT/TERM/정상예외 정리 경로와 강제 종료 대비 계층을 구분한다.
SIGKILL/전원 장애에서 trap 이나 로그 기록을 모두 보장하지 않는다.
호스트 SSH 를 직접 shaping 하지 않으나 CPU 부하·커널고장·권한실수의 모든 영향을 배제한 보증은 아니다.

실패 시 cleanup.json/result.json/launcher stderr 를 보존하고 호스트 qdisc/route/link 와 잔여 process/namespace 를 확인한다.
죽은 namespace 이름만 보고 호스트의 다른 자원을 지우지 않는다. 원본 구성 복구를 증명하지 못한 운영 NIC 실험은 계속 금지한다.
