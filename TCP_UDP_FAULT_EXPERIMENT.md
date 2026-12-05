# NetDoctor TCP/UDP 네트워크 장애 반응 비교 실험

실행일: **2026-10-13**, Asia/Seoul. 실행 범위 **20:44:31~20:46:26 KST**.
Dataset: `data/experiments/tcp_udp_fault_comparison_2026-10-13/`.

최종 판정: **실험 수행·원본 보존·복구 PASS / 해석 및 관리 확인 범위 WARNING**.
본 실험 12세트의 TCP 12회·UDP 12회가 모두 성공했다. 복구용 1세트(2회)를 별도로 실행했으며 본 통계에서 제외했다. 기대값에 맞춘 보정/표본 제외, 재시도, 신규 Measurement POST는 없다.

## 1. 실험 환경

| 항목 | 확인 |
|---|---|
| Client | SERVER-C, IKEAWOLF-SERVER-C, 192.168.0.202 |
| Server | SERVER-B, 192.168.0.201:5201 |
| Interface / 방향 | wlp1s0, C → B, IPv4 |
| Client tool | /usr/bin/iperf3 3.20 |
| 사전 시간 | synchronized yes, Leap Normal, CF source A29FC87B, local stratum 4 |
| 초기 qdisc | noqueue, netem 없음 |
| Agent | timer disabled/inactive, service inactive, pending 0 |
| Backend | /health HTTP 200, TCP 8000 연결 |
| Wi-Fi | runner 시작/종료 associated, signal -44 dBm; SSID/MAC는 dataset에 저장하지 않음 |
| 기존 테스트 | 50/50 PASS; fixture/mock 테스트는 실제 iperf 실행 수에 포함하지 않음 |

SERVER-B 관리용 SSH는 기존 known host key가 없어 StrictHostKeyChecking=yes에서 중단됐다. host key 검증을 끄거나 인증을 우회하지 않았다. 따라서 **iperf3 service의 systemctl 상태/실행 인자는 직접 조회하지 못했다**. 실제 TCP listener와 26회의 정상 iperf 교환으로 서비스 동작은 확인했다.

서버 보호 사양(합산 10 Mbps/1초 평균, 요청 시간 최대 10초)은 사용자 제공 정보로 기록했다. 이를 변경/우회하지 않았고, Client 요청은 항상 1 stream·5/2 Mbps·3초였다. 경계값을 넘겨 보호 정책을 시험하지 않았으므로 관리자 관점의 설정 검증까지 성공했다고 주장하지 않는다.

## 2. 실험 목적

동일한 제한 전송률·시간·방향에서 고정 지연, 지연 변동, 손실에 대한 TCP/UDP Receiver 통계의 변화를 비교한다. 이는 **저부하 장애 반응 실험**이며 최대 링크 capacity, 인터넷 전체 속도, 일반적인 장애 threshold를 확정하는 실험이 아니다.

본 실험의 반복 순서는 NORMAL → DELAY → JITTER → LOSS, 조건마다 3회다. 각 세트는 TCP → 1초 cooldown → UDP 순서이고, 세트 사이에도 종료 후 cooldown이 있다. 26개 실행의 시간 구간이 서로 겹치지 않음을 독립 검증했다.

## 3. TCP와 UDP 측정 설정

공통: forward, IPv4, 1 stream, -J, connect timeout 2초, process timeout 15초.

```text
TCP: /usr/bin/iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -t 3 -b 5M -J --connect-timeout 2000
UDP: /usr/bin/iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -t 3 -b 2M -J --connect-timeout 2000 -u
```

TCP Sender/Receiver는 end.sum_sent와 end.sum_received로 분리한다. TCP retransmits는 Sender summary에서 얻는다. UDP Receiver throughput/jitter/lost_packets/packets/lost_percent는 **end.sum_received**를 사용한다. Sender 목표값이나 legacy end.sum을 Receiver 값으로 대체하지 않는다.

CSV Mbps는 원본 bits_per_second ÷ 1,000,000의 full precision이다. 원래 Agent API의 3자리 projection이나 Schema는 변경하지 않았다. duration은 요청값 3초와 원본 Sender/Receiver seconds를 구분해 보존했다.

udp_total_packets는 원본 **Receiver summary packets**다. 이 counter를 성공 수신 datagram 수나 모든 버전의 reported loss 분모라고 무조건 해석하지 않는다. Sender packets도 별도 보존하고 reported lost_percent를 유지했다. 이번 raw JSON의 loss counter/percentage를 수작업으로 보정하지 않았다.

CSV는 label/condition/set timestamp, protocol별 timestamp·sender/receiver Mbps·duration·exit code·status/error·raw path, TCP retransmits, UDP jitter/lost/receiver packets/sender packets/loss%, environment_valid를 포함한다. null은 문자 null로 명시하며 지표 계산에서는 결측으로 처리한다.

## 4. netem 조건 및 안전성

| Condition | 실제 적용 명령 옵션 | 본 반복 |
|---|---|---:|
| NORMAL | noqueue, netem 미적용 | 3 |
| DELAY | root netem delay 100ms | 3 |
| JITTER | root netem delay 50ms 20ms | 3 |
| LOSS | root netem loss 5% | 3 |

실행 당시 실제 qdisc(시각 UTC; KST는 +9시간):

| Condition | 적용 확인 UTC | qdisc 첫 줄 |
|---|---|---|
| NORMAL | 11:44:31 | `qdisc noqueue 0: root refcnt 2` |
| DELAY | 11:44:56 | `qdisc netem 7d13: root refcnt 2 limit 1000 delay 100ms seed 14200147219348775601` |
| JITTER | 11:45:25 | `qdisc netem 7d13: root refcnt 2 limit 1000 delay 50ms  20ms seed 11990577162204154554` |
| LOSS | 11:45:52 | `qdisc netem 7d13: root refcnt 2 limit 1000 loss 5% seed 11642845009913280753` |

적용은 `tc qdisc replace dev wlp1s0 root handle 7d13: netem <조건>`이다. 기존 noqueue와 default/target route, source IP, Wi-Fi association을 먼저 검증했다. root netem은 **C의 outgoing traffic**에 적용되며 B ingress/bidirectional WAN 장애를 구현한 것이 아니다. seed는 kernel이 생성한 실제 값이며 qdisc 원본에 보존했다.

기존 `fault_test.sh`는 latency 200ms/loss 10% 고정 조건 뒤에 Agent diagnose를 실행한다. 이 실험과 다른 부하·업로드를 만들 수 있어 수정하지 않고 **reset 기능만 재사용**했다. 조건 전후 및 세트 전후 qdisc snapshot을 저장했다.

정리 보호:

- 신호 처리/finally에서 실험 소유 handle의 netem 제거.
- 기존 reset이 route 변화로 거부되면, 동일 interface의 **소유 handle 7d13:**만 확인 후 삭제하는 fallback.
- SIGKILL/terminal 상실에 대비한 독립 transient 안전 timer(5분 후 cleanup-only). 정상 종료 때 정지했다.
- Agent timer는 계속 disabled. NetDoctor 서비스·영구 systemd 설정 변경 없음.
- 각 시험 전에 시간/Wi-Fi/route/qdisc 상태 검사. 서버 보호 또는 busy 거부 시 반복 재시도하지 않고 중단하도록 설계.

일회성 runner는 dataset 내부 `experiment_runner.py`에 보존했다. Agent 기능 추가가 아니다. 같은 dataset에서 재실행하면 기존 config.json을 감지해 원본 덮어쓰기/암묵적 반복을 거부한다.

## 5. 전체 12회 결과

숫자 표시는 소수점 6자리, 원본 JSON/CSV는 원래 precision을 유지한다. Timestamp 열은 UTC 시각(2026-10-13, KST +9h)이다. TCP retx는 횟수, jitter는 ms, loss는 %다. Lost/Total은 UDP Receiver summary의 counter다.

| Label | Set UTC | TCP Sender Mbps | TCP Receiver Mbps | TCP retx | UDP Sender Mbps | UDP Receiver Mbps | UDP jitter ms | UDP Lost/Total | UDP loss % | TCP/UDP |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| NORMAL-01 | 11:44:31 | 5.239155 | 4.880376 | 4 | 2.003131 | 2.002369 | 0.833941 | 0/519 | 0.000000 | ok/ok |
| NORMAL-02 | 11:44:39 | 5.239096 | 5.235604 | 1 | 2.003065 | 2.001531 | 0.230502 | 0/519 | 0.000000 | ok/ok |
| NORMAL-03 | 11:44:48 | 5.240108 | 5.236546 | 0 | 2.002974 | 2.001504 | 0.324310 | 0/519 | 0.000000 | ok/ok |
| DELAY-01 | 11:44:56 | 5.239083 | 5.061928 | 0 | 1.999911 | 1.933821 | 2.593440 | 0/518 | 0.000000 | ok/ok |
| DELAY-02 | 11:45:05 | 5.241791 | 4.907731 | 0 | 2.003209 | 1.937708 | 3.019384 | 0/519 | 0.000000 | ok/ok |
| DELAY-03 | 11:45:15 | 5.239157 | 5.065968 | 0 | 2.002828 | 1.936773 | 0.357807 | 0/519 | 0.000000 | ok/ok |
| JITTER-01 | 11:45:25 | 5.238954 | 4.815964 | 13 | 2.003674 | 1.962013 | 14.773686 | 0/519 | 0.000000 | ok/ok |
| JITTER-02 | 11:45:34 | 2.794800 | 2.395182 | 19 | 2.003289 | 1.964568 | 14.398110 | 1/519 | 0.192678 | ok/ok |
| JITTER-03 | 11:45:43 | 5.239967 | 5.153005 | 12 | 1.999905 | 1.957366 | 13.753196 | 0/518 | 0.000000 | ok/ok |
| LOSS-01 | 11:45:52 | 5.239071 | 4.886465 | 93 | 2.003372 | 1.871084 | 0.456178 | 34/519 | 6.551060 | ok/ok |
| LOSS-02 | 11:46:00 | 5.239981 | 5.233613 | 79 | 1.999573 | 1.885530 | 0.136793 | 29/518 | 5.598456 | ok/ok |
| LOSS-03 | 11:46:09 | 5.241058 | 5.237205 | 63 | 2.003317 | 1.859746 | 3.789027 | 34/519 | 6.551060 | ok/ok |

**조건별 평균 ± 표본 표준편차(ddof=1):**

| Condition | TCP Receiver Mbps | TCP retx 횟수 | UDP Receiver Mbps | UDP jitter ms | UDP loss % | 유효 n (TCP/retx/UDP/jitter/loss) |
|---|---:|---:|---:|---:|---:|---|
| NORMAL | 5.117509 ± 0.205363 | 1.666667 ± 2.081666 | 2.001801 ± 0.000492 | 0.462917 ± 0.324721 | 0.000000 ± 0.000000 | 3/3/3/3/3 |
| DELAY | 5.011876 ± 0.090214 | 0.000000 ± 0.000000 | 1.936100 ± 0.002029 | 1.990210 ± 1.429655 | 0.000000 ± 0.000000 | 3/3/3/3/3 |
| JITTER | 4.121383 ± 1.504403 | 14.666667 ± 3.785939 | 1.961316 ± 0.003651 | 14.308331 ± 0.516135 | 0.064226 ± 0.111243 | 3/3/3/3/3 |
| LOSS | 5.119094 ± 0.201471 | 78.333333 ± 15.011107 | 1.872120 ± 0.012923 | 1.460666 ± 2.022733 | 6.233525 ± 0.549986 | 3/3/3/3/3 |

코드로 statistics.mean / statistics.stdev를 계산했으며, 원본 26개 JSON·CSV·요약 계산을 별도로 재대조했다. 위 통계에는 RECOVERY-01이 없다. 모든 metric의 본 표본 n은 조건별 3이다.

**NORMAL 대비 평균 변화량:**

| Condition | Δ TCP Mbps | TCP 변화율 | Δ TCP retx | Δ UDP Mbps | UDP 변화율 | Δ jitter ms | Δ loss percentage points |
|---|---:|---:|---:|---:|---:|---:|---:|
| DELAY | -0.105633 | -2.064% | -1.666667 | -0.065701 | -3.282% | 1.527293 | 0.000000 |
| JITTER | -0.996125 | -19.465% | 13.000000 | -0.040486 | -2.022% | 13.845413 | 0.064226 |
| LOSS | 0.001585 | 0.031% | 76.666667 | -0.129681 | -6.478% | 0.997749 | 6.233525 |

## 6. TCP Throughput 비교

NORMAL 평균 5.117509 Mbps, DELAY 5.011876, JITTER 4.121383, LOSS 5.119094 Mbps였다.

JITTER 평균은 NORMAL 대비 약 19.465% 낮았지만 SD 1.504403 Mbps로 컸다. 특히 JITTER-02 Receiver 2.395182/Sender 2.794800 Mbps를 그대로 포함했다. 재측정하거나 이상치로 제외하지 않았다.

LOSS 평균은 NORMAL보다 약 0.031% 높아 사실상 거의 같았다. NORMAL-01에서도 Receiver 4.880376 Mbps와 retransmits 4회가 관측됐다. 기대상 손실 조건의 throughput이 반드시 낮아야 한다고 보고값을 수정하지 않았다.

DELAY의 Receiver seconds는 약 3.10~3.20초로 Sender의 약 3.00초보다 길었다. throughput은 해당 endpoint의 bytes/time이므로 Receiver 평균 하락에는 종료/수신 시간창 효과도 포함될 수 있다. 이를 그대로 최대 capacity 감소로 해석하지 않는다.

## 7. TCP Retransmission 비교

관측 횟수:

- NORMAL: 4, 1, 0 → 평균 1.666667.
- DELAY: 0, 0, 0 → 평균 0.
- JITTER: 13, 19, 12 → 평균 14.666667.
- LOSS: 93, 79, 63 → 평균 78.333333.

LOSS에서 큰 재전송 증가와 거의 유지된 capped 평균 수신률이 함께 관측됐다. TCP가 손실 복구를 수행한 결과와 부합하지만, 이 짧은 시험만으로 모든 손실 환경에서 성능이 유지된다고 일반화하지 않는다.

재전송은 횟수이며 기존 TShark retransmission_pct와 다른 표본/지표다. Frame capture를 하지 않았으므로 JITTER에서 증가한 재전송의 구체적인 트리거(재정렬, timer, 실제 전달 누락 등)를 확정하지 않는다.

## 8. UDP Throughput 비교

NORMAL 2.001801 → DELAY 1.936100 / JITTER 1.961316 / LOSS 1.872120 Mbps였다.

NORMAL 대비 각각 약 -3.282%, -2.022%, -6.478%다. Sender는 대부분 목표 2 Mbps 근처였지만 Receiver는 실제 도착 bytes와 수신 시간창 기준이다. DELAY/JITTER의 Receiver seconds 연장과 LOSS의 수신 bytes 감소를 구분해서 해석해야 한다.

## 9. UDP Jitter 비교

NORMAL 평균 0.462917 ms 대비 JITTER 14.308331 ms, 변화량 +13.845413 ms였다. 설정의 20ms 변동 파라미터와 Receiver jitter 평균 14.308331 ms를 동일한 값으로 취급하지 않는다.

DELAY 평균 1.990210 ms이고 개별값은 2.593440, 3.019384, 0.357807 ms였다. 고정 지연인데도 관측 jitter가 항상 0 또는 큰 값이 되는 것은 아니었다. 실제 Wi-Fi와 짧은 측정창의 변동을 포함한 결과다.

LOSS jitter는 0.456178, 0.136793, 3.789027 ms로 SD가 2.022733 ms였다. Jitter 하나만으로 손실률이나 장애 원인을 단정하지 않는다.

## 10. UDP Packet Loss 비교

NORMAL/DELAY는 세 번 모두 0 lost/0%였다. JITTER-02는 **1/519, 0.192678%**였으며 나머지 JITTER 두 번은 0이다. loss를 설정하지 않았다는 이유로 이 1 packet을 지우지 않았다.

LOSS 원본:

- LOSS-01: 34/519, 6.551060%.
- LOSS-02: 29/518, 5.598456%.
- LOSS-03: 34/519, 6.551060%.

reported percentage의 단순 반복 평균은 **6.233525 ± 0.549986%**다. 설정 5%와 정확히 일치하지 않는 실제 표본이다. 구성/원본 값을 맞추기 위해 보정하지 않았다. ICMP Ping loss와 혼동하지 않는다.

## 11. TCP/UDP 반응 차이

관측된 대표 차이:

- LOSS: TCP의 capped 평균 Receiver throughput은 NORMAL과 거의 같았으나 재전송은 평균 +76.666667회였다. UDP는 Receiver throughput 평균 -0.129681 Mbps 및 loss 평균 6.233525%가 함께 관측됐다.
- JITTER: UDP Receiver jitter가 약 14.308 ms로 증가했다. TCP는 retransmits 증가와 큰 수신률 변동이 관측됐다.
- DELAY: 재전송/loss 증가 없이 양쪽 Receiver throughput의 작은 하락 및 수신 시간창 연장이 관측됐다.

이는 이번 조건/방향/전송률/시간의 결과다. UDP는 TCP처럼 동일한 신뢰성 재전송을 제공하지 않는 테스트이지만, 위 데이터만으로 일반 서비스의 체감 영향이나 인터넷 bandwidth를 확정하지 않는다.

Raw UDP의 out_of_order는 JITTER 세 번 모두 0이었다. netem 지연 변동이 재정렬을 만들 수 있다는 일반 가능성을 이번 UDP에서 실제로 관측한 사실처럼 보고하지 않는다.

## 12. 측정 실패 및 null

- 본 TCP 12/12, UDP 12/12 성공, exit code 전부 0.
- 복구 TCP/UDP 1회씩 성공. 전체 실행 수 26.
- 실제 metric null 0, malformed JSON 0, timeout 0.
- protocol/환경 실패 0, 재시도 0, 서버 보호/busy 거부 0.
- 신규 Measurement upload 0회, Server Agent 목록 33→33.
- SSH 관리 확인 실패와 최초 dataset mkdir의 권한 문제는 **측정 실패와 구분**했다. 기존 root 소유 experiments 부모를 변경하지 않고, 요청한 dated child만 사용자 소유 0700으로 생성했다.

`errors_and_events.json`은 실패/재시도 없음의 빈 목록, `setup_notes.json`에는 관리 확인/디렉터리 권한 한계를 기록했다. 실제 실패가 없었다는 이유로 파일을 생략하지 않았다.

원본 iperf JSON에는 tool이 생성한 테스트 session cookie/endpoint metadata가 들어 있을 수 있다. 이는 브라우저 Cookie/로그인 정보가 아니다. 사용자 payload/pcap/API Key는 저장하지 않으며 데이터 디렉터리 0700, JSON/CSV 0600으로 로컬 보존한다. Raw JSON을 수정하지 않았고 Git commit/push도 하지 않았다.

## 13. 실험의 한계

1. 조건당 3회, 3초다. 통계는 기술적 요약이지 모집단 성능 추정 또는 확정적인 Rule threshold가 아니다.
2. TCP 5/UDP 2 Mbps 목표의 capped 시험이다. 목표보다 조금 높은 실제 Sender/Receiver rate도 buffer/pacing 및 짧은 구간 결과이며 최대 capacity가 아니다. [iperf3 공식 옵션](https://software.es.net/iperf/invoking.html)
3. 순서가 고정되고 세트마다 TCP가 먼저다. warmup/시간/Wi-Fi 상태와 조건 효과를 완전히 분리하지 못한다.
4. netem은 C egress에 있다. TCP Small Queues, segmentation/offload, kernel timer 및 sender-side queue가 관측에 영향을 줄 수 있어 receiver ingress의 현실적인 TCP 경로 모델과 동일하지 않다. [iproute2 netem 공식 매뉴얼 원본](https://github.com/iproute2/iproute2/blob/main/man/man8/tc-netem.8)
5. wlp1s0의 모든 outgoing traffic에 영향을 주므로 테스트 제어 연결과 작은 NTP/기타 기존 통신도 영향 범위다. 다른 사용자 트래픽을 수집하거나 추가 외부 부하를 만들지는 않았다.
6. Sender/Receiver seconds와 bytes가 다르며 endpoint 수신 창이 끝나는 시점/지연도 throughput 계산에 영향을 준다.
7. 패킷 payload를 캡처하지 않아 재전송/1-packet loss의 정확한 원인까지 분석하지 않았다.
8. 서버 보호 인자의 관리자 직접 조회는 하지 못했다. 사용자 제공 사양을 존중했으며 임계값/정책 변경 또는 회피 요청을 보내지 않았다.

## 14. netem 복구 및 기존 기능 보호

LOSS 종료 직후 own root netem을 reset하고 noqueue를 확인했다. 모든 조건 전후의 reset qdisc 원본은 `qdisc_snapshots.json`에 있다. 안전용 transient timer는 inactive로 정지됐고 iperf3 child process는 남지 않았다.

복구 확인 세트 **RECOVERY-01**(20:46:17 KST 시작, 본 12개에서 제외):

| TCP Receiver Mbps | TCP retx | UDP Receiver Mbps | UDP jitter ms | UDP Lost/Total | Exit / Status |
|---:|---:|---:|---:|---|---|
| 5.237430 | 1 | 2.002454 | 1.665628 | 0/519 | 0/0, ok/ok |

복구 jitter가 NORMAL 평균보다 높았지만 값을 맞추거나 추가 측정하지 않았다. 복구 기준은 impairment 제거와 정상 통신이며 지표가 이전 평균과 정확히 일치하는 것은 아니다.

최종 확인:

- noqueue / netem 없음, target route wlp1s0 및 source 192.168.0.202 유지.
- TCP 5201 연결, Backend health HTTP 200, 복구 TCP/UDP 응답 정상.
- synchronized yes / Leap Normal, A29FC87B / local stratum 4.
- 종료 system time 0.597084 ms fast, RMS offset 3.359824 ms (chrony 잔량/추정 통계, UTC 절대 오차 인증은 아님).
- Agent timer disabled/inactive, production throughput disabled/host null, pending 0.
- 기존 추적 파일 59개와 이전 TIME_SYNC_RECOVERY_C.md 모두 SHA-256 동일.
- Server ID 21~42의 사전/사후 조회 hash 모두 동일. 과거 Measurement/Schema/Rule/AI/Health Score 수정 없음.
- 실제 API Key 미노출 검사(새 파일/보고서 93개)와 26개 Raw JSON/CSV/통계의 독립 검증 결과를 dataset의 validation.json에 기록했다. 기존 unit test 50개도 최종 재실행에서 모두 통과했다.
- 마지막에 기존 fault_test.sh reset을 한 번 더 명시적으로 호출해 No netem root qdisc to remove와 noqueue를 확인했다. 이 reset은 새로운 성능 실행/표본을 추가하지 않았다.

보존 파일:

```text
config.json                         실행 설정/시각/기준선
experiment_runner.py                일회성 실행·정리 절차
qdisc_snapshots.json                 조건 전후 및 세트 전후 상태
raw/<LABEL>_tcp.json                 원본 TCP stdout JSON
raw/<LABEL>_udp.json                 원본 UDP stdout JSON
raw/*.summary.json / *.stderr.txt    상세 해석/종료코드/오류
measurements.csv / measurements.json 본 12세트
condition_summary.csv / .json        n/mean/sample SD/변화량
recovery_measurement.csv / .json     복구 세트, 본 통계 제외
errors_and_events.json / setup_notes.json
final_checks.json / validation.json / raw_manifest.json
```

## 15. 향후 NetDoctor 진단 Rule 확장 제안

이번에는 Rule/AI Prompt/Health Score/Measurement Schema를 변경하지 않았다. 다음은 후속 설계 제안이며 구현된 정책이 아니다.

- TCP receiver rate만 보지 말고 target cap, duration, 방향, Sender/Receiver 차이와 iperf retransmission count를 함께 해석한다.
- LOSS처럼 TCP 수신률이 거의 유지되어도 재전송 비용이 증가할 수 있으므로 단일 throughput threshold로 놓치지 않도록 검토한다.
- UDP loss와 receiver/target 비율, jitter를 별도 지표로 평가한다. Jitter 증가와 loss 증가는 서로 독립적으로 또는 같이 나타날 수 있다.
- 임의의 cutoff를 이 3회 평균에서 만들지 않는다. 승인된 더 긴 duration(서버 최대 10초/Agent 정책 범위 내), 충분한 반복, 조건 순서 교차, baseline 변동을 검증한 후 threshold 근거를 정한다.
- 기존 metrics.tcp는 TShark이고 iperf TCP retransmits는 다른 표본이다. 향후 Optional Schema를 확장할 경우 두 값을 명확히 분리하고 과거 ID 21~42는 그대로 유지한다.
- 측정 실패/null/표본 수를 quality와 coverage로 구분한다. 결측을 0 Mbps 또는 0%로 대체하지 않는다.
- Agent는 실측/feature 생성까지만 담당하고 최종 Rule/Score 및 AI 해석은 SERVER-B에서 별도 정책 버전으로 개발한다.
