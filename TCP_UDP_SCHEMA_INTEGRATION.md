# TCP/UDP 상세 Measurement 계약 연동 — SERVER-C

검증일: 2026-10-14 KST. **상세 계약 수신·저장·조회 PASS / 전체 WARNING (실제 UDP 연결 실패, TCP 성공을 보존한 partial 1건).**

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

- Feature branch: `feature/tcp-udp-detail-contract`, 구현 commit `9f235a6`, 기준 commit `3d98b1d`.
- 실제 Server 응답의 **Measurement ID 43**, Agent ID 유지.
- Timestamp: `2026-10-14T13:32:53.729192+00:00` / KST `2026-10-14 22:32:53.729192`.
- 신규 진단 1회, TCP 1회 → UDP 1회, Measurement POST 1회. 추가 진단/iperf 재시험/운영 Fixture POST 없음.

## 9. 실제 TCP/UDP 실측값

| Metric | TCP | UDP |
|---|---:|---:|
| Target Mbps | 5 | 2 |
| Sender Mbps | 5.241903258692798 | null |
| Receiver Mbps / legacy alias | 5.24022844440713 | null |
| iperf retransmits | 0 | 해당 없음 |
| Jitter ms | 해당 없음 | null |
| Lost / Total / Receiver packet counter | 해당 없음 | null / null / null |
| Loss % | 해당 없음 | null |
| Requested duration s | 3 | 3 |
| Receiver measured duration s | 3.001518 | null |
| Streams | 1 | 1 |
| UDP datagram bytes | 해당 없음 | null |
| Test status / exit code | ok / 0 | error / 1 |

공통: `iperf_contract_version=iperf-summary-v1`, `test_direction=agent_to_target`, `test_status=partial`, `iperf_version=iperf 3.20`, 대상 SERVER-B/port5201. UDP datagram은 실패 원문에 start metadata가 없어 null이며 guessed default를 넣지 않았다. TCP 값은 capped 짧은 시험이지 최대 링크 용량이 아니다.

TCP 시작 KST22:33:18.301092, 프로세스 3.048525초. UDP 시작22:33:21.349855, 0.007296초 뒤 exit1이며 `connection_failed`로 분류했다. UDP receiver summary가 없으므로 송신 목표 2 Mbps를 실제값으로 대체하지 않았다. TCP와 UDP는 겹치지 않았다. Agent 원본 partial JSON과 실패 실행의 summary도 비공개 증거에 남겼다.

일반 지표: Gateway RTT2.307 ms/loss0%, Internet RTT4.549 ms/loss0%, DNS System58/Google62/Cloudflare null ms, traceroute12 hops, HTTP TTFB258.329/total259.771 ms, TShark30 packets/retransmits0(0%). DNS partial, iperf3 partial, 나머지 Collector ok. TShark packet counter와 iperf retransmits는 다른 시험/통계다.

## 10. Server 저장 및 API 조회

- 운영 Agent 등록 HTTP200/Agent ID 일치. 실제 기존 API 키를 사용했으며 값은 출력/저장하지 않았다.
- 기존 production `client.upload()` 경로를 사용해 POST **HTTP200**, **60.966755초**, timeout120초, 정확히1회. 응답 ID43을 확인했다. 요청 timeout/422/재전송 없음.
- Agent의 **27개 throughput 값 전체**가 POST 응답과 독립 GET `/api/v1/measurements/43`에서 정확히 동일했다. 실패 UDP의 null 및 status/config metadata도 소실되지 않았다. `target_profile`(port 포함)와 collector_status도 일치했다.
- Diagnosis 내 Measurement, History의 ID43, Dashboard3001 `/api/v1/measurements/43` proxy의 throughput도 동일. Dashboard root/proxy HTTP200. 브라우저 DOM/시각 검증은 미실시.
- PostgreSQL JSONB에 저장된 값의 외부 API round-trip을 검증했다. **직접 SQL/JSONB 조회는 Agent에서 수행하지 못했으며 SERVER-B 담당자에게 ID43과 원본 매핑 근거를 전달해 read-only DB 확인할 수 있다.** HTTP200만으로 판단하지 않았다.
- 기존 DNS `query_success`는 Server 미정의 보조 필드로 제거되는 기존 동작이다. 신규 throughput 27필드에는 제거/변환/반올림 차이가 전혀 없다.
- Queue 0→1→0. 증거 파일과 재조회 성공을 확인한 뒤 ID43에 해당하는 성공 Queue item만 제거했다. partial 측정의 성공 업로드와 Collector 성공을 혼동하지 않는다. 원본 JSON은 증거 파일에 남아 복구 가능하다. 행 수33→34, Agent ID+timestamp 일치 행1개.

## 11. Rule/AI/Health Score 처리

- Diagnosis API HTTP200: Rule severity normal, findings/triggered_rules 없음. AI `available=true`, severity normal, confidence MEDIUM, model `qwen3.5:4b-q4_K_M`, error=null. 응답 내용은 원문대로 유지했다.
- Health Score `health-score-v1.1`은 **최초 POST 응답에 이미 포함**되어 자동 저장을 확인했다. ID43/created_at `2026-10-14T13:36:08.577418Z`, 이후 GET HTTP200. 수동 backfill 없음.
- Overall100/normal, Coverage0.95, quality low_confidence, guard없음. Local/Internet/DNS/TCP/HTTP 각각100. TCP quality low_sample=true/sample_size30, DNS partial/coverage0.6667이다.
- 현재 Score/Rule은 상세 UDP 실패를 새 장애 Rule로 평가하지 않는다. Score100이 UDP 시험 성공을 뜻하지 않는다. 실제 Collector는 partial이다. AI measured_facts에는 기존 throughput.tcp_mbps만 포함됐고 신규 설정/count/port 확장을 요구하지 않았다. 기존 Rule/AI/Score/Server 정책 변경 없음.

## 12. 기존 기능 회귀 검증

사전/사후 **기존 ID21~42 22개 API 반환 SHA-256 전부 동일**, 로컬 기존 데이터/config/Agent ID **107개 파일 SHA-256 전부 동일**. 과거 파일/CSV/Measurement 수정·재전송·Backfill 없음. Agent ID와 기본 disabled 설정 유지.

최종 timer disabled/inactive, qdisc noqueue(netem 없음), pending0, iperf3 프로세스 없음. 시작/종료 모두 synchronized=yes/Leap Normal. 최종 selected time.cloudflare.com/ReferenceA29FC87B/Stratum4/Reach377, system offset0.000068084s fast/RMS0.000527705s. chrony 설정·daemon·timezone·네트워크·Server 보호/서비스를 변경하지 않았다.

전송 JSON의 packet payload/cookie/credentials/HTTP body/browsing history 금지 필드가 없고 API Key 값도 포함되지 않음을 검사했다. iperf JSON은 인증 cookie/connection identifiers를 제외한 start.version/test_start와 end summaries만 증거에 보존한다. TShark는 기존 제한된 diagnostic host filter로 숫자만 수집하며 pcap 파일을 쓰지 않는다.

증거(모두 권한600, Git에 추가하지 않음):

- `data/validation/tcp_udp_schema_2026-10-14_baseline.json`
- `data/validation/tcp_udp_schema_2026-10-14_measurement.json` — 원본 Agent JSON/두 실행 summary/내부 매핑
- `data/validation/tcp_udp_schema_2026-10-14_server_checks.json` — POST/GET/Rule/AI/v1.1/History/proxy
- `data/validation/tcp_udp_schema_2026-10-14_final_checks.json` — 원본 hash/Queue/환경 복구 확인

## 13. 남은 문제

1. **UDP 실제 성공 데이터는 이번 ID43에 없다.** TCP 직후 UDP가 연결 실패했다. 재확인 TCP5201/8000/3001 연결 및 health200은 정상이라 일시적 server listen/restart 공백 가능성이 있지만, SERVER-B service journal을 읽지 못해 원인을 확정하지 않는다. Raw stderr/error 문장은 무조건 로깅하지 않고 실패 분류/exit code만 남겼다. 다음 운영 단계에서 B서버의 22:33:21KST 로그/Restart 정책 확인과 짧은 cooldown 필요 여부를 검토한 뒤 별도 승인된 UDP 성공 실측이 필요하다. 무리한 반복/보호 우회/전체 진단 추가/이번 실패값 교체는 하지 않았다.
2. Cloudflare DNS 결측/TShark30 low sample은 기존 Collector 제한이다. Health Score 정책을 변경하지 않았다.
3. 수신 파일 checksum은 앞의 수신 시 값과 종료 시 값이 동일하다. 별도 송신자 checksum이 없어 외부 원본 인증으로 주장하지 않는다. SQL/브라우저 직접 검증은 미실시다.
4. 첫 Git commit은 작성자 설정 부재로 실패했다. 전역/로컬 설정을 바꾸지 않고 기존 commit 작성자(ikeawolf/localhost)를 commit 인자로 지정하여 해결했다. 이번 작업은 로컬 feature branch commit만 하며 push/merge하지 않았다. 기존 미추적 실험 문서/데이터는 건드리거나 commit에 포함하지 않았다.

**최종: 계약 구현·80개 테스트·ID43 부분 성공 저장·API 값 일치 PASS, 전체 WARNING. UDP 성공 상세 수집/저장까지 완료했다고 주장하지 않는다.**
