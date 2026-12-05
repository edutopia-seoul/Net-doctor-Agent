# SERVER-C 최종 TCP/UDP 보완 실험

실제 실행은 2026-11-30T00:42:36.897065+09:00부터 2026-11-30T00:45:54.344406+09:00까지다. 미실행 12세트와 별도 JITTER_HIGH 3세트가 모두 성공했다. JITTER_HIGH의 UDP jitter>20ms는 3/3건이다. 운영 Measurement 업로드는 0회다.

## 오류 기록과 세션 관리 개선

network_lab.py가 protocol별 Listener stdout/stderr, 실행 명령, 시작/종료 시각, exit code와 Client 명령·stdout/stderr·JSON error·종료 코드·시각·elapsed를 보존한다. qdisc 상세·통계는 적용 전/후, TCP 후, UDP 후, 복구 후에 기록하며 cleanup.json과 timeline.json에 정리 결과·TCP→UDP 순서를 남긴다. API payload에는 raw 로그를 추가하지 않는다.

Listener는 protocol마다 iperf3 --one-off로 생성한다. 서버 namespace의 ss LISTEN 조회로 준비를 확인하며 준비 점검용 iperf 제어 연결을 열지 않는다. TCP Client 종료 후 Listener 정상 종료를 wait로 확인하고 UDP Listener를 만든다. 준비 제한3초·종료 제한5초와 준비 상태 확인용20ms polling이 있다. TCP/UDP 사이에 고정 sleep을 추가하지 않았다. 준비·종료 확인 또는 Client 실패 시 후속 protocol/세트를 중단한다. 실패한 protocol의 실측은 null이며 이미 성공한 TCP는 보존한다.

Lab Listener는 --server-bitrate-limit 10M과 --server-max-duration 10을 사용한다. Lab 명시 설정 --duration-seconds 6으로 기존 _subtest·파서·결과 투영을 재사용했다. _subtest에는 선택적 runner만 추가했으며 운영 Collector의 기본 설정과 1~5초 validator, Host allowlist는 유지했다. SERVER-B 설정·Threshold는 변경하지 않았다.

기존97개+신규12개=109개가 통과했다. 신규 검증은 socket readiness, 중복 Listener 거부, 조기 종료/종료 제한, Client 오류/Timeout 원문, TCP 성공 보존과 실패 후 중단, 정리 오류에도 자원 삭제, 기존 로그 보존, JITTER_HIGH 고정 조건, 운영 duration 제한이다.

실제 격리 사전 점검은 6개 조건의 verify-only 생성/복구, NORMAL1초 로그 수집, 의도한 Client 오류의 원문 보존·Listener 종료·qdisc 복구·namespace 삭제를 통과했다. 의도한 오류는 prechecks/controlled-client-error에 명시했으며 실험 실패 표본에 포함하지 않는다.

## 환경과 고정 조건

SERVER-C 192.168.0.4/enp1s0, Ethernet100Mbps Full Duplex, SERVER-B 192.168.0.3이다. 이번 실측 대상은 private namespace의 198.18.0.1/30→198.18.0.2/30:5201이며 iperf3 3.20, iperf-summary-v1을 사용했다. 외부 bridge/NAT/default route가 없고 운영 enp1s0의 qdisc/route/link는 변경하지 않았다.

TCP5Mbps·UDP2Mbps, 각6초·1stream·agent_to_target 순차다. NORMAL 장애없음, DELAY100ms, JITTER50ms20ms, LOSS5%, BANDWIDTH는 TBF3Mbps/burst16kb/latency100ms 아래 netem limit100/delay0ms로 이전 조건을 유지했다. 자식 netem이 queue를 담당하므로 TBF latency가 전체 queue 지연 상한을 보장하지 않는다. 실제 명령과 qdisc·통계는 개별 폴더에 보존했다.

JITTER_HIGH는 실행 전 experiment_config.json에 delay100ms50ms로 고정하고 3세트만 수행했다. 기존 JITTER 통계와 분리하며 실제값을 맞추기 위한 재시도·보정은 하지 않았다. protocol별 one-off Listener는 과거 지속 Listener와 다른 실행기 수명 관리이므로 세션 차이를 metadata에 남겼다. Namespace 결과는 물리 Ethernet 최대 성능 또는 과거 Wi-Fi 기준을 대표하지 않는다.

## 전체 후속 개별 결과

표만 반올림했으며 원래 정밀도와 전체27필드는 JSON·CSV에 유지했다.

| Label | 상태 | TCP 수신 Mbps | 재전송 | UDP 수신 Mbps | Jitter ms | Loss % | UDP total | TCP/UDP 실제초 |
|---|---|---:|---:|---:|---:|---:|---:|---|
| NORMAL-04 | ok | 5.066255 | 0 | 2.001621 | 0.012260 | 0.000000 | 1037 | 6.002206/6.001440 |
| NORMAL-05 | ok | 5.065938 | 0 | 2.001375 | 0.009862 | 0.000000 | 1037 | 6.002581/6.002178 |
| DELAY-04 | ok | 4.982987 | 0 | 1.968507 | 0.059300 | 0.000000 | 1037 | 6.102505/6.102396 |
| DELAY-05 | ok | 4.982892 | 0 | 1.968540 | 0.064921 | 0.000000 | 1037 | 6.102621/6.102294 |
| JITTER-04 | ok | 0.693948 | 2 | 1.986130 | 13.334286 | 0.096432 | 1037 | 6.044118/6.042416 |
| JITTER-05 | ok | 1.036556 | 1 | 1.981991 | 14.144272 | 0.096432 | 1037 | 6.069578/6.043345 |
| LOSS-03 | ok | 5.065991 | 63 | 1.891334 | 0.013272 | 5.496625 | 1037 | 6.002518/6.002283 |
| LOSS-04 | ok | 5.065992 | 100 | 1.902913 | 0.010567 | 4.918033 | 1037 | 6.002517/6.002284 |
| LOSS-05 | ok | 5.066140 | 129 | 1.904996 | 0.010832 | 4.821601 | 1037 | 6.002342/6.001802 |
| BANDWIDTH-03 | ok | 2.812154 | 0 | 2.001413 | 0.016723 | 0.000000 | 1037 | 6.338840/6.002065 |
| BANDWIDTH-04 | ok | 2.557982 | 0 | 2.001364 | 0.014499 | 0.000000 | 1037 | 6.148846/6.002209 |
| BANDWIDTH-05 | ok | 2.812087 | 0 | 1.999818 | 0.009103 | 0.000000 | 1036 | 6.338990/6.001057 |
| JITTER_HIGH-01 | ok | 0.346397 | 0 | 1.969792 | 28.804833 | 0.385728 | 1037 | 6.054187/6.063130 |
| JITTER_HIGH-02 | ok | 0.343413 | 0 | 1.963717 | 35.633956 | 0.385728 | 1037 | 6.106797/6.081887 |
| JITTER_HIGH-03 | ok | 0.343663 | 0 | 1.967768 | 30.470721 | 0.192864 | 1037 | 6.102351/6.092913 |

## 후속 세션 통계

| 조건 | Metric | 유효 n | 평균 | 표본 SD | 최소 | 최대 |
|---|---|---:|---:|---:|---:|---:|
| NORMAL | tcp_receiver_mbps | 2 | 5.066096 | 0.000224 | 5.065938 | 5.066255 |
| NORMAL | tcp_retransmits | 2 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| NORMAL | udp_receiver_mbps | 2 | 2.001498 | 0.000174 | 2.001375 | 2.001621 |
| NORMAL | udp_jitter_ms | 2 | 0.011061 | 0.001695 | 0.009862 | 0.012260 |
| NORMAL | udp_loss_pct | 2 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| DELAY | tcp_receiver_mbps | 2 | 4.982940 | 0.000067 | 4.982892 | 4.982987 |
| DELAY | tcp_retransmits | 2 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| DELAY | udp_receiver_mbps | 2 | 1.968523 | 0.000023 | 1.968507 | 1.968540 |
| DELAY | udp_jitter_ms | 2 | 0.062111 | 0.003975 | 0.059300 | 0.064921 |
| DELAY | udp_loss_pct | 2 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| JITTER | tcp_receiver_mbps | 2 | 0.865252 | 0.242260 | 0.693948 | 1.036556 |
| JITTER | tcp_retransmits | 2 | 1.500000 | 0.707107 | 1.000000 | 2.000000 |
| JITTER | udp_receiver_mbps | 2 | 1.984061 | 0.002927 | 1.981991 | 1.986130 |
| JITTER | udp_jitter_ms | 2 | 13.739279 | 0.572747 | 13.334286 | 14.144272 |
| JITTER | udp_loss_pct | 2 | 0.096432 | 0.000000 | 0.096432 | 0.096432 |
| LOSS | tcp_receiver_mbps | 3 | 5.066041 | 0.000086 | 5.065991 | 5.066140 |
| LOSS | tcp_retransmits | 3 | 97.333333 | 33.080709 | 63.000000 | 129.000000 |
| LOSS | udp_receiver_mbps | 3 | 1.899748 | 0.007361 | 1.891334 | 1.904996 |
| LOSS | udp_jitter_ms | 3 | 0.011557 | 0.001491 | 0.010567 | 0.013272 |
| LOSS | udp_loss_pct | 3 | 5.078753 | 0.365086 | 4.821601 | 5.496625 |
| BANDWIDTH | tcp_receiver_mbps | 3 | 2.727408 | 0.146727 | 2.557982 | 2.812154 |
| BANDWIDTH | tcp_retransmits | 3 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| BANDWIDTH | udp_receiver_mbps | 3 | 2.000865 | 0.000907 | 1.999818 | 2.001413 |
| BANDWIDTH | udp_jitter_ms | 3 | 0.013442 | 0.003919 | 0.009103 | 0.016723 |
| BANDWIDTH | udp_loss_pct | 3 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| JITTER_HIGH | tcp_receiver_mbps | 3 | 0.344491 | 0.001655 | 0.343413 | 0.346397 |
| JITTER_HIGH | tcp_retransmits | 3 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| JITTER_HIGH | udp_receiver_mbps | 3 | 1.967092 | 0.003093 | 1.963717 | 1.969792 |
| JITTER_HIGH | udp_jitter_ms | 3 | 31.636503 | 3.560690 | 28.804833 | 35.633956 |
| JITTER_HIGH | udp_loss_pct | 3 | 0.321440 | 0.111350 | 0.192864 | 0.385728 |

condition_statistics.json/CSV는 이번 세션 전용이다. campaign_statistics.json은 원본13세트와 보완12세트의 출처를 표시한 합산 참고 통계이며 JITTER_HIGH는 별도 조건이다. 원래25세트는 이제 전부 시도됐으나 **완전 성공24·부분 성공1**이다. 기존 JITTER-03을 재시험하거나 성공으로 바꾸지 않았다.

## 품질·오류·평가 범위

TCP와 UDP 실제시간은 전15세트에서5초 이상이며 UDP 표본은1036~1037개다. 계약27필드·receiver alias·세션 순서·cleanup 검증은15/15 통과했다. JITTER_HIGH 실제 UDP jitter는 28.804832738516748, 35.633955695726875, 30.470721024818136 ms다. 최소 시간/표본을 만족한20ms 초과 입력3건을 확보했으며 SERVER-B 진단 엔진의 실제 양성 판정은 이번 세션에서 실행하지 않았다. 참조 policy_snapshot/hash는 이전 자료에서 가져왔음을 명시했다.

후속 실험 실패·결측·미실행은0건이다. 기존 #43과 JITTER-03의 근본 원인은 계속 미확정이며 이번 개선/성공으로 과거 원인을 단정하지 않는다. 기존 JITTER-03 UDP 원문·null·partial은 보존했다. SIGTERM/오류는 가능한 정리 정보를 남기지만 SIGKILL/호스트 장애 시 종료 로그 기록까지 보장하지 않는다. 기존 PID/network/mount namespace와 외부 deadline을 유지했다.

## 보존·복구·Git

기존 data 436개는 변경·누락0이며 원본 SHA256SUMS 254개 검증이 성공했다. Agent ID hash가 동일하며 Measurement ID21~50을 수정·재업로드하지 않았다. API 등록/POST 호출은0회다. 기존 설정과 다른 미커밋 변경도 유지했다.

운영 links/routes/qdisc, namespace 목록, iperf3 프로세스 전후가 동일하고 잠금 재획득이 성공했다. enp1s0 pfifo_fast 유지, 잔여 namespace/veth/iperf3 없음, Timer disabled/inactive, Pending 0, 시간 synchronized=yes, chrony Leap Normal이다.

테스트 109 passed / failures 0 / errors 0 / skipped 0다. Branch feature/tcp-udp-detail-contract, HEAD bff0ab6adc64a2bfc485f3f15eb3fbcd1100dd9b 유지다. 이번 소스·테스트·보고서는 미커밋이며 commit/push/reset은 수행하지 않았다.

## 전달 자료와 수동 전송

원본은 /home/ikeawolf/NetDoctor-Agent/data/experiments/final_tcp_udp_supplement_2026-11-30이다. raw JSON, Listener/Client 로그, 실험 CSV, 조건 통계, diagnostic_inputs.json, SHA256SUMS와 이 보고서 사본을 포함한다. 새 manifest는 자기 자신을 제외한 이 데이터셋 산출물만 검증하며 과거 manifest와 구분한다.

기존 엄격한 SSH 검사로 .3 연결을 시도했지만 저장된 ED25519 호스트 키가 없어 Host key verification failed로 차단됐다. 전송과 B 프로젝트 실제 경로 확인을 하지 못했으며 SSH/방화벽/known_hosts/인증 설정은 변경하지 않았다. 인증정보·환경파일·개인키·패킷 Payload는 전달 자료에 포함하지 않는다.

SERVER-B 실제 프로젝트 루트에서, 기존 승인된 C 접속 정보가 있는 경우 다음 명령을 사용한다. 목적지가 이미 있으면 mkdir 실패로 중단하므로 기존 파일을 덮어쓰지 않는다. B에서의 실제 checksum 비교는 아직 미수행이다.

```bash
mkdir -p reports/final_tcp_udp_validation
dst=reports/final_tcp_udp_validation/supplement_2026-11-30
if mkdir "$dst"; then
  scp -rp -o StrictHostKeyChecking=yes     ikeawolf@192.168.0.4:/home/ikeawolf/NetDoctor-Agent/data/experiments/final_tcp_udp_supplement_2026-11-30     "$dst/" &&
  (cd "$dst/final_tcp_udp_supplement_2026-11-30" && sha256sum -c SHA256SUMS)
fi
```

최종 판정은 **실험/복구 PASS, SERVER-B 전달·진단 엔진 실제 양성 평가 대기 WARNING**이다.
