# 실험 결과와 원본 위치

이자료는기존실험만재사용한다. 원본을수정하거나실패를제외하지않았다. 정확한원본/사본 SHA 는 PROVENANCE.json 에있다.

| 자료 | 완료 범위 | 원본 위치(프로젝트 기준) |
|---|---|---|
| 4 종장애 |20 건, ID21~40, 각조건 5 건 |data/experiments/final_four_conditions_2026-09-28.json |
| 과거 Wi-Fi TCP/UDP |12 세트/24 회, 복구 1 세트/2 회 |data/experiments/tcp_udp_fault_comparison_2026-10-13/ |
| 유선정상 |5 건, ID46~50 |data/experiments/final_tcp_udp_validation_2026-11-29/physical/ |
| 격리원본 |13 시도/12 완전성공/1partial, 그날 12 미실행 |data/experiments/final_tcp_udp_validation_2026-11-29/isolated/ |
| 보완 |12 누락세트성공+별도 JITTER_HIGH3 성공 |data/experiments/final_tcp_udp_supplement_2026-11-30/isolated/ |
| Controlled Probe #51 |기존 30 개/Probe236 개/20 성공연결 |data/validation/measurement_quality_2026-11-30/ |
| L1/L2 #52 |RX+1681/TX+2770, errors/drops0, 유효 41.135 초 |data/validation/link_layer_integration_2026-11-30/ |
| 최종 #53 |9ok/DNSpartial, 정확히 1POST/1 신규 |data/validation/final_end_to_end_2026-11-30/ |

원조건 25 세트는 24ok+1partial, JITTER_HIGH 별도 3 건을합하면 28 세트/27ok+1partial 다.
28 개모두 TCP 성공, UDP27 성공/1 실패로 protocol56 회중 55 성공이다. 초기미실행 12 행은세션이력이며보완자료와함께본다.

## 격리 28 세트 기술 통계

기존 campaign_statistics 의값을사용한다. 셀은평균±표본 SD(유효 n), 실패 UDP 는 null 로유지한다.
세션별실행기수명관리차이가있으므로조건간인과효과의확정으로해석하지않는다.

| 조건 | TCP 수신 Mbps | TCP 재전송 | UDP 수신 Mbps | UDPJitter ms | UDPLoss % |
|---|---|---|---|---|---|
| NORMAL | 5.066100 ± 0.000115 (n=5) | 0.000000 ± 0.000000 (n=5) | 2.001433 ± 0.000105 (n=5) | 0.011708 ± 0.003555 (n=5) | 0.000000 ± 0.000000 (n=5) |
| DELAY | 4.982899 ± 0.000079 (n=5) | 0.000000 ± 0.000000 (n=5) | 1.968531 ± 0.000050 (n=5) | 0.068380 ± 0.009416 (n=5) | 0.000000 ± 0.000000 (n=5) |
| JITTER | 0.830435 ± 0.143665 (n=5) | 1.000000 ± 0.707107 (n=5) | 1.982987 ± 0.002353 (n=4) | 14.483666 ± 1.732549 (n=4) | 0.120540 ± 0.121341 (n=4) |
| LOSS | 5.066049 ± 0.000062 (n=5) | 129.000000 ± 49.553002 (n=5) | 1.892916 ± 0.010899 (n=5) | 0.011713 ± 0.001507 (n=5) | 5.419479 ± 0.542939 (n=5) |
| BANDWIDTH | 2.761506 ± 0.113774 (n=5) | 0.000000 ± 0.000000 (n=5) | 2.001058 ± 0.000693 (n=5) | 0.012348 ± 0.003172 (n=5) | 0.000000 ± 0.000000 (n=5) |
| JITTER_HIGH | 0.344491 ± 0.001655 (n=3) | 0.000000 ± 0.000000 (n=3) | 1.967092 ± 0.003093 (n=3) | 31.636503 ± 3.560690 (n=3) | 0.321440 ± 0.111350 (n=3) |

유선기준선 46~50 은 TCP 수신평균 5.066002Mbps/UDP2.001347Mbps/Jitter0.080353ms/loss0%다.
과거 Wi-Fi 의 NORMAL 은 TCP5.117509/UDP2.001801Mbps/Jitter0.462917ms 이며환경·시간·duration 이다르다.
해당개별값/valid_n/min/max/SD 는 csv/의각환경별파일에서확인한다. 서로합산하지않는다.

## JITTER-03 partial 과양성입력

JITTER-03 TCP 수신 0.8642949965851077Mbps, UDPexit1/약 0.090536 초/Connection reset by peer 이다.
UDP 실측은 null 이며과거 Listener 로그가없어근본원인은미확정이다. 재측정으로기존결과를바꾸지않았다.
원본 rawJSON 과실행오류를대표사본에포함했다. 이후보완 12 세트는별도 Label/세션이다.
JITTER_HIGH 는사전고정 delay100ms50ms 로 3 회만실행했고 UDP 실측은
28.804832738516748, 35.633955695726875, 30.470721024818136ms 로 3/3 이 20ms 초과다.
원래 JITTER 통계와섞지않는다. 실제 SERVER-B 양성 Rule 평가까지이번자료에서확인된것은아니다.

## 파일선택과공유정책

csv/lab_all_28_sets.csv 와 raw_json/diagnostic_inputs_28_sets.json 에모든개별격리결과 27 필드·명령·qdisc·오류·session 을보존했다.
csv/initial_session_all_30_planned_rows.csv 는물리 5+격리계획 25 행이며 12not_executed 도남아있다.
raw_json/에는선별대표 iperf 원본형태사본과 51/52/53Payload 사본, 53 서버분석응답이있다.
실제 Agent ID·host/session 식별자를제거한비식별화사본이며원본과해시가다를수있다. 원본이아니며 API 업로드용도아니다.
원본 6 개 SHA256SUMS 와 Wi-Firaw_manifest26 항목은릴리스점검시검증했다. ZIP 의 manifest 는선별사본검증용이다.
