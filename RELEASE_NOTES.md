# NetDoctor Agent v3.0.0-demo 릴리스 노트

2026-11-30, 제출·발표용 코드 동결. 제품 소스 `5a01e00`, 이전 검증 HEAD `931efa0`.
최종 릴리스는 이후 문서 커밋을 annotated tag 로 가리킨다. 원격 push 없음.
Python 배포 metadata 0.1.0 과 프로젝트 시연 태그 v3.0.0-demo 는 서로 다른 버전 표기다.

## 확정 기능

Interface 자동 탐지, ICMP RTT/손실, resolver 별 DNS 상세, HTTP 시간, Traceroute,
대상 제한 TShark, Controlled TCP Probe, 제한된 순차 TCP/UDP iperf3, L1/L2 측정 구간 Counter,
schema 1.0 및 iperf-summary-v1/link-layer-v1 전송, Pending 보존·로컬 중복 재전송 차단을 포함한다.
격리 Namespace 실험 도구는 NORMAL/DELAY/JITTER/JITTER_HIGH/LOSS/TBF 대역폭 제한을 지원한다.
운영 NIC 장애 주입은 지원하지 않는다.

## 최종 검증 근거

- Measurement #53 정확히 1 건, HTTP 200, 원본과 독립 GET 일치.
- TCP 5.065981Mbps/재전송 0, UDP 2.001272Mbps/Jitter 0.056575ms/손실 0%.
- L1 up/100Mbps/full, 유효 Delta RX3693/TX6872, errors/drops 증가 0.
- ai-diagnosis-v2 자동 저장, Ollama/Fallback 없음, 사실 47 개 대조.
- Rule normal, Score v1.1 100/low_confidence, LAB NO_VIOLATION, L1/L2 NO_VIOLATION.
- 기존 및 최종 격리 재현 테스트 193 PASS. 실측 소스와 검증 HEAD 차이는 문서 3 개뿐이었다.

## 이번 확정에서 수행한 일

기술 문서 6 개, 발표용 문서 9 개, 선별 CSV·비식별 JSON·출처 해시, source snapshot,
파일 목록과 checksum 을 포함한 제출 ZIP 을 생성한다. 재현성/태그 충돌 검사 후 annotated tag 만 로컬 생성한다.
코드 기능·운영 설정·Threshold 는 변경하지 않고 신규 실험이나 Measurement 업로드도 하지 않는다.

## 알려진 제한

Cloudflare UDP connection_refused 원인 장비 미확정, 기존 TShark 26 개 저표본,
서버의 영구 idempotency 부재, 과거 #43/JITTER-03 원인 미확정,
Namespace 와 물리 경로의 차이가 남는다. JITTER_HIGH 3/3 입력이 20ms 를 넘었으나
보완 세션에서 SERVER-B 의 실제 양성 Rule 실행 결과까지 검증한 것으로 주장하지 않는다.
자세한 운영 조건과 복구 정책은 KNOWN_LIMITATIONS.md 및 각 가이드를 따른다.
