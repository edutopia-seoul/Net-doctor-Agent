# NetDoctor TCP/UDP Measurement API 계약 — Server 구현 1단계

- 구현·배포 검증: **2026-10-13 KST**, Backend 교체 시각 22:57:03.
- SERVER-B: `192.168.0.201:8000`, SERVER-C: `192.168.0.202`.
- 실제 Agent ID: `549dc09b-4438-4e02-ad3b-2e70c4110b95`.
- Measurement Schema: **`1.0` 유지**. iperf 상세 계약 식별자: **`iperf-summary-v1`**.
- 범위: 수신·검증·JSONB 저장·조회. 신규 성능 Rule/AI/Health Score/UI 기능은 아직 구현하지 않았다.
- 아래 JSON은 **계약 설명용 가상 데이터**다. 운영 DB에 전송하지 않았다. Agent는 자신의 실제 신규 측정값만 전송한다.

## 1. API 및 정확한 JSON 계층

```text
POST http://192.168.0.201:8000/api/v1/measurements
Content-Type: application/json
X-NetDoctor-Key: <Agent가 보유한 기존 API 키>
```

Agent 등록 API도 기존 `POST /api/v1/agents/register`를 유지한다. 미등록 Agent의 Measurement는 404다. API 키 값은 이 문서에 기록하지 않는다.

```text
Measurement
├─ schema_version: "1.0"
├─ agent_id / timestamp / network / collector_status: 기존 계약 유지
├─ target_profile
│  ├─ iperf_host: 기존 필드, 시험 대상
│  └─ iperf_port: 신규 Optional 정수
└─ metrics
   ├─ gateway_ping / internet_ping / dns / traceroute / http / tcp: 기존 계약 유지
   └─ throughput: 기존 4필드 + 신규 23필드, 총 27필드
```

새로운 `iperf_target` 중복 필드는 추가하지 않는다. 대상은 `target_profile.iperf_host`/`iperf_port`만 사용한다. `metrics.tcp`는 기존 TShark 결과이며 iperf 결과로 덮어쓰지 않는다.

모든 throughput 필드와 `iperf_port`는 **생략 또는 null 가능**하다. 기본값은 null이며 미측정값을 0으로 채우지 않는다. 단 `iperf_contract_version="iperf-summary-v1"`이면 두 protocol 상태는 생략/null할 수 없다. 목표·sender·시간·개수 등 부가 지표가 누락되어도 유효한 receiver 결과는 유지할 수 있다.

## 2. 필드 자료형·단위·범위

JSON `number`는 유한한 실제 숫자다. 정수 표기 `5`도 실수 필드에 허용하지만 `"5"`, bool, NaN, ±Infinity는 거부한다. `integer`는 정수 표기만 허용하며 `1.0`, `"1"`, bool은 거부한다. **미정의 throughput 필드는 422**로 거부하여 오타가 조용히 소실되지 않도록 했다.

### 2.1 TCP 및 기존 alias

모든 아래 필드는 `metrics.throughput` 아래에 있고 nullable이다.

| 필드 | JSON 자료형 | 단위·범위 | 의미 |
|---|---|---|---|
| `tcp_mbps` | number/null | Mbps, ≥0 | 기존 receiver alias, 제거하지 않음 |
| `tcp_target_mbps` | number/null | Mbps, >0 | 설정 송신 목표. 무제한/목표 불명은 null |
| `tcp_sender_mbps` | number/null | Mbps, ≥0 | 실측 sender 처리량 |
| `tcp_receiver_mbps` | number/null | Mbps, ≥0 | 실측 receiver 처리량 |
| `tcp_retransmits` | integer/null | count, ≥0 | sender의 iperf TCP 재전송 횟수. TShark % 아님 |
| `tcp_requested_duration_seconds` | number/null | seconds, >0 | 요청한 시험 시간 |
| `tcp_duration_seconds` | number/null | seconds, >0 | receiver 요약의 실제 측정 구간 |
| `tcp_streams` | integer/null | count, ≥1 | 시험 stream 개수 |
| `tcp_test_status` | string/null | 아래 protocol Enum | TCP 실행·파싱 상태 |

### 2.2 UDP 및 기존 지표

모든 아래 필드는 `metrics.throughput` 아래에 있고 nullable이다.

| 필드 | JSON 자료형 | 단위·범위 | 의미 |
|---|---|---|---|
| `udp_mbps` | number/null | Mbps, ≥0 | 기존 receiver alias |
| `udp_target_mbps` | number/null | Mbps, >0 | 설정 송신 목표 |
| `udp_sender_mbps` | number/null | Mbps, ≥0 | 실측 sender 처리량 |
| `udp_receiver_mbps` | number/null | Mbps, ≥0 | 실측 receiver 처리량 |
| `udp_jitter_ms` | number/null | ms, ≥0 | receiver jitter. 기존 필드 재사용 |
| `udp_lost_packets` | integer/null | count, ≥0 | receiver가 보고한 손실 횟수 |
| `udp_total_packets` | integer/null | count, ≥0 | **손실률 계산에 실제 사용된 분모** |
| `udp_receiver_packets` | integer/null | count, ≥0 | receiver 요약의 원문 packet counter; 분모와 다를 수 있음 |
| `udp_loss_pct` | number/null | %, 0~100 | receiver가 보고한 loss percentage. 기존 필드 재사용 |
| `udp_requested_duration_seconds` | number/null | seconds, >0 | 요청한 시험 시간 |
| `udp_duration_seconds` | number/null | seconds, >0 | receiver 요약의 실제 측정 구간 |
| `udp_streams` | integer/null | count, ≥1 | UDP stream 개수 |
| `udp_datagram_bytes` | integer/null | bytes, ≥1 | datagram 설정 크기 |
| `udp_test_status` | string/null | 아래 protocol Enum | UDP 실행·파싱 상태 |

### 2.3 공통 설정

| 위치·필드 | JSON 자료형 | nullable | 허용 값·범위 |
|---|---|---|---|
| `metrics.throughput.iperf_contract_version` | string | 예 | `iperf-summary-v1`만 허용 |
| `metrics.throughput.test_direction` | string | 예 | `agent_to_target`만 허용 |
| `metrics.throughput.test_status` | string | 예 | `ok`, `partial`, `error`, `skipped`, `unknown` |
| `metrics.throughput.iperf_version` | string | 예 | Client 버전 문자열, 길이 1~128 |
| `target_profile.iperf_host` | string | 예 | 기존 목적 host 필드 유지 |
| `target_profile.iperf_port` | integer | 예 | 1~65535, 최초 연동은 5201 |

TCP/UDP protocol Enum은 `ok`, `error`, `timeout`, `skipped`, `unknown`이다. 임의의 `SUCCESS`, `FAILED`, `SKIPPED` 대문자 또는 `success`, `failed`는 계약 값이 아니므로 422다.

처리량을 target 이하로 강제로 제한하지 않는다. 짧은 pacing 시험에서 receiver가 목표를 약간 초과할 수 있다. 이 단계는 처리량 정상/장애를 판정하지 않는다.

## 3. SERVER-C iperf3 파싱 계약

첫 Agent 구현 profile은 **C→B 단방향, stream=1, omit=0, 짧은 제한 송신률 시험**이다. 같은 대상·포트·Client 버전으로 TCP/UDP를 실행한다. `-R`, `--bidir`, `-O` warmup 또는 다중 stream 결과를 검증 없이 이 profile에 섞지 않는다. Schema는 양의 stream 수를 수신할 수 있지만 다중 stream 목표의 합산 의미나 성능 Rule은 아직 구현하지 않았다.

| 필드 | Client `-J` JSON 경로·처리 |
|---|---|
| `{tcp,udp}_target_mbps` | `start.test_start.target_bitrate / 1_000_000`; >0일 때만. 목표 불명/무제한은 null |
| `{tcp,udp}_sender_mbps` | `end.sum_sent.bits_per_second / 1_000_000` |
| `{tcp,udp}_receiver_mbps` | `end.sum_received.bits_per_second / 1_000_000` |
| `{tcp,udp}_mbps` | 위 receiver 값을 **동일 변수에서 그대로 복사** |
| `{tcp,udp}_requested_duration_seconds` | `start.test_start.duration` |
| `{tcp,udp}_duration_seconds` | `end.sum_received.seconds` |
| `{tcp,udp}_streams` | `start.test_start.num_streams` |
| `tcp_retransmits` | `end.sum_sent.retransmits`; 누락 시 null, 0 합성 금지 |
| `udp_jitter_ms` | `end.sum_received.jitter_ms`, 단위 이미 ms |
| `udp_lost_packets` | `end.sum_received.lost_packets` |
| `udp_loss_pct` | `end.sum_received.lost_percent`, 단위 이미 % |
| `udp_receiver_packets` | `end.sum_received.packets` 원문 |
| `udp_total_packets` | 3.20 단일 stream/omit=0에서 양의 `end.sum_sent.packets` 우선, 없거나 0이면 `end.sum_received.packets` |
| `udp_datagram_bytes` | `start.test_start.blksize` |
| `iperf_version` | `start.version` (SERVER-B 버전으로 대체하지 않음) |

### 3.1 기존 설계의 UDP 분모 명시 정정

`TCP_UDP_DIAGNOSIS_DESIGN.md`의 초기 표는 `udp_total_packets`를 receiver `packets`로 매핑했다. 실제 구현 전 [iperf3 3.20 공식 집계 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c)를 재확인한 결과, **loss percentage는 sender packet count가 있으면 이를 분모로 사용하지만 `sum_received.packets`에는 receiver counter를 출력한다**. 짧은 시험에서 둘이 달라질 수 있다.

따라서 이 구현 계약에서는 `udp_total_packets`를 실제 손실률 분모로 확정하고 Optional `udp_receiver_packets`를 별도로 추가했다. 최초 설계 문서는 당시 기록으로 보존하며, Agent 구현은 **이 문서의 정정된 계약**을 따른다. receiver counter는 sequence 기반 집계이므로 실제 도착 packet 수로 재명명하거나 `sender - receiver`로 lost를 생성하지 않는다.

예: sender packets=635, receiver packets=615, receiver lost=40이면 `udp_total_packets=635`, `udp_receiver_packets=615`, `udp_lost_packets=40`, 원문 `udp_loss_pct≈6.2992125984`를 유지한다. `40/615`로 손실률을 재작성하지 않는다.

다른 iperf 버전/profile의 분모는 먼저 실제 raw JSON과 공식 구현으로 검증한다. 비율이 모순되면 값에 맞춰 원문 %를 수정하지 말고 Agent가 오류/부분 성공을 명시한다. 필요한 부가 지표만 불명확하면 해당 필드를 null로 두고 유효 receiver 처리량은 보존할 수 있다. 미완결/손상된 receiver 전체 결과를 성공으로 만들지 않는다.

### 3.2 UDP 수치 정합성

- 양쪽 count가 있으면 `udp_lost_packets <= udp_total_packets`.
- receiver counter와 분모가 있으면 `udp_receiver_packets <= udp_total_packets`.
- total>0, lost와 pct 모두 있으면 `abs(udp_loss_pct - 100*lost/total) <= 0.01` **percentage point**. 부동소수점 경계의 미세 오차만 허용한다. 이는 계약 정합성 허용 오차이지 장애 Threshold가 아니다.
- total=0 **또는** receiver_packets=0이면 `udp_loss_pct`와 `udp_jitter_ms`는 null이어야 한다. 0개 표본을 정상 0%/0ms 증거로 사용하지 않는다.
- count가 없으면 추정하지 않는다. null 상태를 유지하며 이 단계에서 표본 부족 자체를 장애로 판정하지 않는다.

## 4. 기존 Receiver alias 정책

1. 기존 `tcp_mbps`/`udp_mbps` 의미는 receiver Mbps다.
2. 기존 alias와 신규 receiver가 둘 다 nonnull이면 **수치가 정확히 같아야 한다**. 예: `5`와 `5.0`은 같다. `5.1`과 `5.1001`은 충돌하여 422다. alias 별도 허용 오차는 0이며 전송 전에 서로 다르게 반올림하지 않는다.
3. 신규 receiver만 제공되면 신규 입력을 저장할 때 Server가 기존 alias를 동일 값으로 채운다. POST 응답에도 동일하다.
4. 기존 alias만 있는 legacy 요청은 허용하며 신규 receiver는 null이다. **과거 DB 행에 신규 값·설정을 backfill하지 않는다.**
5. 둘 다 null이면 미측정이다. sender/target 값을 receiver로 대신 사용하지 않는다.

## 5. 독립 실행 상태 및 부분 성공

`ok`는 실행·파싱 완료이지 네트워크 품질 정상이라는 뜻이 아니다. 해당 protocol의 receiver 처리량(legacy alias 또는 신규 receiver)이 있어야 하며 **실측 0 Mbps도 값이 있으면 허용**한다. 선택 지표 누락은 null이다.

`error`/`timeout`/`skipped`이면 해당 protocol의 **실측값은 전부 null**이다. target, requested duration, streams, datagram 크기는 이미 알려진 설정이므로 유지할 수 있다. timeout의 interval 결과를 완결된 receiver end 요약처럼 업로드하지 않는다.

- TCP 실측 null 대상: `tcp_mbps`, `tcp_sender_mbps`, `tcp_receiver_mbps`, `tcp_retransmits`, `tcp_duration_seconds`.
- UDP 실측 null 대상: `udp_mbps`, `udp_sender_mbps`, `udp_receiver_mbps`, `udp_jitter_ms`, `udp_loss_pct`, `udp_lost_packets`, `udp_total_packets`, `udp_receiver_packets`, `udp_duration_seconds`.
- `unknown`/null은 과거 형식 또는 상태 metadata 불명이다. 없는 status를 성공으로 추정하지 않는다.

| TCP/UDP 조합 | `test_status` |
|---|---|
| ok / ok | ok |
| 한 쪽 ok, 다른 쪽은 ok 아님 | partial |
| skipped / skipped | skipped |
| 양쪽 모두 ok 아님, 어느 한 쪽 error 또는 timeout | error |
| 그 밖의 unknown/null 조합 | unknown |

상태가 하나라도 제공되면 Server가 aggregate를 계산한다. `test_status` 생략/null은 계산값으로 채우며, 명시한 값이 계산값과 다르면 422다. 개별 상태가 둘 다 없는 legacy 입력은 aggregate 생략/null/unknown만 허용한다. 새 계약 마커가 있으면 두 개별 상태가 모두 필요하다.

`collector_status`의 `name="iperf3"` 항목을 권장한다. **해당 항목이 존재하면** status가 aggregate와 같아야 한다. aggregate unknown일 때는 `unknown` 또는 `unavailable`이 가능하다. legacy와 호환하기 위해 항목 생략 자체는 거부하지 않는다. 다른 Collector가 실패해도 유효한 TCP/UDP 값은 그대로 보존된다. message에는 실패 종류만 적고 키/패킷 payload를 넣지 않는다.

## 6. 전체 성공 JSON 예시 — 신규 27필드 전부 포함

아래 최소 Measurement는 모든 throughput 필드를 포함한다. 예시 timestamp/agent_id/수치를 실제 측정으로 오인하지 않는다. 실제 Agent는 network 및 다른 Collector 결과를 함께 유지한다.

```json
{
  "schema_version": "1.0",
  "agent_id": "demo-agent",
  "timestamp": "2026-10-13T00:00:00Z",
  "target_profile": {"iperf_host": "192.168.0.201", "iperf_port": 5201},
  "network": {},
  "metrics": {
    "throughput": {
      "tcp_mbps": 5.1,
      "udp_mbps": 1.984,
      "udp_jitter_ms": 0.4,
      "udp_loss_pct": 0.8,
      "tcp_target_mbps": 5,
      "tcp_sender_mbps": 5.12,
      "tcp_receiver_mbps": 5.1,
      "tcp_retransmits": 2,
      "tcp_requested_duration_seconds": 3,
      "tcp_duration_seconds": 3.01,
      "tcp_streams": 1,
      "tcp_test_status": "ok",
      "udp_target_mbps": 2,
      "udp_sender_mbps": 2,
      "udp_receiver_mbps": 1.984,
      "udp_lost_packets": 5,
      "udp_total_packets": 625,
      "udp_receiver_packets": 625,
      "udp_requested_duration_seconds": 3,
      "udp_duration_seconds": 3,
      "udp_streams": 1,
      "udp_datagram_bytes": 1200,
      "udp_test_status": "ok",
      "iperf_contract_version": "iperf-summary-v1",
      "test_direction": "agent_to_target",
      "test_status": "ok",
      "iperf_version": "iperf 3.20"
    }
  },
  "collector_status": [{"name": "iperf3", "status": "ok", "message": "synthetic contract example"}]
}
```

다른 Collector와 신규 27필드를 포함한 자동화용 Fixture는 [`backend/tests/fixtures/throughput_full.json`](backend/tests/fixtures/throughput_full.json)이다. 이 Fixture는 **격리 테스트 전용**이며 운영 API로 전송하지 않는다.

## 7. 부분 성공 JSON 예시 — TCP 성공 / UDP 실패

```json
{
  "schema_version": "1.0",
  "agent_id": "demo-agent",
  "timestamp": "2026-10-13T00:00:00Z",
  "target_profile": {"iperf_host": "192.168.0.201", "iperf_port": 5201},
  "network": {},
  "metrics": {
    "throughput": {
      "iperf_contract_version": "iperf-summary-v1",
      "iperf_version": "iperf 3.20",
      "test_direction": "agent_to_target",
      "test_status": "partial",
      "tcp_test_status": "ok",
      "tcp_target_mbps": 5,
      "tcp_sender_mbps": 5.12,
      "tcp_receiver_mbps": 5.1,
      "tcp_mbps": 5.1,
      "tcp_retransmits": 2,
      "tcp_requested_duration_seconds": 3,
      "tcp_duration_seconds": 3.01,
      "tcp_streams": 1,
      "udp_test_status": "error",
      "udp_target_mbps": 2,
      "udp_requested_duration_seconds": 3,
      "udp_streams": 1,
      "udp_datagram_bytes": 1200,
      "udp_mbps": null,
      "udp_sender_mbps": null,
      "udp_receiver_mbps": null,
      "udp_jitter_ms": null,
      "udp_loss_pct": null,
      "udp_lost_packets": null,
      "udp_total_packets": null,
      "udp_receiver_packets": null,
      "udp_duration_seconds": null
    }
  },
  "collector_status": [{"name": "iperf3", "status": "partial", "message": "synthetic example: UDP failed"}]
}
```

반대로 TCP 실패/UDP 성공도 동일한 정책이다. TCP의 실측 5필드만 null로 만들고 `tcp_test_status="error"`, `udp_test_status="ok"`, aggregate/Collector를 `partial`로 한다. 성공한 UDP 값은 지우지 않는다. 두 방향 부분 성공 및 timeout 조합은 API/JSONB 테스트로 검증했다.

## 8. 양쪽 skipped JSON 예시

```json
{
  "schema_version": "1.0",
  "agent_id": "demo-agent",
  "timestamp": "2026-10-13T00:00:00Z",
  "target_profile": {"iperf_host": "192.168.0.201", "iperf_port": 5201},
  "network": {},
  "metrics": {
    "throughput": {
      "iperf_contract_version": "iperf-summary-v1",
      "test_direction": "agent_to_target",
      "test_status": "skipped",
      "tcp_test_status": "skipped",
      "tcp_target_mbps": 5,
      "tcp_requested_duration_seconds": 3,
      "tcp_streams": 1,
      "tcp_mbps": null,
      "tcp_sender_mbps": null,
      "tcp_receiver_mbps": null,
      "tcp_retransmits": null,
      "tcp_duration_seconds": null,
      "udp_test_status": "skipped",
      "udp_target_mbps": 2,
      "udp_requested_duration_seconds": 3,
      "udp_streams": 1,
      "udp_datagram_bytes": 1200,
      "udp_mbps": null,
      "udp_sender_mbps": null,
      "udp_receiver_mbps": null,
      "udp_jitter_ms": null,
      "udp_loss_pct": null,
      "udp_lost_packets": null,
      "udp_total_packets": null,
      "udp_receiver_packets": null,
      "udp_duration_seconds": null,
      "iperf_version": null
    }
  },
  "collector_status": [{"name": "iperf3", "status": "skipped", "message": "synthetic example: not executed"}]
}
```

## 9. PostgreSQL 저장·API 응답

기존 `measurements.metrics` 및 `target_profile` JSONB 열을 재사용한다. **Migration/새 열/새 테이블 없음.** 전체 `model_dump(mode="json")` 결과를 저장하며 optional 신규 값이 serializer에서 소실되지 않도록 검증했다.

| API | throughput 응답 위치 |
|---|---|
| POST `/api/v1/measurements` | `metrics.throughput` |
| GET `/api/v1/measurements/{id}` | `metrics.throughput` |
| GET `/api/v1/measurements?agent_id=...&limit=...` | 각 원소 `metrics.throughput` |
| GET `/api/v1/diagnoses/{id}` 또는 목록 | `measurement.metrics.throughput` |
| GET `/api/v1/agents/{agent_id}/history` | 각 원소 `metrics.throughput` |

기존 DB throughput 객체에 없는 신규 필드는 **조회 응답에서만 null**로 표시한다. 과거 throughput 자체가 null이면 그대로 null이다. `target_profile.iperf_port`도 과거 응답에서 null이다. 읽을 때 수치를 엄격 모델로 재정정하거나 기존 행에 값을 저장하지 않는다.

HTTP 200만 보지 말고 POST 응답 → GET → DB 저장값에서 숫자·상태·메타데이터가 동일한지 확인한다. 오류 입력은 HTTP 422의 `detail`을 반환하며 NaN/Infinity도 JSON-safe 오류 응답을 반환한다. 인증/등록 오류는 기존 401/404를 유지한다.

이번 강화로 기존 숫자 문자열·음수·범위 밖 loss·무한수 등 **유효하지 않은 수치**는 더 이상 입력으로 허용하지 않는다. 기존 유효한 Schema 1.0 숫자/null Measurement는 계속 수신한다. 과거 데이터 조회에는 이 새 입력 Validation을 소급 적용하지 않는다.

## 10. 기존 진단 파이프라인 보존

- Rule Engine/YAML 원문, Health Score v1/v1.1 계산·정책·저장 모듈, DB 모델 변경 없음.
- 신규 지표는 저장·조회만 하고 새 Rule/Severity Guard/Score 감점으로 사용하지 않는다.
- AI 모듈·System Prompt·응답 Schema 변경 없음. 호출부에서 **기존 throughput 네 필드만** 전달하여 target/설정/count가 새로운 measured_facts로 오인되는 확장을 막았다. 신규 port도 AI 입력에서 제외한다. 기존 AI 실패 fallback도 같은 기존 필드만 사용한다.
- Dashboard 소스·빌드·컨테이너 변경 없음. 기존 alias를 유지하므로 현재 화면/API client가 계속 동작한다. 상세 지표의 새 UI는 후속 단계다.
- 측정 불변 검증 범위 ID 21~42의 Measurement·Rule·AI·모든 Score 행 및 저장된 정책 snapshot 전체가 작업 전후 동일했다. 기존 v1 20행/v1.1 22행을 유지했으며 없는 과거 Score를 새로 생성하지 않았다.

## 11. 실제 배포·검증 상태

- Feature branch: `feature/tcp-udp-measurement-schema`; 기준 Commit `add4dae`에서 시작했다.
- 운영 Backend 이미지: `netdoctor-server-backend:latest`, manifest SHA256 `3ece66d97eaf85f402424983129c08a01260c09aed7e9a36776ff56c9012e1a6`.
- `docker compose build backend` 후 `docker compose up -d --no-deps backend`로 **Backend만** 교체했다. Python 3.12 / Pydantic 2.14.1 환경에서 검증했다. Dockerfile·requirements 변경 없음.
- OpenAPI `/openapi.json`에 throughput **27필드**, `additionalProperties=false`, `iperf_port` 반영 확인.
- Backend 기존 64 + 신규 83 = **147/147 통과**. 로컬 SQLite와 배포 이미지의 격리 PostgreSQL 환경 모두 통과. 신규 저장 검증은 별도 `netdoctor_schema_test` DB + rollback 트랜잭션, 외부 포트 없는 tmpfs 컨테이너에서 수행했다. 운영 DB에 가상 Measurement를 쓰지 않았다.
- Frontend 기존 테스트 **3/3 통과**. Dashboard HTTP 200, 3001의 Measurement API proxy HTTP 200. 이번 단계 실제 브라우저 DOM/시각 검증은 수행하지 않았다.
- 실제 GET `/health`, `/docs`, 실제 Agent, ID42 Measurement/Diagnosis/Score, History 모두 HTTP 200. 무인증 Measurement 조회는 401.
- ID42: TCP 5.236 Mbps / UDP 2.002 Mbps / UDP jitter 0.4101799845633257 ms / loss 0% 유지. 신규 receiver/target/count/status/port는 null.
- History에 ID21~42 존재 및 timestamp 순서 확인. 보호 행 전체 JSON의 before/after MD5: `51805f0ec58341248be3ec12585a518d` (무결성 비교용).
- Frontend/PostgreSQL 기존 시작 시각 유지. Ollama `/api/tags` HTTP 200 및 선택 모델 존재 확인; 새 LLM 추론은 실행하지 않았다.
- UFW 설정 파일과 iperf3 unit이 백업과 동일. iperf3 PID 3263429 / NRestarts0 / LAN TCP5201 유지. 포트/서비스/방화벽 변경 없음.

**신규 상세 계약으로 SERVER-C가 실제 값을 전송하는 교차 검증은 아직 남았다.** 기존 ID42의 옛 네 필드 조회 성공을 신규 상세 수신 완료로 주장하지 않는다.

## 12. SERVER-C 구현 체크리스트

1. Server OpenAPI에서 `udp_receiver_packets`, `tcp_receiver_mbps`, `iperf_port` 등 신규 필드가 있는지 먼저 확인한다.
2. 기존 endpoint/Header/schema_version/agent_id 및 다른 Collector 계약을 유지한다.
3. 신규 collector는 계약 마커, 두 protocol 상태, 방향, Client version, target host/port를 제공한다. 알고 있는 시간·설정·표본 값을 원문에서 가져온다.
4. Mbps는 bps/1e6, jitter는 ms 원문, pct는 % 원문, 재전송은 정수 count. target은 설정값으로 따로 유지한다.
5. legacy alias와 신규 receiver를 동일 변수에서 복사한다. 기존 요약만 따로 3자리로 반올림하지 않는다.
6. UDP 분모를 위 3.20 매핑으로 가져오고 receiver counter를 별도로 보존한다. ratio 불일치를 수치 조작으로 해결하지 않는다.
7. 실패/timeout/skipped의 해당 protocol 실측만 null로 만들고 성공한 다른 protocol 결과를 보존한다. Collector aggregate를 맞춘다.
8. NaN/Infinity/숫자 문자열/소수 count/빈 duration을 보내지 않는다. 미지원 값은 null이다. 새 필드를 임의 추가하지 않는다.
9. 과거 ID21~42를 재전송하거나 수정하지 않는다. **신규 실제 측정 한 건**을 전송하고 응답의 ID와 27필드를 기록한다.
10. POST/GET 대조 후 SERVER-B에 ID와 Agent 측 raw mapping 근거를 전달한다. Server는 read-only DB 조회로 신규 행을 추가 확인한다. Fixture를 운영 실험값으로 사용하지 않는다.

## 13. 테스트 재현·복구

로컬 테스트:

```bash
.venv/bin/python -m pytest backend/tests -q
npm --prefix frontend test
```

신규 PG 테스트를 실행하려면 별도 `netdoctor_schema_test` DB를 사용한다. `NETDOCTOR_TEST_DATABASE_URL`이 지정되면 새 테스트는 이 DB명만 허용한다. 운영 URL이나 운영 컨테이너를 테스트 대상으로 지정하지 않는다. 전체 테스트 실행 시 app startup의 URL도 격리 DB로 맞추기 위해 `DATABASE_URL`을 함께 지정한다. 이번 검증에서는 테스트가 끝난 외부 포트 없는 임시 컨테이너를 제거하고 Fixture/테스트만 남겼다.

작업 전 백업은 root 전용 `/var/backups/netdoctor-tcp-udp-schema-20261013T222407/`에 있다. source archive, custom-format `database-before.dump`, UFW/unit 백업을 포함하며 Git에 추가하지 않았다. 일반 Schema 배포 복구에 **DB restore는 필요 없고 실행하지 않는다**.

문제가 생기면 Agent 상세 업로드를 일시 중지하거나 옛 형식으로 전환한 뒤 보존된 Backend 이미지로만 복구한다:

```bash
docker image tag netdoctor-server-backend:pre-tcp-udp-schema-20261013 netdoctor-server-backend:latest
docker compose up -d --no-deps backend
```

구버전은 신규 상세 필드를 ignore하여 잃을 수 있으므로, 구버전 rollback 상태에서 상세 업로드를 계속하지 않는다. PostgreSQL/Frontend/Ollama/iperf3/UFW는 재시작·초기화·변경하지 않는다. 이후 수정된 Backend를 다시 build/배포하고 `/health`, OpenAPI, 저장값을 확인한다.
