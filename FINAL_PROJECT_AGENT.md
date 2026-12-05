# NetDoctor Agent 최종 프로젝트 보고서

기준일: 2026-11-30 KST. SERVER-C 192.168.0.4/enp1s0/Ethernet 100Mbps Full Duplex,
SERVER-B 192.168.0.3(API 8000, Dashboard 3001, iperf3 5201).
검증된 제품 소스는 `5a01e00`, 기존 최종 검증 HEAD 는 `931efa0`이다.
이번 릴리스는 제품 코드 변경 없이 문서와 선별 제출 자료를 확정한다.
릴리스 태그 `v3.0.0-demo`는 검증을 통과한 최종 문서 커밋을 가리키며 원격 push 는 하지 않는다.
정확한 최종 commit/tag 와 ZIP 해시는 압축 내부 `RELEASE_IDENTITY.json` 및 압축 외부 `release/FINAL_PACKAGE_METADATA.json`에 기록한다.

## 역할과 아키텍처

```mermaid
flowchart LR
  A[환경·프로파일·기존 Agent ID] --> B[Interface와 L1/L2 시작 관측]
  B --> C[Ping → DNS → Traceroute → HTTP → TShark]
  C --> D[선택적 Controlled Probe → TCP iperf3 → UDP iperf3]
  D --> E[L1/L2 종료 관측·Delta 검증]
  E --> F[Measurement JSON·Pending 원본]
  F --> G[로컬 전송 기록·단일 POST]
  G --> H[SERVER-B 저장·Rule·Score·LAB·OSI·AI]
  H --> I[독립 GET 대조·History]
```

Python 표준 라이브러리와 Linux 측정 도구를 조합한다. `netdoctor/main.py`가 순서를 제어하고
`collectors/`가 관측, `parsers/`가 결과 해석, `api/client.py`와 `upload_guard.py`가 전송을 담당한다.
규칙·Health Score·OSI 판정과 LLM 추론은 SERVER-B 기능이다. Agent 는 LLM 이나 진단 Threshold 를 개발하지 않는다.
각 Collector 실패를 분리하고 확보한 값은 보존한다. 실제 0/false 와 미측정 null 을 구별한다.

## 전체 Collector

| Collector | 구현·측정 방법 | 계약/주요 단위 |
|---|---|---|
| Network Information | ip JSON, default route, resolvectl, ethtool/선택적 iw | network.*; 주소/Interface/Mbps |
| Link Layer | 같은 NIC 의 진단 전후 sysfs 관측, UTC+monotonic | metrics.link_layer; link-layer-v1 |
| Gateway/Internet Ping | ICMP echo, 수신 RTT 와 ping 손실 요약 | metrics.*_ping; ms/% |
| DNS | system/Google/Cloudflare 에 제한된 dig UDP 질의 | metrics.dns; ms, status/rcode/transport |
| Traceroute | 숫자 주소, 기본 최대 12 홉·홉당 1 회 | metrics.traceroute; 홉/ms |
| HTTP | curl 의 요청 단계별 누적 시간·상태 | metrics.http; ms/HTTP code |
| 기존 TShark | 진단 URL 의 IPv4/port 만 BPF 캡처 후 필드 분석 | metrics.tcp; packets/% |
| Controlled TCP Probe | SERVER-B /health 에 새 TCP 연결 최대 20 개 | metrics.tcp.controlled_probe; packets/%/s |
| iperf3 TCP/UDP | allowlist 대상에 순차 실행, JSON receiver/sender 분리 | metrics.throughput; iperf-summary-v1, Mbps/ms/% |

정확한 필드·수식·한계는 `release/presentation_agent/COLLECTOR_EXPLANATION.md`에 있다.
L5/L6 의 독립 평가는 지원하지 않는다. Agent 등록은 별도 기능이며 NIC 정보가 등록 metadata 에 포함될 수 있다.
L1/L2 는 등록값이 아닌 Measurement 시점 관측이다.

## 최종 실제 통합 #53

2026-11-30 09:28 KST 시작. 전체 수집 52.999249 초, 단일 HTTP 58.801022 초,
진단→응답 111.802784 초, 독립 조회 검증 포함 112.944997 초였다.
Measurement POST 1 회/HTTP 200/신규 1 건/독립 GET 일치다.

Carrier true/up/100Mbps/full, 유효 관측 52.997975798 초.
RX 182644→186337(+3693), TX 220521→227393(+6872), errors/drops 증가 모두 0.
Gateway 평균 RTT 0.405ms, Internet 0.824ms, 손실 각각 0%.
System DNS 25ms, Google 54ms, Cloudflare UDP connection_refused 로 null.
HTTP 200/TTFB 239.550ms, 기존 TShark 26 개, Probe 240 개·20 연결 성공.
TCP 수신 5.065981177936637Mbps/재전송 0/6.00253 초,
UDP 수신 2.001272139576835Mbps/Jitter 0.056575318537256065ms/손실 0%/1037 패킷/6.002486 초.
Collector 9 개 ok·DNS partial 1 개이며 실패와 저표본을 숨기지 않았다.

Rule normal, Score v1.1 100/low_confidence, iperf-lab-v1 NO_VIOLATION.
network-layer-v1.1 L1/L2 NO_VIOLATION/complete, L7 WARNING/partial.
ai-diagnosis-v2 는 신규 처리에서 자동 저장됐고 source=ollama, Fallback 없음이다.
measured_facts 47 개와 measurement evidence 8 개가 저장 Metric 과 일치했다.
서버 AI 단계는 58.639 초다. Health Score 100 이 전체 Collector 성공 또는 전체 경로 정상의 증명은 아니다.

## 실험과 보존

- 2026-09-28 기존 장애 20 건: ID21~40, NORMAL/LATENCY/LOSS/MIXED 각 5 건.
- 2026-10-13 Wi-Fi TCP/UDP: 12 세트/24 protocol 시험, 별도 복구 1 세트/2 protocol 시험.
- 2026-11-29 실제 유선 기준선: ID46~50, 5 건.
- 격리 원본 13 세트 + 보완 12 세트 + 별도 JITTER_HIGH 3 세트 = 28 세트.
  완전 성공 27, JITTER-03 TCP 성공/UDP 실패 partial 1. 원본 오류·null 은 그대로 유지했다.
- #51 Controlled Probe 236 개/20 연결(기존 TShark 30 개), #52 L1/L2 최초 통합,
  #53 최종 전체 통합. 세 범위를 혼합하지 않는다.

Namespace/veth 자료는 같은 커널의 합성 경로이며 실제 Ethernet 이나 이전 Wi-Fi 의 성능을 대표하지 않는다.
100Mbps 는 링크 협상 속도, 5/2Mbps 는 제한 시험 목표다.
원본·해시·세션 구분·모든 개별 결과는 `EXPERIMENT_RESULTS.md`, `PROVENANCE.json`, 선별 CSV/JSON 에 있다.

## 동결·재현성과 범위

기존 193/193 테스트와 깨끗한 HEAD 설치 결과를 보존한다. 최종 문서 커밋에서도 코드 트리 동일성과
격리 설치·테스트를 확인한 뒤 annotated tag 를 생성한다. pyproject 의 배포 패키지 버전은 0.1.0 으로 유지되며
v3.0.0-demo 는 프로젝트 시연 릴리스 태그다. 제품 버전 필드를 바꾸지 않았다.
기존 미커밋 REPORT_AGENT 와 개인/migration 자료는 일괄 커밋하지 않는다.
이번 작업에서 신규 측정·POST·장애 주입·운영 설정 변경·push 는 수행하지 않는다.

설치/운영/실험/한계는 별도 가이드에 정리했다. 현재 판정은 기능·재현성 PASS / 측정 품질 WARNING 이다.
