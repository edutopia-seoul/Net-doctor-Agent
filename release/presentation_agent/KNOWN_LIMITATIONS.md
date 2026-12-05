# 알려진 기술적 한계와 해석 범위

1. 기존 TShark 는 짧은 한 HTTP 흐름 중심이다. #51 은 30 개, #53 은 26 개로 저표본이다.
   Probe 의 236/240 개를 더하거나 기존 Health Score 품질을 임의로 올리지 않는다.
   기존 파서는 모든 TCP 분석 필드가 빈 행을 표본에서 제외할 수 있다. Controlled Probe 는 명시적 4-tuple 을 별도 집계한다.
2. System/Google DNS 성공과 Cloudflare UDP connection_refused 가 함께 관측됐다.
   DNS RCODE REFUSED 와 다르며 ISP/공유기/방화벽 중 원인을 확정하지 못했다. Resolver 를 임의 변경하지 않는다.
3. #43 과 JITTER-03 UDP 제어 연결 실패의 근본 원인은 미확정이다. 과거 Listener 로그 부재가 있다.
   후속 one-off Listener·준비 확인·로그 개선과 성공은 과거 원인 입증이 아니다.
4. 서버에는 영구 idempotency 가 없다. 로컬 ledger 는 한 클라이언트의 재전송 방어이며 다른 클라이언트,
   ledger 손실, 모든 전원 장애를 포괄하지 않는다. Timeout 은 미저장 증거가 아니다.
5. HTTP connect 5 초/read 180 초/전체 210 초는 서로 다르다. DNS 는 개별 5 초 상한이 아닌 전체 deadline 에 포함된다.
   서버 처리 상한, process 정리 오버헤드, 모든 상황에서 600 초 내 성공을 보장하지 않는다.
6. Interface Counter 는 NIC 전체 누적통계다. 배경/관리 트래픽도 포함하고 errors/drops 만으로 케이블·스위치 원인을 확정하지 않는다.
   동일부팅·ifindex·sysfs 경로/inode 등으로 연속성을 검증하나 같은 정체성을 유지한 숨은 reset 후재증가를 모두 감지할 수 없다.
7. default route 의 첫 항목·IPv4 중심이다. 멀티경로/정책라우팅/IPv6 전체 경로와 모든 Wi-Fi 지표를 포괄하지 않는다.
   Wi-Fi/가상 NIC 의 speed/duplex/carrier 등 미지원은 null 이다. L5/L6 독립 평가는 없다.
8. ICMP jitter 는 연속 수신 RTT 차이의 평균 절댓값이며 UDP iperf jitter 와 다르다. 작은 Ping 표본의 손실은 설정 확률과 다를 수 있다.
   Traceroute 의 무응답/지연 점프는 장애 위치의 확증이 아니다. HTTP TTFB 는 DNS/TCP/TLS 를 포함하는 누적 시간이다.
9. TCP/UDP 는 forward 단일 stream·제한 부하 시험이다. 100Mbps 협상 속도와 5/2Mbps 실측 목표를 구별한다.
   역방향/양방향/여러 stream·여러 버전의 UDP packet 분모는 동일하게 검증하지 않았다.
   udp_receiver_packets 는 receiver sequence counter 이며 성공 도착 패킷 수로 재해석하지 않는다.
10. Namespace/veth 는 같은 커널의 합성 경로다. 과거 Wi-Fi/물리 Ethernet/격리 자료를 동일 조건으로 합산하지 않는다.
    보완 Listener 수명 관리도 초기 세션과 달라 session 을 남겼다. TBF+netem 의 전체 지연 상한은 TBF latency 와 같지 않다.
11. JITTER_HIGH 3 건에서 20ms 초과 입력을 확보했다. 보완 보고서에는 SERVER-B 의 실제 양성 Rule 평가가 없으므로
    해당 입력 확보와 실제 엔진 탐지 확증을 구별한다. Threshold/Health Score 를 변경하지 않았다.
12. AI v2 source=ollama 라도 서버 후처리(impact 제약)가 있다. measured_facts 47 개 일치는 측정 근거의 정합성이지
    모든 설명·원인 가설의 과학적 확증은 아니다. Score 100/LOW_CONFIDENCE 는 전체 정상 보증이 아니다.
13. Namespace 기반 SSH 보호는 운영 NIC 를 직접 변경하지 않는 범위다. SIGKILL/호스트 장애에서 모든 로그와 trap 복구를 보장하지 않는다.
14. 깨끗한 worktree/새 venv 설치와 193 개 테스트를 확인했으나 새 OS 전체 재설치나 지원 Python 의 모든 버전은 미검증이다.
    systemd 설치 script 는 기존 unit 을 덮어쓸 수 있다. 공개 패키지에는 실제 API Key/기존 Agent ID 가 없어 보호 배포가 별도로 필요하다.

이 한계는 향후 작업 목록이며 이번 코드 동결에서 새로운 기능/정책으로 해결하지 않았다.
