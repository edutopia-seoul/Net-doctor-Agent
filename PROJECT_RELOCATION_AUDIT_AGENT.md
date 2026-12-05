# NetDoctor SERVER-C 서버 이전 후 종합 점검

## 1. 점검 일시와 범위

2026-11-29 13:36~13:46 KST에 실제 시스템, 현재 배포 API, 코드, 테스트, 이관 백업과 과거 실험 자료를 조사했다. 전체 판정은 **WARNING**이다. Agent 개발과 오프라인 검증은 재개 가능하다. 새로운 TCP/UDP 실측과 최종 장애 실험에는 SERVER-B의 5201 접근 복구와 실험 도구 보완이 필요하다.

이번에 수행한 네트워크 요청은 Gateway와 확인된 SERVER-B에 대한 각 3회 Ping, 8000/3001/5201의 TCP 연결 확인, Backend health/OpenAPI/기존 인증 GET, 소수의 DNS 질의다. 로컬 Interface Collector를 실행하고 기존 테스트 80개를 격리 실행했다. 운영 설정 변경과 신규 Measurement 생성·POST는 0회다. 프로젝트 산출물은 이 보고서다. 점검 시작 때 수집한 기존 프로젝트 파일 175개의 내용·권한을 종료 시 재대조해 변경·누락이 없음을 확인했다.

SERVER-B 주소는 이 대화에서 담당자가 확인한 `192.168.0.3`을 사용했다. 인증 전 `/health`의 `service=netdoctor-server`를 확인했다. 과거 `.201` 장치에는 요청하지 않았다. API 키는 root 소유 환경파일에서 메모리로만 읽었으며 출력하거나 보고서에 저장하지 않았다.

## 2. 시스템 상태

| 항목 | 실제 확인 결과 |
|---|---|
| Hostname | `ikeawolf-server-c` |
| OS / Kernel | Ubuntu 26.04.1 LTS / `7.0.0-44-generic`, x86_64 |
| CPU | Intel Core i7-6700 3.40GHz, 4 cores / 8 logical CPUs |
| Uptime | 시작 시 약 2일 20시간 39분, load average 0.00/0.00/0.00 |
| 부팅 시각 | `uptime -s`는 2026-11-26 16:56:57 KST, `who -b`는 2026-11-27 01:16 |
| 부팅 시각 차이 | 이관 당시 chrony가 시계를 약 29,993.85초 뒤로 교정한 로그가 있다. 교정 전 부팅 기록과 현재 시각 기반 계산이 다르며, 두 값만으로 재부팅 횟수를 판정할 수 없다 |
| RAM / Swap | RAM 30GiB 중 약 29GiB available, Swap 4GiB 중 사용 0 |
| 디스크 | `/` ext4 231GiB, 약 211GiB available, 사용률 4% |
| 실패한 systemd unit | `systemctl --failed` 0개 |
| Python | 시스템·venv 모두 3.14.4, Agent 0.1.0, 표준 라이브러리 기반 |
| 현재 프로젝트 | `/home/ikeawolf/NetDoctor-Agent` |
| 현재 데이터 | `/home/ikeawolf/NetDoctor-Agent/data` |
| 옛 프로젝트 경로 | `/home/ikeawolf/net-proj-agent/NetDoctor-Agent` 존재하지 않음 |

설치 여부와 실행 가능 여부를 각각 확인했다. 아래 바이너리는 모두 발견됐고 버전 조회가 exit 0이었다.

| 도구 | 버전 / 실제 동작 확인 범위 |
|---|---|
| Python | 3.14.4, venv CLI help 및 격리 테스트 실행 |
| iproute2 / tc | 6.19.0, 실제 주소·경로·qdisc 조회 |
| ping | iputils 20250605, Gateway·SERVER-B 응답 |
| traceroute | 2.1.6, 버전 조회·fixture 파서 테스트 |
| dig | 9.20.24, 시스템·공용 DNS 질의 |
| curl | 8.18.0, 바이너리 실행 확인, HTTP 연결은 읽기 전용 GET으로 별도 확인 |
| ethtool | 6.19, 링크·드라이버 카운터 실제 조회 |
| tshark / dumpcap | 4.6.4, 버전 및 비root `dumpcap -D` 성공 |
| iperf3 | 3.20, 버전 조회와 mock 테스트, 실제 전송은 이번 조사 범위 밖 |
| chronyc | 4.8, 실행 중인 chrony 상태·source 조회 |
| netem | 현재 커널의 `sch_netem.ko.zst` 존재, qdisc 변경을 통한 작동 시험은 미실행 |

일반 사용자 ethtool 조회에서 일부 netlink 권한 오류가 있었으나 링크 정보는 반환됐다. root 읽기 조회에서는 ethtool과 `ethtool -S` 모두 exit 0이었다. 패키지 설치·재설치·업그레이드는 수행하지 않았다.

venv 실행 파일 shebang과 editable import는 현재 프로젝트 경로다. 설치 metadata에는 `netdoctor-migration-20261126`도 발견되는 packaging 문제가 있다. `pyproject.toml`의 `include=["netdoctor*"]`가 백업 폴더 이름까지 포함하는 것으로 확인된다. Agent import 및 테스트는 정상이며, 후속 packaging 정리에 기록한다.

## 3. 이전 환경과 현재 네트워크 비교

| 항목 | 2026-10-14까지의 환경 | 현재 환경 |
|---|---|---|
| SERVER-C | `192.168.0.202` | `192.168.0.4/24` |
| Interface / 매체 | `wlp1s0`, Wi-Fi | `enp1s0`, Ethernet |
| SERVER-B | `192.168.0.201` | 담당자가 확인한 `192.168.0.3` |
| Gateway | `192.168.0.1` | `192.168.0.1` |
| DNS | `1.1.1.1`, `8.8.8.8` | DHCP로 받은 `1.0.0.1`, `8.8.4.4` |
| qdisc | `noqueue` | `pfifo_fast` |
| 프로젝트 경로 | `/home/ikeawolf/net-proj-agent/NetDoctor-Agent` | `/home/ikeawolf/NetDoctor-Agent` |

default route는 `default via 192.168.0.1 dev enp1s0 proto dhcp src 192.168.0.4 metric 100`이다. SERVER-B 경로는 `192.168.0.3 dev enp1s0 src 192.168.0.4`로 같은 subnet의 직접 경로다. 두 경로 모두 enp1s0를 사용하지만 SERVER-B 통신에는 Gateway를 경유하지 않는다.

MTU 1500, IPv6는 link-local 주소와 `fe80::/64` 경로만 있고 IPv6 default route는 없다. `networkctl`은 systemd-networkd/netplan 관리와 DHCPv4 할당을 확인했다. `nmcli`는 설치되지 않아 명령 실행 불가이며 networkctl로 조사했다.

매체·DNS·호스트·링크 조건이 달라졌다. 옛 Wi-Fi 실험의 RTT, DNS, Throughput을 현재 정상 baseline으로 직접 사용하면 환경 변화와 장애 효과가 섞인다. 현재 유선 환경에서 별도 baseline 데이터셋이 필요하다. 물리적 위치의 정확한 변경 내역은 파일과 시스템만으로 확인할 수 없다.

## 4. Interface 및 연결 품질

`enp1s0`는 UP/LOWER_UP, carrier=1, Ethernet, r8169 드라이버다. 자동 협상 결과 **100Mb/s Full Duplex**이며 NIC 지원 목록에는 1000baseT/Full도 있다. Link partner 광고에는 10/100Mbps만 보인다. 케이블·스위치·포트 중 어느 부분이 100Mbps 협상을 결정했는지는 이 조사로 확정할 수 없다.

현재 부팅 후 누적 카운터는 RX errors 0 / dropped 8 / missed 0, TX errors 0 / dropped 0 / carrier errors 0 / collisions 0이다. 드라이버 카운터의 tx_errors, rx_errors, rx_missed, align_errors, 충돌도 모두 0이었다. RX drop 8건의 발생 시점과 원인은 확인되지 않는다. 단일 누적값으로 지속 손실률을 추정하지 않는다.

현재 부팅의 systemd-networkd 로그에서 초기 Link UP/carrier 획득/DHCP 할당을 확인했다. 이후 enp1s0의 link-down·재접속 이벤트는 이 조회에서 발견되지 않았다. Wi-Fi RSSI·채널·Power Save는 현재 Ethernet 인터페이스에는 해당하지 않는다.

Gateway Ping 3/3, 평균 0.381ms, 손실 0%였다. 이는 연결 확인용 소표본이다. 현재 5/2Mbps 제한 실험은 100Mbps 협상 속도보다 낮으며, 이 설정으로 링크 최대 용량을 측정할 수 없다.

## 5. SERVER-B 연결

| 대상 / 확인 | 2026-11-29 결과 |
|---|---|
| SERVER-B ICMP | 3/3 응답, 평균 0.230ms, 손실 0% |
| TCP 8000 | 연결 성공 |
| `/health` | HTTP 200, `status=ok`, `service=netdoctor-server` |
| `/openapi.json` | HTTP 200, API 0.2.1 |
| 인증 Agent GET | HTTP 200, 기존 Agent와 새 hostname/interface 확인 |
| 인증 Measurement 목록 | HTTP 200, ID 10~44 총 35건 |
| Measurement 43 / 44 GET | 각각 HTTP 200 |
| TCP 3001 | 3초 연결 제한에서 TimeoutError, Dashboard HTTP 확인 불가 |
| TCP 5201 | 3초 연결 제한에서 TimeoutError |

2026-11-27 전달받은 SERVER-B 점검에서는 중지된 Backend/PostgreSQL을 복구하고 `.4 → .3 TCP8000` UFW 규칙을 추가했다. Frontend는 당시 중지 상태로 유지했다. 이번 8000 결과는 복구 이후 상태와 일치한다. 3001/5201의 현재 listener·방화벽 상태는 SERVER-B 측 조회가 필요하다. C에서의 timeout만으로 서버 프로세스 중지와 필터링을 구분할 수 없다.

SERVER-C UFW는 root 읽기 조회에서 inactive였다. 5201의 TCP 연결만 확인했으므로 UDP 전달 가능 여부는 미확인이다. 현재 5201 timeout과 과거 #43 실패는 날짜와 서버 주소가 달라 동일 원인으로 연결할 수 없다.

## 6. Agent 설정과 주소 참조

| 설정 | 확인된 값 |
|---|---|
| 환경파일 | `/etc/netdoctor-agent.env`, root:root, 0600 |
| Server URL | `http://192.168.0.3:8000` |
| API Key | 설정 존재, 값 비공개 |
| NETDOCTOR_DATA_DIR | `/home/ikeawolf/NetDoctor-Agent/data` |
| production throughput | `iperf_host=null`, `iperf_enabled=false`, allowed host `.3`, port 5201 |
| 현재 시험 profile | `config.iperf-current.yaml`, host `.3`, enabled=false |
| TCP / UDP 목표 | 5Mbps / 2Mbps |
| TCP / UDP 요청 시간 | 각각 3초, 허용 범위 1~5초 |
| streams / direction | 코드에서 `-P 1`, agent→target |
| iperf connect / process timeout | 2초 / 각 duration+12초, 현재 각 15초 |
| Ping / Traceroute | 10회 / 최대 12 hops |
| HTTP / TShark | HTTP timeout 15초, TShark window 5초 |
| 등록 / Measurement 업로드 timeout | 10초 / 120초 |
| Service 총 timeout | 180초 |
| Interface 선택 | `ip -j route show default`의 dev를 자동 선택 |

production과 current profile을 `load()`로 해석할 수 있으며, 실제 Interface Collector도 현재 enp1s0/.4를 반환했다. 직접 CLI는 환경파일을 자동으로 읽지 않는다. 현재 systemd에는 EnvironmentFile이 지정돼 있다.

| 구주소·구경로 위치 | 성격 / 후속 처리 |
|---|---|
| `netdoctor/config.py` DEFAULTS의 allowed host `.201` | 실행 기본값에 남은 참조. 현재 config에서 `.3`으로 override되며 누락 config·직접 호출 시 주의 필요 |
| `netdoctor/collectors/throughput.py` ALLOWED_HOSTS `.201` | 직접 `collect_result()` 호출의 기본 allowlist. CLI는 config의 `.3` 전달 |
| `.env.example`의 Backend `.201:8000` | 현재 신규 설정 안내로 재사용할 때 갱신 필요 |
| `config.iperf-smoke.yaml`의 `.201` | 과거 시험 profile. 현재용은 `config.iperf-current.yaml` |
| `scripts/fault_test.sh` | wlp1s0 하드코딩 없음, Interface 인자로 지정 후 default route 대조 |
| 과거 `experiment_runner.py` | `.201`, `.202`, `wlp1s0`, 옛 프로젝트 경로 고정. 과거 실험 원본으로 보존하고 신규 실행기는 별도 준비 |
| tests / fixtures / 계약 예제 / 과거 보고서·검증 JSON | 역사적 주소·합성 입력. 운영 주소로 일괄 치환할 대상이 아님 |
| README·REPORT_AGENT·MIGRATION_RESULT | 옛 프로젝트/백업 경로와 11/26의 연결 실패 서술이 남음. 최신 운영 안내는 현 경로와 #44 재연동 사실 반영 필요 |
| `netdoctor-migration-20261126/venv-original` | 백업 venv의 옛 경로. 현재 실행용 venv는 새 경로 |

## 7. Agent ID

`data/agent-id`의 실제 값은 `549dc09b-4438-4e02-ad3b-2e70c4110b95`이며 0600이다. 이관 manifest의 원본 해시와 일치한다. SERVER-B의 Agent GET 및 #43/#44도 같은 ID다. 서버 Agent metadata는 hostname `ikeawolf-server-c`, enp1s0/.4, link speed 100으로 갱신돼 있다. last_seen은 `2026-11-27T02:27:21.975718Z`다.

IP 변경에 따른 ID 재생성은 필요하지 않다. 이전 컴퓨터에서 같은 ID가 동시에 실행 중인지는 이번 C 로컬 조사에서 직접 확인할 수 없다.

## 8. 시간 동기화

13:36 KST 표본에서 `System clock synchronized=yes`, chrony active, Asia/Seoul, Leap Normal이었다. selected source는 `time.cloudflare.com` (`162.159.200.1`), local stratum 4, source stratum 3, Reach 377이다. System time은 NTP보다 0.000144298초 slow, RMS 0.000196782초로 각각 약 0.144ms / 0.197ms다. Ref time은 당일 04:29:58 UTC였다.

`chronyc activity`는 3 sources online이다. 활성 source 파일은 time.cloudflare.com, 1.ntp.ubuntu.com, 3.ntp.ubuntu.com의 `server ... iburst`이며 `nts` 옵션이 없다. root `chronyc authdata`에서도 인증 Mode가 `-`, Cookie 0이었다. 현재는 일반 NTP다. 소스 DNS 이름에 `nts`가 포함된 것만으로 NTS 사용을 의미하지 않는다.

현재 동기화 실패는 발견되지 않았다. NTS-KE 원인 복구는 과거 보고서에서도 미해결이며 이번에는 새 NTS 연결 시험을 하지 않았다. systemd가 chrony/Agent service/timer에 `NeedDaemonReload=yes` 경고를 보고한다. 로드된 Agent 경로는 현재 경로와 일치한다. unit 차이와 경고 원인을 검토하고 다음 운영 재개 시 daemon-reload 여부를 결정할 수 있다.

## 9. Git 및 프로젝트 상태

현재 브랜치는 `feature/tcp-udp-detail-contract`, HEAD는 `a913303115693d5cced0cbf8047920a4a2937eef`다. 10/14 이후 새 commit은 없다. `8b60aff`, `3d98b1d`, `9f235a6`, `a913303`이 모두 보존돼 있다. 이전 기능 브랜치 `feature/iperf3-safe-integration`은 `3d98b1d`다. tag는 없다.

로컬 master와 저장된 `origin/master`는 `d90a7a1`이며 현재 HEAD는 그 기준 7 commit 앞선다. feature branch의 upstream은 없다. 원격 fetch를 하지 않아 실제 원격의 최신 상태는 미확인이다.

점검 시작 시 tracked 변경은 README.md, REPORT_AGENT.md, config.yaml 3개, diff 합계 66 insertions / 1 deletion이었다. 코드의 tracked diff는 없었다. 설정 diff는 allowed host `.201 → .3`, 문서 diff는 이관 기록이다.

기존 미추적 항목은 TCP_UDP_FAULT_EXPERIMENT.md, TIME_SYNC_RECOVERY_C.md, config.iperf-current.yaml, 10/13 실험 폴더, 10/14 검증 JSON 4개, netdoctor-migration-20261126/다. 이번 보고서도 새 미추적 파일로 추가된다. 이 자료는 아직 전부 원격 보존됐다고 볼 수 없다.

검토한 보고서는 README, REPORT_AGENT, IPERF3_AGENT_AUDIT, IPERF3_AGENT_INTEGRATION, TCP_UDP_FAULT_EXPERIMENT, TCP_UDP_API_CONTRACT, TCP_UDP_SCHEMA_INTEGRATION, TIME_SYNC_RECOVERY_C 및 이관 폴더의 결과·검증·초기설정 스크립트다. `TIME_SYNC_REPORT_C.md`는 현재 파일과 이관 manifest에 없다. 그 파일이 원래 존재했는지는 제공된 증거로 확인되지 않는다.

10/08 초기 audit의 미구현 항목은 10/09 구현과 10/14 상세 계약으로 진행됐다. 과거 문서의 당시 상태를 현재 상태로 해석하지 않았다. 현재 README/REPORT는 11/27 경로 수정과 #44 재연동 결과가 아직 반영되지 않았다.

## 10. Collector 구현 상태

아래 표의 구현·테스트·통합은 각각 별도 증거다. TESTED는 이번 격리 테스트와 과거 증거를 포함하며, INTEGRATED에는 현재 GET으로 확인한 #44도 사용했다.

| 기능 | 코드 | 테스트·로컬 증거 | 서버 통합 상태 |
|---|---|---|---|
| Network Information | IMPLEMENTED | TESTED, 실제 collect에서 enp1s0/.4 반환 | INTEGRATED, Agent metadata/#44 |
| Gateway Ping | IMPLEMENTED | TESTED parser, 현재 별도 Ping 3회 | INTEGRATED #44 |
| Internet Ping | IMPLEMENTED | TESTED parser | INTEGRATED #44, 이번 외부 Ping 미실행 |
| DNS | IMPLEMENTED | TESTED, 현재 system/Google 성공, Cloudflare 실패 | PARTIAL #43/#44 및 현재 소규모 질의 |
| Traceroute | IMPLEMENTED | TESTED parser | INTEGRATED #44 |
| HTTP | IMPLEMENTED | TESTED parser | INTEGRATED #44 |
| TShark TCP Summary | IMPLEMENTED | TESTED parser, dumpcap 인터페이스 조회 가능 | INTEGRATED #44, 표본 31개로 PARTIAL 품질 |
| iperf3 TCP | IMPLEMENTED | TESTED, #43 실측 summary 보존 | INTEGRATED #43, 현재 재실측은 5201 차단 |
| iperf3 UDP | IMPLEMENTED | TESTED, #42와 10/13 과거 UDP 성공 증거 | PARTIAL, 상세 계약 성공값의 운영 통합은 미완료 |
| Measurement JSON | IMPLEMENTED | TESTED Schema 1.0 / 상세 27필드 | INTEGRATED #43/#44 |
| Registration | IMPLEMENTED | TESTED API mock | INTEGRATED 11/27 HTTP200 및 현재 Agent GET |
| Upload | IMPLEMENTED | TESTED payload/422 | INTEGRATED #44, 오늘 POST 0회 |
| Pending Queue | IMPLEMENTED | TESTED 오프라인 보존·재전송 | INTEGRATED 과거 0→1→0, 현재 0 |
| Error Handling | IMPLEMENTED | TESTED timeout/오류/partial/null | PARTIAL 운영 예산·중복 방지 보완 필요 |

Collector는 순차 실행되며 일반 Collector 뒤에 TCP→UDP를 실행한다. 실패한 Collector의 지표는 null과 상태로 남는다. DNS 화면 출력은 부분 실패에도 `dns: OK`가 될 수 있지만 JSON collector_status에는 partial이 기록된다.

Interface 탐지는 default route 기준이다. 현재 default route와 diagnostic target 경로가 같은 인터페이스라 오캡처 근거는 없다. 향후 다중 NIC/VPN 환경은 대상 경로와 캡처 인터페이스를 추가 대조해야 한다.

## 11. TCP/UDP 상세 계약

Measurement schema는 1.0, 상세 마커는 `iperf-summary-v1`다. 현재 SERVER-B `ThroughputMetrics`는 27필드, additionalProperties=false이며 보존한 OpenAPI fixture와 동일하다. TargetProfile도 10/14 기준 schema와 동일하고 port는 `target_profile.iperf_port`에 있다.

| 구분 | 수집·직렬화되는 필드 |
|---|---|
| TCP | tcp_target_mbps, tcp_sender_mbps, tcp_receiver_mbps, tcp_retransmits, tcp_requested_duration_seconds, tcp_duration_seconds, tcp_streams, tcp_test_status |
| UDP | udp_target_mbps, udp_sender_mbps, udp_receiver_mbps, udp_jitter_ms, udp_lost_packets, udp_total_packets, udp_receiver_packets, udp_loss_pct, udp_requested_duration_seconds, udp_duration_seconds, udp_streams, udp_datagram_bytes, udp_test_status |
| 공통 | iperf_contract_version, test_direction, iperf_version, test_status |
| receiver alias | tcp_mbps=tcp_receiver_mbps, udp_mbps=udp_receiver_mbps |
| 대상 | target_profile.iperf_host / iperf_port |

Sender는 sum_sent, receiver는 sum_received에서 파싱한다. UDP는 sender나 legacy sum으로 receiver를 대체하지 않는다. packet 분모는 iperf3 3.20/단일 stream/omit=0에서 검증한 규칙을 사용하고, receiver packet counter를 별도로 보존한다. 다른 버전·불일치에서는 분모를 null로 둘 수 있다. reported loss를 강제로 재계산하지 않는다.

실패한 protocol의 실측값은 null이며 알려진 target/duration/streams는 유지한다. TCP 성공·UDP 실패는 partial이며 TCP 값을 보존한다. optional 지표 누락, 0 표본, invalid number, timeout, alias 일치, 422 queue 보존을 기존 테스트에서 검증했다. #43 현재 GET의 27개 throughput 값은 로컬 원본과 동일하다.

| 파일 | SHA-256 |
|---|---|
| TCP_UDP_API_CONTRACT.md | `eb1bbeb76cd753fa6f521ba0750730f62871c65c4b267a7d92570698a33af078` |
| throughput_full.server-reference.json | `7c43f7bba999c42029a2b28cd9b74041605fc2e28fb7a1dd2e22eb2f1d263cca` |
| fixtures/throughput_server_openapi.json | `9550084a026e413850c54c6491c36671b2fbb9b17255a8c9f6e213404819d915` |

앞의 계약·reference 해시는 10/14 수신 기록과 일치한다. 별도 송신자 체크섬은 제공되지 않아 송신자 원본 인증은 미확인이다.

## 12. Measurement #43 UDP 실패

근거는 `data/validation/tcp_udp_schema_2026-10-14_measurement.json`, server_checks/final_checks와 TCP_UDP_SCHEMA_INTEGRATION.md다. 서버의 #43은 현재 HTTP200이며 target_profile, network, collector_status, throughput이 로컬 원본과 같다.

| 항목 | 확인된 사실 |
|---|---|
| Measurement timestamp | 2026-10-14 22:32:53.729192 KST |
| TCP 시작 / 소요 | 22:33:18.301092 / 3.048525438초 |
| TCP 결과 | exit0, Target5 / Sender5.241903258692798 / Receiver5.24022844440713 Mbps, retransmits0 |
| TCP 종료 추정 | 22:33:21.349617 KST |
| UDP 시작 / 소요 | 22:33:21.349855 / 0.007296231초 |
| UDP 결과 | exit1, connection_failed, test_start·sender/receiver summary 없음 |
| TCP→UDP 간격 추정 | 약 0.238ms. 시작 wall-clock과 경과시간을 조합한 추정이며 별도 종료 timestamp 기록은 없음 |
| Upload | HTTP200, 당시 약 60.967초, partial 저장 |

기록된 실제 명령은 아래와 같다. 이번에는 실행하지 않았다.

```text
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -J --connect-timeout 2000 -t 3 -b 5M
iperf3 -4 -c 192.168.0.201 -p 5201 -P 1 -J --connect-timeout 2000 -u -t 3 -b 2M
```

**확인된 실패 단계**는 정상 UDP receiver summary를 얻기 전의 연결 실패 분류와 exit1이다. UDP 성능값은 null이다. 전체 원시 stdout/stderr 및 JSON error 문장은 이 실행의 보존 파일에 없다. 저장된 것은 version/test_start/end의 제한된 summary와 분류다. C의 현재 journal에도 10/14 실행 원문이 없고 SERVER-B 당시 service journal은 제공되지 않았다.

**가능성이 있는 원인**은 TCP 종료 직후 iperf listener의 재시작·일회성 종료·동시성/보호 처리로 생긴 연결 공백이다. 당시 TCP 성공과 직후 짧은 실패가 이 후보와 양립하지만 원인을 확정할 근거는 부족하다. 일반적인 UDP 경로/정책 문제도 로그로 배제되지 않았다.

**현재 확인할 수 없는 내용**은 구체적인 syscall 오류, 연결 거부·busy·보호 거부의 원문, SERVER-B listener/restart 상태, UDP 데이터 전송 시작 여부와 특정 방화벽 규칙이다. B에서 2026-10-14 22:33:18~22:33:22 KST의 로그와 unit ExecStart/Restart/one-off 설정, 보호 이벤트를 조회해야 한다. 로그가 소실됐다면 그 한계를 유지하고 이후 승인된 단독 시험에서 증거를 확보한다.

현재 코드에는 TCP→UDP 사이 sleep이 없다. 10/14 이후 코드 commit·tracked 코드 변경도 없다. 10/13 standalone 실험의 cooldown 1초는 그 데이터셋의 당시 조건이며 Agent의 #43 간격과 다르다. 이것만으로 cooldown 추가의 필요성을 확정하지 않는다.

이후 서버에는 #44만 추가됐고 iperf3는 skipped다. 로컬 자료에서도 #43 이후 UDP 성공·재시험은 발견되지 않았다. 성공 증거는 실패 이전 #42와 10/13의 UDP 12회+복구1회다. 별도 SERVER-B UDP 원인 보고서는 이 대화에 전달되지 않았다.

## 13. TShark와 개인정보

현재 capture window는 5초, 코드 clamp는 1~30초다. default route interface를 넘기며, BPF는 지정 diagnostic URL의 첫 IPv4와 port에 대한 `tcp and host <IPv4> and port <port>`다. dumpcap은 duration 제한을 사용하고 packet-count 제한은 없다. parser display filter는 tcp다.

dumpcap stdout을 tshark stdin에 연결하고 분석 필드 5개만 추출한다. curl은 같은 주소로 `--resolve`를 지정해 요청 1회를 발생시킨다. 요청 timeout은 duration, wrapper timeout은 duration+2초, parser 대기는 duration+5초, capture 종료 대기는 2초다. raw packet 파일은 생성하지 않고 결과 JSON에는 집계값만 들어간다.

재전송은 normal/fast retransmission 필드 중 하나가 있는 행을 1회로 세고, captured row 수를 분모로 백분율을 계산한다. Duplicate ACK, RST, Zero Window도 별도 count다. Agent에는 low_sample 임계값 판정이 없고 Server Health Score에 반영된다.

과거 #41은 일회성 20초·추가 요청으로 136개였으며 기본 구현 변경은 없었다. #42 27개, #43 30개, 현재 조회한 #44 31개다. #44 Health Score는 TCP low_sample=true, Overall quality=low_confidence, coverage0.95, score100이다. 새 네트워크에서도 저표본 제한이 남아 있다.

이번에는 인터페이스 목록·권한과 코드·기존 집계만 확인했다. 새 packet capture는 0회다. 향후 표본 정책을 정할 때 동일 진단 대상·요청 수·바이트/시간 한도를 고정하고 표본 수와 저신뢰 플래그를 함께 보존해야 한다.

## 14. netem과 장애 실험 도구

현재 enp1s0의 root qdisc는 pfifo_fast, lo는 noqueue다. 활성 netem은 없다. sch_netem 모듈 파일은 존재한다.

`scripts/fault_test.sh`는 Interface 인자와 실제 default route를 대조하고 기존 netem 또는 낯선 qdisc를 거부한다. noqueue/fq_codel만 허용하므로 현재 pfifo_fast에서는 normal/latency/loss/mixed 경로를 거부한다. reset은 기존 netem 여부를 보고 삭제하므로 실제 적용 없이 실행하지 않았다.

| 기능 | 코드 확인 |
|---|---|
| Delay | latency 200ms |
| Loss | 10% |
| Mixed | delay100ms + loss5% |
| Jitter | 이 범용 스크립트에는 없음. 10/13 전용 실행기에 delay50ms±20ms 조건 존재 |
| Reset | root netem 삭제 |
| 종료 복구 | EXIT/INT/TERM trap, SIGKILL·전원 단절에는 실행 보장 없음 |
| Interface 탐지 | 인자로 지정하고 default route와 검증, wlp1s0 하드코딩 없음 |
| 관리 연결 영향 | 해당 interface의 egress 전체에 적용돼 SSH·NTP·업로드에 영향 가능 |

기존 스크립트를 현재 인터페이스에서 그대로 장애 실험에 사용할 준비는 되지 않았다. 현재 baseline qdisc의 정확한 복구, 소유한 netem만 제거하는 검증, 원격 세션 단절 시 복구 수단, 신규 데이터 저장 경로를 먼저 설계해야 한다. 단순 allowlist 확장만으로 안전성이 입증되지 않는다.

## 15. Service 및 Timer

Agent service는 존재하고 inactive(dead), Result=success, 마지막 journal 실행은 2026-11-27 11:26:57~11:27:25 KST다. 등록 HTTP200, `Upload: 1 sent, 0 pending`이 기록돼 있고 서버 #44의 시각과 일치한다. ExecMainStart/Exit timestamp 필드는 현재 비어 있으므로 최근 실행 시각은 journal과 서버 기록을 사용했다.

WorkingDirectory와 ReadWritePaths는 현재 프로젝트/data 경로다. ExecStart는 `/usr/bin/python3 -m netdoctor.main diagnose`, User=ikeawolf, SupplementaryGroups=wireshark, EnvironmentFile=/etc/netdoctor-agent.env, TimeoutStartSec=180이다.

Timer는 disabled/inactive, Trigger=n/a, list-timers에 예약 실행 항목이 없다. 자동 업로드는 예약돼 있지 않다. service/timer와 chrony의 NeedDaemonReload=yes 경고는 발견된 유지보수 항목이다. 이번에는 상태 조회만 했다.

최근 Agent journal에 422·업로드 timeout은 보이지 않았다. 최신 #44의 AI Diagnosis는 available=false, error=`ConnectError: [Errno 113] No route to host`, model=qwen3.5:4b-q4_K_M이다. 저장·Rule 경로는 성공했고 이 AI 연결 오류는 SERVER-B→추론 서버 경로 조사 대상으로 전달해야 한다.

## 16. Pending Queue와 전송 안정성

pending JSON은 0개다. `.gitkeep`만 존재한다. 마지막 확인된 성공 업로드는 11/27 11:27:25 KST journal이며 서버 #44 created_at은 11:27:21.974918 KST다. 오늘 기존 조회의 최신 ID는 44다.

과거 기록에는 초기 10초 POST timeout 후 실제 저장을 읽기 대조해 queue를 정리한 이력과 등록 링크 속도 타입의 422 수정 이력이 있다. 현재 업로드 timeout은 120초다. 이번 테스트에서 422 시 queue 원본 보존이 통과했다.

현재 코드는 파일 저장 후 성공 HTTP에만 unlink하지만, queue 쓰기는 최종 경로에 직접 수행되고 upload의 claim/lock 및 idempotency key는 없다. process kill 중 부분 파일, 동시 diagnose/upload, 서버 저장 뒤 응답 timeout에 대한 일반적인 중복·재시도 위험은 코드상 남아 있다. 서비스 180초 안에 일반 진단과 최대120초 POST를 여러 건 처리할 예산도 보장되지 않는다.

향후 pending이 생기면 agent_id+timestamp로 기존 저장 여부와 metrics를 먼저 조회하고, 모호한 POST 결과에 즉시 일괄 재전송을 적용하지 않는 절차가 필요하다. 장기적으로 원자적 queue 저장·전송 직렬화·서버 중복 방지를 별도 변경으로 검토한다. 현재 데이터 손실이나 대기 중 과거 데이터는 발견되지 않았다.

## 17. 기존 실험 데이터 보존

이관 manifest와 현재 파일을 비교했다. 코드18개, tests4개, fixture10개, scripts3개, systemd2개 및 **data110개**가 원본 내용과 일치했다. 비교 대상에서 venv/Git/runtime cache는 제외했다. 원본 대비 변경된 프로젝트 파일은 이미 존재하던 README.md, REPORT_AGENT.md, config.yaml 3개이며 누락 파일은 없었다.

원본 tar.gz의 regular file 1,220개와 symlink5개를 manifest와 대조해 일치했다. 압축본 SHA-256도 이관 기록의 `92f1731dde2eb252f9162e3798563cc31d11ee93f86243a518bc7af9304a5936`과 일치한다.

### A. 기존 20건 장애 실험

`data/experiments/final_four_conditions_2026-09-28.json`에 NORMAL/LATENCY/LOSS/MIXED 각5건, 서버 ID21~40 총20건이 있다. SHA-256은 `467764a4dde0e0c55f7213457740fa12ee7edb7e48f234d34c36149a18b65251`로 과거 기록과 같다. 조건·통계는 REPORT_AGENT.md 19절에 보존돼 있다. 이 데이터셋의 독립 CSV는 현재 파일·이관 manifest에 없다.

현재 API에서 20건 전부 조회되며 로컬의 주요 Ping/DNS/HTTP/TCP 값도 20/20 일치했다. 추가로 ID21~42 전체22건의 API 응답을 10/14 기준과 같은 `score_version=health-score-v1.1`, 정렬 key·compact JSON·UTF-8 방식으로 SHA-256 계산해 **22/22 일치**했다.

### B. TCP/UDP 장애 반응 실험

`data/experiments/tcp_udp_fault_comparison_2026-10-13/`에 NORMAL/DELAY/JITTER/LOSS 각3세트 총12세트와 복구1세트가 있다. TCP12+UDP12, 복구 TCP1+UDP1로 원본26개다. raw_manifest의 SHA-256이 **26/26 일치**했다. 측정·통계·복구 JSON/CSV, 설정, qdisc snapshot, 원본 stderr 및 보고서가 보존돼 있다.

measurements.csv는 12행, recovery CSV는 1행이다. 조건별 TCP receiver/retransmits 및 UDP receiver/jitter/loss의 평균·표본SD를 현재 JSON에서 재계산해 저장 통계와 일치했다. 당시 실험은 실패·재시도0, 서버 업로드0으로 기록돼 있다.

현재 환경의 신규 데이터셋은 별도 날짜 폴더를 사용하고 IP/interface/매체/링크속도/MTU/목표전송률/시간/stream/버전/qdisc/조건/동기화/순서/반복/실패까지 함께 기록해야 한다. 과거 데이터셋의 값과 설정은 비교 자료로 보존한다.

## 18. 테스트와 검증 범위

현재 venv Python으로 unittest discover를 실행했다. 테스트 프로세스에서 실제 subprocess 실행을 차단하고 socket 접속은 loopback만 허용했다. API mock은 임시 로컬 HTTP 서버, queue는 임시 디렉터리를 사용했다.

결과는 **discovered80 / run80 / success80 / failures0 / errors0 / skipped0**다. 기존50개와 상세 계약30개가 존재한다. Parser, schema, receiver alias, UDP 분모, null/0, timeout·부분성공, 잘못된 JSON, allowlist·설정, API payload, HTTP422·queue 보존·재전송을 포함한다. Interface 자동 탐지의 실 시스템 경로는 별도 `interface.collect()` 읽기 실행으로 확인했다.

Agent와 tests의 Python22개를 AST 파싱했고 `bash -n scripts/fault_test.sh`, `git diff --check`도 통과했다. 테스트 통과를 실제 UDP 송수신 검증으로 해석하지 않는다. 이번 실제 TCP/UDP 부하 시험은 0회다.

## 19. 발견된 문제와 제한

1. SERVER-C→B TCP5201 timeout으로 현재 UDP/TCP 실측을 재개할 수 없다. B의 listener·보호·방화벽 조회가 선행돼야 한다.
2. Dashboard TCP3001도 timeout이다. 발표용 UI 확인에 필요한 서버 측 준비가 남았다.
3. #43 연결 실패의 원시 stdout/stderr/error와 B 당시 로그가 없어 원인 확정이 어렵다. 새 sleep 추가의 근거가 확보되지 않았다.
4. #44 AI는 No route to host로 unavailable이다. Agent 업로드·저장 성공과 별도로 B의 추론 서버 연결을 복구할 필요가 있다.
5. 기본 TShark31개 저표본, DNS Cloudflare 결측이 계속된다. 소규모 직접 dig는 `1.1.1.1#53: connection refused`였다. 거부를 만든 장비·정책은 미확정이다.
6. 새 Ethernet baseline은 pfifo_fast이며 기존 장애 스크립트의 허용 범위 밖이다. SIGKILL 복구·관리 경로·정확한 qdisc 복원도 검토해야 한다.
7. chrony·Agent unit의 NeedDaemonReload 경고가 있다. 현재 로드된 Agent 경로는 맞다.
8. 운영 주소·현 경로와 일부 기본값·예제·문서가 다르고, 현재 IP는 DHCP라 장기 고정 여부를 별도 확인해야 한다.
9. 중요한 실험/검증 자료가 미추적 상태다. 이관 백업과 해시는 정상이나 원격 보존 여부는 미확인이다.
10. 전송 중복 방지·queue 동시성·180초 실행 예산은 후속 안정성 과제다. 현재 pending0이다.
11. 100Mbps 협상 원인, NTS-KE 근본 원인, 옛 컴퓨터의 현재 실행 상태는 직접 확인되지 않았다.
12. editable packaging이 백업 폴더까지 발견한다. 실행 테스트는 통과했으며 배포 metadata 범위를 정리할 여지가 있다.

## 20. P0~P3 작업과 개발 순서

| 우선순위 | 작업 | 완료 기준 |
|---|---|---|
| P0 | B의 5201 listener·C(.4) 허용 범위·지속 실행/보호 정책 조사 | C→B TCP5201 연결 성공, UDP 시험 전 서버 준비 확인 |
| P0 | 실험 원본/미추적 파일의 보존 경로 확인 | checksum 포함 별도 백업, 공개할 파일과 비공개 증거의 보존 범위 확정 |
| P0 | 향후 unit 실행 전 NeedDaemonReload 경고 검토 | 디스크/로드 설정 대조 후 필요한 운영 조치와 경로 확인 |
| P1 | B의 #43 당시 로그·restart/one-off·보호 정책 조사 | 확인 사실·미확인 원인 문서화, 증거에 근거한 수정 여부 결정 |
| P1 | UDP 단독→TCP/UDP 순차 실측→상세 계약 저장 | 각 단계 1회부터 시작, receiver/count/duration/null을 원본과 API로 대조 |
| P1 | 현재 환경 baseline·표본 정책·Collector 정확성 | 고정된 시험 조건, sample/quality 포함, DNS 거부·TShark 표본 제한 설명 |
| P1 | 새 Ethernet 장애 도구 준비 | baseline 복구·관리 연결 영향·비정상 종료 복구 확인 후 실험 |
| P1 | B→추론 서버 연결 조사 | 새 AI 실행 전 연결 경로 복구 및 #44 실패 설명 |
| P1 | queue 원자성·직렬화·중복 방지 및 service 예산 검토 | timeout 후 저장 대조와 동시 실행의 일관성 검증 |
| P2 | Dashboard 복구·브라우저 확인, 발표 그림·터미널 정리 | 발표 경로에서 실측 근거를 조회하고 환경·시각·단위를 표시 |
| P2 | 운영 가이드·현재 예제·packaging 정리 | 현 경로/.3 안내, historical profile 식별, 배포 대상 한정 |
| P2 | DHCP 주소 유지 계획·100Mbps 협상 점검 | IP 변경 시 UFW/API 대상 재확인 절차, 협상 조건 기록 |
| P3 | 멀티 Agent·장기 시각화/확장 | 12월 발표 핵심 검증 완료 이후 별도 설계 |

기존 Backend 연결·시간 동기화·데이터 해시에서는 현재 P0 장애가 발견되지 않았다. P0의 5201 항목은 신규 성능 실험을 막는 문제다. 준비 순서는 B 읽기 조사 → 필요한 복구 → UDP 단독 → TCP→UDP → 상세 Measurement round-trip → 현재 baseline → 장애 실험 → 발표 검증으로 제안한다.

## 21. 신규 실험 준비 상태

다음은 계획이다. 파일 경로가 확정되지 않은 B 측 구현 파일은 이름을 추측해 기재하지 않았다. 새 측정은 과거 원본을 갱신하지 않고 새로운 timestamp/실험 폴더/서버 행으로 보존한다.

| 작업 | 현재 상태·선행 조건 | 예상 변경 파일·산출물 | 예상 부하 | 기존 데이터 영향 / 위험 / 차단 요인 |
|---|---|---|---|---|
| A. B 통신 복구 | Backend READY, 3001/5201 PARTIAL | 필요 시 B의 실제 unit/UFW/배포 설정 | health/연결 확인 정도 | 기존 DB 유지, 현 timeout 원인 조회 필요 |
| B. Agent 주소 | READY, env/production/current profile .3 적용 | 추후 .env.example·기본 allowlist·README 정리 | 없음 | 과거 fixture/profile 별도 보존, 현재 운영 주소 수정 불필요 |
| C. 기존 ID 등록·갱신 | INTEGRATED, 11/27 metadata 갱신 확인 | 후속 승인된 일반 진단 시 등록/새 행 | 일반 Collector+HTTP | 오늘 재등록 불필요, 중복 실행 방지 필요 |
| D. UDP 단독 Smoke | BLOCKED, B TCP/UDP5201과 정책 확인 | 새 날짜의 UDP summary·실행 시각·오류 분류 | 2Mbps×3초, 명목 약0.75MB+overhead | 원본 유지, listener/방화벽 준비 미확인 |
| E. TCP→UDP 순차 | BLOCKED, D 성공 및 B 로그 관찰 준비 | 새 실행 로그·각 단계 시작/끝·간격 | TCP5Mbps×3초+UDP2Mbps×3초, 명목2.625MB+overhead | #43 값 보존, 근거 없는 cooldown·연속 재시도 지양 |
| F. 상세 Measurement | PARTIAL, E 성공·현재 계약 유지 | 새 validation JSON·서버 신규 ID | 일반 진단+E, POST 응답 최대120초 | 과거 행 보존, timeout 시 GET 대조 필요 |
| G. TCP/UDP Lab Rule 데이터 | PLANNED, B Rule 계약·목적·baseline 합의 | 새 데이터셋과 B 측 별도 Rule 검증 산출물 | 조건·반복 수에 비례 | 기존 점수 backfill 없이 별도 평가, 현재 새 Rule 통합 미확인 |
| H. 현재 정상 baseline | PLANNED, 동기화·5201·표본 조건 고정 | `data/experiments/<새 날짜·목적>/` 계획 | 소수 반복부터 산정 | 옛 Wi-Fi와 혼합하지 않음, 실패/null 포함 필요 |
| I. 최종 장애 실험 | BLOCKED, H와 안전한 qdisc 복구·관리 수단 | 신규 실행기·조건·원본·CSV·통계 | enp1s0 egress 전반에 영향 | SSH/NTP/API 영향, 현재 스크립트 pfifo_fast 거부 |
| J. 발표 자료 | PARTIAL, 기존 자료 사용 가능·새 결과는 H/I 이후 | 터미널 출력·도표·원본 경로 | 기존 자료 가공은 부하 없음 | Dashboard 복구/AI 상태 설명과 환경 날짜 표시 필요 |

제안 일정은 12월 발표일을 확인해 조정한다. 11/29 조사 결과 공유 후 가장 먼저 B의 5201과 AI 경로를 점검하고, 이어서 승인된 정상 실측과 상세 저장 검증을 끝낸다. 그다음 새 baseline/장애 데이터와 재현성·복구 확인을 진행하고 발표 전에는 구현 범위를 고정해 터미널·Dashboard·원본 자료를 대조한다. 멀티 Agent 개발은 후순위다.

## 22. SERVER-B에 전달할 현재 연결 정보

```text
점검일 2026-11-29 KST
SERVER-C hostname ikeawolf-server-c
SERVER-C IPv4 192.168.0.4/24 (DHCP)
Interface enp1s0 / Ethernet / 100Mbps Full Duplex / MTU1500
SERVER-B 확인 주소 192.168.0.3
B 경로 192.168.0.3 dev enp1s0 src 192.168.0.4
Backend TCP8000 및 health/인증 GET HTTP200
Dashboard TCP3001 timeout
iperf3 TCP5201 timeout, UDP 성능시험 미실행
Agent ID 549dc09b-4438-4e02-ad3b-2e70c4110b95
현재 프로젝트 /home/ikeawolf/NetDoctor-Agent
현재 data /home/ikeawolf/NetDoctor-Agent/data
Agent 마지막 Measurement #44 / 2026-11-27 11:26:57 KST
측정 목록 ID10~44 총35건, pending0
#44 AI available=false / ConnectError [Errno113] No route to host
iperf3 client3.20 / TCP5Mbps UDP2Mbps / 각3초 / 1stream / C→B
시간 sync=yes / Leap Normal / 일반NTP / selected time.cloudflare.com
Timer disabled/inactive, iperf_enabled=false, netem 없음
```

B 담당자에게 현재 5201 listener·C(.4)용 TCP/UDP 허용·one-off/restart/보호 설정과, #43의 2026-10-14 22:33:18~22:33:22 KST 로그 및 B→추론 서버 경로를 요청하면 된다. B의 내부 구성은 그 서버에서 읽기 점검 후 조치 범위를 결정한다.

최종적으로 Agent 코드·계약·원본 자료·기본 연결은 개발 재개에 사용할 수 있다. 상세 UDP 성공 저장과 최종 장애 실험의 재개 조건은 아직 충족되지 않았다. 감사 중의 임시 조회·검증 파일은 `/tmp/netdoctor-relocation-audit-20261129-axlifnu3/`에 있으며 영구 실험 원본은 기존 data에 보존돼 있다.
