# SERVER-C TCP/UDP iperf3 Collector 개선 및 통합 진행 기록

작성일: 2026-10-09 (Asia/Seoul).

현재 판정: **구현/자동 테스트 PASS, 실제 측정 및 신규 Server 통합 보류(WARNING)**.

사전 점검에서 `NTPSynchronized=no`, chrony `Leap status: Not synchronised`, 선택 소스 없음이 확인되었다. 기존 NTS 소스의 NTS-KE timeout이 반복되고 있다. 시간 설정 변경은 별도 승인을 요청했으며, 승인 전에는 Smoke Test와 신규 Measurement를 실행하지 않았다. 테스트 fixture 값을 실제 측정값으로 보고하지 않는다.

Git 복구 지점: `093a03d` (`checkpoint/pre-iperf3-integration-20261009`). 기능 브랜치: `feature/iperf3-safe-integration`. 구현 commit: `276f424` (`fix: isolate bounded iperf3 tests and use receiver throughput`). 원격 push/merge는 수행하지 않았다.

## 1. 변경한 Collector 구조

`netdoctor/collectors/throughput.py`에 protocol별 `SubtestResult` 및 전체 `ThroughputResult`를 도입했다. `collect_result()`가 상세 내부 결과를 반환하고 기존 `collect()`는 기존 네 필드만 반환하는 wrapper로 유지한다.

```text
일반 Interface/Ping/DNS/Traceroute/HTTP/TShark 완료
  → TCP bounded process → TCP parsing/상태 확정
  → UDP bounded process → UDP parsing/상태 확정
  → ThroughputResult.metrics (Schema 1.0 기존 4필드)
  → Measurement JSON → Queue → 기존 Upload 경로
```

실행과 파싱은 순차다. TCP가 실패해도 UDP를 실행하고, UDP가 실패해도 성공한 TCP 값은 보존한다. 기존 일반 Collector와 iperf3가 겹치지 않는 순서를 unit test로 확인했다.

변경 파일:

- `netdoctor/collectors/throughput.py`: 독립 실행/결과/상태, rate cap, allowlist, timeout.
- `netdoctor/parsers/measurements.py`: Receiver 기반 파싱, 상세 송수신 정보, JSON 검증.
- `netdoctor/main.py`: iperf 상태 반영, process timeout 격리, 일회성 CLI opt-in.
- `netdoctor/config.py`: bool/float parsing 및 성능 설정 검증.
- `config.yaml`: 기존 host null 유지, 기본 disabled 및 안전한 rate/duration 추가.
- `config.iperf-smoke.yaml`: SERVER-B 지정, 기본 disabled인 수동 검증 profile.
- `fixtures/iperf_tcp.json`, `fixtures/iperf_udp.json`: 송수신 값이 다른 합성 summary 추가.
- `tests/test_throughput.py`: 신규 36개 테스트.
- `README.md`: 정책, 설정, 단위/범위, 제한 및 실행 안내.
- 이 문서 및 `REPORT_AGENT.md`: 실제 진행 상태 기록.

Server API Schema, 인증 설정, Rule/AI/Health Score 정책, timer, netem은 변경하지 않았다.

## 2. 수정된 오류 처리

각 protocol은 독립적으로 다음을 처리한다:

| 실패 | 처리 / 보존 |
|---|---|
| `subprocess.TimeoutExpired` | 해당 protocol error/timeout, 다른 protocol 계속 실행 |
| `FileNotFoundError` | error/not_installed |
| nonzero return code | error/process_failed; 제한된 분류로 connection_failed/server_busy 구분 |
| 연결 OS 오류 | error/execution_failed |
| `JSONDecodeError` | error/invalid_json |
| JSON 내부 error | error/invalid_result, 원문 error는 로그/업로드에 복사하지 않음 |
| 필수 Receiver summary/bitrate 누락 | error/invalid_result, Sender/legacy 값으로 대체하지 않음 |
| UDP jitter 또는 loss 누락 | Receiver Mbps 등 정상 값 보존, partial 및 누락 값 null |
| list/null summary/잘못된 numeric type/NaN/Infinity/음수 | ValueError로 정규화하여 protocol 실패 격리 |

bool을 숫자로 취급하지 않고 counter는 음이 아닌 정수, loss는 0~100, duration은 양수로 검증한다. 큰 JSON 정수가 `math.isfinite`에서 overflow하는 경우도 ValueError로 처리한다. 비정상 JSON을 정상 0 Mbps로 변환하지 않는다.

main의 일반 Collector 경계에도 `TimeoutExpired` 처리를 추가하여 해당 Collector 실패를 기록하고 나머지 측정을 유지한다. Timeout 프로세스의 원시 stdout/stderr/payload를 출력하거나 저장하지 않는다. 표준 `subprocess.run(timeout=...)`가 해당 child를 종료/회수하는 기존 실행 방식을 사용한다.

## 3. TCP JSON 매핑

| JSON 출처 | 내부 상세 필드 | 업로드 |
|---|---|---|
| `end.sum_sent.bits_per_second` ÷ 1e6 | sender_mbps | 미포함 |
| `end.sum_received.bits_per_second` ÷ 1e6 | receiver_mbps | `metrics.throughput.tcp_mbps` |
| `end.sum_sent.retransmits` | retransmissions | 미포함; 없으면 null |
| `end.sum_sent.seconds` | sender_duration_s | 미포함 |
| `end.sum_received.seconds` | receiver_duration_s | 미포함 |

Mbps는 SI 단위이며 소수점 3자리로 저장하는 기존 계약을 유지한다. Sender와 Receiver를 구분하며 receiver bitrate가 없으면 실패다. 부가적인 retransmits가 없는 플랫폼은 null로 보존한다. TShark의 재전송 비율을 iperf3 재전송 횟수로 덮어쓰지 않는다.

## 4. UDP JSON 매핑

`end.sum_received`만 Receiver 결과 출처로 사용한다. legacy `end.sum`이나 Sender 값으로 fallback하지 않는다.

| JSON 출처 | 내부 상세 필드 | 업로드 |
|---|---|---|
| Receiver bits_per_second ÷ 1e6 | receiver_mbps | udp_mbps |
| Receiver jitter_ms | jitter_ms | udp_jitter_ms |
| Receiver lost_percent | loss_pct | udp_loss_pct |
| Receiver lost_packets | lost_packets | 미포함 |
| Receiver packets | receiver_packets | 미포함 |
| Sender packets | sender_packets | 미포함 |
| Sender bits_per_second ÷ 1e6 | sender_mbps | 미포함 |
| 각각 seconds | sender_duration_s / receiver_duration_s | 미포함 |

Packet count를 성공 수신 datagram 수로 임의 해석하지 않는다. iperf3 3.20에서 Receiver packets는 sequence 기반 counter일 수 있고, reported lost_percent 분모는 Sender count와 다를 수 있다. 원래 percentage를 유지하고 Receiver counter로 다시 계산해 덮어쓰지 않는다. 이것은 ICMP Ping loss와 별도 지표다. [3.20 summary 생성 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c#L4149-L4439)

Forward 시험에서 jitter는 SERVER-B 수신측의 reported ms 값이다. Packet Payload를 분석/저장하지 않는다. [3.20 UDP 처리 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_udp.c#L130-L195)

## 5. Bitrate/Duration 및 사전 점검

| 항목 | 설정 / 확인 |
|---|---|
| Agent binary | `/usr/bin/iperf3`, 3.20, Ubuntu package 3.20-2 |
| TCP | 5 Mbps cap, 3초, 1 stream, C → B |
| UDP | 2 Mbps target, 3초, 1 stream, C → B |
| Connect timeout | 2000 ms |
| 각 process timeout | duration + 12초; 기본 15초 |
| 허용 duration | 정수 1~5초 |
| 허용 TCP / UDP bitrate | 양수, 최대 5 / 2 Mbps |
| 허용 port | 정수 1~65535 |
| Host | literal IPv4 + 명시적 allowlist, 기본 192.168.0.201 |
| 일반 설정 | iperf_enabled false, iperf_host null |
| 시험 profile | host 192.168.0.201, enabled false; flag가 있어야 실행 |
| API 환경파일 | URL/Key 존재 YES, 예상 URL 일치 YES; 값 미기록, root:root 600 유지 |
| SERVER-B TCP 5201 | 연결 성공; UDP 시험/수신 결과는 아직 미확인 |
| Backend health | HTTP 200, status ok |
| Backend / Dashboard TCP | 8000 / 3001 연결 성공 |
| Agent timer | disabled / inactive |
| Pending Queue | 0건 |
| Interface / netem | wlp1s0, default route 일치, qdisc noqueue |
| 시간 동기화 | NTPSynchronized=no, Leap Not synchronised, 선택 소스 없음 |

명령 생성은 unit test에서 다음 옵션을 확인했다. 실제 실행 전에는 시간 동기화를 해결해야 한다.

```text
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -J --connect-timeout 2000 -t 3 -b 5M
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -J --connect-timeout 2000 -u -t 3 -b 2M
```

명목 payload는 TCP 1.875 MB + UDP 0.75 MB = 총 2.625 MB/한 쌍이고 제어/헤더는 별도다. cap은 전송률 목표이며 모든 순간의 burst 상한이나 최대 링크 성능을 의미하지 않는다. 무제한 TCP 시험은 구현/실행하지 않았다. [공식 rate 옵션 설명](https://software.es.net/iperf/invoking.html)

승인된 후 전체 진단 1회 실행에 사용할 CLI(이번에는 아직 미실행):

```bash
.venv/bin/netdoctor-agent diagnose --config config.iperf-smoke.yaml --with-throughput
```

기존 `/etc/netdoctor-agent.env`는 Agent가 자동으로 읽지 않는다. systemd 또는 보안 로더가 기존 credential을 process environment에 넣은 일반 사용자 프로세스에서 실행해야 한다. 인증키를 CLI 인자/시험 profile/보고서에 쓰지 않는다.

## 6. Collector Status

| TCP | UDP | 전체 iperf3 status |
|---|---|---|
| ok | ok | ok |
| ok | error | partial; TCP 보존 |
| error | ok | partial; UDP 보존 |
| partial | ok/partial/error | partial; 정상 metric 보존 |
| error | error | error; 네 값 null |
| disabled 또는 host 미설정 | 실행하지 않음 | skipped; 네 값 null |

Protocol별 상세 상태는 내부 객체에서 유지하고, 업로드 `collector_status`에는 기존 name/status/message 구조만 사용한다. 에러 message는 제한된 분류/필드명이며 raw iperf JSON/stdout/stderr를 포함하지 않는다.

## 7. 테스트 결과

실행:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v
git diff --check
```

결과: **49/49 PASS = 기존 13개 유지 + 신규 36개**. 테스트는 fixture/mock 및 기존 localhost HTTP mock만 사용하며 실제 iperf 부하를 발생시키지 않았다.

신규 검증 범위:

- TCP/UDP 정상 JSON, sender/receiver 구분, Receiver source와 단위/재전송/duration.
- UDP receiver/bitrate 누락 거부, jitter/loss 누락 null/partial.
- TCP/UDP 각 한쪽 성공, 양쪽 실패, 양쪽 방향 timeout, JSON error, nonzero 연결 오류, binary 없음.
- malformed/list/null/NaN/음수/자료형/큰 정수/역할 mismatch 방어.
- disabled/host null에서는 process 호출 없음, allowlist 밖 host 차단.
- port/duration/rate/bool/flat YAML 검증 및 기존 기본 설정 호환.
- 일회성 CLI flag만 runtime 활성화하며 이후 기본 disabled 유지.
- 일반 Collector 완료 후 iperf 시작, 정확히 기존 네 필드만 Measurement/Upload JSON에 포함.
- 일반 Collector TimeoutExpired도 diagnose를 중단시키지 않음.

Fixture의 높은 bitrate 수치는 Parser 검증용 합성 데이터이며 실제 발생시킨 트래픽 또는 실측 결과가 아니다.

## 8. 실제 TCP 결과

**미실행: 시간 동기화 사전 조건 미충족.** Target 5 Mbps / duration 3초로 준비했지만 Sender/Receiver Mbps, retransmissions, measured duration, exit code의 실제 값은 없다. 0 또는 fixture 값을 기입하지 않는다.

## 9. 실제 UDP 결과

**미실행: 시간 동기화 사전 조건 미충족.** Target 2 Mbps / duration 3초로 준비했지만 실제 receiver Mbps, jitter, lost/packet count, percentage, measured duration, exit code의 실제 값은 없다.

## 10. 전체 NetDoctor 신규 Measurement ID

신규 Measurement 미생성, ID 없음, POST 0회. 순서상 protocol Smoke Test의 성공을 먼저 확인한 뒤 새 전체 진단 1회만 실행할 예정이다. 현재 pending 0건이며 기존 ID 21~41의 수정/삭제/Backfill 요청을 보내지 않았다.

## 11. Server 저장 결과

실제 신규 저장은 아직 검증하지 않았다. mock Upload 검증에서 `schema_version=1.0`과 throughput의 `tcp_mbps`, `udp_mbps`, `udp_jitter_ms`, `udp_loss_pct` 네 필드만 포함됨을 확인했다. 새 상세 필드를 Server JSON에 추가하지 않았다.

후속 실측에서 POST timeout이 발생하면 Queue를 보존하고 agent_id/timestamp로 실제 저장 여부를 확인해야 한다. 서버에 이미 저장된 경우 재POST하지 않는다. 정상 응답 후에도 조회된 네 값이 로컬 요청과 동일한지 확인한 뒤 해당 성공 Queue item만 처리한다.

## 12. Rule/AI/Health Score 영향

Rule Engine, Ollama, Health Score v1.1 정책은 변경하지 않았다. 실제 신규 Rule/AI/Score/History/Dashboard API 경로는 미검증이다. 기존 정책이 throughput을 평가하는지 이번 결과만으로 추정하지 않는다.

후속 검증은 저장된 네 throughput 값을 먼저 확인하고, 신규 Rule 존재, AI available, health-score-v1.1 및 History/Dashboard API 표시를 조회한다. 직접 PostgreSQL 접근 없이 API로 확인한 범위는 API 검증으로 명확히 기록한다.

## 13. 남은 개선점 / 현재 blocker

1. **현재 blocker: chrony NTS 동기화 장애.** selected source 없음, 반복 NTS-KE timeout. 정상적인 시간 설정으로 간주하지 않았다. 임시 비영구 NTP 동기화는 승인을 요청했으며 아직 수행하지 않았다.
2. 실제 SERVER-B TCP/UDP Smoke Test 및 전체 신규 Measurement를 실행해야 완료 조건을 충족한다. TCP listener 연결만으로 UDP 성공을 주장하지 않는다.
3. 일반 subprocess 격리/부분 성공은 자동 테스트로 확인했지만 실제 서비스 환경의 전체 소요시간과 동기 AI upload 지연은 후속 검증이 필요하다.
4. Optional 상세 Schema 확장, 새 Rule/Score, idempotency 정책은 이번 범위에서 구현하지 않았다.
5. 기존 `/etc/netdoctor-agent.env`, chrony 설정, timer, qdisc는 변경하지 않았다. 실제 iperf Client를 실행하지 않아 정리할 잔여 Client 프로세스도 생성하지 않았다.

종료 점검: 원본 4종 실험 summary 및 ID 41 검증 원본 SHA-256이 조사 당시 값과 동일했다. 기존 REPORT 본문은 그대로 보존하고 새 절만 추가했다. Agent ID 일치, pending 0, timer disabled/inactive, qdisc noqueue, iperf3 프로세스 없음, credential 파일 mode 600을 확인했다. 변경 파일에 실제 API Key가 포함되지 않았음을 값 출력 없이 검사했다. 시간 상태는 계속 Not synchronised다.

## 14. 향후 성능 실험 제안

시간 동기화 정상화 승인/확인 → TCP 5 Mbps 및 UDP 2 Mbps 각 3초 1회 순차 Smoke Test → 상세 숫자 요약 기록 → 전체 Agent 진단 1회 → 기존 Schema upload/store 비교 → Rule/AI/v1.1/History 확인 순서로 재개한다.

3초 capped 시험 결과는 연결과 파싱의 검증이며 최대 용량/장애 Threshold의 근거로 쓰지 않는다. 추가 duration 5초/반복/다른 cap/Netem 실험은 초기 통합 성공 이후 별도 목표와 부하 정책으로 진행한다. Agent timer는 이번 검증 완료 후에도 별도 지시 없이는 활성화하지 않는다.
