# SERVER-C 최종 TCP/UDP 진단 검증용 실험

실행일은 2026-11-29 KST다. 실제 SERVER-B 대상 유선 전체 진단 5회는 완료했다. 격리 veth 실험은 계획 25세트 중 13세트를 시도했고, JITTER-03 UDP 오류에서 후속 12세트를 중단했다. 완전 성공 12세트와 부분 성공 1세트의 원본을 별도 보존했다.

## 사전 보존과 실행 방식

안전 실험 도구·관련 테스트·운영 장애 차단·설계서 4개 파일을 `bff0ab6adc64a2bfc485f3f15eb3fbcd1100dd9b` commit으로 보존했다. 다른 기존 미커밋 변경은 별도로 유지했고 push/reset은 수행하지 않았다.

운영 Collector와 network_lab.py의 기본 3초/최대 5초 설정은 유지했다. 사용자 지정 6초 시험은 별도 experiment_runner.py에서 명시적 `-t 6` 명령을 실행하고 기존 파서·오류 정규화·결과 구조·Namespace 수명 관리를 재사용했다. 전체 진단에는 이 프로세스의 throughput callback만 주입했다. 운영 설정이나 Threshold를 영구 변경하지 않았다.

TCP 5Mbps·UDP 2Mbps, 각 6초, 1stream, TCP→UDP 순차다. SERVER-B의 최대 10Mbps·시험 10초 보호 정책은 유지했다. 한 세트의 합계 요청 시간은 12초이며 각 protocol 요청은 6초다.

## 현재 정책과 환경

SERVER-C는 192.168.0.4/enp1s0, Ethernet 100Mbps Full Duplex이며 실제 SERVER-B는 192.168.0.3:5201이다. 시간 동기화·timer disabled·pending 0·운영 pfifo_fast를 확인했다. 격리 peer는 198.18.0.1/30↔198.18.0.2/30이다. 가상 환경에는 외부 bridge·NAT·default route가 없다.

서버 GET `/api/v1/measurements/45/performance`에서 iperf-lab-v1 정책을 확인했다. Receiver/Target<0.90, UDP loss>3%, jitter>20ms, 최소 실측 5초, UDP 총 500패킷, 최소 손실 3패킷이며 TCP retransmit 경고는 disabled다. 실제 policy_snapshot/hash는 server-before.json과 diagnostic_inputs.json에 보존했다.

## 실제 유선 기준선

다음 측정은 이전 POST와 저장 진단/AI 조회가 끝난 뒤 순차 실행했다. 운영 NIC에는 장애를 주입하지 않았다.

| 순서 | ID | TCP receiver Mbps | UDP receiver Mbps | TCP/UDP 실제초 | UDP 총패킷 | LAB | AI |
|---|---:|---:|---:|---|---:|---|---|
| 1 | 46 | 5.066031 | 2.001313 | 6.002471/6.002364 | 1037 | NO_VIOLATION | True |
| 2 | 47 | 5.066098 | 2.001307 | 6.002391/6.002382 | 1037 | NO_VIOLATION | True |
| 3 | 48 | 5.066052 | 2.001298 | 6.002446/6.002409 | 1037 | NO_VIOLATION | True |
| 4 | 49 | 5.065996 | 2.001351 | 6.002513/6.002248 | 1037 | NO_VIOLATION | True |
| 5 | 50 | 5.065833 | 2.001469 | 6.002705/6.001897 | 1037 | NO_VIOLATION | True |

Gateway/Internet RTT·loss, DNS, HTTP TTFB, TShark sample, Rule/AI/Health Score는 physical 폴더의 각 Measurement 원본과 server.json, 전체 CSV에 함께 기록했다. 이는 현재 유선 환경의 초기 baseline 5건이다. 정상 분포와 링크 최대 용량의 확정에는 추가 근거가 필요하다.

## 격리 조건과 qdisc

NORMAL, DELAY 100ms, JITTER 50±20ms, LOSS 5%, BANDWIDTH 3Mbps를 조건별 5세트 계획했다. 실제 시도는 NORMAL 3 / DELAY 3 / JITTER 3 / LOSS 2 / BANDWIDTH 2세트다. 시간 순서의 편향을 줄이기 위해 반복 번호마다 5개 조건을 교차했다. 각 세트의 TCP/UDP 원본 JSON·stderr·명령·시각·요청/실측 시간, qdisc-before/applied/restored와 통계를 저장했다.

BANDWIDTH는 TBF root 1 / 3Mbps / burst 16kb와 netem child 10 / parent 1:1 / limit 100 / delay 0ms다. TCP 목표 5Mbps는 제한 3Mbps보다 높고 UDP 목표 2Mbps는 제한보다 낮다. 자식 netem이 있으므로 TBF latency 100ms를 결합 queue의 보장된 전체 대기 상한으로 해석하지 않는다.

## 조건별 기술 통계

각 셀은 평균 ± 표본표준편차 / 최솟값~최댓값 / 유효n이다. SD는 n−1 분모다. 실패·null은 원본에서 보존하고 해당 지표의 valid_n/missing_n을 함께 기록했다. SD의 n은 실제 유효값 수이며, 미실행 세트는 not_executed_n으로 별도 기록했다. 계획5회가 모두 완료된 통계로 해석하지 않는다.

| 환경·조건 | TCP receiver Mbps | TCP retransmits | UDP receiver Mbps | UDP jitter ms | UDP loss % |
|---|---|---|---|---|---|
| 실제유선 NORMAL | 5.066002 ± 0.000101 / 5.065833~5.066098 / n=5 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=5 | 2.001347 ± 0.000071 / 2.001298~2.001469 / n=5 | 0.080353 ± 0.065223 / 0.021364~0.184385 / n=5 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=5 |
| 격리 NORMAL | 5.066102 ± 0.000035 / 5.066061~5.066125 / n=3 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=3 | 2.001390 ± 0.000006 / 2.001385~2.001396 / n=3 | 0.012139 ± 0.004810 / 0.007347~0.016967 / n=3 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=3 |
| 격리 DELAY | 4.982872 ± 0.000087 / 4.982819~4.982972 / n=3 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=3 | 1.968536 ± 0.000069 / 1.968461~1.968597 / n=3 | 0.072559 ± 0.010194 / 0.062819~0.083153 / n=3 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=3 |
| 격리 JITTER | 0.807224 ± 0.099568 / 0.692254~0.865124 / n=3 | 0.666667 ± 0.577350 / 0.000000~1.000000 / n=3 | 1.981914 ± 0.001853 / 1.980604~1.983224 / n=2 | 15.228053 ± 2.541789 / 13.430737~17.025369 / n=2 | 0.144648 ± 0.204563 / 0.000000~0.289296 / n=2 |
| 격리 LOSS | 5.066062 ± 0.000002 / 5.066061~5.066063 / n=2 | 176.500000 ± 10.606602 / 169.000000~184.000000 / n=2 | 1.882670 ± 0.004095 / 1.879774~1.885565 / n=2 | 0.011948 ± 0.002110 / 0.010456~0.013440 / n=2 | 5.930569 ± 0.204563 / 5.785921~6.075217 / n=2 |
| 격리 BANDWIDTH | 2.812654 ± 0.000280 / 2.812456~2.812852 / n=2 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=2 | 2.001347 ± 0.000018 / 2.001334~2.001360 / n=2 | 0.010708 ± 0.000760 / 0.010171~0.011245 / n=2 | 0.000000 ± 0.000000 / 0.000000~0.000000 / n=2 |

Sender/receiver·ratio·duration·lost/total/receiver packet과 실제 유선의 일반 진단 지표 전체 통계는 condition_statistics.csv 및 JSON에 있다. 격리 환경에서 측정하지 않은 Gateway/DNS/HTTP 값은 JSON에 만들지 않았으며 전체 CSV의 해당 열은 비워 뒀다.

## 평가 조건과 Rule 탐지 구분

실제 유선은 SERVER-B performance API의 실제 iperf-lab-v1 응답을 기록했다. 격리 13건은 정책 스냅샷에 대한 로컬 후보 기준 비교를 제공한다. 이 데이터의 서버 엔진 격리 평가는 후속 전달 자료를 이용해야 한다. 격리 데이터의 PostgreSQL 업로드는 0회다.

| 환경·조건 | 완전성공/시도/계획 | TCP 평가가능 | UDP 평가가능 | TCP 비율<0.90 | UDP 비율<0.90 | UDP loss>3% 및 lost≥3 | UDP jitter>20ms |
|---|---|---:|---:|---:|---:|---:|---:|
| isolated_veth/BANDWIDTH | 2/2/5 | 2 | 2 | 2 | 0 | 0 | 0 |
| isolated_veth/DELAY | 3/3/5 | 3 | 3 | 0 | 0 | 0 | 0 |
| isolated_veth/JITTER | 2/3/5 | 3 | 2 | 3 | 0 | 0 | 0 |
| isolated_veth/LOSS | 2/2/5 | 2 | 2 | 0 | 0 | 2 | 0 |
| isolated_veth/NORMAL | 3/3/5 | 3 | 3 | 0 | 0 | 0 | 0 |
| physical_ethernet/NORMAL | 5/5/5 | 5 | 5 | 0 | 0 | 0 | 0 |

JITTER 설정의 variation20ms는 iperf3 receiver jitter20ms와 같은 값이 아니다. 고정지연·변동지연을 현재 Throughput/Loss/Jitter 후보가 모두 탐지해야 한다고 가정하지 않는다. TCP 재전송은 원본대로 기록하고 경고 기준은 활성화하지 않았다.

100Mbps는 물리 링크 협상 속도이고 이번5/2Mbps는 시험 송신 목표다. 격리 결과에는 같은커널·sender-egress·timer·queue·TCP Small Queues 영향이 있으며 물리 Ethernet 장비의 성능을 대표하지 않는다. 과거 Wi-Fi/현재유선/격리veth는 별도 scope로 보존한다.

## 실패·결측·보존·종료

JITTER-03에서 TCP는 exit 0 / receiver 0.8642949965851077Mbps로 완료됐지만, 직후 UDP는 약 0.0905초 만에 exit 1이었다. JSON error 원문은 `unable to receive control message - port may not be available, the other side may have stopped running, etc.: Connection reset by peer`다. stderr는 빈 문자열이다. UDP 실측은 null로 보존하고 TCP 성공값은 통계에 포함했다.

확인된 것은 UDP 제어 연결 오류다. listener stdout/stderr는 기존 도구가 /dev/null로 보내므로 server 측 원인은 확인 불가다. #43과의 원인 연관성도 미확정이다. sleep 추가·재시도·조건 변경은 0회이며 cleanup 성공을 확인한 뒤 후속 12세트를 중단했다.

실제 유선 5건의 DNS Cloudflare 값은 null이다. TCP 표본도 원본의 low_sample 상태를 유지했다. 이 결측과 품질 플래그를 원본대로 보존했다.

실행 요약 오류는 `RuntimeError: Lab failure in JITTER-03; subsequent runs stopped.`다. 기존 데이터181개와 Agent ID가 보존됐고, 실험 전 서버 Measurement의 hash도 유지됐다. source 설정 변경은0회다.

종료 검증은 {"links": true, "routes": true, "qdisc": true, "namespaces": true, "iperf3_pids": true}이며 운영 qdisc·route·links·namespace 목록·iperf3 process가 전후 동일하다. lock은 해제 후 재획득했고 시간동기화yes, pending0, timer disabled/inactive다.

기존 테스트97개가 통과했고 실패0/오류0/Skipped0다. 이전 실험 자료와 #43~45를 수정하거나 재전송하지 않았다.

## SERVER-B 전달 자료

- diagnostic_inputs.json은 실제유선5건과 격리13건을 분리한 iperf-summary-v1 throughput 및 실제 meta다. 격리 항목을 운영 Measurement POST에 넣지 않고 읽기 전용/격리 평가에 사용한다.
- all_experiments.csv와 measurements.json은 계획30행(실제시도18·중단후미실행12)을 포함한 전체 세트, condition_statistics.csv/JSON은 조건별 통계, evaluation_summary.json은 sample조건·candidate 비교다.
- physical/ 및 isolated/ 하위의 tcp.json·udp.json과 stderr·*-run.json은 원본·오류·시간·명령 증거다. iperf tool session cookie가 들어갈 수 있어 raw 파일은 private로 보존한다. API키는 포함하지 않는다.
- SHA256SUMS는 이 데이터셋 산출물과 보존한 실행기/집계기의 SHA-256 목록이다. 재검증은 데이터셋 폴더에서 sha256sum -c SHA256SUMS로 수행한다.

데이터셋 경로는 `/home/ikeawolf/NetDoctor-Agent/data/experiments/final_tcp_udp_validation_2026-11-29`다. 이 보고서는 `/home/ikeawolf/NetDoctor-Agent/FINAL_TCP_UDP_VALIDATION_AGENT.md`이며 누적 개발 기록은 REPORT_AGENT.md의 마지막 절에 추가했다.

최종 판정은 WARNING이다. 실제 유선 기준선 5회와 데이터 보존·복구는 완료했으나 격리 25세트 중 12세트가 미실행이다. JITTER의 UDP jitter>20ms 양성 표본도 확보하지 못했다. 추가 실험은 실패 원인과 listener 로그 확보 방안을 검토한 뒤 별도 실행해야 한다. 조건 설정을 보고 측정값이나 Rule 결과를 맞추는 보정은 수행하지 않았다.
