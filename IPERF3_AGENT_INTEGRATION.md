# SERVER-C TCP/UDP iperf3 Collector 개선 및 통합 진행 기록

작성일: 2026-10-09 (Asia/Seoul).

현재 판정: **TCP/UDP 실측·신규 Measurement 저장·Rule/AI/v1.1 통합 PASS / 운영 WARNING**. 기존 NTS 영구 동기화 장애, DNS 부분 결측, TShark 저표본은 남아 있다.

최초 사전 점검의 NTS 동기화 장애로 측정을 보류했지만, 사용자 승인 후 설정 파일을 바꾸지 않는 임시 일반 NTP 동기화로 재개했다. Smoke Test·신규 측정·업로드·API 검증 중에는 `NTPSynchronized=yes`, `Leap status: Normal`과 선택 소스를 확인했다. 종료 후 임시 소스/선택 옵션을 제거해 기존 NTS 구성을 복원했으므로 현재는 다시 Not synchronised다. 테스트 fixture 값을 실제 측정값으로 사용하지 않았다.

Git 복구 지점: `093a03d` (`checkpoint/pre-iperf3-integration-20261009`). 기능 브랜치: `feature/iperf3-safe-integration`. 기본 개선 commit `276f424`, TCP sender 표식 해석 수정 commit `8b60aff`. 원격 push/merge는 수행하지 않았다.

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
- `tests/test_throughput.py`: 신규 37개 테스트.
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

실측 전 3.20 소스를 재대조해 초기 fixture의 TCP sender 표식 가정을 수정했다. TCP `sum_received.sender`는 summary의 송수신 구분이 아니라 보고 endpoint의 역할을 나타내므로 forward Client에서는 true일 수 있다. Receiver는 `sum_received` 키로 구분하며 flag는 bool 여부만 검증한다. 양쪽 flag가 true/false인 경우에도 송수신 수치가 정확히 분리되는 regression test를 추가했고 실제 Client 결과도 성공했다. UDP의 명시적인 수신 summary 표식과는 구분한다. [iperf3 3.20 원본 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c)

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
| SERVER-B TCP 5201 | 연결 및 TCP/UDP 시험 성공 |
| Backend health | HTTP 200, status ok |
| Backend / Dashboard TCP | 8000 / 3001 연결 성공 |
| Agent timer | disabled / inactive |
| Pending Queue | 0건 |
| Interface / netem | wlp1s0, default route 일치, qdisc noqueue |
| 시간 동기화 | 최초 no → 임시 동기화 yes/Normal에서 실측 → 기존 설정 복원 후 no |

unit test로 옵션을 확인하고, 동기화 성공 후 다음 명령을 Smoke Test 및 전체 진단에서 각각 한 쌍씩 순차 실행했다. 재시도/추가 성능 시험은 없었다.

```text
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -J --connect-timeout 2000 -t 3 -b 5M
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -J --connect-timeout 2000 -u -t 3 -b 2M
```

명목 payload는 TCP 1.875 MB + UDP 0.75 MB = 총 2.625 MB/한 쌍이고 제어/헤더는 별도다. cap은 전송률 목표이며 모든 순간의 burst 상한이나 최대 링크 성능을 의미하지 않는다. 무제한 TCP 시험은 구현/실행하지 않았다. [공식 rate 옵션 설명](https://software.es.net/iperf/invoking.html)

동일한 전체 진단을 재현하는 CLI:

```bash
.venv/bin/netdoctor-agent diagnose --config config.iperf-smoke.yaml --with-throughput
```

기존 `/etc/netdoctor-agent.env`는 Agent가 자동으로 읽지 않는다. systemd 또는 보안 로더가 기존 credential을 process environment에 넣은 일반 사용자 프로세스에서 실행해야 한다. 인증키를 CLI 인자/시험 profile/보고서에 쓰지 않는다.

이번 검증은 root가 기존 환경파일을 읽고 즉시 일반 Agent 사용자로 권한을 낮춘 프로세스에서 실행했다. 기존 서비스와 동일하게 wireshark 보조 그룹을 프로세스에만 부여했다. `main.registration`, `main.diagnose`, `main.queue`를 그대로 사용하고, 업로드는 기존 endpoint/header/JSON/120초 timeout으로 응답 body까지 확인했다. Collector wrapper는 반환된 상세 통계만 기록했으며 실행 명령/결과를 변경하지 않았다. API Key나 인증 환경파일은 수정하지 않았다.

임시 시간 동기화에는 `216.239.35.8` 일반 NTP를 런타임에 추가했다. NTS의 알려진 IP뿐 아니라 `selectdata -a`에 보이는 미해결 pool ID에도 임시 noselect가 필요했다. 그렇지 않으면 authselectmode의 require 조건 때문에 일반 소스가 W 상태로 대기했다. 약 30 ms 오차를 정상 보정한 뒤 임시 소스가 `^*`로 선택됐다. 종료 후 `chronyc delete`와 chrony 재시작으로 런타임 변경을 제거했고, 기존 설정 파일 3개의 SHA-256이 모두 동일했다. NTS 인증을 영구 비활성화하지 않았다. [chronyc 런타임 선택 옵션](https://chrony-project.org/doc/4.8/chronyc.html#_ntp_sources), [인증 기반 선택 정책](https://chrony-project.org/doc/4.8/chrony.conf.html#authselectmode)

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

결과: **50/50 PASS = 기존 13개 유지 + 신규 37개**. 자동 테스트는 fixture/mock 및 기존 localhost HTTP mock만 사용한다. 실제 iperf는 별도의 승인된 Smoke Test와 전체 진단에서만 실행했다.

신규 검증 범위:

- TCP/UDP 정상 JSON, sender/receiver 구분, Receiver source와 단위/재전송/duration.
- UDP receiver/bitrate 누락 거부, jitter/loss 누락 null/partial.
- TCP/UDP 각 한쪽 성공, 양쪽 실패, 양쪽 방향 timeout, JSON error, nonzero 연결 오류, binary 없음.
- malformed/list/null/NaN/음수/자료형/큰 정수/UDP 역할 mismatch 방어 및 TCP reporting flag 의미 확인.
- disabled/host null에서는 process 호출 없음, allowlist 밖 host 차단.
- port/duration/rate/bool/flat YAML 검증 및 기존 기본 설정 호환.
- 일회성 CLI flag만 runtime 활성화하며 이후 기본 disabled 유지.
- 일반 Collector 완료 후 iperf 시작, 정확히 기존 네 필드만 Measurement/Upload JSON에 포함.
- 일반 Collector TimeoutExpired도 diagnose를 중단시키지 않음.

Fixture의 높은 bitrate 수치는 Parser 검증용 합성 데이터이며 실제 발생시킨 트래픽 또는 실측 결과가 아니다.

## 8. 실제 TCP 결과

| 실행 | Target Mbps | Sender Mbps | Receiver Mbps | Retransmits | Sender seconds | Receiver seconds | Exit / Status |
|---|---:|---:|---:|---:|---:|---:|---|
| 단독 Smoke | 5 | 5.239 | 5.235 | 0 | 3.002159 | 3.004283 | 0 / ok |
| Measurement 42 | 5 | 5.240 | 5.236 | 0 | 3.001610 | 3.003724 | 0 / ok |

Smoke는 2026-10-09 01:08:32~01:08:38 KST에 TCP → UDP 순차 실행했다. 실제 TCP 결과가 5 Mbps 목표보다 조금 높았지만 block/pacing 및 짧은 측정 구간의 실제 결과를 그대로 기록했다. 5 Mbps를 최대 네트워크 용량으로 해석하거나 결과를 목표값으로 보정하지 않았다.

## 9. 실제 UDP 결과

| 실행 | Target Mbps | Sender Mbps | Receiver Mbps | Jitter ms | Lost | Receiver packets | Sender packets | Loss % | Receiver seconds | Exit / Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 단독 Smoke | 2 | 2.003 | 1.999 | 0.206698 | 0 | 518 | 519 | 0 | 3.002220 | 0 / ok |
| Measurement 42 | 2 | 2.004 | 2.002 | 0.410180 | 0 | 519 | 519 | 0 | 3.002789 | 0 / ok |

Sender seconds는 각각 3.001553, 3.000657이다. 표의 jitter 표시만 소수점 6자리로 반올림했으며 원본 summary 값은 증거 JSON에 그대로 보존했다. Smoke의 두 packet counter가 다르다고 임의로 lost=1로 바꾸지 않았고 reported lost_packets=0/lost_percent=0을 유지했다.

## 10. 전체 NetDoctor 신규 Measurement ID

신규 Server Measurement ID: **42**. Agent ID `549dc09b-4438-4e02-ad3b-2e70c4110b95`. 등록 HTTP 200, hostname IKEAWOLF-SERVER-C, interface wlp1s0 및 기존 capabilities 확인.

Timestamp: `2026-10-08T16:09:54.300488+00:00` = **2026-10-09 01:09:54.300488 KST**. 전체 진단은 정확히 1회 실행했다.

| 일반 metric | 실측 |
|---|---|
| Gateway avg RTT / Loss | 2.494 ms / 0% |
| Internet avg RTT / Loss | 2.875 ms / 0% |
| DNS System / Google / Cloudflare | 64 ms / 61 ms / null |
| Traceroute | 12 hops, hop 2~12 timeout 기록 |
| HTTP TTFB / Total / Status | 194.935 ms / 195.070 ms / 200 |
| TShark captured / retransmissions / duplicate ACK | 27 / 0 / 1 |
| Collector | dns partial; interface/ping/traceroute/http/tshark/iperf3 ok |

미응답 traceroute hop을 장애로 단정하지 않았고 DNS null을 보정하지 않았다. 기존 ID 21~41 수정/삭제/Backfill 요청은 없다.

## 11. Server 저장 결과

Measurement POST **HTTP 200**, 1회, timeout/재전송 없음. 시작 `16:10:24.808911 UTC`, POST monotonic 소요 **53.342초**, 응답 및 저장 조회 완료 기록 `16:11:18.191127 UTC`.

실제 Server GET 결과의 네 필드는 다음과 같으며 로컬 요청과 모두 일치한다:

```json
{
  "tcp_mbps": 5.236,
  "udp_mbps": 2.002,
  "udp_jitter_ms": 0.4101799845633257,
  "udp_loss_pct": 0.0
}
```

기존 Schema 1.0/endpoint/header를 유지했다. Server가 기존 계약에 따라 제외하는 DNS 보조 `query_success`만 비교에서 분리했으며, 계약 내 전체 metrics/network/target_profile/collector_status가 모두 동일했다. Sender/재전송/counter/duration 상세 값은 업로드에 추가하지 않았다.

Agent 목록은 32→33건, agent_id+timestamp 일치 행은 정확히 1건이었다. 사전/사후 기존 ID 21~41의 API 반환값 SHA-256이 모두 동일했다. PostgreSQL 직접 접속은 하지 않았으며, 저장 성공은 POST 응답 및 독립 GET 조회로 확인했다.

Queue는 0→1→0건. HTTP 성공과 저장값 일치, 증거 보존을 확인한 뒤 해당 성공 파일 하나만 제거했다. 삭제된 Queue 원본은 measurement 증거 JSON과 Server ID 42로 복구 가능하다.

후속 실측에서 POST timeout이 발생하면 Queue를 보존하고 agent_id/timestamp로 실제 저장 여부를 확인해야 한다. 서버에 이미 저장된 경우 재POST하지 않는다. 정상 응답 후에도 조회된 네 값이 로컬 요청과 동일한지 확인한 뒤 해당 성공 Queue item만 처리한다.

## 12. Rule/AI/Health Score 영향

Rule Engine, Ollama, Health Score v1.1 정책은 변경하지 않았다. 신규 결과:

- Diagnosis GET HTTP 200. Rule severity normal, findings/triggered_rules 빈 목록.
- AI available=true, severity normal, confidence MEDIUM, model qwen3.5:4b-q4_K_M, error null. AI measured_facts에도 새 throughput 네 값이 포함됐다.
- 첫 POST 응답에 `health-score-v1.1`, measurement_id=42, created_at=`2026-10-08T16:10:24.822004Z`가 이미 포함됐다. 수동 Backfill 없이 자동 생성된 결과이며 별도 Score GET HTTP 200에서도 확인했다.
- Overall score 100, status/base severity normal, coverage 0.95, quality **low_confidence**. Local/Internet/DNS/TCP/HTTP 점수는 모두 100, guard_triggered 빈 목록.
- TCP category는 TShark sample_size=27, quality low_sample, low_sample=true다. iperf throughput 표본과 TShark packet 표본을 혼동하지 않는다. DNS는 Cloudflare 결측으로 coverage 0.6667/quality partial이다.
- 현재 반환된 Score evidence/weights는 기존 다섯 category이며 throughput 전용 감점/가중치는 없다. 이번 Rule도 throughput-specific finding을 반환하지 않았다. 전체 Rule 정책 소스를 조사하지 않았으므로 모든 상황에서 관련 Rule이 없다고 단정하지 않는다.
- Agent History API HTTP 200, ID 42 포함. Dashboard 루트 HTTP 200. 브라우저 렌더링/상호작용은 직접 검증하지 않았다.

직접 PostgreSQL 테이블/unique 제약이나 브라우저를 확인한 것으로 과장하지 않는다. 위 결과는 신규 저장/진단/점수/History API의 실제 검증이다.

## 13. 남은 개선점 / 복구 및 증거

1. **운영 이슈: 기존 NTS 영구 동기화 장애.** 임시 일반 NTP에서 실측/업로드를 모두 마친 뒤 원래 설정을 복원했으며 현재 다시 Not synchronised다. 영구 chrony/NTS 설정 변경은 이번 범위에서 하지 않았다.
2. DNS Cloudflare 결측, TShark 저표본 및 브라우저 직접 렌더링 미검증이 남아 있다. 값을 조작하거나 성능 트래픽을 추가해 Score를 좋게 만들지 않았다.
3. 실제 이번 업로드는 53.342초로 120초 제한 내 완료했다. 전체 service 180초의 모든 환경/다중 pending에 대한 충분성까지 보장하지는 않으며 timer는 disabled로 유지한다.
4. Optional 상세 Schema 확장, 새 Rule/Score, idempotency 정책은 이번 범위에서 구현하지 않았다.
5. 기존 `/etc/netdoctor-agent.env`, chrony 설정 파일, timer, qdisc는 변경하지 않았다. 종료 시 iperf3 프로세스 없음, timer disabled/inactive, qdisc noqueue, pending 0, production host null/enabled false를 확인했다.

종료 점검: 원본 4종 실험 summary 및 ID 41 검증 원본 SHA-256이 동일했다. 기존 REPORT 1~20절은 그대로 보존하고 이번 21절만 갱신했다. Credential mode 600을 유지하며 API Key 미노출 및 payload/cookie/사용자 데이터 필드 미포함을 검사했다.

보존한 증거 파일(권한 600):

- `data/validation/iperf3_integration_2026-10-09_smoke.json`: 동기화/기존 ID hash 기준선, 실제 TCP/UDP 상세 숫자.
- `data/validation/iperf3_integration_2026-10-09_measurement.json`: 실제 Agent 요청, 내부 성능 통계, POST 응답, 저장 일치.
- `data/validation/iperf3_integration_2026-10-09_server_checks.json`: Rule/AI/v1.1/History/API 비교, 기존 ID hash.
- `data/validation/iperf3_integration_2026-10-09_final_checks.json`: 설정 파일/원본 무변경, timer/netem/process/Queue 및 임시 시간 소스 제거.

검증 중 일시적인 실행 보정: 초기 guard가 `systemctl is-enabled`의 disabled 반환 코드 1을 예외로 오해했다. return code가 아닌 stdout 상태를 확인하도록 검증 스크립트를 수정했고, 그 실패 시점에는 iperf/Measurement POST가 아직 실행되지 않았다. 실제 성능 시험 재시도 및 Measurement 중복은 0건이다.

## 14. 향후 성능 실험 제안

이번 낮은 부하 Smoke Test → 전체 신규 진단 1회 → 저장/Rule/AI/v1.1/History 검증 순서를 완료했다. 추가 성능 실험 전에는 기존 NTS 영구 복구 또는 다시 승인된 임시 동기화를 확보해야 한다.

3초 capped 시험 결과는 연결과 파싱의 검증이며 최대 용량/장애 Threshold의 근거로 쓰지 않는다. 추가 duration 5초/반복/다른 cap/Netem 실험은 초기 통합 성공 이후 별도 목표와 부하 정책으로 진행한다. Agent timer는 이번 검증 완료 후에도 별도 지시 없이는 활성화하지 않는다.
