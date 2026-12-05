# SERVER-C 환경 복구 및 TCP/UDP 상세 통합

2026-11-29 20:35 KST 이후 진행했다. **TCP/UDP 상세 수집·저장·조회 통합 PASS, 전체 WARNING**이다. 새 Measurement는 **#45**이며 TCP·UDP 모두 ok다. 실제 Ethernet 장애 실험 지원은 qdisc 복구 검증이 더 필요하다.

## 현재 환경과 연결

SERVER-B 담당자의 복구 결과를 전달받은 뒤 SERVER-C에서 독립 확인했다. `.3:8000`, `.3:3001`, `.3:5201` TCP 연결 성공, Backend `/health`와 Dashboard 루트 HTTP200, 인증 Agent·Measurement 조회 HTTP200이었다. SERVER-B의 시간 설정은 C에서 직접 조회하지 않았으며 이번 실측의 C는 synchronized=yes/Leap Normal이다.

SERVER-C는 `192.168.0.4/24`, Ethernet `enp1s0`, 100Mbps Full Duplex, MTU1500이다. SERVER-B 경로와 default route 모두 enp1s0를 사용하며, B는 같은 subnet의 직접 경로다. 기존 Agent ID `549dc09b-4438-4e02-ad3b-2e70c4110b95`를 확인했다.

환경파일은 root:root0600이고 URL은 `http://192.168.0.3:8000`, DATA_DIR은 `/home/ikeawolf/NetDoctor-Agent/data`, API Key는 설정돼 있다. 실제 키는 로그·보고서에 출력하지 않았다.

## 최소 설정 정리

- `netdoctor/collectors/throughput.py`의 기본 ALLOWED_HOSTS를 `.3`으로 변경했다.
- `netdoctor/config.py`는 같은 상수를 기본 allowlist에 재사용하도록 했다. 현재 config가 누락된 경우에도 구주소를 기본 허용하지 않는다.
- `.env.example`의 Backend 주소를 `.3:8000`으로 갱신했다.
- 기존 mock 테스트의 실행 대상은 `.3`으로 조정했고, 기본 대상 제한과 현재 profile의 비활성·부하 제한 회귀 테스트 2개를 추가했다.

기존 `config.yaml`과 `config.iperf-current.yaml`은 이미 `.3` 허용, 5201, TCP5Mbps/UDP2Mbps·각3초로 설정돼 있었다. production host=null/enabled=false와 current profile enabled=false를 유지했고 이번 프로세스의 config만 일회성 enabled=true로 사용했다. 과거 profile `config.iperf-smoke.yaml`, fixtures, 계약 예제, 실험 실행기와 원본 데이터는 보존했다. 현재 시험에 사용한 allowlist는 `.3` 한 주소다.

Network Information은 실제 default route를 탐지하고 Ping은 그 결과의 Gateway를 사용한다. TShark는 같은 enp1s0를 받고 iperf3는 `.3`의 실제 경로를 사용했다. 운영 코드·범용 fault script에서 wlp1s0 하드코딩은 발견되지 않았다. 역사적 실험 실행기는 과거 환경 기록으로 남아 있다.

## systemd 재로딩

디스크 unit과 로드된 User/ExecStart/WorkingDirectory/ReadWritePaths/EnvironmentFile을 대조했다. Agent 경로는 현재 프로젝트, chrony ExecStart는 배포된 chronyd-starter, User는 _chrony로 일치했다. unit 구문을 검증한 뒤 `systemctl daemon-reload`를 실행했다. 이후 Agent service/timer·chrony의 NeedDaemonReload는 모두 no다.

chrony PID6622는 유지됐고 서비스 재시작은 0회다. Agent service는 inactive, timer는 disabled/inactive다. 실측은 일반 사용자·wireshark 보조 그룹으로 기존 registration/diagnose/queue/client.upload 진입 함수를 사용했다.

## qdisc 조사와 격리 검증

실제 enp1s0는 root pfifo_fast, handle0, bands3, 표준 priomap이다. 시스템 default_qdisc는 fq_codel이어서 단순 root 삭제가 원래 pfifo_fast를 복구한다고 보장할 수 없다.

root 전용 독립 network/mount namespace에 dummy `audit0`를 만들었다. pfifo_fast→netem→root 삭제→pfifo_fast 재생성을 시험했다. dummy의 root 삭제 결과는 noqueue였고 명시적 pfifo_fast 재생성에는 자동 handle이 부여됐다. 이 결과로 실제 Ethernet의 원본 handle0 및 전체 상태 복구가 검증됐다고 볼 수 없다.

범용 fault script를 같은 격리 환경에서 실행해 pfifo_fast와 미지원 tbf를 exit2로 거부하고 qdisc·진단 실행을 변경하지 않는 것을 확인했다. 초기 격리 검증은 namespace의 sysfs 가시성 문제로 중단됐고, private mount namespace 안에 sysfs를 마운트한 뒤 검증을 완료했다. 이 준비 단계에서 실측·POST는 실행되지 않았다.

따라서 이번에는 fault script의 허용 범위를 확장하지 않았다. **운영 enp1s0의 netem 주입은 0회**다. 실제 qdisc의 전후 JSON도 동일했다. SSH와 같은 관리 연결의 egress도 영향받을 수 있어 다음 변경에서는 다음 조건을 충족해야 한다.

- 실제 default route 및 Interface 검증과 변경 전 전체 qdisc·filter 상태 보존.
- 격리 환경에서 복원 명령과 복원 후 설정 대조를 먼저 통과.
- 미지원 상태·낯선 netem·동시 실행 시 변경 전 중단.
- 소유한 설정만 정리하는 signal 처리와 독립 복구 수단.
- 원격 관리 경로를 분리하거나 검증된 관리 트래픽 제외·시간 제한·복구 경로 확보.

기존 script의 EXIT/INT/TERM trap은 SIGKILL·전원 단절의 복구를 보장하지 않는다. 복구를 입증할 때까지 운영 장애 적용을 보류한다.

## UDP 단독 Smoke Test

실행은 **1회**, 2026-11-29 20:39:34.789767~20:39:37.798749 KST다. 명령은 아래와 같다.

```text
iperf3 -4 -c 192.168.0.3 -p 5201 -P 1 -J --connect-timeout 2000 -u -t 3 -b 2M
```

| 항목 | 결과 |
|---|---|
| Exit code / stderr / JSON error | 0 / 빈 문자열 / null |
| Receiver Mbps | 2.0026701842746935 |
| Jitter ms | 0.02626913592662246 |
| Lost / Total packets | 0 / 519 |
| Loss percentage | 0% |

시작·종료 timestamp, 명령, 소요시간, return code, stderr 원문과 JSON error를 로컬 증거에 저장했다. stdout에서는 client version/test_start와 sender/receiver 요약을 보존하고 session cookie·connection 식별자는 제외했다. 실패 재시도는 0회다.

이번 성공은 현재 `.3` 서버와 유선 환경의 결과다. #43의 구주소·구환경 연결 실패 원인은 당시 원시 오류와 B 로그가 없어 여전히 미확정이다. 실패를 근거 없이 sleep으로 우회하는 변경은 하지 않았다.

## 전체 진단과 상세 Measurement #45

UDP 단독 성공 후 전체 진단을 **1회** 실행했다. Measurement timestamp는 `2026-11-29T11:39:37.963885+00:00`이다. 등록 HTTP200, TCP 시작20:40:02.904195/종료20:40:05.914935, UDP 시작20:40:05.916130/종료20:40:08.929050 KST로 순차 실행됐다. 두 iperf exit는0, stderr는 빈 문자열, JSON error는 null이다.

| 상세 항목 | TCP | UDP |
|---|---:|---:|
| Target Mbps | 5 | 2 |
| Sender Mbps | 5.23940103771096 | 2.003001122089165 |
| Receiver Mbps | 5.2387536084077775 | 2.0027202182570414 |
| Requested seconds | 3 | 3 |
| Receiver seconds | 3.002363 | 3.001965 |
| Streams | 1 | 1 |
| Status | ok | ok |
| Retransmits | 0 | 해당 없음 |
| Jitter ms | 해당 없음 | 0.021665299997132167 |
| Lost / Total / Receiver packets | 해당 없음 | 0 / 519 / 519 |
| Loss percentage | 해당 없음 | 0% |
| Datagram bytes | 해당 없음 | 1448 |

공통 값은 `iperf-summary-v1`, `agent_to_target`, client `iperf 3.20`, overall test_status=ok다. TCP/UDP legacy alias는 각각 receiver 필드와 정확히 같고 target port는 `target_profile.iperf_port=5201`이다. Sender/receiver 값을 서로 대체하지 않았다.

Measurement POST는 20:40:08.933789~20:40:45.856961 KST, 약36.923초, **HTTP200**, 요청 **1회**다. 응답 ID45와 독립 GET HTTP200을 확인했다. 27개 throughput 필드, network, target_profile, collector_status 및 계약에 포함된 다른 metrics가 모두 일치했다. Server가 기존 계약상 제외하는 DNS 보조 query_success는 원본에 보존했다. POST 전체 응답과 GET 응답도 일치했다.

원본은 queue에 저장한 뒤 단 한 번 업로드했다. 저장값 대조 완료 후 해당 queue item만 정리해 pending0이다. 이번 POST timeout·재POST는0회다. 검증 절차는 응답이 모호한 경우 agent_id+timestamp로 서버 저장을 조회하고 성공 여부를 확정할 때까지 queue를 유지하도록 구성했다.

## Rule / AI / Health Score / History

- Rule severity=normal, findings/triggered_rules 빈 배열이다.
- AI available=true, error=null, model=`qwen3.5:4b-q4_K_M`이다. 기존 #44 fallback은 보존했다.
- 첫 POST 응답에 `health-score-v1.1`과 created_at=`2026-11-29T11:40:08.945933Z`가 이미 포함됐다. 자동 생성된 점수를 독립 GET에서도 확인했다.
- Overall score100/normal, coverage0.95, quality=low_confidence다. TCP sample30 low_sample, DNS partial이 제한이다.
- History GET HTTP200이며 ID45가 포함돼 있다.

이번 score와 Rule은 수집된 지표와 기존 정책의 결과다. UDP 시험 성공 판단의 근거는 실제 receiver summary·protocol status·저장 대조다. 신규 TCP/UDP 장애 Rule이나 점수 정책은 변경하지 않았다.

## 현재 Ethernet 환경의 초기 관측

| 지표 | #45 결과 |
|---|---|
| Gateway RTT / loss | 평균0.413ms / 0% |
| Internet RTT / loss | 평균1.138ms / 0% |
| DNS system / Google / Cloudflare | 64 / 60 / null ms |
| HTTP TTFB / total / status | 262.284 / 262.366 ms / 200 |
| TShark sample / retransmissions | 30 / 0 |
| TCP receiver / retransmits | 5.2387536084077775Mbps / 0 |
| UDP receiver / jitter / loss | 2.0027202182570414Mbps / 0.021665299997132167ms / 0% |

이 측정은 현재 유선 환경의 초기 정상 관측 1건으로 별도 보존한다. baseline 분포 확정에는 반복과 조건 통제가 더 필요하다. 100Mbps는 협상 링크 속도이며 5/2Mbps 제한 시험은 최대 대역폭 추정에 사용할 수 없다. 과거 Wi-Fi 장애 실험과 동일 기준으로 합산하지 않는다.

## 데이터 보존과 테스트

실행 전 이 Agent의 기존 Measurement35건(ID10~44)을 정렬 JSON 해시로 보존하고 실행 후 **35/35 일치**를 확인했다. #43/#44 Diagnosis도 전후 동일하다. 목록은 새 #45 추가로35→36건이며 기존 실험·fallback을 수정하지 않았다.

현재 작업 시작 전의 data110개 SHA-256이 모두 유지됐다. 기존20건 장애 JSON, TCP/UDP 본24회+복구2회 자료, Agent ID와 계약·reference fixture도 보존했다. 새 증거 폴더는0700, 파일은0600이다.

기존80개 테스트와 주소 설정 회귀2개로 **82/82 PASS**, 실패·오류·Skipped0이다. 기존 테스트 목적과 합성 fixture를 유지했다. 추가 검증은 isolated qdisc 거부2건, Python 구문·shell 구문·diff 검사를 포함한다. 테스트 과정의 운영 업로드와 실제 부하 시험은0회이며 위 승인된 실측과 별개다.

## 변경 파일과 증거

이번 소스 변경은 `.env.example`, `netdoctor/config.py`, `netdoctor/collectors/throughput.py`, `tests/test_throughput.py`, `tests/test_throughput_contract.py`다. 본 보고서를 생성하고 REPORT_AGENT.md 24절에 결과를 추가했다. 기존 미커밋 README/config/이관 기록은 작업 시작 상태를 유지했다. Git commit·push는 수행하지 않았다.

증거는 `data/validation/relocation_recovery_2026-11-29/`에 있다.

- `management.json` — unit 대조·reload·chrony PID·격리 qdisc 결과.
- `before.json` — 기존 서버 hash와 #43/#44 Diagnosis.
- `udp-smoke.json`, `udp-smoke-parsed.json` — 단독 실행 시각·원문 오류·요약·파싱값.
- `full-iperf-1.json`, `full-iperf-2.json` — 전체 진단의 두 protocol 실행 증거.
- `measurement-original.json`, `registration.json`, `queue-record.json`, `post.json` — 원본·전송 증거.
- `server-checks.json`, `final.json` — GET/History/Score/Diagnosis 대조·최종 환경.

## 최종 상태와 남은 작업

기본 연결 복구와 상세 TCP/UDP 성공값의 저장·조회는 완료했다. 마지막 확인은 timer disabled/inactive, service inactive, pending0, production iperf disabled, enp1s0 pfifo_fast 유지, netem 없음, 일반NTP synchronized=yes/Leap Normal/stratum4다. 종료 시 System time은 약0.475ms fast, RMS0.179ms다.

잔여 문제는 Ethernet qdisc의 정확한 복구·SSH 보호를 갖춘 장애 실험 도구, DNS Cloudflare 결측, TShark 저표본, #43의 미확정 과거 원인이다. 현재 일반 수집과 수동 TCP/UDP 연동은 재개 가능하며, 운영 장애 실험은 qdisc 복구 조건 충족 뒤 진행한다. 외부 공인 URL은 이번 검증 범위 밖이다.
