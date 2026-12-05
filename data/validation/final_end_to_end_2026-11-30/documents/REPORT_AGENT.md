# NetDoctor Agent 개발 기록

## 1. 담당 역할

실제 네트워크를 측정하고 수치를 JSON으로 만들어 서버에 전송한다. 장애 판정은 서버가 맡는다.

## 2. 초기 환경

- 2026-09-28: Ubuntu 26.04.1 LTS, Linux 7.0.0-31-generic, Python 3.14.4
- CPU: Intel Core i5-7200U, 4 논리 CPU; RAM: 7.1 GiB
- 기본 인터페이스: `wlp1s0` (Wi-Fi, UP); 기본 게이트웨이와 IP는 사설 주소이므로 공개 보고서에서 생략
- DNS: systemd-resolved stub; 실제 uplink DNS 1.1.1.1, 8.8.8.8
- Wi-Fi link speed: `ethtool`은 값을 제공하지 않아 `iw`의 현재 TX bitrate를 사용한다. 초기 관찰값은 TX 526.6 Mb/s, RX 585.1 Mb/s였다. 연결 중 변할 수 있는 순간값이다.
- `/opt` 쓰기 권한 없음; 현재 사용자 소유 프로젝트 디렉터리를 사용
- 사용자 승인 후 비밀번호 파일을 sudo 표준입력에만 연결해 패키지를 설치했다. 비밀번호 값은 읽거나 기록하지 않았다.

## 3. 설치한 도구

Ubuntu 26.04 저장소의 실제 패키지명을 확인해 설치했다. `dnsutils` 기능은 `bind9-dnsutils` 패키지로 제공된다.

| 도구 | 패키지 버전 | 목적 |
|---|---|---|
| Python | 3.14.4 실행 버전 | Agent 런타임 |
| iproute2 | 6.19.0-1ubuntu1.1 | 인터페이스/경로 조회, tc |
| iputils-ping | 20250605-1ubuntu1 | RTT/손실 측정 |
| traceroute | 2.1.6-1build1 | hop 측정 |
| bind9-dnsutils | 9.20.24-1ubuntu0.3 | dig DNS 측정 |
| curl | 8.18.0-1ubuntu2.7 | HTTP 단계별 시간 |
| ethtool | 6.19-1 | 링크 속도 조회 |
| iw | 6.17-1 | Wi-Fi 현재 TX bitrate 조회 |
| tshark | 4.6.4-1 | TCP 통계 |
| iperf3 | 3.20-2 | 선택적 처리량 측정 |

## 4. Agent Architecture

`CLI → 독립 Collector → Parser → Measurement JSON → 로컬 Queue → Server API`. 등록/업로드 실패는 로컬 측정을 중단시키지 않는다.

## 5. 생성/수정 파일

- `netdoctor/main.py`: CLI, Collector 격리 실행, 스키마 생성, 등록, 로컬 Queue
- `netdoctor/config.py`, `config.yaml`, `.env.example`: 대상과 Server 설정
- `netdoctor/collectors/`: Interface, Ping, DNS, Traceroute, HTTP, TCP, Throughput
- `netdoctor/parsers/`: 명령 출력 파싱과 수치 Feature 계산
- `netdoctor/api/client.py`: 인증 헤더를 포함한 Server POST
- `tests/`, `fixtures/`: 명령 출력 Fixture, Parser 11개와 API 1개 테스트
- `scripts/fault_test.sh`: 분리된 netem 시나리오와 자동 복구
- `systemd/`, `scripts/install_service.sh`, `scripts/uninstall_service.sh`: 주기 진단 Unit
- `README.md`, `REPORT_AGENT.md`: 실행 설명 및 실험 기록
- `pyproject.toml`, `requirements.txt`, `.gitignore`: CLI 패키징, 의존성, 비밀/측정 파일 제외
- Git 저장소를 초기화했다. `.venv`, API 키 파일, Agent ID, Pending JSON과 pcap은 추적 대상에서 제외했다.

## 6. 주요 명령어

```bash
.venv/bin/netdoctor-agent info
.venv/bin/netdoctor-agent diagnose
.venv/bin/netdoctor-agent upload
.venv/bin/netdoctor-agent status
python3 -m unittest discover -s tests -v
sudo bash scripts/fault_test.sh loss wlp1s0
sudo bash scripts/fault_test.sh reset wlp1s0
tc qdisc show dev wlp1s0
sudo systemctl start netdoctor-agent.service
```

현재는 `.venv`에 editable 패키지 설치를 완료했다. `data/agent-id`는 여러 실행에서 동일한 UUID를 유지했다.

## 7. Collector 구현

| Collector | 입력 / 도구 | 추출 데이터 | 예외 처리 |
|---|---|---|---|
| Interface | 기본 경로, `ip -j`, `resolvectl`, `ethtool`, `iw` | 인터페이스, 주소, 게이트웨이, DNS, Wi-Fi 현재 TX 속도 | 속도 미확인 시 null |
| Gateway/Internet Ping | 자동 게이트웨이/설정 Target, `ping` | RTT min/avg/max, 손실, jitter | 응답 0개면 RTT/jitter null |
| DNS | 설정 도메인, `dig` | 시스템/Cloudflare/Google 응답 시간, 성공 여부, A 레코드 | 일부 실패는 partial, 해당 시간 null |
| Traceroute | 외부 Target, `traceroute -n` | hop, RTT, timeout, 첫 30 ms 이상 증가 | 응답 없는 hop은 장애로 판정하지 않음 |
| HTTP | 설정 URL, `curl -w %{json}` | DNS, connect, TLS, TTFB, total, status | 연결 실패는 error 및 null |
| TCP | 설정 URL/IP/port, `dumpcap` 파이프 + `tshark` | TCP 요약 카운트 | 권한/캡처 실패는 error 및 null |
| Throughput | 선택적 iperf Host, `iperf3 -J` | TCP/UDP Mbps, UDP jitter/loss | Host 없으면 skipped 및 null |

Ping jitter는 연속으로 수신한 RTT 간 절댓값 차이의 평균이다. Traceroute jump는 이전 응답 hop에 비해 RTT가 30 ms 이상 증가한 첫 위치만 Feature로 남긴다. 최종 장애 진단은 서버에서 수행한다.

## 8. Measurement JSON

정상 실측(2026-09-28 06:54 UTC)의 공개용 발췌. 실제 파일에는 전체 스키마와 hop 목록이 있고, 여기서는 Agent ID와 로컬 IP/MAC/게이트웨이를 마스킹했다.

```json
{
  "schema_version": "1.0",
  "agent_id": "<stable-uuid-redacted>",
  "timestamp": "2026-09-28T06:54:29+00:00",
  "target_profile": {"internet_host": "1.1.1.1", "dns_domain": "example.com", "http_url": "https://example.com", "iperf_host": null},
  "network": {"default_interface": "wlp1s0", "local_ip": "<redacted>", "gateway": "<redacted>", "dns_servers": ["<redacted>"]},
  "metrics": {
    "gateway_ping": {"min_rtt_ms": 1.63, "avg_rtt_ms": 2.365, "max_rtt_ms": 3.11, "packet_loss_pct": 0, "jitter_ms": 0.677},
    "internet_ping": {"min_rtt_ms": 1.89, "avg_rtt_ms": 4.095, "max_rtt_ms": 6.68, "packet_loss_pct": 0, "jitter_ms": 3.43},
    "dns": {"system_ms": 0, "cloudflare_ms": null, "google_ms": 64, "resolved_ip": "<redacted>", "query_success": {"system": true, "cloudflare": false, "google": true}},
    "traceroute": {"hop_count": 12, "latency_jump_hop": null, "latency_jump_ms": null, "hops": ["<redacted>"]},
    "http": {"dns_ms": 0.845, "connect_ms": 61.876, "tls_ms": 79.447, "ttfb_ms": 204.632, "total_ms": 204.874, "status_code": 200},
    "tcp": {"captured_packets": 24, "retransmissions": 0, "retransmission_pct": 0, "duplicate_ack": 0, "rst": 0, "zero_window": 0},
    "throughput": {"tcp_mbps": null, "udp_mbps": null, "udp_jitter_ms": null, "udp_loss_pct": null}
  },
  "collector_status": [{"name": "dns", "status": "partial", "message": "some resolver queries failed"}]
}
```

`collector_status`와 `traceroute.hops`는 공간상 발췌했다. 실제 Queue JSON은 `data/pending/`에 있다.

## 9. Server 통신

시작 시 `POST /api/v1/agents/register`, 측정 후 `POST /api/v1/measurements`를 `X-NetDoctor-Key` 헤더와 함께 요청한다. 서버가 없거나 키가 미설정이어도 진단을 계속하며, JSON을 `data/pending/`에 먼저 저장한다. HTTP 성공 후에만 Queue 파일을 제거한다. 로컬 모의 HTTP 서버 테스트에서 등록, 인증 헤더, 오프라인 보존, 온라인 재전송이 성공했다. 실제 Ubuntu Server URL/키는 아직 제공되지 않아 원격 등록/업로드는 수행할 수 없으며 현재 9개 JSON이 보관 중이다.

## 10. TShark

`wireshark-common`의 비root 캡처 설정을 활성화해 `/usr/bin/dumpcap`에 `cap_net_admin,cap_net_raw=eip`를 부여하고 실행 권한을 `wireshark` 그룹으로 제한했다. 사용자를 그룹에 추가했다. 현재 로그인 셸은 그룹 변경 전 세션이므로 `sudo -u ikeawolf -g wireshark`로 비root 실측했고, systemd는 `SupplementaryGroups=wireshark`로 성공했다.

Capture BPF는 `tcp and host <설정 진단 URL의 IPv4> and port <HTTP port>`, Display Filter는 `tcp`이다. 추출 필드는 재전송, 빠른 재전송, duplicate ACK, RST, zero window 5개다. `dumpcap -w -`를 `tshark -r -`로 파이프 연결해 패킷 파일을 디스크에 남기지 않는다. Server에는 카운트와 백분율만 전송한다. 서비스 실행에서 TCP 30패킷, 재전송 0건을 확인했다.

## 11. Fault Simulation

| Scenario | 적용 조건/명령 | 예상 | 실제 결과 |
|---|---|---|---|
| A Normal | netem 없음, `fault_test.sh normal wlp1s0` | 낮은 RTT/손실 | Gateway 2.365 ms, Internet 4.095 ms, Internet Loss 0%, HTTP 204.874 ms |
| B High Latency | `tc qdisc replace ... netem delay 200ms` | RTT/HTTP 증가 | 첫 실험 Gateway 202.5 ms, Internet 204.25 ms, HTTP 740.827 ms. 재실험 Internet 209.5 ms, HTTP 연결 실패 |
| C Packet Loss | `tc qdisc replace ... netem loss 10%` | 손실/HTTP 악화 | 10회 Ping 재실험 Gateway Loss 20%, Internet Loss 30%, HTTP 1406.623 ms. TCP 재전송 0건 관찰 |
| D Mixed | `tc qdisc replace ... netem delay 100ms loss 5%` | RTT와 손실 동시 증가 | Gateway 103.0 ms, Internet 103.667 ms, 4회 Internet Ping Loss 25%, HTTP 514.666 ms |

손실률은 표본 수가 적으면 설정한 10%와 다를 수 있다. 처음 4회 Ping 손실 실험에서는 0%가 나와 기본 설정을 10회로 늘려 재실험했다. TCP 재전송은 짧은 캡처와 HTTP 요청 1회에서는 발생하지 않을 수 있으며 없는 값을 임의로 만들지 않았다. 각 스크립트 종료 후 `tc qdisc show dev wlp1s0`가 `noqueue`로 복원된 것을 확인했다.

## 12. 테스트 결과

| 테스트 | 예상 | 실제 | 결과 |
|---|---|---|---|
| IP/Ping/DNS/Traceroute/Curl/TShark/iperf3 Fixture Parser 12개 | 고정 출력에서 정확한 수치 | 12개 통과 | PASS |
| API 등록 및 오프라인 Queue 재전송 1개 | 헤더/Endpoint 일치, 파일 보존 후 전송 | 1개 통과 | PASS |
| `compileall`, Bash syntax | 구문 오류 없음 | 오류 없음 | PASS |
| 실제 Wi-Fi CLI 진단 | 7개 Collector 격리 수행 | Ping/DNS/Traceroute/HTTP/TCP 성공, iperf3 skipped | PASS |
| Collector 부분 실패 | HTTP 오류여도 후속 TCP 수집 실행 | 지연 재실험에서 HTTP error, TShark ok | PASS |
| systemd 일회성 실행 | 비root 측정 및 Queue 저장 | 최종 실행 exit 0, TShark ok | PASS |
| iperf3 로컬 loopback | TCP/UDP JSON 파싱 | TCP 33503.955 Mb/s, UDP 10.04 Mb/s, jitter 0.026 ms, loss 0% | PASS |
| 4개 netem Scenario | 측정 후 복구 | 모두 측정, 최종 qdisc noqueue | PASS |

## 13. 발생한 오류와 해결

- 처음에는 비대화형 sudo 인증이 없었으나 사용자가 지정한 권한 파일을 sudo 표준입력에 연결하도록 승인했다. 비밀번호를 출력하지 않고 패키지를 설치했다.
- 초기 지연 실험에서 root PATH에 `rg`가 없어 자동 복구가 실행되지 않았다. 즉시 `tc qdisc del`로 복구하고 스크립트를 Bash 문자열 검사로 바꿨다. 이후 loss/mixed/normal/latency에서 복구를 확인했다.
- 기존 TShark 직접 캡처는 내부 임시 pcapng 생성 때문에 `ProtectSystem=strict` systemd 환경에서 실패했다. `dumpcap` → pipe → `tshark` 스트리밍으로 바꿔 디스크 저장 없이 동작하게 했다.
- 일부 직접 Cloudflare DNS 질의가 타임아웃돼 해당 시간은 null과 `partial` 상태로 기록했다. 시스템 및 Google DNS 결과는 수집됐다.
- Wi-Fi `ethtool`은 고정 링크 속도를 제공하지 않았다. `iw` 현재 TX bitrate를 fallback으로 사용한다.

## 14. 최종 상태

Agent CLI, 안정 ID, 7개 Collector, JSON, API Queue, 시나리오 스크립트, README, Git, 13개 자동 테스트, systemd 일회성 Unit 완료. 최종 확인에서 서비스 `Result=success`, 종료 코드 0, Timer `disabled`, 네트워크 qdisc `noqueue`, Pending JSON 9개였다. Timer Unit은 설치됐으나 서버 주소/키가 없어 비활성이다. 실제 서버 업로드는 미검증이며 로컬 모의 서버로 계약을 검증했다. iperf3는 로컬 테스트 완료, 원격 Host 미설정으로 정규 측정에서는 skipped이다.

## 15. Server와 통합하기 위해 필요한 정보

- `NETDOCTOR_SERVER_URL=http://SERVER_IP:8000`
- `NETDOCTOR_API_KEY` 공유 키 및 `X-NetDoctor-Key` 검증
- `POST /api/v1/agents/register`, `POST /api/v1/measurements` 스키마 1.0 수용
- 선택적 iperf3 Host와 TCP/UDP 5201 포트
- 서버 연결 후 `netdoctor-agent upload`로 9개 보류 JSON 재전송. 서비스용 자격증명은 `/etc/netdoctor-agent.env`에 root 전용 권한으로 배치

## 16. 발표/PPT용 핵심 내용

Agent는 실제 인터페이스와 네트워크 품질을 측정해 구조화 JSON으로 Server에 전달한다. Server의 Rule Engine과 LLM이 판정을 담당한다. Python, iproute2, ping, dig, traceroute, curl, dumpcap/tshark, iperf3를 사용했다. 핵심 Feature는 RTT/손실/jitter, DNS 비교, HTTP 단계별 시간, TCP 재전송/ACK 통계다. BPF로 진단 대상 IP/port만 캡처하고 패킷은 pipe로 처리했다. netem 200 ms 지연에서 Internet RTT 4.095→204.25 ms, 10% 손실 실험에서 10회 Ping 손실 30%와 HTTP 1.41초가 기록됐다. Collector 독립 실패 처리와 Server 오프라인 Queue가 기술적 특징이다.

## 17. 발표용 캡처 목록

- `ip -j route show default` 화면 (사설 IP 마스킹)
- `netdoctor-agent info`의 자동 인터페이스 탐지 (MAC/IP 마스킹)
- 정상 진단 CLI 및 `collector_status`
- High Latency/Packet Loss/Mixed의 CLI와 비교 표
- 공개용 Measurement JSON 및 Pending Queue
- TShark 필드 5개, BPF, TCP 요약 숫자
- systemd 성공 상태와 로컬 모의 Server 업로드 테스트
- `tc qdisc show`의 netem 적용/`noqueue` 복구 화면

## 18. 실제 Server 통합 테스트

- 테스트 시작: 2026-09-28 16:59 KST (07:59 UTC)
- Server URL: `http://192.168.0.201:8000`; Dashboard URL: `http://192.168.0.201:3001`
- Agent ID: `549dc09b-4438-4e02-ad3b-2e70c4110b95` (기존 ID 유지)
- 인증키: 아직 Agent 환경에 미설정. 실제 값은 보고서에 기록하지 않는다.
- 연결 점검: `192.168.0.201` ICMP 3/3 성공, 평균 2.576 ms. 같은 로컬 서브넷 경로와 ARP 응답 확인. `/health`의 TCP 8000 연결은 3~5초 제한에서 timeout, HTTP status `000`. Dashboard TCP 3001도 timeout, HTTP status `000`. 17:02 KST 재시도에서도 `/health` HTTP `000`/timeout.
- 등록 결과: 미실행. `/health` 연결과 실제 API 키가 준비되면 요청할 예정. 반환 agent_id/HTTP status 미확인.
- Pending 9건 전송 결과: 성공 0 / 실패 0 / 보류 9. 모두 유효한 JSON이고 동일 Agent ID를 가진다. 접속 및 인증 전에는 요청하지 않아 Queue에서 삭제된 파일이 없다.
- 신규 Measurement: 이번 통합 시도에서는 아직 실행하지 않았다. 연결 복구 후 1회 측정 예정.
- systemd: 기존 일회성 Unit은 설치돼 있으며 이전 로컬 측정에서 성공. 실제 Server 설정 적용 후 검증은 보류. Timer는 disabled.
- 개인정보 확인: Pending JSON 9건의 Key 집합에 `cookie`, `authorization`, `api_key`, `password`, `payload`, `raw_packet`, `pcap`, `visited_sites`, `user_data`가 없다. 전송 대상은 측정 수치와 지정된 Target/경로/주소 정보다.
- 실패한 요청과 원인: GET `/health` 및 Dashboard 루트는 TCP 연결 시간 초과. ICMP는 성공하므로 Server의 서비스 Listen Address 또는 방화벽/컨테이너 포트 공개 상태 확인이 필요하다. 원인은 Server 측에서 아직 확정하지 못했다.
- 최종 통합 성공 여부: **진행 중**. 실제 API Key와 TCP 연결이 준비되어야 등록, Queue 업로드, 새 측정, Server DB/Rule/AI/Dashboard 경로를 검증할 수 있다.

### LAN 복구 후 재시도 (2026-09-28 17:18 KST)

- LAN TCP 복구: `nc -vz -w 5`로 Backend `192.168.0.201:8000`, Frontend `192.168.0.201:3001` 모두 성공.
- `/health`: 실제 Server에서 HTTP 200, `status: ok`, `service: netdoctor-server` 응답.
- Server OpenAPI: `/openapi.json` HTTP 200. `POST /api/v1/agents/register`의 `AgentRegister`와 `POST /api/v1/measurements`의 `MeasurementIn` 확인. 기존 Agent JSON의 최상위 필드 및 `schema_version: 1.0` 유지.
- Agent ID: `549dc09b-4438-4e02-ad3b-2e70c4110b95` 그대로. Pending 9건 모두 동일 ID·유효한 JSON.
- 인증키: 아직 Agent 실행 환경과 `/etc/netdoctor-agent.env`에 설정되지 않음. 실제 값은 기록하지 않는다.
- Agent Register: 키 설정 대기, 요청 미전송. HTTP status/response 미확인.
- Pending 9건: 성공 0 / 실패 0 / 미전송 9. Queue 파일 보존.
- 신규 Measurement 및 systemd 실제 Server 전송: 수동 등록·기존 Queue 전송 완료 후 실시 예정. Timer는 disabled.
- Schema/API 문제: 아직 인증된 요청을 보내지 않아 422 등 실제 API 검증 결과 없음. Server OpenAPI의 `InterfaceInfo.link_speed_mbps`는 integer 또는 null로 선언돼 있어 등록 응답을 확인할 때 실제 값의 형식을 주의한다.
- 최종 통합 성공 여부: **TCP/health 단계 성공, 인증·전송 단계 대기**.

### 18.1 인증 설정 (최종 재검증: 2026-09-28 17:57 KST)

- `/etc/netdoctor-agent.env`: root 소유, 권한 600. Server URL 항목 YES, API Key 항목 YES를 값 출력 없이 확인했다. URL은 `http://192.168.0.201:8000`과 일치했다.
- 수동 통합 검증은 root가 환경파일을 읽은 직후 프로세스 권한을 일반 Agent 사용자로 낮춰 수행했다. systemd는 `EnvironmentFiles=/etc/netdoctor-agent.env`로 직접 읽는다.
- API Key의 실제 값은 코드, 로그, 이 보고서에 기록하지 않았다. 일반 로그인 셸은 root 전용 파일을 자동으로 읽지 않으므로 CLI 직접 실행 시 환경변수를 별도로 전달해야 한다.
- Backend `/health` HTTP 200. Backend TCP 8000, Frontend TCP 3001 및 Frontend 루트 HTTP 200 확인. Timer는 계속 disabled.

### 18.2 실제 Agent 등록

- Agent ID `549dc09b-4438-4e02-ad3b-2e70c4110b95`, hostname `IKEAWOLF-SERVER-C`, interface `wlp1s0`.
- capabilities: ping, traceroute, dns, http, tshark, iperf3, ethtool.
- 첫 실제 등록은 HTTP 200, Server 응답 `status=ok`, 반환 Agent ID 일치. 이후 Wi-Fi 속도가 소수였던 신규 진단 시 HTTP 422 (`interfaces[0].link_speed_mbps`, `int_from_float`)를 발견했다.
- Server OpenAPI의 정수 계약에 맞춰 **등록 요청의 링크 속도만 반올림해 정수로 직렬화**했다. 측정/정보 Collector 값과 Server 스키마는 바꾸지 않았다. 재등록 HTTP 200, 반환 Agent ID 일치. systemd 실행에서도 `Registration HTTP 200`.

### 18.3 Pending Queue 실제 전송

기존 Pending before 9건, Server 저장 확인 9건, 최종 Pending after 0건. 첫 8건은 서버의 응답이 10초보다 늦어 POST의 HTTP 상태를 수신하지 못했다. **실패로 단정하거나 재전송하지 않고**, 인증된 `GET /api/v1/measurements?agent_id=...` HTTP 200에서 Agent ID·타임스탬프·Server ID가 일치함을 확인한 뒤 해당 로컬 파일만 제거했다. 마지막 건은 기다림을 늘려 POST HTTP 200을 직접 확인했다.

| 로컬 타임스탬프 (UTC) | POST 응답 | Server 저장 조회 | Queue 처리 |
|---|---|---|---|
| 06:51:07.506558 | 10초 timeout | GET 200, ID 10 | 저장 확인 후 제거 |
| 06:52:46.051157 | 10초 timeout | GET 200, ID 11 | 저장 확인 후 제거 |
| 06:53:34.895671 | 10초 timeout | GET 200, ID 12 | 저장 확인 후 제거 |
| 06:54:09.162416 | 10초 timeout | GET 200, ID 13 | 저장 확인 후 제거 |
| 06:54:29.700325 | 10초 timeout | GET 200, ID 14 | 저장 확인 후 제거 |
| 06:54:46.539059 | 10초 timeout | GET 200, ID 15 | 저장 확인 후 제거 |
| 06:56:00.750781 | 10초 timeout | GET 200, ID 16 | 저장 확인 후 제거 |
| 06:58:13.725639 | 요청 중 중단, 응답 미수신 | GET 200, ID 17 | 저장 확인 후 제거 |
| 06:59:54.705510 | HTTP 200 | ID 18 | 성공 응답 후 제거 |

처음 8건의 POST 응답 자체는 수신되지 않아 HTTP 200이라고 기록하지 않는다. 서버에는 9개 고유 ID로 한 번씩 저장됐고, 최종 전송 실패/미처리 파일은 0건이다.

### 18.4 신규 정상 Measurement

- 수동 신규 측정 타임스탬프: `2026-09-28T08:52:07.884298+00:00`; Server POST HTTP 200, Measurement ID 19, Pending 0.
- Gateway: 평균 RTT 2.348 ms, 손실 0%. Internet: 평균 RTT 2.574 ms, 손실 0%.
- DNS: System 65 ms, Google 57 ms, Cloudflare timeout/null → DNS Collector `partial`.
- Traceroute 12 hops (응답 없는 hop 포함). HTTP TTFB 275.985 ms. TCP 31패킷, 재전송 0건/0%.
- Collector Status: interface/gateway_ping/internet_ping/traceroute/http/tshark `ok`, dns `partial`, iperf3 `skipped` (Host 미설정).
- 추가 systemd 일회성 측정: `2026-09-28T08:54:04.162445+00:00`, Server ID 20, Queue 0.

### 18.5 Server API 호환성 및 개인정보

- Measurement JSON은 기존 `schema_version: 1.0` 그대로 Server에서 수락했다. Measurement POST에 HTTP 422는 없었다. null, timestamp, traceroute hops, collector_status, throughput optional 값도 수락됐다.
- 등록 요청의 Wi-Fi 링크 속도 소수값이 HTTP 422의 유일한 확인된 Schema 문제였다. `netdoctor/main.py`의 등록 payload 형식만 정수로 보정했다.
- Server가 Measurement 저장 후 응답까지 수십 초 걸려 기존 Agent의 5초 HTTP timeout으로는 성공 응답을 놓칠 수 있었다. Measurement 요청 timeout만 120초로, systemd `TimeoutStartSec`를 180초로 늘렸다. API 규격과 Server 구현은 변경하지 않았다.
- 실제 Server 저장본 ID 19/20에서 `cookie`, `authorization`, `api_key`, `password`, `payload`, `raw_packet`, `pcap`, `http_body`, `visited_sites`, `login` 필드가 없음을 확인했다. Packet Payload, HTTP Body 및 사용자의 사이트 이용 기록은 전송하지 않는다.
- Server의 `GET /api/v1/diagnoses/19`, `/20`은 HTTP 200이고 Rule Diagnosis는 두 건 모두 `normal`이었다. AI Diagnosis는 두 건 모두 `available=false`; 서버가 `JSONDecodeError: Unterminated string`을 기록했다. Ollama 모델 출력 파싱 문제로 보이며 Agent 측 측정·전송 오류와 구분해야 한다.
- Frontend 루트 HTTP 200은 확인했으나 브라우저 Dashboard의 실제 데이터 렌더링은 이 Agent에서 검증하지 않았다.

### 18.6 systemd 실제 Server 연동

- root 전용 EnvironmentFile을 읽은 일회성 실행에서 `Registration HTTP 200`, `Upload: 1 sent, 0 pending` 기록.
- `systemctl show`: `Result=success`, `ExecMainStatus=0`, 서비스는 oneshot 종료 후 inactive. Server GET에서 새 Measurement ID 20 확인.
- 타이머는 `disabled`로 유지했다. 네트워크 qdisc는 `noqueue`이며 장애 시뮬레이션은 실행하지 않았다.
- 자동 테스트 13개 통과, Python 구문 검사와 systemd Unit 검증 통과.

### 18.7 Agent 측 최종 통합 판정

**Agent → 인증 등록 → 기존 9건 저장 확인 → 신규 진단/업로드 → systemd 업로드는 성공.** Server 조회에서 Measurement ID 10–20을 확인했고 로컬 Pending은 0건이다. Rule Engine 응답도 확인했다. **전체 AI/Dashboard 경로는 부분성공:** AI Diagnosis의 서버 측 JSON 파싱 오류와 Dashboard 데이터 표시 확인이 남아 있다. Agent API Key나 Packet Payload는 보고서에 기록하지 않았다.

## 19. 최종 4종 네트워크 장애 실험

### 19.1 실험 환경

- 시작: 2026-09-28 19:31 KST. Agent `IKEAWOLF-SERVER-C`, Wi-Fi `wlp1s0`, Agent ID `549dc09b-4438-4e02-ad3b-2e70c4110b95`.
- 기본 경로는 `wlp1s0`이며 실험 전 qdisc는 `noqueue`. Server `/health` HTTP 200, Backend TCP 8000과 Frontend TCP 3001 접속 성공, Pending Queue 0건. root 전용 환경파일에 URL/키 항목 모두 설정 확인 (값은 기록하지 않음).
- 각 Measurement 완료 뒤 Server 저장과 AI Diagnosis를 확인하고 다음 건으로 진행한다. 타이머와 병렬 실행은 사용하지 않는다.

### 19.2 시간 동기화

- 실험 전 `timedatectl`: `System clock synchronized: yes`, NTP active.
- `chronyc tracking`: `Leap status: Normal`, Stratum 3, System time 약 0.000301초 slow.
- `chronyc sources -v`: `^* ntp-nts-1.ps6.canonical.com` 선택, Reach 377. chrony 설정 변경 없음.

### 19.3 자동 Timer 상태

- `netdoctor-agent.timer`: `disabled`, `inactive (dead)`. 실험 중 활성화하지 않는다.

### 19.4 NORMAL 실험

`fault_test.sh reset wlp1s0 --yes`로 기존 netem 부재를 확인하고 `qdisc noqueue`에서 순차 5회 측정했다. 각 건은 Server 저장, Rule Diagnosis 및 AI `available=true` 확인 뒤 다음 건을 실행했다.

| Label | Server ID | Gateway RTT ms | Internet RTT ms | Internet Loss % | DNS System ms | HTTP TTFB ms | TCP Retrans % | AI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| NORMAL-01 | 21 | 5.633 | 2.794 | 0 | 60 | 330.416 | 0 | 완료 |
| NORMAL-02 | 22 | 2.512 | 2.682 | 0 | 1 | 298.385 | 0 | 완료 |
| NORMAL-03 | 23 | 3.776 | 3.484 | 0 | 64 | 197.422 | 0 | 완료 |
| NORMAL-04 | 24 | 2.491 | 2.463 | 0 | 1 | 286.371 | 0 | 완료 |
| NORMAL-05 | 25 | 2.528 | 2.712 | 0 | 1 | 201.247 | 0 | 완료 |

5건 모두 Server Upload와 AI 확인 성공. Internet RTT 평균은 코드 계산으로 2.827 ms, Packet Loss는 모두 0%. 종료 후 qdisc `noqueue` 확인. 실제 결과는 `data/experiments/final_four_conditions_2026-09-28.json`에도 순차 저장 중이다.

### 19.5 HIGH_LATENCY 실험

`NORMAL` 종료 후 qdisc reset으로 `noqueue`를 확인하고 `tc qdisc replace dev wlp1s0 root netem delay 200ms`를 적용했다. `tc qdisc show`에서 `netem delay 200ms` 확인. 기존 `fault_test.sh`는 한 건 후 자동 reset하므로 5건 연속 조건 유지에는 직접 `tc` 적용을 사용했다. 각 건 Server 저장·AI 완료 확인 후 다음 건을 실행했다.

| Label | Server ID | Gateway RTT ms | Internet RTT ms | Internet Loss % | DNS System ms | HTTP TTFB ms | TCP Retrans % | AI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| LATENCY-01 | 26 | 202.9 | 202.9 | 0 | 0 | 809.733 | 0 | 완료 |
| LATENCY-02 | 27 | 202.9 | 203.5 | 0 | 0 | 734.644 | 0 | 완료 |
| LATENCY-03 | 28 | 203.0 | 203.5 | 0 | 263 | 1066.528 | 0 | 완료 |
| LATENCY-04 | 29 | 203.4 | 203.0 | 0 | 0 | 804.694 | 0 | 완료 |
| LATENCY-05 | 30 | 202.7 | 202.7 | 0 | 0 | 806.165 | 0 | 완료 |

5건 모두 Server Upload·AI 확인 성공. Internet RTT 평균 203.120 ms (코드 계산). 일부 DNS 0 ms는 캐시 응답의 실제 `dig` 측정값이며 보정하지 않았다. 마지막 측정 후 netem 제거, qdisc `noqueue` 확인.

### 19.6 PACKET_LOSS 실험

LATENCY 종료 후 `noqueue`를 확인하고 `tc qdisc replace dev wlp1s0 root netem loss 10%`를 적용했다. qdisc에서 `netem loss 10%`를 확인했다. 각 건 Server 저장·AI 완료 확인 후 다음 건을 실행했다.

| Label | Server ID | Gateway RTT ms | Internet RTT ms | Internet Loss % | DNS System ms | HTTP TTFB ms | TCP Retrans % | AI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| LOSS-01 | 31 | 2.865 | 3.192 | 10 | 0 | 690.465 | 8.333 | 완료 |
| LOSS-02 | 32 | 3.422 | 3.203 | 20 | 0 | 204.828 | 0 | 완료 |
| LOSS-03 | 33 | 2.654 | 3.361 | 10 | null | 2280.194 | 3.333 | 완료 |
| LOSS-04 | 34 | 2.698 | 6.941 | 10 | 60 | 363.305 | 6.667 | 완료 |
| LOSS-05 | 35 | 1.989 | 3.715 | 0 | 1 | 260.206 | 3.125 | 완료 |

5건 모두 Server Upload·AI 확인 성공. 관측 Internet Loss 평균은 코드 계산으로 10.0%. 10회 Ping 개별 표본은 0–20%로 변했다. TCP 재전송은 5건 중 4건에서 관측됐고 1건에서는 0건이었다. LOSS-03 DNS System `null`을 그대로 보존했다. 종료 후 netem 제거, qdisc `noqueue` 확인.

### 19.7 MIXED 실험

LOSS 종료 후 `noqueue`를 확인하고 `tc qdisc replace dev wlp1s0 root netem delay 100ms loss 5%`를 적용했다. qdisc에서 두 조건을 동시에 확인했다. 각 건 Server 저장·AI 완료 확인 후 다음 건을 실행했다.

| Label | Server ID | Gateway RTT ms | Internet RTT ms | Internet Loss % | DNS System ms | HTTP TTFB ms | TCP Retrans % | AI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| MIXED-01 | 36 | 105.778 | 104.556 | 10 | 0 | 559.636 | 0 | 완료 |
| MIXED-02 | 37 | 103.556 | 102.800 | 0 | 164 | 984.275 | 3.571 | 완료 |
| MIXED-03 | 38 | 102.889 | 103.200 | 0 | 1 | 511.540 | 0 | 완료 |
| MIXED-04 | 39 | 103.000 | 104.125 | 20 | 0 | 1069.635 | 2.703 | 완료 |
| MIXED-05 | 40 | 103.000 | 104.000 | 10 | 0 | 504.033 | 0 | 완료 |

5건 모두 Server Upload·AI 확인 성공. Internet RTT 평균 103.736 ms, 관측 Packet Loss 평균 8.0% (모두 코드 계산). 개별 10회 Ping 결과의 0% 및 20%도 그대로 보존했다. 마지막 측정 직후 netem 제거, qdisc `noqueue` 확인.

### 19.8 전체 Measurement 표

총 20건 모두 순차 수행, Server 저장 및 AI `available=true` 확인. 로컬 타임스탬프(UTC), Gateway Loss, DNS Google/Cloudflare, traceroute hop, HTTP Total, TCP 패킷/재전송 수, 각 Collector Status 및 Upload 결과는 [실험 원본 요약](data/experiments/final_four_conditions_2026-09-28.json)에 건별로 보존했다. 아래 DNS는 System DNS(ms), HTTP는 TTFB(ms), TCP는 재전송 비율(%). 모든 행의 Collector는 `dns:partial` (Cloudflare 응답 없음) 및 `iperf3:skipped` (Host 미설정), 나머지는 `ok`였다. `null`은 실제 미측정값이다.

| Label | Server ID | Gateway RTT | Internet RTT | Internet Loss | DNS | HTTP TTFB | TCP Retrans % | Collector |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| NORMAL-01 | 21 | 5.633 | 2.794 | 0 | 60 | 330.416 | 0 | DNS partial |
| NORMAL-02 | 22 | 2.512 | 2.682 | 0 | 1 | 298.385 | 0 | DNS partial |
| NORMAL-03 | 23 | 3.776 | 3.484 | 0 | 64 | 197.422 | 0 | DNS partial |
| NORMAL-04 | 24 | 2.491 | 2.463 | 0 | 1 | 286.371 | 0 | DNS partial |
| NORMAL-05 | 25 | 2.528 | 2.712 | 0 | 1 | 201.247 | 0 | DNS partial |
| LATENCY-01 | 26 | 202.900 | 202.900 | 0 | 0 | 809.733 | 0 | DNS partial |
| LATENCY-02 | 27 | 202.900 | 203.500 | 0 | 0 | 734.644 | 0 | DNS partial |
| LATENCY-03 | 28 | 203.000 | 203.500 | 0 | 263 | 1066.528 | 0 | DNS partial |
| LATENCY-04 | 29 | 203.400 | 203.000 | 0 | 0 | 804.694 | 0 | DNS partial |
| LATENCY-05 | 30 | 202.700 | 202.700 | 0 | 0 | 806.165 | 0 | DNS partial |
| LOSS-01 | 31 | 2.865 | 3.192 | 10 | 0 | 690.465 | 8.333 | DNS partial |
| LOSS-02 | 32 | 3.422 | 3.203 | 20 | 0 | 204.828 | 0 | DNS partial |
| LOSS-03 | 33 | 2.654 | 3.361 | 10 | null | 2280.194 | 3.333 | DNS partial |
| LOSS-04 | 34 | 2.698 | 6.941 | 10 | 60 | 363.305 | 6.667 | DNS partial |
| LOSS-05 | 35 | 1.989 | 3.715 | 0 | 1 | 260.206 | 3.125 | DNS partial |
| MIXED-01 | 36 | 105.778 | 104.556 | 10 | 0 | 559.636 | 0 | DNS partial |
| MIXED-02 | 37 | 103.556 | 102.800 | 0 | 164 | 984.275 | 3.571 | DNS partial |
| MIXED-03 | 38 | 102.889 | 103.200 | 0 | 1 | 511.540 | 0 | DNS partial |
| MIXED-04 | 39 | 103.000 | 104.125 | 20 | 0 | 1069.635 | 2.703 | DNS partial |
| MIXED-05 | 40 | 103.000 | 104.000 | 10 | 0 | 504.033 | 0 | DNS partial |

Label → Server ID 매핑: NORMAL-01~05 → 21~25, LATENCY-01~05 → 26~30, LOSS-01~05 → 31~35, MIXED-01~05 → 36~40. 20개 ID는 모두 고유하며 해당 Agent에 속한다.

### 19.9 Condition별 평균 및 표준편차

Python `statistics.mean`과 `statistics.stdev`로 실험 원본 JSON에서 직접 계산했다. 표준편차는 표본 표준편차(n−1), 단위는 RTT/DNS/TTFB ms 및 Loss/TCP Retrans %. `null`은 추정값으로 대체하지 않고 해당 지표에서만 제외했다. DNS는 System DNS 응답시간이다.

| Condition | Gateway RTT 평균±SD | Internet RTT 평균±SD | Internet Loss 평균±SD | DNS 평균±SD | HTTP TTFB 평균±SD | TCP Retrans 평균±SD |
|---|---:|---:|---:|---:|---:|---:|
| NORMAL | 3.388±1.370 | 2.827±0.387 | 0.000±0.000 | 25.400±33.441 | 262.768±60.118 | 0.000±0.000 |
| LATENCY | 202.980±0.259 | 203.120±0.363 | 0.000±0.000 | 52.600±117.617 | 844.353±128.089 | 0.000±0.000 |
| LOSS | 2.726±0.513 | 4.082±1.612 | 10.000±7.071 | 15.250±29.837 (n=4) | 759.800±870.517 | 4.292±3.266 |
| MIXED | 103.645±1.221 | 103.736±0.717 | 8.000±8.367 | 33.000±73.233 | 725.824±277.367 | 1.255±1.745 |

다른 모든 통계는 조건별 n=5. System DNS가 `null`인 LOSS-03만 DNS 평균에서 제외했다. 추가로 HTTP Total 평균은 NORMAL 263.778, LATENCY 845.753, LOSS 761.874, MIXED 726.330 ms. TCP 재전송 건수 평균은 각각 0, 0, 1.4, 0.4건이다. `dig`의 0 ms는 캐시 응답 측정값을 그대로 반영했다.

### 19.10 실패 및 재시도 기록

실험 Measurement 실패 0건, 재시도 0건, Server 중복 ID 0건. 20건 모두 서비스 종료 코드 0, Server 저장, 로컬 Queue 0, Rule Diagnosis 및 AI `available=true`를 확인했다. DNS Collector는 전 건 `partial`: Cloudflare 직접 질의가 모두 실패해 `null`, System과 Google은 대부분 성공했다. LOSS-03에서 System과 Google도 `null`이었지만 나머지 측정과 Server/AI 처리가 성공해 유효 데이터로 보존했다. iperf3는 Host 미설정으로 전 건 `skipped`이며 오류가 아니다.

### 19.11 netem 최종 복구

MIXED-05 즉시 `tc qdisc del dev wlp1s0 root`로 netem을 제거했고, 추가로 `fault_test.sh reset wlp1s0 --yes`를 실행해 잔여 netem이 없음을 확인했다. 최종 `tc qdisc show dev wlp1s0`: `qdisc noqueue 0: root`. 실험 종료 후 1.1.1.1 Ping 3/3 성공, 평균 2.385 ms, 손실 0%; `https://example.com` HTTP 200, 총 0.312초. Pending Queue 0, timer `disabled/inactive`.

종료 후 `timedatectl`: `System clock synchronized: yes`, NTP active. `chronyc tracking`: `Leap status: Normal`, System time 약 0.000464초 slow. `chronyc sources -v`: `^* ntp-nts-1.ps6.canonical.com` 선택, Reach 377. chrony 설정은 처음부터 끝까지 변경하지 않았다.

### 19.12 Agent 측 관찰 결과

NORMAL 대비 200ms 지연 조건의 Internet RTT는 2.827→203.120 ms, HTTP TTFB는 262.768→844.353 ms로 증가했다. 10% 손실 조건의 관측 Internet Loss 평균은 10.0%, TCP 재전송 비율 평균은 4.292%였으나 LOSS-02는 실제 재전송 0건이었다. MIXED 조건은 Internet RTT 평균 103.736 ms, 손실 평균 8.0%, TTFB 평균 725.824 ms였다. 10회 Ping 표본과 짧은 TCP 캡처의 한계를 고려해 각 건의 0%/20% 손실과 0건 재전송도 보존했다.

Server Rule Engine은 NORMAL 5건을 `normal`, LATENCY 5건을 `warning`, LOSS 4건을 `warning`·1건(LOSS-05)을 `normal`, MIXED 5건을 `warning`으로 반환했다. 모든 건에서 AI Diagnosis `available=true`가 확인된 뒤 다음 측정을 수행했다. Cloudflare DNS는 전 조건에서 timeout/null이므로 이 지표로 조건 간 속도 차이를 판단하지 않는다.

발표 대표 자료 (모두 실측):

| 조건 | 대표 ID | Internet RTT / Loss | HTTP TTFB / Total | TCP 패킷 / 재전송 | Server Rule |
|---|---:|---:|---:|---:|---|
| NORMAL-02 | 22 | 2.682 ms / 0% | 298.385 / 298.537 ms | 27 / 0 | normal |
| LATENCY-01 | 26 | 202.900 ms / 0% | 809.733 / 810.284 ms | 29 / 0 | warning |
| LOSS-01 | 31 | 3.192 ms / 10% | 690.465 / 692.331 ms | 36 / 3 | warning |
| MIXED-01 | 36 | 104.556 ms / 10% | 559.636 / 561.226 ms | 27 / 0 | warning |

PPT 캡처 추천: `timedatectl status`/`chronyc tracking`/선택 소스, `systemctl status netdoctor-agent.timer`, 기본 경로와 `wlp1s0`, 네 조건의 `tc qdisc show dev wlp1s0`, 대표 Server Measurement/Diagnosis ID 22·26·31·36, 위 통계 표, 최종 `qdisc noqueue`와 Ping/HTTP 복구. netem 적용 명령은 `tc qdisc replace dev wlp1s0 root netem delay 200ms`, `... netem loss 10%`, `... netem delay 100ms loss 5%`; reset은 `tc qdisc del dev wlp1s0 root` 및 별도 `fault_test.sh reset`으로 수행했다.

실험용 일회성 실행/조회 코드는 제거했다. Agent 기능·API Schema·Timer 설정은 변경하지 않았고, 재현 가능한 수치 데이터 JSON과 이 보고서만 남겼다. Server GET 재확인에서 해당 Agent의 Measurement 총 31건(기존 11건 + 본 실험 20건)이 조회됐다. 보고서의 20개 행을 결과 JSON과 코드로 대조해 모두 일치함을 확인했다.

## 20. Health Score v1.1 실제 신규 Measurement 검증

### 20.1 실행 환경 및 사전 확인 (2026-10-04 KST)

- 기존 Agent ID와 `wlp1s0` 기본 경로를 확인했다. qdisc는 `noqueue`로 netem 지연/손실 없음. `netdoctor-agent.timer`는 `disabled/inactive`, 서비스도 inactive, pending 0건이다.
- Backend `/health` 및 Dashboard 루트는 HTTP 200. root 전용 환경파일의 URL/키 존재를 값 노출 없이 확인했고 인증된 Measurement 목록 조회는 HTTP 200, 기존 31건(ID 10–40)이었다.
- 시작 시 `System clock synchronized: no`. chrony의 마지막 동기화는 2026-10-01 08:07:15 UTC, 선택 가능한 소스가 없었다. 과거 `Leap status: Normal`만으로 현재 동기화가 정상이라고 판정하지 않았다. 기존 NTS 소스의 재시도(`burst`, `refresh`, `rekey`)와 chrony 서비스 재시작으로 복구되지 않았으며, 재시작 후 `Leap status: Not synchronised`를 확인했다. chrony 설정파일은 변경하지 않았다.
- TCP Collector는 기본 5초 창에서 진단 URL GET 1회만 실행한다. 일회성 20초 캡처와 동일 진단 대상에 제한된 순차 요청을 추가하는 방안을 검토했다. 원본 Agent 코드 및 설정, Health Score 정책은 변경하지 않는다.
- 신규 Measurement는 시간 동기화 조건 충족 후 1회만 실행한다. 기존 ID 21–40 및 원본 실험 JSON은 수정하지 않는다.

### 20.2 시간 동기화 장애 및 실행 보류

- Ubuntu 기본 NTS 소스들의 NTS-KE timeout과 `no selectable sources`를 chrony 로그에서 확인했다. TCP 4460/TLS 연결 및 인증서 검증은 성공했지만 NTS 키 교환 응답은 timeout이었다. Cloudflare와 Netnod NTS도 읽기 전용 점검에서 동기화되지 않았다.
- `chronyd -Q`(시계 보정 비활성화)로 기존 Ubuntu 서버의 일반 NTP 응답은 확인했다. 관측 offset은 약 +0.102초였으나 시계를 변경하지 않았다. 실제 방화벽·중간장비·원격 서버 중 어느 지점에서 NTS 응답이 차단되는지는 확정하지 못했다.
- 인증된 시간 동기화에서 일반 NTP로 전환하는 것은 인증 정책 변경이므로 사용자에게 임시 사용 여부를 질문했다. 답변을 기다리는 동안 일반 NTP fallback이나 수동 시각 변경을 실행하지 않았다.
- 최종 확인 2026-10-04 10:32:59 KST: `NTPSynchronized=no`. 사용자가 지정한 측정 시작 조건에 미달하므로 신규 Measurement를 생성하거나 업로드하지 않았다. 이는 Health Score 구현 실패 판정이 아니라 검증 사전 조건 미충족이다.

### 20.3 TCP 표본 확대 검토

- 기존 `tcp.collect`는 기본 5초(내부 제한 1–30초) 캡처 중 HTTP GET을 1회 발생시킨다. 시간만 늘려도 표본이 100패킷 이상으로 증가한다고 보장할 수 없다.
- 재개 시 후보: 일회성 20초 캡처 동안 기존 `https://example.com`의 동일 IPv4/포트에 추가 GET 4회를 간격을 두고 순차 실행한다. 응답은 `/dev/null`로 보내고 요청마다 시간·크기 제한을 둔다. 표본 수에 맞춰 반복 측정하거나 결과를 보정하지 않는다.
- 이번에는 측정을 보류했으므로 추가 트래픽, 설정 조정, 캡처를 실행하지 않았다. captured_packets, TCP score/sample_size/quality/low_sample은 모두 신규 데이터 미확인이다.
- 기존 Collector의 대상 제한 BPF와 dumpcap→파이프→TShark 필드 추출을 검토했다. Raw packet이나 HTTP 본문을 디스크에 저장하는 기능은 추가하지 않았다.

### 20.4 신규 Measurement 및 Health Score 상태

| 검증 항목 | 이번 결과 |
|---|---|
| 신규 Measurement ID / timestamp | 미생성 |
| Gateway / Internet RTT·Loss, DNS, Traceroute, HTTP | 신규 측정 미실행 |
| TCP packets / retransmissions / Collector Status | 신규 측정 미실행 |
| 신규 Upload HTTP status | 요청 미전송 |
| 신규 Rule / AI available | 미검증 |
| v1 자동 저장 / v1.1 자동 저장 / 두 버전 공존 | 신규 Measurement가 없어 미검증 |
| Overall / Base Status / Final Status / Data Quality | 신규 결과 없음 |
| Local / Internet / DNS / TCP / HTTP score | 신규 결과 없음 |
| Coverage / Deductions / Guard Trigger | 신규 결과 없음 |
| Health Score 중복 row | 신규 데이터 미생성, DB row 중복 여부 직접 확인 불가 |

기존 ID 40의 v1과 v1.1 Health Score 조회는 각각 HTTP 200이었다. 이 사실을 신규 Measurement의 자동 저장 성공 근거로 사용하지 않는다. 수동 Backfill은 실행하지 않았고 점수 정책·API Schema도 수정하지 않았다.

### 20.5 기존 데이터 보존 및 Regression 점검

- 인증된 Measurement 목록과 Agent History API 모두 HTTP 200, 각 31건(ID 10–40). 신규 추가 0건, pending 0건.
- 기존 ID 40 진단 API HTTP 200, Rule 응답 존재, AI `available=true`. 이는 기존 처리 결과의 조회 확인이며 이번에 Ollama를 새로 호출한 것은 아니다.
- Dashboard 루트 HTML 및 참조 JS/CSS 모두 HTTP 200. 브라우저 화면의 실제 렌더링/상호작용은 확인하지 않았다.
- ID 21–40의 API 반환값을 정렬 JSON으로 직렬화한 SHA-256을 사전·사후 비교해 20건 모두 동일함을 확인했다. 원본 실험 JSON, Agent Python 파일, config.yaml 총 20개 파일의 SHA-256도 동일했다.
- 기존 4종 실험 JSON SHA-256: `467764a4dde0e0c55f7213457740fa12ee7edb7e48f234d34c36149a18b65251`.
- 비교 기준: `data/validation/health_score_v11_2026-10-04_baseline.json`; 최종 사전 점검 결과: `data/validation/health_score_v11_2026-10-04_preflight.json`. 인증키는 포함하지 않았다.
- 최종 qdisc `noqueue`, timer `disabled/inactive`. 장애 조건을 적용하지 않았다.

### 20.6 최초 보류 판정 및 재개 조건 (2026-10-04)

**WARNING — 시간 동기화 사전 조건 미충족으로 신규 실측 검증 보류.** 신규 1건의 Upload→Rule→AI→Health Score v1.1 자동 생성 성공/실패는 아직 판정할 수 없다.

NTS 동기화를 복구하거나 사용자가 승인한 임시 일반 NTP로 `System clock synchronized: yes`와 `Leap status: Normal`을 확인한 뒤, 기존 경로로 Measurement를 1회만 생성하고 이 절을 실제 결과로 갱신해야 한다. 기존 실험 데이터와 Health Score 정책은 변경하지 않는다.

### 20.7 실제 검증 재개 및 최종 결과 (2026-10-08 KST)

**신규 ID 41의 Agent 측정→Server 저장→Rule→AI→Health Score v1.1 자동 저장은 PASS. 전체 판정은 WARNING:** 신규 v1 점수는 저장되지 않았고, 검증 종료 후 원래 NTS 설정으로 복구하자 시간 동기화 장애가 다시 남았다. 기존 실험 데이터나 점수 정책은 수정하지 않았다.

#### 20.7.1 실행 환경과 시간 동기화

- 사용자 승인 후 임시 일반 NTP로 재개했다. 실행 전 `wlp1s0` 기본 경로, qdisc `noqueue`, pending 0건, timer `disabled/inactive`, 서비스 inactive, Backend `/health` 및 Dashboard HTTP 200을 확인했다.
- 기존 chrony 소스의 주소/ID와 선택 옵션, 설정파일 SHA-256을 `health_score_v11_2026-10-08_time_snapshot.json`에 보존했다. 기존 NTS 소스 10개에 런타임 `chronyc selectopts <source> +noselect`를 적용하고, 읽기 전용 응답 확인을 마친 `216.239.35.8`(Google NTP)을 `chronyc add server 216.239.35.8 iburst`로 일시 추가했다. `/etc/chrony` 설정파일은 변경하지 않았다.
- `chronyc waitsync 12 0.01 0 5` 이후 `System clock synchronized: yes`, `Leap status: Normal`, 선택 소스 `^* 216.239.35.8`을 확인했다. 신규 측정부터 업로드/검증 완료까지 동기화 상태가 유지됐다.
- root 전용 `/etc/netdoctor-agent.env`를 읽은 뒤 일반 Agent 사용자로 권한을 낮춰 기존 `main.registration`, `main.diagnose`, `main.queue` 경로를 사용했다. 캡처에는 기존 서비스와 동일한 `wireshark` 보조 그룹을 프로세스에만 부여했다. 사용자 그룹 구성이나 dumpcap capability는 변경하지 않았다.

#### 20.7.2 신규 Measurement 실제 값

- Agent ID: `549dc09b-4438-4e02-ad3b-2e70c4110b95`; hostname `IKEAWOLF-SERVER-C`; interface `wlp1s0`.
- Measurement timestamp: `2026-10-08T08:36:13.083736+00:00` = **2026-10-08 17:36:13.083736 KST**.
- Server Measurement ID: **41**, 이번 실행의 신규 데이터는 이 1건뿐이다.

| 항목 | 실측값 |
|---|---|
| Gateway RTT min / avg / max | 1.650 / 2.482 / 3.870 ms |
| Gateway Loss / jitter | 0% / 1.162 ms |
| Internet RTT min / avg / max | 1.830 / 2.832 / 3.710 ms |
| Internet Loss / jitter | 0% / 0.334 ms |
| DNS System / Google / Cloudflare | 66 / 61 / null ms |
| Traceroute | 12개 hop probe, 1개 응답·11개 timeout, latency jump 없음 |
| HTTP DNS / connect / TLS | 65.231 / 125.545 / 67.720 ms |
| HTTP TTFB / total / status | 256.508 / 257.280 ms / 200 |
| TCP captured packets | 136 |
| TCP retransmissions / retransmission percentage | 0건 / 0% |
| TCP duplicate ACK / RST / zero window | 0 / 0 / 0 |

Traceroute의 12는 실제 목적지까지 확인된 경로 길이가 아니라 설정된 최대 hop까지의 탐색 기록이다. 응답하지 않는 router를 곧바로 장애라고 판정하지 않았다.

Collector: interface, gateway_ping, internet_ping, traceroute, http, tshark는 `ok`; dns는 Cloudflare 질의 실패로 `partial`; iperf3는 Host 미설정으로 `skipped`. null을 숫자로 보정하거나 부분 실패 데이터를 제외하지 않았다.

#### 20.7.3 TCP 표본 확대와 개인정보

- Agent 코드나 config.yaml 수정 없이 이번 프로세스의 `tshark_duration_seconds`만 5→20초로 설정했다.
- 기존 dumpcap 프로세스의 BPF를 확인한 뒤 같은 진단 URL `https://example.com`의 동일 IPv4/443에 GET 4회를 순차 추가했다. Collector의 기본 GET을 포함하면 총 5회다. 추가 요청 간 약 1초 간격, 각 요청 connect timeout 2초/max time 3초, 최대 파일 64 KiB, rate 32 KiB/s 제한을 적용했다. 추가 4회 모두 HTTP 200/exit 0이었다.
- BPF는 단일 진단 대상 TCP/443로 제한했다. 응답 본문은 `/dev/null`로 보내고 dumpcap→파이프→TShark 필드 추출만 사용했다. Packet Payload, Cookie, 로그인 정보, HTTP Body, 방문 목록을 저장하거나 전송하지 않았다.
- 실제 수집량 **136 packets**로 목표 100 이상을 달성했다. 재전송은 실제 0건이며 값을 수정하지 않았다. 측정 JSON의 민감 필드 검사 결과 문제 0건.
- 기존 ID 40의 v1.1은 TCP sample_size 39, quality `low_sample`, low_sample=true였고, 신규 ID 41은 sample_size 136, quality `complete`, low_sample=false다. 이번에는 Overall도 `low_confidence`가 아니라 `partial`이며 남은 제한은 DNS 결측이다. 이는 표본 신뢰도 비교이며 서로 다른 실험 조건의 성능 효과를 단정하는 비교는 아니다.

#### 20.7.4 Upload, Rule, AI 및 자동 저장 증거

- 등록 HTTP **200**. Measurement POST는 `2026-10-08T08:36:52.718298+00:00` 시작, `08:37:40.599617+00:00` 종료, HTTP **200**, 소요 약 **47.881초**. timeout/재전송 없이 1회 요청했다.
- **첫 POST 응답 자체에** `measurement_id=41`, `score_version=health-score-v1.1`, `created_at=2026-10-08T08:36:52.803003Z`의 점수가 포함됐다. 별도 Health Score GET 전에 이미 생성됐으므로 수동 Backfill에 의존하지 않는 자동 저장을 확인했다.
- Rule Diagnosis: severity `normal`, findings와 triggered_rules는 빈 배열.
- AI Diagnosis: `available=true`, 모델 `qwen3.5:4b-q4_K_M`. 새 측정은 추가로 실행하지 않았다.
- Measurement, Diagnosis, v1.1 Health Score, History GET 모두 HTTP **200**. 같은 v1.1 점수 재조회에서도 created_at이 동일했다.

| v1.1 확인 항목 | 실제 결과 |
|---|---|
| score_version | health-score-v1.1 |
| Overall Score | 100 |
| Base Status / Final Status | normal / normal |
| Data Quality | partial |
| Overall Coverage / included_weight | 0.95 / 1.0 |
| Guard Trigger / Guard Reason | [] / null |
| Deductions / top_causes | 모든 Category 빈 배열 / 빈 배열 |

| Category | Score | Coverage | Quality | sample_size | low_sample |
|---|---:|---:|---|---:|---|
| Local | 100 | 1.0 | complete | null | false |
| Internet | 100 | 1.0 | complete | null | false |
| DNS | 100 | 0.6667 | partial | null | false |
| TCP | 100 | 1.0 | complete | 136 | false |
| HTTP | 100 | 1.0 | complete | null | false |

Cloudflare DNS 결측은 Coverage와 Data Quality에 반영됐다. 각 Category 점수는 Server 반환값 그대로 기록했다.

#### 20.7.5 v1/v1.1 공존 및 Queue 처리

- 신규 ID 41에 `score_version=health-score-v1`로 GET 요청하면 HTTP **404**, `health score not stored for the requested version`이다. v1 지정 History에서도 ID 41의 health_score는 null이었다. **이번 신규 데이터에는 v1 자동 저장/두 버전 공존이 확인되지 않았다.** 기존 ID 40에는 두 버전이 남아 있다. Server 정책 변경이나 Backfill은 실행하지 않았다.
- 새 Measurement의 Agent ID·timestamp에 일치하는 Server 행은 정확히 1개이며, 전체 목록은 31→32건이다. v1.1 반복 조회 결과도 동일했다. API에서 중복 Measurement는 없었으나 Agent 측 API 조회만 수행했으므로 PostgreSQL 점수 테이블의 중복 row/unique 제약은 직접 검사하지 않았다.
- 첫 로컬/Server 비교는 `metrics.dns.query_success` 차이로 불일치했다. Server OpenAPI의 `DNSMetrics`에는 이 보조 필드가 없으며, Server가 이를 제외하는 기존 계약임을 확인했다. **계약에 있는 모든 metrics, network, target_profile, collector_status, ID/timestamp가 일치**함을 확인한 뒤 성공 Queue item만 제거했다. 보조 필드는 원본 증거 JSON에 보존했다.
- 최종 pending **0건**, 추가 POST **0회**. Agent JSON이나 Server Schema를 변경하지 않았다.

#### 20.7.6 Regression, 복구 및 증거 파일

- 사전/사후 ID 21–40의 API 반환값 SHA-256이 모두 동일했다. 원본 4종 실험 JSON, Agent Python 파일, config.yaml의 해시도 동일했다.
- Agent 업로드와 인증 API, 신규 Rule/AI, History에 ID 41 표시를 확인했다. Dashboard 루트 HTTP 200을 확인했으며 브라우저의 실제 렌더링/상호작용은 이번 환경에서 확인하지 않았다.
- 검증 종료 후 `chronyc delete 216.239.35.8` 및 `systemctl restart chrony`로 임시 일반 NTP와 런타임 noselect 변경을 제거했다. 기존 `/etc/chrony` 설정파일 3개 해시는 사전 값과 동일하다.
- 원래 NTS 환경으로 복구 후 `NTPSynchronized=no`, `Leap status: Not synchronised`다. 측정/업로드 중 동기화 성공과 이후 NTS 장애를 구분한다. **NTS 영구 복구는 남은 운영 문제**다.
- 최종 qdisc는 `noqueue`, timer `disabled/inactive`, 서비스 inactive다. Agent 설정·Health Score 정책·자동 타이머를 변경하지 않았다.
- 증거: `data/validation/health_score_v11_2026-10-08_time_snapshot.json`, `..._baseline.json`, `..._result.json`, `..._queue_reconciliation.json`, `..._final_checks.json`. result JSON에는 실제 Agent 요청, POST 응답, Rule/AI, 두 버전 조회 및 재조회 결과를 보존했다. 최종 점검에서 임시 소스 제거·선택 옵션 복원·설정파일 해시 일치·pending 0·기존 ID 보존을 확인했다. 증거 파일 권한은 600이며, 보고서/증거에 인증키 값이 없는지도 검사했다.

**최종: v1.1 자동 처리 경로 PASS / 전체 WARNING (신규 v1 미저장, 원래 NTS 동기화 장애 및 브라우저 렌더링 직접 확인 미실시).** Health Score 정책 변경이나 기존 실험 수정 없이 신규 정상 실측 1건으로 핵심 목표를 검증했다.

## 21. TCP/UDP iperf3 Collector 개선 및 실제 연동 검증 (2026-10-09)

### 21.1 Git 및 사전 점검

- 브랜치 `feature/iperf3-safe-integration`. 복구 지점 `093a03d`, checkpoint branch `checkpoint/pre-iperf3-integration-20261009`. 기본 개선 commit `276f424`, TCP reporting sender flag 수정 commit `8b60aff`. push/merge 미실행.
- Agent iperf3 `/usr/bin/iperf3` 3.20 (패키지 3.20-2). SERVER-B TCP 5201/8000/3001 연결 성공, Backend `/health` HTTP 200.
- 기존 root 전용 환경파일은 URL/Key 설정 존재 및 예상 Server URL 일치만 Boolean으로 검사했다. 인증키 값은 출력/저장하지 않았고 파일 권한 root:root 600을 유지했다.
- default route `wlp1s0`, qdisc `noqueue`, timer disabled/inactive, pending 0건.
- 최초 시간 사전 조건은 미충족이었다. 사용자 승인 후 임시 일반 NTP `216.239.35.8` 및 NTS source의 런타임 noselect로 `NTPSynchronized=yes`, `Leap status: Normal`, 선택 소스를 확인한 뒤 재개했다. 기존 NTS의 미해결 pool ID에도 require가 적용되어 `selectdata -a`로 확인 후 런타임 noselect가 필요했다. 설정 파일/인증 정책을 영구 변경하지 않았다.

### 21.2 구현 및 Schema 보존

- TCP/UDP를 순차 실행·즉시 파싱하며 독립 결과 객체로 실패를 격리한다. 한쪽 실패 시 성공한 다른 쪽 결과를 보존하고 overall `partial`, 양쪽 실패는 `error`다.
- subprocess TimeoutExpired, 파일 미설치, nonzero 종료, JSON 오류/내부 error, 필수 Receiver 누락을 처리한다. null을 임의의 0으로 바꾸지 않는다.
- TCP/UDP 모두 `end.sum_received`의 receiver Mbps를 저장한다. UDP legacy sum/Sender fallback은 없다. UDP jitter/loss 누락은 null/partial로 보존한다.
- TCP의 sum_received.sender가 forward Client에서도 true인 3.20 원본 의미를 반영했다. Sender/Receiver는 flag가 아닌 summary 키로 구분하며, 이 경우의 regression test와 실제 Client 측정 성공을 확인했다.
- Sender/Receiver, retransmission, duration, packet counters는 내부 결과에만 유지한다. Server로는 기존 Schema 1.0 throughput 네 필드만 전송한다. API/Rule/Health Score 정책 변경 없음.
- 기본 profile은 host null / enabled false다. 별도 `config.iperf-smoke.yaml`도 enabled false이고 `--with-throughput`으로 일회성 opt-in 한다. TCP 최대 5 Mbps, UDP 최대 2 Mbps, 각 기본 3초/최대 5초, 1 stream, connect 2초/process 기본 15초를 적용한다.
- literal IPv4 allowlist/port/duration/finite bitrate/bool 설정을 검증한다. Raw packet, Cookie, 사용자 browsing 기록 또는 원시 stdout/stderr를 저장/업로드하지 않는다.

### 21.3 테스트 및 실제 결과

- 기존 13개 + 신규 37개 = **50/50 PASS**, `git diff --check` 통과. 자동 테스트는 fixture/mock이며 아래는 실제 허가된 SERVER-B 측정 결과다.
- 단독 Smoke TCP → UDP 각 3초 1회 성공 후 전체 진단을 정확히 1회 실행했다. 무제한 시험/성능 시험 재시도/동시 실행은 없었다. 모든 iperf 종료 코드는 0이고 status ok다.

| 실행 | TCP Target / Sender / Receiver Mbps | TCP Retransmits | UDP Target / Receiver Mbps | UDP Jitter ms | UDP Lost / Receiver packets / Sender packets | UDP Loss |
|---|---|---:|---|---:|---|---:|
| 단독 Smoke | 5 / 5.239 / 5.235 | 0 | 2 / 1.999 | 0.206698 | 0 / 518 / 519 | 0% |
| 신규 ID 42 | 5 / 5.240 / 5.236 | 0 | 2 / 2.002 | 0.410180 | 0 / 519 / 519 | 0% |

짧은 capped 결과는 최대 링크 capacity가 아니다. 목표보다 조금 높은 TCP/UDP 실제 값도 그대로 보존했고 reported UDP loss를 counter 차이로 임의 재계산하지 않았다. jitter 원본 precision, 각 measured duration은 증거 JSON에 보존했다.

- 신규 **Measurement ID 42**, timestamp `2026-10-08T16:09:54.300488+00:00` (2026-10-09 01:09:54.300488 KST). Agent ID/hostname/interface/capabilities 등록 HTTP 200.
- 일반 지표: Gateway RTT 2.494 ms/Loss 0%, Internet RTT 2.875 ms/Loss 0%, DNS System 64/Google 61/Cloudflare null ms, traceroute 12 hops, HTTP TTFB 194.935/Total 195.070 ms, TShark 27 packets/재전송 0/duplicate ACK 1. dns만 partial, 나머지 Collector 및 iperf3는 ok.
- Measurement POST **HTTP 200**, 1회, **53.342초**, timeout/재전송 없음. 네 throughput 값은 `5.236`, `2.002`, `0.4101799845633257`, `0.0`이고 Server 조회와 모두 일치했다.
- DNS 보조 query_success만 기존 Server 계약의 제외 필드로 구분했으며 계약 내 전체 metrics/network/target_profile/collector_status가 일치했다. 새 필드 추가/Schema 변경 없음.
- 전체 Agent 행 수 32→33, agent_id+timestamp 일치 행 1건. 사전/사후 기존 ID 21~41 API 반환값 hash가 전부 동일했다. PostgreSQL 직접 접속 없이 POST+GET으로 저장을 검증했다.
- Queue 0→1→0. 증거 보존 및 성공 저장 확인 후 성공 item만 제거했다. 기존 ID 21~41 수정/삭제/Backfill 요청 없음.
- Rule Diagnosis HTTP 200, severity normal, findings/triggered_rules 빈 목록. AI available=true, severity normal, confidence MEDIUM, 모델 qwen3.5:4b-q4_K_M, error null. AI measured_facts에 새 throughput 네 값도 포함됐다.
- 첫 POST 응답에 `health-score-v1.1`, measurement_id=42, created_at `2026-10-08T16:10:24.822004Z`가 포함되어 자동 생성을 확인했다. Overall 100/normal, coverage 0.95, guard 없음, quality low_confidence. 기존 다섯 Category 점수는 모두 100이다.
- TCP quality는 TShark sample_size=27/low_sample=true이며 iperf 수집 성공과 별개다. DNS coverage 0.6667/partial도 유지했다. 현재 Score evidence/weights에 throughput 전용 항목은 없으며 이번 Rule은 해당 finding을 반환하지 않았다. 모든 Rule 정책 소스를 조사했다고 주장하지 않는다.
- History HTTP 200 및 ID 42 포함, Dashboard 루트 HTTP 200. 브라우저 직접 렌더링은 미검증이다. Rule/Score 정책을 변경하지 않았다.
- 상세 기록: [IPERF3_AGENT_INTEGRATION.md](IPERF3_AGENT_INTEGRATION.md).

### 21.4 복구 및 최종 판정

**TCP/UDP Collector·제한된 실측·기존 Schema 저장·Rule/AI/v1.1 API 통합 PASS / 운영 WARNING.** 검증 종료 후 임시 NTP 소스를 삭제하고 chrony를 재시작해 noselect 런타임 변경도 복원했다. 설정 파일 3개의 hash는 원본과 동일하며 현재 원래 NTS 환경에서 다시 Not synchronised다. NTS 영구 복구, DNS 결측 및 TShark 저표본은 남은 이슈다.

종료 점검: 기존 4종 실험 및 ID 41 원본 hash 동일, 기존 REPORT 1~20절 보존, Agent ID 유지, pending 0, timer disabled/inactive, qdisc noqueue, iperf3 프로세스 없음. production host null/enabled false, 인증 환경파일 600 유지. API Key 및 raw payload/cookie/개인정보 필드 미노출을 검사했다. 증거 파일은 `data/validation/iperf3_integration_2026-10-09_{smoke,measurement,server_checks,final_checks}.json` (각 600)에 보존했다.

## 22. TCP/UDP 상세 Measurement 계약 연동 (2026-10-14)

### 22.1 계약 확인 및 구현

전달 계약 `TCP_UDP_API_CONTRACT.md` 전체/참조 Fixture와 배포 OpenAPI 0.2.1을 대조했다. Schema 1.0 유지, `iperf-summary-v1`의 정확한 throughput 27필드와 `target_profile.iperf_port`를 적용했다. TCP/UDP의 원문 metadata와 실제 receiver duration, sender/receiver, retransmits/count를 구분한다. UDP loss 분모는 3.20 단일 stream/omit=0의 sender packets 우선이며 receiver counter를 별도 유지한다. legacy receiver alias는 동일 변수에서 복사하고 불필요한 3자리 반올림을 제거했다. 과거 수치/파일 재계산은 없다.

내부 부분 성공과 서버 계약 상태를 구분하여 timeout/optional/skipped를 정확히 표현한다. 실패 protocol의 실측은 null, 다른 성공 protocol은 보존한다. 기본 disabled와 허가 host/제한 bitrate/순차 실행은 그대로다. 새 Rule/AI/Health Score/자동 실행 정책을 구현하지 않았다.

### 22.2 테스트 및 사전 상태

Feature branch `feature/tcp-udp-detail-contract`, 기준 `3d98b1d`. 기존 50개 테스트 목적을 유지하며 확장 payload/precision assertion을 갱신했고, 신규 계약 테스트 30개를 추가했다. **80/80 PASS**, diff check PASS. 가상 Fixture는 운영 POST에 사용하지 않는다.

시간 synchronized=yes/Leap Normal, timer disabled/inactive, netem noqueue, pending0, Backend200, TCP5201 정상. 기존 ID21~42 22개/로컬 원본107개 hash를 사전 기록했다. API Key는 존재만 확인하고 값은 출력/저장하지 않는다.

### 22.3 실제 검증 진행 상태

실제 신규 **ID43**, timestamp `2026-10-14T13:32:53.729192+00:00`(KST22:32:53.729192). 등록200, production client.upload POST200/60.966755초/1회, timeout·422·재전송 없음. TCP→UDP 각1회, 신규 진단1회만 수행했다. 운영 Fixture/예상값 전송 없음.

| 항목 | TCP | UDP |
|---|---:|---:|
| Target Mbps | 5 | 2 |
| Sender Mbps | 5.241903258692798 | null |
| Receiver Mbps (=legacy alias) | 5.24022844440713 | null |
| Requested / measured duration s | 3 / 3.001518 | 3 / null |
| Streams | 1 | 1 |
| Retransmits | 0 | 해당 없음 |
| Jitter / loss | 해당 없음 | null / null |
| Lost / denominator / receiver counter | 해당 없음 | null / null / null |
| Status / exit | ok / 0 | error / 1 |

UDP는 TCP 직후 KST22:33:21.349855에 연결 실패(`connection_failed`)했다. 실제 Receiver summary가 없으며 값을 0/목표값으로 합성하지 않았다. UDP datagram도 불명확하여 null. 공통 contract/version/direction은 iperf-summary-v1/iperf3.20/agent_to_target, aggregate 및 Collector는 partial, target port5201이다. 성공 TCP는 그대로 보존했다.

### 22.4 Server 저장·진단 및 보호 확인

27개 필드 전체(UDP null 포함), port, Collector 상태가 POST 및 독립 GET에서 원본과 정확히 같다. Diagnosis의 Measurement/History/Dashboard API proxy에서도 동일했다. PostgreSQL 저장값의 API round-trip을 확인했으며 직접 SQL 조회는 미실시다. 기존 DNS query_success 제외는 별도 기존 보조 필드 정책이다.

Rule normal/findings없음, AI available=true/error=null/MEDIUM, v1.1은 최초 POST에 자동 저장되었으며 이후 GET200이다. Score100/normal, Coverage0.95/low_confidence, TShark30 low_sample=true, DNS System58/Google62/Cloudflare null. 신규 성능 Rule이 없어 Score100을 UDP 성공으로 해석하지 않는다. Dashboard root/proxy200, History ID43 포함; 브라우저 DOM 미검증.

기존 ID21~42 22개와 원본107개 파일 hash 전부 동일. 행 수33→34/새 timestamp일치1행, Queue0→1→0. 성공 저장 및 증거 보존 확인 후 해당 성공 Queue item만 제거했다. timer disabled/inactive, netem noqueue, iperf 프로세스없음. 시간 시작/종료yes/Normal, 최종 offset0.000068084s fast/RMS0.000527705s/Reach377. 기본 config/Agent ID/chrony/Server 보호/기존 실험 데이터를 바꾸지 않았다.

### 22.5 결과·남은 문제

**상세 계약 구현/80개 테스트/ID43 partial 저장 및 API 일치 PASS / 전체 WARNING: UDP 실제 성공 실측 미완료.** 재확인 B서버5201/8000/3001 및 health는 정상이나 UDP 당시 서버 listen 공백/restart 여부는 B서버 journal 확인이 필요하다. 신규1건 원칙에 따라 추가 진단·iperf 반복·실패값 덮어쓰기를 하지 않았다. 다음 별도 운영 단계에서 원인 확인 후 UDP 성공 검증을 권장한다. 이번 단계 새 Rule/Health Score/AI prompt/Schema 변경 없음.

구현 commit `9f235a6`. Git 작성자 미설정 문제는 기존 작성자를 commit 인자로 사용해 해결했으며 Git 설정/push/merge는 변경하지 않았다. 계약/Fixture 수신 SHA-256과 종료 SHA-256은 동일하고 송신자 제공 별도 checksum은 없었다. 전송 JSON에 API Key/packet payload/cookie/인증정보/HTTP body/방문기록이 없음을 확인했다.

상세 문서: [TCP_UDP_SCHEMA_INTEGRATION.md](TCP_UDP_SCHEMA_INTEGRATION.md). 비공개 증거: `data/validation/tcp_udp_schema_2026-10-14_{baseline,measurement,server_checks,final_checks}.json`(권한600, commit 제외). 기존 실험 원본/미추적 문서 유지.

## 23. SERVER-C 전체 이관 (2026-11-26)

### 23.1 범위·복구 지점

기존 SERVER-C를 새 Ubuntu 컴퓨터로 완전히 대체하는 사용자 요청으로 진행했다. 원본 컴퓨터는 현재 `.9`이고 새 컴퓨터는 `.4`이며 IP/route/DNS/interface 설정을 변경하지 않았다. 새 SERVER-B는 `.3`이다. 코드·숨김 파일·전체 .git·미커밋 실험 문서·기존 JSON/CSV/data·설정을 모두 복사했다. 원본 프로젝트는 삭제하지 않았다.

프로젝트 경로 `/home/ikeawolf/net-proj-agent/NetDoctor-Agent`, 브랜치 `feature/tcp-udp-detail-contract`, 기준 HEAD `a913303115693d5cced0cbf8047920a4a2937eef`, Stable ID `549dc09b-4438-4e02-ad3b-2e70c4110b95`를 유지한다. 기존 측정 원본을 재전송/수정하지 않았다.

수정 전 전체 복사 **1,220개 regular file SHA-256 / 5개 symlink target 모두 일치**. 원본 압축 백업 SHA-256 `92f1731dde2eb252f9162e3798563cc31d11ee93f86243a518bc7af9304a5936`도 양쪽에서 같았다.

- 원본 백업: `/home/ikeawolf/netdoctor-migration-20261126-iGGfBj7n/`
- 새 서버 백업·검증: `/home/ikeawolf/netdoctor-migration-20261126/`
- 새 서버 시스템 설정 백업: `/var/backups/netdoctor-agent-migration-20261126/` (root 전용)
- 원본 .venv도 새 서버 백업의 `venv-original`로 별도 보존하고 새 .venv를 재생성했다.

### 23.2 신규 환경·도구·설정

Ubuntu26.04.1/Python3.14.4/kernel7.0.0-44-generic/x86_64, 새 interface는 유선 `enp1s0`/IP `.4`다. Python/venv/setuptools, iproute2(ip/tc), ping, traceroute, bind9-dnsutils(dig), curl, ethtool, iw, TShark4.6.4/dumpcap, iperf3 3.20, chrony4.8, git/gh, rsync/SSH, ripgrep를 설치·확인했다. pip는 Ubuntu wheel로 offline 설치하고 프로젝트를 editable 설치했으며 불필요한 서버용 FastAPI/PostgreSQL/Ollama는 설치하지 않았다. iperf3 server daemon은 disabled/inactive로 둔다.

새 API 환경파일은 root:root0600, URL을 `http://192.168.0.3:8000`으로 변경하고 DATA_DIR을 기존 프로젝트 data 경로로 지정했다. API Key는 SSH 암호화 전송·동일 값 유지, 출력/보고서/명령 인자/저장소에 노출하지 않았다. 개인 GitHub/SSH/Codex 로그인 토큰이나 sudo password 파일을 새 서버에 복제하지 않았다. gh 재인증은 별도다.

production config의 허용 iperf host만 `.3`으로 변경하고 host=null/enabled=false를 유지했다. 새 `config.iperf-current.yaml`은 `.3:5201`, 5/2Mbps·각3초·1stream의 disabled profile이다. 역사적 `config.iperf-smoke.yaml`, 원본 fixture/계약/실험 JSON/CSV는 수정하지 않았다.

systemd unit을 기존 설치 스크립트로 설치했다. User=ikeawolf/SupplementaryGroups=wireshark/원래 WorkingDirectory/EnvironmentFile 로딩을 확인했다. transient systemd status에서 stable ID·pending0·server_configured=true를 확인했다. timer는 disabled/inactive, 정기 실행/신규 서버 업로드는 수행하지 않았다. 기존 컴퓨터의 Agent도 inactive/timer disabled를 유지한다. 같은 ID로 두 컴퓨터에서 동시에 진단하지 않는다.

### 23.3 실제 문제·안전한 해결

1. 새 서버가 NTS-KE timeout으로 stratum0/Leap Not synchronised였고 실제 시계가 약8시간 앞서 있었다. 기존 chrony 전체 설정을 root 전용 백업 후, 이전 SERVER-C에서 검증한 일반 NTP 3개 endpoint 정책을 복원했다. chrony의 정상 makestep/동기화로 시계를 교정했고 date-s/RTC-local/route/DNS/UFW 변경은 하지 않았다. timezone은 원본과 같은 Asia/Seoul로 맞췄다. 일반 NTP이므로 NTS 암호 인증은 없다는 차이를 유지·명시한다. 이후 수분 간 yes/Normal 및 selected source/Reach 증가를 확인했다.
2. kr.archive.ubuntu.com의 IPv4/IPv6 연결 실패로 설치가 실패했다. apt sources를 백업하고 정상 HTTP200인 공식 archive.ubuntu.com으로 해당 URI만 교체했다. 서명 검증/Release 검증을 끄지 않았다. 재시도 다운로드는 dpkg 실행 전 안전하게 중단했으며 이후 정상 설치를 완료했다.
3. wireshark 그룹 추가 후 기존 multiplexed SSH 연결은 이전 그룹 목록을 유지했다. SSH를 새로 연결해 wireshark 그룹 반영을 확인했다. dumpcap cap_net_admin,cap_net_raw 및 비root 인터페이스 접근/실제 capture를 검증했다. 무조건 sudo tshark를 사용하지 않았다.
4. SERVER-B `.3`는 ping 성공이나 TCP8000/3001/5201이 연결 timeout이다. Backend health HTTP200/인증/등록/신규 저장을 확인하지 못했다. 새 Agent 및 B서버 firewall/listen 상태의 최종 확인이 필요하며, B서버/UFW/보호 정책을 임의 변경하지 않았다.
5. 새 Ethernet root qdisc는 pfifo_fast다. 기존 fault_test.sh는 noqueue/fq_codel만 허용하므로 현재 fault apply를 안전하게 거부한다. migration 중 netem 주입/보호 우회/스크립트 확장은 하지 않았다. 추후 장애 실험 호환성 검토가 필요하다.

### 23.4 테스트·실측 결과

원본 80/80 및 신규 환경 80/80 unit test PASS. 프로그램 설치 후 editable CLI·interface 자동 탐지·Stable ID·systemd 환경 로딩·dumpcap 비root 권한을 검증했다. 신규 환경 테스트 중 Packet payload/pcap/cookie/사용자 웹 내용은 저장하지 않았다.

정상 로컬 실제 diagnose 1회: timestamp `2026-11-26T08:50:43.397725+00:00`, interface enp1s0/local IP `.4`, Gateway RTT0.342ms/loss0%, Internet RTT0.848ms/loss0%, DNS System67/Google60/Cloudflare null ms, traceroute12 hops, HTTP200/TTFB265.7/total266.02ms, TShark32 packets/재전송0(0%). DNS partial, 나머지 일반 Collector ok, iperf3 skipped. .3으로 대역폭 시험/netem/Measurement POST는 수행하지 않았다. 로컬 검증용으로만 보존했고 queue에는 넣지 않아 pending0이다.

### 23.5 최종 상태 및 재개 방법

**파일·이력·실험 원본·프로그램·로컬 진단 이관 완료 / 실서버 재연동은 WARNING(Backend LAN TCP 차단/미준비).** 원본·새 서버 모두 timer 비활성. 서버 `.3`에서 새 Agent `.4`의 TCP8000/3001 및 iperf 사용 시 TCP+UDP5201 접근을 확인한 뒤 새 서버에서 `sudo systemctl start netdoctor-agent.service`로 1회 검증하고 journal/pending/Server 실제 저장값을 확인한다. 자동 timer는 그 전까지 켜지 않는다.

기존 컴퓨터는 복구용으로 남기며 삭제/인증 무효화/원격 Server 데이터 변경을 하지 않았다. GitHub 계정 재로그인 및 추후 pfifo_fast fault 지원은 별도다. 사용자 채팅에 공유된 SSH 비밀번호는 이관 후 교체를 권장하며 보고서에는 값/해시를 남기지 않았다.

### 23.6 최종 재확인

초기 완전 일치 후, .venv 재생성/운영 config/README/본 보고서 및 runtime cache를 제외한 원본 **318개 파일(그중 data110개)**도 사후 SHA-256이 모두 동일했다. Git 객체·원본 코드·과거 실험/검증/Agent ID 보존을 확인했다. 새 로컬 실측 요약과 최종 패키지 버전·운영 상태는 private migration 백업 디렉터리의 `migration-local-validation.json`, `final-verification.json`에 보존한다. 패키지 상세 버전은 최종 검증 JSON의 packages를 따른다.

API Key의 원본/새 서버 값은 메모리 내 hash 비교로 동일함을 확인했고 값이나 비교 hash를 출력/보고서에 저장하지 않았다. 새 Agent UFW는 inactive로 차단 원인이 아니며 이를 변경하지 않았다. 최종 `.3` TCP8000/3001/5201은 여전히 timeout이다. pending0, timer disabled/inactive, Agent service inactive, iperf daemon inactive, netem 없음, 시간yes/Normal/stratum4 유지. 최종 system offset1.322247ms slow/RMS2.857659ms이다.

원본 서버의 프로젝트/Git/과거 데이터는 별도 수정하지 않았고 source archive와 manifest도 남아 있다. 이관된 운영 config 및 README/보고서 변경은 새 서버의 working tree에 남기며 임의 push/merge/전체 미커밋 자료 commit은 하지 않았다.

## 24. 이전 환경 복구 및 TCP/UDP 상세 통합 완료 (2026-11-29)

SERVER-B 담당자의 복구 결과를 전달받고 새 SERVER-C `.4/enp1s0`에서 `.3`의 Backend 8000, Dashboard 3001, iperf3 5201 연결을 확인했다. Backend health·인증 GET과 Dashboard 루트가 HTTP 200이었다. Agent ID `549dc09b-4438-4e02-ad3b-2e70c4110b95`를 유지했다.

운영 코드의 기본 iperf allowlist를 `.201`에서 `.3`으로 정리하고 config 기본값은 같은 상수를 재사용한다. `.env.example`도 `.3:8000`으로 갱신했다. production은 host=null/enabled=false, current profile은 `.3:5201`/enabled=false다. 과거 profile·fixture·실험 데이터는 보존했다. 설정 회귀 테스트 2개를 추가해 기존 80개와 함께 **82/82 PASS**다.

Agent/chrony의 디스크 unit과 로드된 실행 경로·사용자·환경파일·보안 설정을 대조하고 구문 확인 뒤 daemon-reload했다. NeedDaemonReload=no이며 chrony PID도 유지됐다. 서비스 재시작은 0회다. fault script는 독립 network/mount namespace에서 pfifo_fast와 미지원 qdisc를 안전하게 거부했다. root 삭제·재생성만으로 실제 enp1s0의 handle 0과 원본 상태 복구를 입증하지 못해 허용 범위 확장은 보류했다. 실제 운영 netem 주입은 0회이고 pfifo_fast는 전후 동일하다.

UDP 단독 시험을 2Mbps·3초·1stream으로 1회 실행했다. exit 0, receiver 2.0026701842746935Mbps, jitter 0.02626913592662246ms, lost 0/total 519, loss 0%였다. 이어 기존 registration/diagnose/queue/client.upload 경로로 전체 진단을 1회 실행했다. 새 Measurement는 **ID 45**, timestamp `2026-11-29T11:39:37.963885+00:00`이다.

TCP는 target 5 / sender 5.23940103771096 / receiver 5.2387536084077775Mbps, retransmits 0, requested 3초 / receiver 3.002363초, stream 1, status ok다. UDP는 target 2 / sender 2.003001122089165 / receiver 2.0027202182570414Mbps, jitter 0.021665299997132167ms, lost 0 / total 519 / receiver 519, loss 0%, datagram 1448bytes, requested 3초 / receiver 3.001965초, stream 1, status ok다. TCP→UDP 순차 실행, overall ok, client iperf 3.20, 계약 iperf-summary-v1이다. 두 protocol 모두 stderr는 빈 문자열, JSON error는 null, exit는 0이다. timestamp와 오류 원문을 비공개 증거에 보존했고 session cookie·connection 식별자는 제외했다.

등록은 HTTP 200이었다. Measurement POST는 20:40:08.933789~20:40:45.856961 KST, 약 36.923초, HTTP 200, 1회다. 독립 GET에서 상세 27필드·receiver alias·network·target_profile·collector_status 및 계약 metrics가 모두 일치했다. POST 응답과 GET도 같았다. Rule normal, AI available=true/error=null이다. v1.1은 최초 POST 응답에 자동 생성돼 있었으며 score 100, coverage 0.95, quality low_confidence다. History에도 ID 45가 반영됐다. TCP sample 30개와 DNS Cloudflare 결측이 남아 있다.

현재 유선 초기 관측은 Gateway RTT 0.413ms/loss 0%, Internet RTT 1.138ms/loss 0%, DNS system 64/Google 60/Cloudflare null ms, HTTP TTFB 262.284ms/HTTP 200, TCP sample 30개다. 초기 관측 1건과 5/2Mbps 제한 시험의 해석 범위는 현재 조건의 연결·수집 결과까지다. baseline 분포와 최대 대역폭은 후속 검증이 필요하다.

기존 Agent Measurement 35건의 전후 해시 35/35와 #43/#44 Diagnosis가 동일하며 목록은 35→36건이다. 과거 data 110개·Agent ID·실험 원본을 보존했다. #43의 과거 근본 원인은 여전히 미확정이다. sleep 추가·반복 재시도·기존 측정값 변경은 0회다. 최종 timer disabled/inactive, service inactive, pending 0, netem 없음, synchronized yes/Leap Normal이다.

전체 판정은 **TCP/UDP 상세 성공 통합 PASS / 운영 장애 실험 준비 WARNING**이다. 상세 보고서는 [AGENT_RELOCATION_RECOVERY.md](AGENT_RELOCATION_RECOVERY.md), 비공개 증거는 `data/validation/relocation_recovery_2026-11-29/`에 있다. Ethernet qdisc 복구·SSH 관리 보호, DNS 결측·TShark 저표본, #43 과거 로그 확인이 남았다. 결과는 현재 브랜치의 미커밋 작업으로 보존했다.

## 25. 유선 환경의 안전한 장애 실험 도구 (2026-11-29)

운영 enp1s0의 pfifo_fast/handle0 복구가 미검증인 상태에서 실제 NIC를 변경하는 A안과 Namespace·veth B안을 비교해 B를 구현했다. `scripts/network_lab.py`는 private network/mount/PID namespace에 nd-client와 내부 server namespace의 nd-server를 veth로 연결한다. 외부 bridge·NAT·default route 없이 `198.18.0.1/30 ↔ 198.18.0.2/30` 사이에서 기존 TCP/UDP Collector를 재사용한다. API·queue 접근이나 Measurement 업로드 기능은 없다.

NORMAL, DELAY100ms, JITTER50±20ms, LOSS5%, BANDWIDTH_LIMIT를 지원한다. rate limit은 기본1Mbps TBF root1과 netem child10/parent1:1이며 추가 지연0~100ms도 지정할 수 있다. 가상 TCP5Mbps·UDP2Mbps, 각3초·1stream 순차 시험으로 제한한다. 원본 qdisc/options/handle/parent/class/filter를 기록하고 noqueue인 새 veth만 허용한다. 미지원 구성·외부 root 삭제는 거부한다. 복구 결과를 원본과 대조하고 생성한 링크와 namespace만 제거한다.

flock으로 중복 실행을 거부하고 기존 결과 폴더를 덮어쓰지 않는다. worker alarm85초, 외부 timeout90초, PID namespace와 unshare kill-child를 사용한다. SIGTERM 정상 정리와 worker/unshare SIGKILL 시 namespace 프로세스 소멸·잠금 해제를 실제 검증했다. SIGKILL에서는 Python finally가 실행되지 않아 복구 결과 파일이 없을 수 있다는 한계를 기록했다.

5개 조건의 생성·적용·가상 Ping·복구·제거, NORMAL 및 TBF1Mbps+netem20ms에서 기존 Collector의 실제 TCP/UDP 각1회가 모두 통과했다. 정상 가상 receiver는 TCP5.238689Mbps/UDP2.002583Mbps, 제한+지연 조건은 TCP0.831740Mbps/UDP0.984488Mbps였다. 이 가상 링크 결과는 물리적 Ethernet 성능을 대표하지 않는다. 호스트 links/routes/qdisc와 namespace 목록은 전후 동일하다.

기존 `fault_test.sh`의 latency/loss/mixed/reset은 운영 설정 복구를 입증할 때까지 변경 전 거부하도록 수정했다. normal의 일반 진단 동작은 유지했다. 이번에는 운영 장애 주입과 normal 진단·업로드 모두0회다. 실제 SSH 경로에 장애를 넣어 무중단을 보장한 것으로 해석하지 않는다.

기존82개와 신규15개로 **97/97 PASS**다. Interface 검증·pfifo_fast/미지원 qdisc·자식/parent/filter 관계·원본 기록·부분 오류 rollback·setup/cleanup 실패·동시 실행·host worker 거부·운영 script 차단을 검증했다. 기존 data123개·Agent ID·#45 포함 증거를 보존했다. Timer disabled/inactive, pending0, enp1s0 pfifo_fast 유지다.

DNS 소규모 조회에서 시스템·Google은 성공, Cloudflare1.1.1.1은 UDP/TCP 모두 exit9/connection refused였다. 거부 지점은 미확정이며 resolver 설정은 유지했다. TShark는 현재5초·요청1회의 저표본을 개선하기 위해 통제한 시험 host·요청 수·바이트·시간 한도를 둔 전용 트래픽 검증을 제안했다. 새 캡처와 생산 Collector 변경은0회다.

설계·실행 예시·향후 실제 유선 실험 순서는 [SAFE_NETWORK_EXPERIMENT_DESIGN.md](SAFE_NETWORK_EXPERIMENT_DESIGN.md), 비공개 증거는 `data/validation/safe_network_2026-11-29/`에 있다. **격리 도구 PASS / 운영 NIC 장애 실험 WARNING**이다. 물리적 qdisc 복구·SSH 보호 입증과 정상 유선 baseline 반복 수집이 다음 조건이다. 변경은 현재 브랜치의 미커밋 작업으로 남겼다.

## 26. 최종 TCP/UDP 진단 검증 실험 (2026-11-29)

검증한 network_lab.py·fault_test.sh·관련 테스트·설계서 4개 파일을 `bff0ab6` commit으로 별도 보존했다. 이전 설정·문서·실측 자료의 미커밋 변경은 분리해 유지했다. 기존 테스트 97개가 실행 전후 통과했고 원격 push/reset은 수행하지 않았다.

사용자 지정 조건은 TCP 5Mbps·UDP 2Mbps, 각 6초·1stream·순차 실행이다. 운영 Collector의 기본 3초/최대 5초와 production config는 유지하고, 별도 실험 실행기의 명시적 -t6 명령과 기존 파서·결과 구조·Namespace 수명 관리를 사용했다. 서버의 10Mbps/최대10초 정책 변경은 없다.

실제 SERVER-B `.3:5201` 대상 전체 NetDoctor 진단 5회가 신규 ID **46~50**으로 저장됐다. 각각 이전 POST와 AI 처리가 완료된 뒤 실행했다. 등록·POST·독립 GET이 모두 성공했고 서버 LAB `iperf-lab-v1` 평가는 전 건 NO_VIOLATION, AI available=true다. Health Score v1.1과 일반 지표도 함께 보존했다. 유선 평균 TCP receiver 5.066002Mbps, UDP receiver 2.001347Mbps, UDP jitter 0.080353ms, loss 0%였다. UDP 표본은 전 건1037개, 두 protocol 실측은 모두6초 이상이다.

격리25세트는 반복마다 NORMAL→DELAY100ms→JITTER50±20ms→LOSS5%→BANDWIDTH3Mbps로 교차 계획했다. NORMAL3·DELAY3·JITTER3·LOSS2·BANDWIDTH2, 총13세트 시도 후 JITTER-03의 UDP 제어 연결 오류에서 후속12세트를 중단했다. 완전 성공12세트, TCP성공/UDP실패 partial1세트다. 오류 원문은 `Connection reset by peer`를 포함하며 stderr는 빈 문자열이다. 기존 도구가 listener 로그를 버려 server 측 근본 원인은 미확정이다. 재시도·sleep 추가·Threshold 변경은0회다.

JITTER의 TCP receiver 평균0.807224Mbps(n=3), UDP jitter15.228053ms(n=2), LOSS의 UDP loss5.930569%(n=2), BANDWIDTH의 TCP receiver2.812654Mbps/UDP receiver2.001347Mbps(n=2)를 관측했다. 실패 세트의 성공 TCP는 포함하고 실패 UDP는 null로 남겼다. 로컬 후보 기준 비교에서는 JITTER의 TCP 비율 저하3건, BANDWIDTH의 TCP 비율 저하2건, LOSS의 UDP 손실 기준 초과2건이 있었다. UDP jitter>20ms 양성 표본은 없었다. 이 비교는 Namespace 자료에 대한 서버 엔진 실행 결과와 구분해 제공한다.

성공 protocol35회는 모두 실측5초 이상이며, 성공 UDP17회는 전부1037패킷이다. 전체 원본36회 중 UDP 오류1회를 보존했다. all_experiments.csv에는 계획30행(실제시도18·미실행12)을 명시했고, 조건별 mean/표본SD/min/max/valid_n/missing_n/not_executed_n을 JSON·CSV로 제공한다. diagnostic_inputs.json은 실제유선5건과 격리13건을 분리한 iperf-summary-v1 입력과 실제 metadata이며 격리 PostgreSQL 업로드는0회다.

기존 data181개와 Agent ID, 기존 Agent Measurement36건의 전후 해시가 일치하며 ID21~45가 보존됐다. 운영 links/routes/qdisc와 namespace 목록·iperf3 process는 전후 동일, 잠금 재획득 성공, 시간 synchronized=yes, timer disabled/inactive, pending0이다. 운영 enp1s0에는 netem을 주입하지 않았다.

최종 판정은 **WARNING — 유선 기준선 완료 / 격리25세트 미완료**다. 상세 보고서는 [FINAL_TCP_UDP_VALIDATION_AGENT.md](FINAL_TCP_UDP_VALIDATION_AGENT.md), 자료는 `data/experiments/final_tcp_udp_validation_2026-11-29/`다. 실패 원인과 listener 로그 확보를 검토한 뒤 별도 실험 재개가 필요하다. 실패·결측·미실행을 숨기거나 목표에 맞춰 결과를 보정하지 않았다.


## 27. 최종 장애 실험 보완 및 UDP Jitter 검증 (2026-11-30)

Listener/Client 원문·명령·시각·종료 코드·JSON error, qdisc 통계, cleanup 결과를 기록하도록 개선했다. socket LISTEN 조회와 protocol별 one-off Listener 종료 확인을 사용하며 TCP→UDP 고정 sleep은 추가하지 않았다. _subtest의 선택적 runner로 기존 파서·계약27필드를 재사용했고 운영 duration validator·설정·Threshold는 유지했다.

미실행12세트와 사전 고정 JITTER_HIGH delay100ms50ms 3세트가 모두 성공했다. HIGH의 UDP jitter는 28.804832738516748, 35.633955695726875, 30.470721024818136ms, >20ms는3/3건이다. 전15세트가 실제5초/UDP500패킷 조건을 만족했다. SERVER-B 실제 Rule 평가는 수행하지 않았으며 신규 양성 후보 입력을 제공했다. 기존 JITTER-03 partial과 #43의 원인 미확정 상태는 유지했고 원래25세트는 완전24·부분1로 기록했다.

사전 격리6조건 생성/복구·NORMAL1초·의도한 오류 로그/정리가 통과했고 기존97+신규12=109/109 PASS다. 기존 data436개·Agent ID와 원본 SHA256SUMS254개가 보존됐다. 운영 link/route/qdisc·namespace·iperf3 목록이 같고 잠금이 해제됐다. Timer disabled/inactive·Pending0·시간 synchronized=yes다. 운영 장애 주입·신규 Measurement 업로드·push/reset은0회다.

자료는 data/experiments/final_tcp_udp_supplement_2026-11-30/에 새로 저장했다. SSH는 B 호스트 키 부재로 실패해 전송하지 않았으며 설정을 변경하지 않았다. 상세 결과·수동 SCP·체크섬 검증은 [FINAL_TCP_UDP_SUPPLEMENT_AGENT.md](FINAL_TCP_UDP_SUPPLEMENT_AGENT.md)에 있다. HEAD bff0ab6 유지, 이번 변경은 미커밋이다. 최종 WARNING은 B 전달·실제 양성 Rule 평가가 남았기 때문이다.


## 28. TShark 및 DNS 측정 품질 개선 (2026-11-30)

직전 Listener 로그 개선을 c048b19로 분리 보존했다. 배포 OpenAPI의 DNS query_success/resolver_results와 TCP controlled_probe 자료형·상태를 직접 확인하고 구현했다. 기존5초·HTTP1회 TShark 의미는 유지하며 별도 opt-in Probe를 추가했다. SERVER-B /health만20개의 고유 socket으로 순차 요청하고 2Hz·20초·16초 캡처·4096패킷 한도와 정확한 TCP4tuple 검증을 적용했다. PCAP/HTTP Payload/인증정보를 저장하지 않는다.

전체 진단1회가 신규 #51로 POST200 저장됐으며 독립 GET 신규/기존 상세 필드가 일치했다. 기존 TCP30개, Probe236개/성공20연결/16.077735초이며 재전송0·0.0%, duplicateACK/RST/zeroWindow0이다. iperf3는 skipped다. System62ms/Google63ms는 NOERROR/UDP 성공, Cloudflare는 UDP connection_refused/RCODE null/응답시간null이다. 원인은 미확정이며 DNS/방화벽 설정을 유지했다.

Rule normal·AI available=true, Health Score v1.1=100과 기존 low_confidence/TCP sample30을 그대로 유지했다. 올바른 score_version=health-score-v1.1로 독립 조회200과 History 반영을 확인했다. 기존 data963개·Agent ID·서버 ID21~50 hash가 보존됐다. 운영 link/route/pfifo_fast·Timer disabled·Pending0·시간동기 정상, capture 잔여 프로세스0이다. 기존109+신규23=132/132 PASS다.

[MEASUREMENT_QUALITY_AGENT.md](MEASUREMENT_QUALITY_AGENT.md)에 구조·계약·실측·오류 원문·검증을 기록했고, 증거는 data/validation/measurement_quality_2026-11-30/에 보존했다. 기존 다른 미커밋 변경은 유지했다. 최종 WARNING은 Cloudflare 거부 원인 미확정과 기존 저표본 상태가 남았기 때문이다.


## 29. L1/L2 계측 코어 준비·배포 계약 확인 (2026-11-30)

실제 .3:8000 OpenAPI를 직접·cache배제 재조회했으나 Metrics에link_layer와관련모델이 없어 확정계약 mapping과신규 Measurement는 보류했다. network-layers API존재만으로 입력계약배포를 가정하지 않았다.

독립 sysfs snapshot/Counter구간 계산을 구현하고, ifindex/sysfs경로·inode/boot_id·일관성을검증한다. 누락·감소·재생성·잘못된monotonic구간은Delta null이며실측0은0이다. 코어와신규21테스트를 09acc7e로별도보존했고기존132+신규21=153/153 PASS다. 기존main/config와다른미커밋작업은유지했다.

신규진단/POST/장애주입/iperf3는0회이며#21~51·Agent ID·기존원본을유지했다. 기존#51 network-layers readonly결과L1/L2는 INSUFFICIENT_DATA였다. Timer disabled·Pending0·pfifo_fast유지다. [LINK_LAYER_MEASUREMENT_AGENT.md](LINK_LAYER_MEASUREMENT_AGENT.md)에근거·미완료범위·통합재개조건을기록했고Inventory를갱신했다. 최종WARNING은배포계약확인대기이며실제통합완료가아니다.


## 30. L1/L2 link-layer-v1 최종 통합 (2026-11-30)

새 OpenAPI의MeasurementIn→Metrics→LinkLayerMetrics/LinkCounters와전달계약을확인해이전보류를해소했다.09acc7e코어를재사용하고진단첫네트워크Collector전/마지막Collector후snapshot을연결했다. UTC·monotonic차이≤0.01초,동일Interface생명주기, Counter감소/미지원/0/null및error/skipped를검증한다.관련코드4파일만9e7283a로커밋했고다른미커밋작업은유지했다.

정상전체진단1회가실제응답ID#52/POST200으로저장됐다. Carriertrue/up/100Mbps/Full, 41.135040688초유효구간에서RX61701→63382(+1681), TX73799→76569(+2770), errors/drops모두0→0(+0)이다. POST는종료관측후수행했고독립GET신규/기존필드·collector_status가일치했다. network-layer-v1.1 L1/L2는각NO_VIOLATION/complete,Rule normal·AI available=true·Health Score100/LOW_CONFIDENCE 유지·History반영이다.

기존153+신규24=177/177 PASS다. 기존원본1568파일검증과ID21~51의31개서버응답hash를보존했고Agent ID·pfifo_fast·route/link·Timerdisabled·Pending0·시간동기정상·잔여capture/iperf없음을확인했다. 추가iperf/장애주입/AI·HealthScore정책변경/push는0회다.이전보류보고서는새근거폴더에별도보존했다. 상세결과는[LINK_LAYER_MEASUREMENT_AGENT.md](LINK_LAYER_MEASUREMENT_AGENT.md),근거는data/validation/link_layer_integration_2026-11-30/다. 최종PASS는이번관측구간의통합성공이며전체링크무장애확증이아니다.


## 31. 최종 End-to-End 검증·RC 재현성 (2026-11-30)

운영주소/프로파일/테스트/실행문서를선별정리하고runtime 5a01e00를깨끗한worktree·새venv에설치해193/193 PASS를재현했다. HTTPconnect5/read180/전체210초를분리하고localattemptledger로불명POST재전송·무인batch를차단했다. oneshot600초를실제drop-in에반영했고Timerdisabled를유지했다.

실제전체진단1회/MeasurementPOST1회로응답ID#53이한건생성됐다. Collector53.00초,HTTP58.80초,진단→POST결과111.80초다. TCP수신5.065981Mbps/retrans0,UDP수신2.001272Mbps/jitter0.056575ms/loss0%,각실제6초이상/UDP1037개다. L1true/up/100/Full,전체NIC RX+3693/TX+6872,errors/drops+0유효구간이다. 기존TShark26·Probe240/20연결을분리했다. DNSCloudflareconnection_refused는partial로보존했다.

독립GET전체입력일치·중복timestamp1건·새ID1건을확인했고기존#21~52응답hash와#52진단을보존했다. Rule normal,Score100/LOW_CONFIDENCE,LAB NO_VIOLATION,OSI v1.1 L1/L2 NO_VIOLATION/complete·L7WARNING이다. ai-diagnosis-v2가새POST처리로자동저장됐고sourceollama/Fallback없음,서버AI58.639초,measured_facts47개와별도ProbeEvidence를대조했다. 기존AI재생성이나AI-analysisPOST는없다.

사전점검의disabled종료코드해석오류1회는수집/POST전에중단됐으며원본을보존하고수정했다. 이후정상결과를위한재측정은없다. qdisc/route/link·Agent ID·원본·Timerdisabled/Pending0/시간동기화를유지했고운영NIC장애·Threshold/HealthScore/AI기능변경·push/tag는없다. FINAL_END_TO_END_AGENT.md와data/validation/final_end_to_end_2026-11-30/에상세근거를보존했다. 최종WARNING은기존DNS부분실패와legacy저표본이며통합/재현성/안전성은PASS다.
