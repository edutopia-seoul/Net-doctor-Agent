# SERVER-C iperf3 Agent 점검 및 확장 설계

점검일: 2026-10-08 (Asia/Seoul). 프로젝트: `/home/ikeawolf/net-proj-agent/NetDoctor-Agent`.

이번 작업은 코드 조사, 설치 상태 확인, 기존 테스트 및 네트워크 명령을 mock한 검증만 수행했다. 이 문서 외에 Agent 코드, 설정, API Schema, systemd, 방화벽, netem, 기존 실험 데이터를 변경하지 않았다. 실제 iperf3 Client/Server 실행, 대역폭 부하 테스트, Measurement POST, Backfill은 수행하지 않았다. API Key를 읽어 출력하거나 기록하지 않았다.

판정: **확장 설계 가능 / 실서버 측정 활성화 전 보완 필요(WARNING)**. TCP/UDP Client 실행과 최소 JSON Parser는 이미 존재하지만, UDP receiver 값 구분, 프로토콜별 부분 성공 보존, 실제 subprocess timeout 격리가 먼저 필요하다. 설치되어 있다는 사실과 실제 원격 측정 준비 완료는 다르다.

## 1. iperf3 설치 상태

| 항목 | 직접 확인 결과 |
|---|---|
| Hostname | IKEAWOLF-SERVER-C |
| Agent ID | 549dc09b-4438-4e02-ad3b-2e70c4110b95 (기존 식별자 유지) |
| Default interface / IPv4 | wlp1s0 / 192.168.0.202 |
| Default gateway | 192.168.0.1 |
| SERVER-B Backend | http://192.168.0.201:8000 |
| `command -v iperf3` | `/usr/bin/iperf3` |
| Agent가 선택하는 실행 파일 | `/usr/bin/iperf3` |
| 실행 파일 버전 | iperf 3.20 (cJSON 1.7.15) |
| Ubuntu 패키지 버전 | iperf3 3.20-2 |
| 현재 iperf host / port | `null` / `5201` |
| Agent timer / service | disabled / inactive |
| service 실행 제한 | 180초 |

`netdoctor/utils.py:7`은 `.local-tools/usr/bin`, `.local-tools/usr/sbin`의 실행 파일을 PATH보다 우선한다. 이번 환경에서는 시스템 실행 파일이 선택되었다. 패키지 설치/업데이트는 하지 않았다.

확인에 사용한 읽기 전용 명령:

```bash
command -v iperf3
iperf3 --version
dpkg-query -W -f='${Package} ${Version}\n' iperf3
ip route show default
systemctl is-enabled netdoctor-agent.timer
systemctl show netdoctor-agent.service -p ActiveState -p TimeoutStartUSec
```

SERVER-B의 iperf3 설치 버전, listener, 5201 접근성은 이번 조사에서 검증하지 않았다. 기존 보고서의 loopback 성공 기록은 원격 SERVER-C → SERVER-B 성공 증거로 사용하지 않는다.

## 2. Collector 구현 현황

| 역할 | 파일 / 위치 |
|---|---|
| TCP/UDP Client 실행 | `netdoctor/collectors/throughput.py:8` |
| TCP/UDP JSON Parser | `netdoctor/parsers/measurements.py:76`, `:84` |
| subprocess / 실행 파일 탐색 | `netdoctor/utils.py:7`, `:17` |
| 기본 설정 / 환경변수 | `netdoctor/config.py:5`, `:13`, `config.yaml` |
| 측정 순서 / 상태 / Queue | `netdoctor/main.py:55`, `:99`, `:104` |
| Measurement 업로드 | `netdoctor/api/client.py:6` |
| Parser / API 테스트 | `tests/test_parsers.py`, `tests/test_api.py` |
| iperf fixture | `fixtures/iperf_tcp.json`, `fixtures/iperf_udp.json` |

현재 생성되는 명령은 다음과 같다. **아래 명령을 실제로 실행하지 않았다.**

```text
TCP: iperf3 -c <host> -p <port> -t 3 -J
UDP: iperf3 -c <host> -p <port> -t 3 -J -u -b 10M
각 subprocess timeout: 12초
```

Client만 구현되어 있다. SERVER-C에서 iperf3 Server를 자동으로 띄우지 않는다. 방향은 기본 forward, 즉 C 송신 → B 수신이다. `-R`, `--bidir`는 사용하지 않는다. 병렬 스트림 옵션을 지정하지 않아 기본 1개이며, 실행은 TCP 다음 UDP 순차이다.

현재 코드가 TCP JSON을 파싱하는 시점은 UDP 실행이 끝난 뒤다. TCP stdout이 잘못된 JSON이어도 return code가 0이면 불필요한 UDP 테스트가 먼저 발생할 수 있다. 향후 TCP 실행 직후 파싱/상태 확정 → UDP 실행 순서로 분리할 필요가 있다.

일반 Collector도 순차 실행한다:

```text
Interface → Gateway ping → Internet ping → DNS → Traceroute
          → HTTP → TShark 진단 트래픽 → TCP iperf3 → UDP iperf3
          → JSON Queue 저장 → Server Upload
```

현재 `iperf_host`에 값만 넣으면 모든 `diagnose`에서 TCP/UDP가 자동 실행된다. 별도의 수동 성능 측정 옵션은 없다. 이번에는 host를 설정하지 않았다.

## 3. TCP 지원 범위

| 요청 지표 | 현재 지원 | 향후 추출 대상 |
|---|---|---|
| Sender Throughput | 미수집 | `end.sum_sent.bits_per_second` |
| Receiver Throughput | 수집 | `end.sum_received.bits_per_second` |
| Retransmissions | 미수집 | `end.sum_sent.retransmits` (있을 때만) |
| Duration | 미수집 | `end.sum_sent.seconds`, `end.sum_received.seconds` |
| 성공/실패 | Collector 전체 상태만 있음 | TCP 전용 상태 / 오류 |
| 단위 | receiver 값 ÷ 1,000,000, 소수점 3자리 | SI Mbps 유지 |

TCP 실행은 3초, 기본 1개 스트림이지만 전송률 제한이 없다. 짧은 테스트라도 Wi-Fi/LAN의 가용 대역폭을 순간적으로 점유할 수 있다.

Sender/receiver는 측정 위치와 시간 구간이 달라 결과가 다를 수 있으므로 서로 대체하지 않는다. `retransmits`는 플랫폼/지원 상태에 따라 없을 수 있다. 누락은 `null`이지 0회가 아니다. Agent의 TShark `metrics.tcp.retransmission_pct`와 iperf3 TCP 재전송 횟수는 표본과 정의가 달라 덮어쓰거나 혼합하지 않는다. [iperf3 3.20 TCP summary 생성 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c#L4355-L4407)

3초 결과는 연결 확인용으로 해석해야 한다. TCP slow start, Wi-Fi 재전송/경쟁, 서버 CPU 등의 영향 때문에 링크 최대 성능이나 인터넷 품질의 확정 근거로 사용할 수 없다.

## 4. UDP 지원 범위

| 요청 지표 | 현재 지원 | 한계 |
|---|---|---|
| Target Bitrate | 명령에 `10M` 지정 | JSON에는 설정값 미기록, 변경 설정 없음 |
| Actual Receiver Throughput | 구분되지 않음 | `end.sum.bits_per_second`만 사용 |
| Jitter ms | `end.sum.jitter_ms` | 수신측/source 검증 없음 |
| Lost Packets | 미수집 | `lost_packets` 무시 |
| Total Packets | 미수집 | `packets` 무시 |
| Loss Percentage | `end.sum.lost_percent` | 계산 검증, 범위/자료형 검증 없음 |
| Duration | 미수집 | summary의 seconds 무시 |
| 성공/실패 | Collector 전체 상태만 있음 | UDP 전용 상태 / 부분 성공 없음 |

설치 버전 3.20의 upstream 소스에서 legacy `end.sum`은 sender/receiver 의미가 섞인 요약이며 사용을 권장하지 않는다는 주석이 있다. 그 `bits_per_second`는 송신량/송신 시간 기반이고, jitter/loss에는 수신측 정보가 반영된다. 따라서 현재 `udp_mbps`를 실제 receiver throughput이라고 부를 수 없다. 신규 Parser는 `end.sum_received`를 우선하고 `end.sum_sent`를 별도로 보존해야 한다. [iperf3 3.20 UDP summary 생성 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c#L4414-L4439)

Forward 테스트의 jitter는 SERVER-B 수신측이 계산한다. 패킷 transit 차이의 절댓값을 이용해 `J ← J + (차이 − J)/16`으로 평활하며, 출력은 ms다. 이는 Ping의 연속 RTT 차이 기반 jitter와 다른 지표이고 Agent가 재계산할 필요가 없다. [iperf3 3.20 수신측 UDP 처리 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_udp.c#L130-L195)

Packet count는 특별히 주의해야 한다. 수신측 `packets`는 단순히 정상 수신한 datagram 수가 아니라 sequence 기반 counter일 수 있다. 3.20의 reported `lost_percent`는 송신측 count가 있으면 이를 분모로 사용하므로, `sum_received.lost_packets / sum_received.packets`와 항상 일치한다고 가정하면 안 된다. 원래 percentage를 보존하고, 버전/역할/분모 출처를 확인한 경우에만 독립 검증한다. 필드 누락·분모 불명·0 분모를 임의의 0%로 보정하지 않는다. [counter 선택 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c#L4149-L4178), [percentage 생성 코드](https://github.com/esnet/iperf/blob/3.20/src/iperf_api.c#L4417-L4439)

UDP loss는 이 테스트 트래픽의 손실이다. Internet/Gateway ICMP Ping loss와 측정 구간·패킷 종류가 다르므로 별도 필드로 유지한다.

## 5. JSON 파싱 상태

현재 Parser는 `json.loads()` 후 top-level `error`가 있으면 `ValueError`를 발생시킨다. TCP/UDP bitrate는 SI Mbps로 변환하고, UDP jitter/loss는 받은 값을 그대로 전달한다. 원본 JSON 전체를 Server로 보내지는 않는다.

확인된 부족한 검증:

- TCP: `sum_received`만 읽는다. sender/재전송/시간 필드와 성공 결과 완전성을 확인하지 않는다.
- UDP: legacy `end.sum`만 읽는다. `sum_received`만 있는 정상 구조는 모든 UDP 지표가 `null`이 된다.
- 누락된 요약은 `null`로 처리되지만 Collector 상태는 `ok`가 될 수 있다.
- 잘못된 JSON 문법은 `JSONDecodeError`(`ValueError` 하위)로 격리된다. 그러나 JSON 최상위가 list, `end: null`, 숫자 위치의 string 등은 `AttributeError`/`TypeError`로 일반 진단 밖으로 전파될 수 있다.
- NaN/Infinity, 음수, bool을 숫자로 오인하는 경우, Loss 범위 0~100에 대한 방어가 없다.

권장 Parser 계약(향후 구현):

1. top-level / `end` / summary가 object인지 확인하고 오류를 정의된 Collector 예외로 정규화한다.
2. 숫자는 bool 제외 finite number, counter는 음이 아닌 integer, duration은 유효한 양수인지 확인한다.
3. TCP/UDP receiver와 sender를 명시적으로 분리한다. 버전·protocol·direction을 확인한다.
4. legacy fallback은 수신측 의미가 검증될 때만 사용한다. 모호하면 `null` + `partial`을 반환한다.
5. reported UDP loss를 보존하고 counter 기반 검증은 출처가 확인된 분모로만 한다.
6. 성공 지표, 일부 누락, 실행 실패를 구분한다. 없거나 실패한 값을 0으로 만들지 않는다.

자료 대조에는 설치된 `iperf3 --help`와 버전 고정 3.20 소스를 사용했다. 웹의 최신 매뉴얼만 보고 설치 버전에 없는 옵션/JSON 구조를 가정하지 않는다. [공식 실행 문서](https://software.es.net/iperf/invoking.html)

## 6. Measurement 매핑 구조

### 6.1 현재 계약과 업로드

Agent의 `schema_version`은 `1.0`이며 `metrics.throughput` 기본값은 다음과 같다:

```json
{
  "tcp_mbps": null,
  "udp_mbps": null,
  "udp_jitter_ms": null,
  "udp_loss_pct": null
}
```

`target_profile.iperf_host`는 포함되지만 port, duration, target bitrate, direction은 포함되지 않는다. `netdoctor/models/__init__.py`에는 throughput용 typed model이 없고 Agent는 dict를 구성한다. Collector 결과가 `metrics.throughput`에 들어가며 Queue 저장 후 같은 JSON이 `/api/v1/measurements`로 전달된다. 별도 throughput 변환/업로드 endpoint는 없다.

이번에 인증정보 없이 읽기 전용 `GET /openapi.json`으로 확인한 SERVER-B API 버전은 `0.2.1`이다. `Metrics.throughput`은 object 또는 null이며 `ThroughputMetrics`에는 위 4개 number/null 속성만 명시되어 있다. 이 4개 필드는 required로 지정되지 않았다. 새 sender/counter/duration 필드는 현재 문서화되어 있지 않다. 알 수 없는 필드가 요청에서 허용되더라도 DB 저장/응답에 보존된다고 보장할 수 없다.

### 6.2 선택적 확장 제안 — 이번에는 적용하지 않음

기존 4개 필드는 그대로 유지하고 다음 optional object를 추가하는 방안을 SERVER-B와 먼저 합의한다. 모든 object는 생략 또는 null 허용, object 내부 새 필드도 optional/null 허용을 기본으로 한다. 정상 결과일 때 필요한 최소 지표는 실행 결과 검증에서 따로 확인한다.

| 제안 경로 (`metrics.throughput` 하위) | 자료형 | 의미 / 단위 / 출처 |
|---|---|---|
| `tcp` | object / null | TCP 결과 전용 |
| `tcp.status` | string / null | `ok`, `partial`, `error`, `skipped` |
| `tcp.sender_mbps` | number / null | `sum_sent.bits_per_second` ÷ 1e6, Mbps |
| `tcp.receiver_mbps` | number / null | `sum_received.bits_per_second` ÷ 1e6, Mbps |
| `tcp.retransmissions` | integer / null | `sum_sent.retransmits`, 횟수 |
| `tcp.sender_duration_s` | number / null | `sum_sent.seconds`, 초 |
| `tcp.receiver_duration_s` | number / null | `sum_received.seconds`, 초 |
| `tcp.error_code`, `tcp.message` | string / null | 제한된 오류 분류 / 민감정보 없는 요약 |
| `udp` | object / null | UDP 결과 전용 |
| `udp.status` | string / null | `ok`, `partial`, `error`, `skipped` |
| `udp.target_bitrate_mbps` | number / null | Client 요청 전송률, Mbps |
| `udp.sender_mbps` | number / null | 송신측 summary bitrate ÷ 1e6, Mbps |
| `udp.receiver_mbps` | number / null | 수신측 summary bitrate ÷ 1e6, Mbps |
| `udp.jitter_ms` | number / null | 수신측 reported jitter, ms |
| `udp.lost_packets` | integer / null | 수신측 reported loss counter, 패킷 수 |
| `udp.total_packets` | integer / null | reported loss의 확인된 분모, 패킷 수 |
| `udp.receiver_packets` | integer / null | `sum_received.packets`, 수신측 sequence counter; 성공 수신 수로 명명하지 않음 |
| `udp.packet_count_source` | string / null | `sender`, `receiver`, `unknown`; 분모 출처 |
| `udp.loss_pct` | number / null | 수신측 reported lost_percent, % (0~100) |
| `udp.sender_duration_s` | number / null | 송신측 seconds, 초 |
| `udp.receiver_duration_s` | number / null | 수신측 seconds, 초 |
| `udp.summary_source` | string / null | `sum_received`, `validated_legacy`, `unavailable` |
| `udp.error_code`, `udp.message` | string / null | 오류 분류 / 제한된 요약 |
| `test` | object / null | 측정 조건과 해석에 필요한 최소 metadata |
| `test.summary_version` | string / null | 예: `iperf-summary-v2`, legacy와 의미 구분 |
| `test.client_version`, `test.server_version` | string / null | 실제 확인된 버전만 기록 |
| `test.port` | integer / null | 기본 5201, 1~65535 |
| `test.direction` | string / null | 초기 범위 `agent_to_server` |
| `test.purpose` | string / null | `connectivity_smoke`, `capacity`, `controlled_loss` 등 |
| `test.configured_duration_s` | integer / null | 요청 시간, 실제 measured duration과 구분 |
| `test.parallel_streams` | integer / null | 초기 1 |
| `test.tcp_target_bitrate_mbps` | number / null | TCP cap; null이면 무제한임을 별도 정책에서 명확히 정의 |
| `test.started_at` | string / null | ISO-8601 UTC |
| `test.elapsed_s` | number / null | monotonic clock으로 잰 전체 성능 수집 시간, 초 |

`udp.total_packets`는 3.20 forward 결과에서 송신측 counter를 우선해 실제 percentage 계산 분모와 대조한다. 확인하지 못하면 null이며, 수신측 counter를 무조건 분모로 복사하지 않는다. 이를 위해 `receiver_packets`를 별도로 둔다.

신규 TCP legacy `tcp_mbps`는 receiver alias로 유지할 수 있다. 신규 UDP legacy `udp_mbps`를 receiver alias로 통일하려면 summary version과 계약에 명시해야 한다. 과거 legacy `udp_mbps`가 이미 receiver였다고 소급 해석하지 않는다. 신규 Rule/Score는 명시적인 `udp.receiver_mbps`를 우선 사용하도록 제안한다.

Optional 확장이면 기존 `schema_version=1.0`을 유지할 수 있으나 양측 합의가 전제다. SERVER-B request model → 저장 경로 → 응답 serializer까지 확장한 뒤 실제 보존 여부를 검증해야 한다. Schema만 늘리고 저장 과정에서 삭제되는 상태를 성공으로 간주하지 않는다.

## 7. Timeout 및 오류 처리

| 상황 | 현재 동작 | 필요한 보완 |
|---|---|---|
| host 미설정 | 전부 null, `iperf3: skipped` | 유지 |
| 실행 파일 없음 | `FileNotFoundError`가 main에서 잡혀 null/error | 유지 및 테스트 |
| TCP nonzero | RuntimeError, UDP 미실행, null/error | JSON stdout.error도 안전하게 요약 |
| UDP nonzero | RuntimeError, 성공한 TCP도 최종 결과에서 유실 | TCP/UDP 결과 독립 보존, 전체 partial |
| JSON 문법 오류 / top-level error | ValueError 계열, null/error | 프로토콜별 격리 |
| summary 누락 | null 반환, 상태가 ok 가능 | completeness 검증, partial/error 구분 |
| 잘못된 자료형 | TypeError/AttributeError 전파 가능 | Parser 입력 검증 / 예외 정규화 |
| subprocess timeout | `subprocess.TimeoutExpired` 전파 | Collector 경계에서 명시적 격리 필요 |

중요: `netdoctor/utils.py:21`의 `subprocess.run(timeout=12)`는 `subprocess.TimeoutExpired`를 발생시킨다. 이 예외는 main이 잡는 built-in `TimeoutError`의 하위 클래스가 아니다. 현재 `attempt()`가 이를 잡지 않아 `diagnose()` 전체가 끝나지 않을 수 있으며, CLI의 Queue 저장이 diagnose 뒤에 있어 이미 수집한 Ping/DNS/HTTP도 해당 실행에서 저장되지 못할 수 있다. mock으로 이 경로를 재현했다. **host 활성화 전에 해결해야 하는 P0 항목이다.**

연결 전용 `--connect-timeout`은 현재 없고 두 protocol의 실행 시간도 설정할 수 없다. `config.timeout_seconds=15`를 변경해도 iperf3의 12초 제한이나 3초 duration에는 영향이 없다.

현재 정상 iperf 단계는 명목상 3+3초이고 연결/종료 부가시간이 있다. 각 process 외부 제한은 12초이지만 현재는 첫 timeout에서 전체가 중단되므로 두 timeout을 안전하게 소모하는 구조가 아니다. 격리 후에는 각각의 제한과 총 예산을 함께 고려해야 한다.

Upload는 Measurement 120초, 등록은 10초 제한이다. service의 180초에는 일반 Collector, 등록, iperf, 기존 pending 재전송, Server 동기 AI까지 포함된다. 현재 설정이 항상 충분하다고 보장할 수 없다. 개선 시 단계별 시간을 측정하고 합산 예산을 검증한 뒤 필요한 제한 조정을 별도 승인 범위에서 수행한다.

POST timeout은 Server 미저장을 뜻하지 않는다. 기존 Queue 자동 재전송만으로 중복 방지가 보장되지 않는다. 향후 실측에서는 agent_id+timestamp/local identifier로 저장 여부를 확인한 뒤 재시도하고, 서버 측 idempotency 지원 여부를 협의한다. 이번에는 POST/재전송을 하지 않았다.

## 8. 기존 기능과 호환성

로컬 기존 실험 summary에는 Server ID 21~40의 20개 기록이 있고 모두 `iperf3: skipped`였다. ID 41 검증 결과의 원본 Measurement에는 throughput 4개 값이 모두 null이다. 과거 데이터가 성능 측정 미실행인 것은 정상적인 missing data이며 0 Mbps/0% Loss로 바꾸면 안 된다.

이번에는 ID 21~41 및 로컬 원본을 변경하지 않았다. 기존 추적 파일에는 변경이 없고, 종료 시 원본 파일 hash를 다시 비교했다. 원격 Measurement 수정/삭제 요청을 전혀 보내지 않았다.

향후 호환성 조건:

- 과거 throughput null, 생략, 기존 4개 null object를 그대로 허용한다.
- 새 필드는 optional로 추가하고 기존 required 필드를 늘리지 않는다.
- 미측정은 skipped/missing coverage로 표시한다. 오류 또는 null을 낮은 성능 값으로 취급하지 않는다.
- TCP/UDP 일부 성공을 살려 일반 측정 및 offline Queue를 계속 보존한다.
- API/DB/Rule/AI/Health Score/History/Dashboard의 기존 경로를 유지한다. Agent는 진단/점수 계산을 추가하지 않는다.
- 새 metrics를 위해 과거 실험 수정, 강제 Backfill 또는 과거 Health Score 재계산을 실행하지 않는다.

## 9. 테스트 현황

### 9.1 기존 테스트 실행

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v
```

결과: **13/13 PASS**. Parser 테스트 12개, 로컬 HTTP mock/Queue 테스트 1개다. 실제 iperf3를 호출하지 않았고 외부 대역폭 트래픽을 발생시키지 않았다. API 테스트는 임시 디렉터리와 localhost HTTP Server를 사용한다.

iperf 전용 assertion은 `test_iperf3` 1개에 TCP Mbps와 UDP loss 검증만 있다. TCP fixture는 `sum_received.bits_per_second`만, UDP fixture는 legacy `sum`의 bitrate/jitter/loss만 가진 최소 JSON이다. 설치 버전의 실제 전체 구조, sender/receiver 차이, duration, counters, 실패/timeout은 커버하지 않는다. `test_empty_schema`도 throughput 중 tcp_mbps null만 확인한다.

현재 API 테스트의 payload는 schema_version/timestamp만 포함한다. 인증 header와 Queue 보존/성공 삭제를 검증하지만 완전한 Measurement, 실제 SERVER-B validation, 새 throughput 필드의 저장/응답 보존을 검증하는 테스트가 아니다.

### 9.2 변경 없이 수행한 mock 점검

별도 파일 추가 없이 메모리에서 `unittest.mock`으로 process/다른 Collector를 대체했다. 아래는 관찰 결과이며 수정 완료를 뜻하지 않는다.

| 점검 | 실제 결과 |
|---|---|
| Command 생성 | TCP 3초 / UDP 3초 10M, 각각 timeout 12 확인 |
| sender 2 Mbps / receiver 1.8 Mbps / legacy sum 2 Mbps | 현재 UDP parser는 2 Mbps 반환, receiver 구분 실패 |
| `sum_received`만 있는 UDP JSON | UDP 지표 모두 null |
| UDP jitter 누락 | jitter null 유지 |
| TCP retransmits 누락 | throughput만 반환, 재전송 필드 자체 미수집 |
| 깨진 JSON | JSONDecodeError |
| 최상위 list / end null | AttributeError |
| bitrate string | TypeError |
| JSON.error | ValueError |
| TCP 성공 + UDP 실행 실패 | RuntimeError, TCP 결과 반환되지 않음 |
| diagnose에서 일반 RuntimeError | throughput null / iperf3 error, diagnose 반환 |
| diagnose에서 subprocess.TimeoutExpired | diagnose 밖으로 전파, Measurement 반환 실패 |
| 모두 null인 Collector 반환 | iperf3 상태 ok 기록 |
| host None | process 호출 0회 / null 유지 |

### 9.3 향후 추가 테스트

| 테스트 | 기대 결과 / 방법 |
|---|---|
| TCP 정상 전체 JSON | sender/receiver Mbps, retransmits, 각각 duration 확인 |
| UDP 정상 전체 JSON | receiver rate/jitter/loss/counter, target bitrate 유지 |
| sender ≠ receiver | 필드 혼합 금지, 서로 다른 값을 정확히 보존 |
| retransmits / jitter 누락 | 누락만 null, 다른 정상 metric 유지, partial 기준 적용 |
| UDP loss denominator 차이 | 버전별 reported percentage 보존, 출처 확인된 count로만 검증 |
| 0/missing denominator, out-of-order 사례 | 0% 추정/NaN 금지, source와 quality 기록 |
| 연결 거부 / JSON.error / binary 없음 | 실패 protocol만 error, 일반 측정 유지 |
| TCP / UDP TimeoutExpired | 전체 Agent 중단 금지, 앞선 결과 및 Queue 보존 |
| 잘못된 JSON / list / null / string / NaN | 정의된 오류/partial, 타입 예외 전파 금지 |
| TCP 성공 + UDP 실패 및 역방향 | 성공 protocol 보존, 전체 partial |
| Old Schema Compatibility | throughput null/생략/4필드 fixture 모두 동일하게 처리 |
| skipped / manual opt-in | 비활성 시 subprocess 호출 없음, 기존 diagnose 유지 |
| 전체 Measurement API 업로드 | mock은 정확한 JSON 확인; 실제 B에서는 2xx 및 조회 시 필드 보존 확인 |
| Upload timeout + 이미 저장됨 | 저장 확인 전 무조건 재전송하지 않음 |
| 순차 실행 / 간섭 | call-order 검증, iperf와 Ping/HTTP/TShark 동시 실행 금지 |
| 설정 및 시간 예산 | 잘못된 port/rate/duration/boolean 거부, service 총 시간 검증 |

향후 fixture는 documentation IP 등으로 익명화한 버전별 JSON만 저장하고 payload/원본 사용자 트래픽은 저장하지 않는다. 실제 SERVER-B 연결 Smoke Test는 명시적 opt-in 통합 테스트로 분리한다.

## 10. 안전한 측정 설정

### 10.1 초기 정책 제안

| 설정 | 권장 초기값 | 해석 |
|---|---|---|
| 기본 실행 | 비활성 / 수동 opt-in | timer에서 성능 트래픽 자동 발생 방지 |
| Host | 허가된 SERVER-B 192.168.0.201만 | 대상 임의 선택/스캔 금지 |
| Port / direction | 5201 / forward | C 송신 → B 수신 |
| TCP stream / duration | 1 / 3초 | 첫 연결 확인, 필요 시 5초까지 별도 합의 |
| TCP cap | 가능하면 2 Mbps | 무제한 capacity 시험과 구분 |
| UDP target bitrate / duration | 2 Mbps / 3초 | 미설정/무제한 송신 금지 |
| 반복 | 첫 검증 각 1회 | 표본 품질을 입증하는 반복 실험 아님 |
| Connect timeout | 예: 2초 | 설치 버전 옵션 검증 후 명시 |
| Process timeout | 예: 12~15초/단계 | 종료/제어 채널 포함, 총 예산 검증 |
| Netem | 미적용 | 연결 검증 후 별도 장애 실험 |

향후 Smoke Test 명령 예시다. **이번 작업에서 실행하지 않았다.** TCP에도 cap을 넣어 회선 점유를 줄인다.

```bash
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -t 3 -J --connect-timeout 2000 -b 2M
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -t 3 -J --connect-timeout 2000 -u -b 2M
```

`-b`는 TCP에서도 전송률 제한을 지정할 수 있고 여러 stream을 쓰면 stream별 적용이다. `-P 1`을 명시한다. rate 제한은 pacing 목표이지 모든 순간의 완벽한 burst 상한을 보장하지 않으므로, 짧은 테스트도 네트워크 이용 상황을 확인해야 한다. [공식 옵션 설명](https://software.es.net/iperf/invoking.html)

2 Mbps × 3초는 명목상 각 0.75 MB, 두 테스트 합 1.5 MB의 데이터이며 header/제어 트래픽은 별도다. 제한된 TCP/UDP 결과를 회선 최대 throughput으로 표시하면 안 된다. 무제한 TCP capacity 테스트는 초기 Smoke Test 이후 별도 허가/시간대/부하 정책으로만 수행하도록 제안한다.

### 10.2 순서 / 설정 확장

권장 순서: 기존 Ping/DNS/Traceroute/HTTP/TShark 완료 → TCP 실행 및 결과 확정 → 필요 시 짧은 cooldown → UDP 실행 및 결과 확정 → JSON 1건 → Upload → Server Rule/AI 완료 확인. 다음 Measurement를 동시에 실행하지 않는다.

현재 순차 구조는 활용하되, iperf 트래픽을 TShark 일반 진단 표본에 섞지 않는다. 향후 iperf 전용 capture를 원한다면 별도 목적/표본으로 다뤄야 한다.

아래는 아직 존재하지 않는 설정/CLI의 제안이다:

- `iperf_enabled` 기본 false와 `diagnose --with-throughput` 같은 일회성 opt-in.
- `iperf_duration_seconds`, `iperf_tcp_bitrate_mbps`, `iperf_udp_bitrate_mbps`, `iperf_connect_timeout_ms`, `iperf_timeout_seconds`, `iperf_parallel_streams`를 안전한 범위로 검증.
- 현재 YAML parser는 flat scalar 및 DEFAULTS에 있는 키만 지원한다. boolean을 추가하면 bool이 int의 하위 자료형인 점을 고려해 명시적으로 parsing해야 한다. 현재 구현에 단순히 false를 추가하면 정수 처리와 충돌할 수 있다.
- 현재 iperf host/port는 YAML 설정이다. 환경변수 지원은 Server URL/API Key/data directory뿐이므로 throughput 환경변수가 이미 존재하는 것처럼 문서화하지 않는다.

수동 opt-in은 부하 통제와 목적 구분이 쉽다. 자동 진단 포함은 편리하지만 주기적 회선 점유·AI 대기·불필요한 측정이 발생한다. 초기에는 수동만 권장하며 기존 host null을 유지한다.

## 11. SERVER-B에 필요한 사항

1. 설치 버전과 실제 UDP/TCP JSON 구조를 확인한다. Agent와 버전이 같다고 가정하지 않는다.
2. 192.168.0.201:5201에 승인된 iperf3 Server가 지속적으로 listen해야 한다. 단일 `-1` Server는 TCP 후 종료되어 다음 UDP가 실패할 수 있다.
3. TCP 5201의 제어/데이터 연결과 UDP 5201의 테스트 데이터 접근을 Agent 192.168.0.202로 제한하여 허용한다. 기존 Backend/Dashboard 8000/3001 허용만으로는 충분하지 않다. UDP 테스트도 TCP 제어 연결이 필요하다. [공식 동작 설명](https://software.es.net/iperf/invoking.html)
4. Server CPU/동시 사용자/iperf 동시 실행을 관리하고 대역폭 측정 시간대를 합의한다. 정상 통신 테스트와 장애 주입 실험을 분리한다.
5. 신규 optional 필드의 API validation, 저장, 조회를 먼저 지원한다. PostgreSQL 저장 방식은 SERVER-B 담당자가 조사해 migration 필요 여부를 판단한다.
6. Rule/Health Score는 LAN 측정 목적, cap, direction, duration, 데이터 품질을 고려한다. Agent에서 AI 해석/점수를 만들지 않는다.

SERVER-B 담당자가 추후 사용할 수 있는 실행 예시(이번에는 실행하지 않음):

```bash
iperf3 -s -B 192.168.0.201 -p 5201 -J
```

5201은 비특권 port이므로 일반 Client/Server 프로세스에 무조건 root를 요구하지 않는다. listener 설치·방화벽 변경·service 활성화는 SERVER-B의 별도 작업이다. iperf 인증을 추가한다면 NetDoctor HTTP API Key와 구분하며 동일 credential을 재사용/노출하지 않는다.

Agent는 허가된 host/port만 연결하고 임의의 외부 대상으로 자동 탐색하지 않는다. iperf의 합성 테스트 데이터는 사용자 HTTP Payload가 아니지만, 그래도 raw payload/pcap/전체 JSON을 저장·업로드할 필요가 없다. API Key, Cookie, 브라우징 기록을 포함하지 않는 numeric summary와 최소 metadata만 whitelist하여 전달한다. 오류 메시지도 길이 제한만이 아니라 민감정보 제거를 적용하도록 제안한다.

## 12. 구현 예상 변경 파일

아래는 **향후 구현 범위**이며 이번에 변경한 파일 목록이 아니다.

| 파일 | 예상 변경 |
|---|---|
| `netdoctor/collectors/throughput.py` | protocol별 실행/timeout/부분 성공, 설정 기반 command, 결과 metadata |
| `netdoctor/parsers/measurements.py` | typed/validated sender·receiver 분리, counter/duration/버전별 fallback |
| `netdoctor/main.py` | opt-in/순차 상태, iperf partial, 진단 결과 보존 및 timeout 격리 |
| `netdoctor/config.py` | 신규 flat scalar 설정, boolean 및 범위 검증 |
| `config.yaml` | 합의된 안전한 기본값; host는 승인 전 null 유지 |
| `tests/test_parsers.py` 또는 새 `tests/test_throughput.py` | 필드/버전/누락/오류/단위 테스트 |
| `tests/test_api.py` | full Measurement 보존, 실패 Queue 및 compatibility |
| `fixtures/iperf_tcp.json`, `fixtures/iperf_udp.json` 및 추가 fixture | 익명화된 버전별 정상/오류 JSON |
| `README.md`, `REPORT_AGENT.md` | 실행 정책, 의미/단위/시료 한계, 승인된 실측 결과 |
| `netdoctor/utils.py` | 필요 시 process 예외 정규화; 다른 Collector 영향 regression 확인 |
| `systemd/netdoctor-agent.service` | 전체 실행 예산 검증 결과 필요할 때만 별도 검토 |
| `netdoctor/api/client.py` | 기존 JSON 전달은 활용; 오류 진단/중복 방지는 별도 검토 범위 |

SERVER-B의 request model, persistence, serializer, optional Rule/Score/UI 확장이 추가로 필요할 수 있다. 이 Agent 저장소에 서버 소스가 없으므로 파일 경로를 추측하여 확정하지 않는다.

## 13. 기술적 위험

| 우선순위 | 위험 | 대응 제안 |
|---|---|---|
| P0 | TimeoutExpired로 전체 측정 중단 | Collector 경계 격리와 Queue 보존 테스트 |
| P0 | UDP 송신 rate를 수신 rate로 오해 | explicit receiver summary, version/source 검증 |
| P0 | UDP 실패로 성공 TCP 소실 | protocol별 결과 보존 / partial |
| P1 | malformed JSON 자료형 예외 / all-null ok | 검증 및 completeness 기반 상태 |
| P1 | 설정만 넣으면 일반 진단에서 무제한 TCP/10M UDP 발생 | opt-in, 안전한 cap/시간/stream 제한 |
| P1 | API가 새 필드를 저장하지 않음 | Server typed schema/persistence/응답 계약 테스트 |
| P1 | service 종료 / 동기 AI upload timeout / 중복 | 단계별 예산, 순차 처리, 저장 확인 후 재시도 |
| P2 | Wi-Fi 품질·다른 사용자·서버 CPU에 따른 변동 | 환경/목적/기간/제한값 기록, 충분한 후속 반복 |
| P2 | 짧은 capped 결과를 장애/최대 capacity로 오해 | Smoke Test와 capacity 목적 분리 |

### Health Score / Rule Engine 연동 제안

- TCP: `receiver_mbps`, sender/receiver 차이, retransmissions, duration, 성공 여부를 전달한다. 재전송 횟수는 전송량/기간을 고려하며 TShark percentage와 동일 threshold를 사용하지 않는다.
- UDP: target 대비 receiver 비율, reported loss, jitter를 함께 본다. 낮은 전송률만으로 장애를 확정하지 않는다.
- 서버까지의 LAN/Wi-Fi 성능을 Internet category의 성능과 바로 동일시하지 않는다.
- cap이 있는 Smoke Test는 capacity 평가에서 제외하거나 목적별 평가로 분리한다. 예를 들어 2 Mbps 목표에서 2 Mbps가 나오는 것은 느린 회선 증거가 아니다.
- Threshold 근거는 실험 목적/SLA/동일 조건 baseline에서 결정한다. 서버 성능, Wi-Fi, 경쟁 트래픽, duration이 confounder라는 점을 기록한다.
- error/skipped는 데이터 품질/coverage 신호이지 0 throughput이 아니다. Score 정책 변경은 SERVER-B에서 별도 version/compatibility 검토 후 수행한다.

이번에는 새 Rule, AI prompt, Health Score 정책을 구현하거나 과거 점수를 수정하지 않았다.

## 14. 추천 개발 순서

1. SERVER-B와 필드·단위·source·direction·목적·null/optional 계약을 확정한다. 과거 ID 21~41 보존을 명시한다.
2. 설치 버전별 익명 fixture와 timeout/누락/부분 성공 tests를 먼저 만든다.
3. P0 timeout 격리, TCP/UDP 성공 결과 보존, UDP receiver 파싱을 구현한다.
4. 타입/숫자/counter/completeness 검증 및 상태 모델을 보완한다.
5. 수동 opt-in, bounded rate/duration/stream/host 설정과 전체 실행 예산을 구현·검증한다.
6. SERVER-B listener와 Agent에 한정된 TCP/UDP 5201 허용을 담당자가 준비한다. API 저장/조회 확장도 먼저 확인한다.
7. 승인된 정상 네트워크에서 TCP/UDP 각 1회, 3초/1 stream/약 2 Mbps의 낮은 부하 Smoke Test를 순차 실행한다. 실제 필드 보존과 기존 기능 regression을 확인한다.
8. 결과를 연결 확인으로만 보고한다. 충분한 duration/반복/capacity 및 netem 실험은 별도 승인 단계로 진행한다.
9. Rule/Health Score 연동은 SERVER-B에서 측정 목적과 threshold 근거를 분리하여 검토한다. 자동 timer 활성화는 초기 검증과 별개다.

### 이번 작업의 최종 상태

- iperf3 설치/버전, 코드/JSON/Schema/Queue/테스트/운영 시간 제한 점검 완료.
- 기존 unit/API mock 13개 통과, 추가 in-memory mock으로 주요 결함 재현.
- SERVER-B OpenAPI는 GET 조회만 수행. 실제 iperf3 Server 연결 및 성능 검증은 미실행.
- 변경 파일은 `IPERF3_AGENT_AUDIT.md` 하나뿐. 코드/설정/기존 데이터/보고서/커밋/원격 저장소는 변경하지 않음.
- 현재 host null 및 timer disabled 유지. 다음 단계는 합의된 최소 개선 구현이며, **지금 host만 설정해 성능 테스트를 켜는 것은 권장하지 않는다.**
