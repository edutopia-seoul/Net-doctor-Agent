# TCP/UDP 상세 Measurement 계약 연동 — SERVER-C

검증일: 2026-10-14 KST. 상태: 구현 및 오프라인 테스트 완료, 실제 신규 측정 검증 전.

## 1. Server API 계약

전달된 `TCP_UDP_API_CONTRACT.md` 375줄 전체와 `throughput_full.server-reference.json`을 확인했다. Measurement `schema_version=1.0`, 상세 마커 `iperf-summary-v1`, 배포 OpenAPI API 버전 `0.2.1`이다. throughput 27개 필드/extra 금지와 target_profile의 port 위치가 문서·Fixture·실제 OpenAPI에서 일치했다. Fixture는 가상 데이터로 오프라인 테스트에서만 사용한다.

SHA-256 (수신 파일 기준; 별도의 송신자 서명/체크섬은 제공되지 않아 원격 원본 인증으로 주장하지 않음):

- 계약: `eb1bbeb76cd753fa6f521ba0750730f62871c65c4b267a7d92570698a33af078`
- Fixture: `7c43f7bba999c42029a2b28cd9b74041605fc2e28fb7a1dd2e22eb2f1d263cca`

## 2. 적용한 필드

| 종류 | metrics.throughput 필드 |
|---|---|
| 기존 | tcp_mbps, udp_mbps, udp_jitter_ms, udp_loss_pct |
| TCP | tcp_target_mbps, tcp_sender_mbps, tcp_receiver_mbps, tcp_retransmits, tcp_requested_duration_seconds, tcp_duration_seconds, tcp_streams, tcp_test_status |
| UDP | udp_target_mbps, udp_sender_mbps, udp_receiver_mbps, udp_lost_packets, udp_total_packets, udp_receiver_packets, udp_requested_duration_seconds, udp_duration_seconds, udp_streams, udp_datagram_bytes, udp_test_status |
| 공통 | iperf_contract_version, test_direction, test_status, iperf_version |

대상은 기존 `target_profile.iperf_host`, 신규 `target_profile.iperf_port`만 사용한다. 새 이름을 임의 추가하지 않는다. 기존 `metrics.tcp`의 TShark 통계와 iperf TCP count는 별개다.

## 3. TCP JSON 파싱

Sender와 retransmits는 `end.sum_sent`, Receiver와 실제 duration은 `end.sum_received`. 목표/요청 시간/stream은 `start.test_start`, Client 버전은 `start.version`. bps/1e6 변환에서 기존 3자리 반올림을 제거해 원문 precision을 보존하고, 두 receiver alias를 동일 변수에서 복사한다. 과거 파일/DB 값은 재계산하지 않는다. TCP sender flag는 보고 endpoint 역할이므로 두 summary의 true flag를 잘못 배척하지 않는다.

## 4. UDP JSON 파싱

Receiver Mbps/jitter/lost/packet counter/reported loss/실제 시간은 `end.sum_received`. sender Mbps/count는 `end.sum_sent`. 3.20 단일 stream/omit=0에서는 양의 sender count를 `udp_total_packets`로 사용하고 누락/0이면 receiver counter를 사용한다. `udp_receiver_packets`는 원문 sequence counter이며 실제 도착 수로 재명명하지 않는다. reported %를 재작성하지 않는다.

lost/receiver<=total 및 loss % 정합성(0.01 percentage point)을 검사한다. 모순 시 불명확한 total만 null로 두고 경고를 남겨 유효 receiver 결과를 보존한다. total 또는 receiver counter가 0이면 jitter/loss는 null. 다른 버전/다중 stream은 분모를 추정하지 않는다. reverse/bidir/omit profile은 미지원 오류로 격리한다.

## 5. 부분 성공 처리

기존 내부 결과와 backward-compatible 네 필드 `metrics`/`collect()`는 유지하고, `measurement_metrics`로 정확한 27개 계약 값을 전송한다. protocol 상태는 ok/error/timeout/skipped/unknown, aggregate는 ok/partial/error/skipped/unknown이다. Optional 지표 누락은 유효한 receiver가 있으면 protocol ok와 null, 경고 message로 표현한다. 내부 partial 상태를 금지된 protocol Enum으로 업로드하지 않는다.

실패/timeout/skipped의 해당 protocol 실측 값은 모두 null, 이미 알려진 설정은 유지 가능하다. 성공한 다른 protocol은 보존한다. 누락값을 0으로 채우지 않는다. Collector status는 계약 aggregate와 동일하다. raw stdout/stderr/packet payload는 업로드하지 않는다.

## 6. 설정 및 부하 제한

기존 production 및 smoke profile의 enabled=false를 유지한다. 검증 시 smoke profile+일회성 활성만 사용한다. C→B, TCP 5 Mbps/UDP 2 Mbps, 각 3초/1stream, TCP→UDP 순차, 프로세스 timeout 각 15초, connect timeout 2초. 일반 Ping/DNS/Traceroute/HTTP/TShark 완료 뒤 실행한다. 서버 10 Mbps 보호/최대 시간 정책, timer, chrony, netem 설정을 변경하지 않는다.

## 7. 테스트 결과

기존 50개 테스트 목적을 유지하고 확장 payload 및 precision 관련 기존 assertion만 업데이트했다. 기존 50/50 + 신규 30/30 = **80/80 PASS**. `git diff --check` PASS. 전달 Fixture 완전 일치, OpenAPI 타입·범위·Enum, alias, sender/receiver/count/분모, 부분 성공, optional/null/0 표본, timeout/잘못된 JSON/설치·연결 실패/host skipped, legacy API, POST JSON, 422 queue 보존을 검증했다.

테스트는 fixture/mock 및 기존 localhost API 테스트이며 운영 서버에 가상 Fixture/오류 시험 데이터를 저장하지 않았다. 운영 Validation 통과와 저장은 아래 실제 데이터 검증 결과로 구분한다.

## 8. 신규 Measurement ID

실측 전 — 아직 운영 Measurement POST를 수행하지 않았다.

## 9. 실제 TCP/UDP 실측값

실측 전. 예상값으로 값을 미리 채우지 않는다.

## 10. Server 저장 및 API 조회

실측 전. POST 응답/독립 GET/History/Dashboard proxy를 비교할 계획이며 Agent에서는 직접 PostgreSQL SQL 조회 권한이 없다. 직접 JSONB 조회는 SERVER-B 담당자의 read-only 확인이 별도로 필요하다.

## 11. Rule/AI/Health Score 처리

실측 전. 기존 정책/AI prompt/Score/Rule은 수정하지 않는다. 계약상 상세 지표의 신규 진단 반영은 이번 범위 밖이다.

## 12. 기존 기능 회귀 검증

사전 기존 ID21~42 22개 API 반환 hash와 로컬 기존 데이터/config/Agent ID 107개 파일 hash를 기록했다. 실제 검증 종료 후 비교한다. Agent ID 유지, timer disabled/inactive, netem noqueue, 시간 synchronized=yes/Leap Normal, pending=0을 확인했다. 서버 URL/키 설정은 존재만 확인하고 인증키 값은 출력/저장하지 않았다.

## 13. 남은 문제

실제 신규 Measurement/Rule/AI/v1.1/History/Dashboard API 및 이전 데이터 사후 hash 비교가 아직 남았다. 수신 계약 SHA-256 기록은 송신자 인증 체크섬 검증과 다르다. 브라우저 DOM/시각 검증 및 DB 직접 조회는 Agent 환경만으로 완료했다고 주장하지 않는다.
