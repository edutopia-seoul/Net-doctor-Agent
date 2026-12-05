# SERVER-C OSI/TCP-IP 계층 Metric Inventory

점검일은 2026-11-30 KST다. 기존 #51 원본·서버 독립 GET 기록과 현 코드를 대조하고 enp1s0의 상태·Ethernet 통계를 읽기 전용으로 조회했다. 신규 진단·업로드·Packet Capture·설정 변경·코드 수정은 수행하지 않았다. 생성한 프로젝트 파일은 이 보고서뿐이다.

## 근거와 경로 표기

- Measurement 원본은 data/validation/measurement_quality_2026-11-30/measurement.json이며 timestamp는 2026-11-29T16:26:01.085495+00:00(11월30일01:26:01 KST)다. 저장 근거는 같은 디렉터리의 get_measurement.json·post_get_comparison.json·verification_summary.json이다. 본 점검에서 #51을 재업로드하거나 신규 측정하지 않았다.
- 표에서 $.metrics/$.network는 Measurement 루트다. info 출력은 CLI info의 $.info, 등록은 AgentRegister 루트, Agent 조회는 AgentOut의 $.metadata 루트로 구분한다. 이 경로들을 한 Measurement의 필드로 혼동하지 않는다.
- Agent ID는 기존549dc09b-4438-4e02-ad3b-2e70c4110b95다. 현재 SERVER-C 192.168.0.4/enp1s0, SERVER-B 192.168.0.3이다. 인증된 Agent GET1회에서 HTTP200과 metadata.interfaces의 enp1s0/link_speed_mbps100을 확인했으며 인증정보는 출력/저장하지 않았다.
- 구현 여부와 #51의 실행 여부를 구분한다. #51의 iperf3는 skipped이며 상세27필드가 저장돼 있어도 실측 성공을 뜻하지 않는다. null은0이 아니다.
- OSI L1/L2는 TCP/IP Link/Network Access에, L3는 Internet에, L4는 Transport에, L5~L7은 Application에 대응시켜 설명한다. 이 분류는 관측 위치이며 고장 원인 계층을 자동 확정하는 규칙이 아니다.

## L1·Interface 상태

| 정확한 JSON 경로 / 출처 | 단위 | Agent 수집 및 #51 값 | Server 저장 | 측정 한계 |
|---|---|---|---|---|
| Measurement 경로 없음; sysfs carrier | Boolean(원본0/1) | Agent 미수집; 이번 조회1 | 없음 | 순간 link 감지이며 케이블/스위치 원인이나 과거 상태를 확정하지 않음 |
| info 출력 $.info.interfaces[i].state | 문자열 | interface Collector는 수집; 현재 UP | 등록·Measurement 모두 제외 | operstate는 kernel netdev 상태이며 단독 물리 진단이 아님 |
| 등록 $.interfaces[i].link_speed_mbps → Agent 조회 $.metadata.interfaces[i].link_speed_mbps | Mbps | Agent 수집; 현재100 | Agent GET HTTP200에서100 확인; #51에는 없음 | 등록 당시 metadata로 Measurement 시각과 동기화되지 않음; 협상 속도는 실측 처리량이 아님 |
| Measurement 경로 없음; ethtool Duplex, sysfs duplex | full/half 문자열 | Agent 미수집; 이번 조회full | 없음 | 순간 협상 상태; duplex mismatch의 직접 증거는 아님 |
| info 출력 $.info.interfaces[i].kind | ethernet/wifi/unknown | Agent 내부 수집; 실제 Ethernet | 등록 payload에서 제외 | Media 분류이며 물리 정상 여부를 보장하지 않음 |

## L2·Ethernet 관련 통계

| 정확한 JSON 경로 / 출처 | 단위 | Agent 수집 및 #51 값 | Server 저장 | 측정 한계 |
|---|---|---|---|---|
| 등록 $.interfaces[i].mac → Agent metadata 계약 $.metadata.interfaces[i].mac | MAC 주소 문자열 | Agent는 수집·등록 전송 | 등록 계약 지원; 이번 GET에서는 값 자체를 조회·출력하지 않음; #51에는 없음 | MAC은 식별 정보이며 품질 Metric이 아님 |
| Measurement 경로 없음; sysfs statistics/rx_errors, tx_errors | 누적 error count | Agent 미수집; 현재각0 | 없음 | 누적 시작점과 증가 구간이 없어 현재 장애 확정 불가 |
| Measurement 경로 없음; sysfs statistics/rx_dropped, tx_dropped | 누적 packet count | Agent 미수집; 현재각0 | 없음 | kernel/driver drop이며 NIC 이후 경로나 end-to-end loss와 다름 |
| Measurement 경로 없음; sysfs statistics/rx_packets, tx_packets | 누적 packet count | Agent 미수집; 읽기 가능 | 없음 | error/drop 증가 해석의 보조 분모; 비원자적 snapshot은 서로 시각이 다름 |
| Measurement 경로 없음; sysfs statistics/rx_bytes, tx_bytes | 누적 byte | Agent 미수집; 읽기 가능 | 없음 | 단일 누적값을 현재 Mbps로 변환하면 안 됨 |
| Measurement 경로 없음; sysfs rx_crc_errors/rx_frame_errors/rx_missed_errors/tx_carrier_errors/collisions | 누적 count | Agent 미수집; 파일값 모두0 | 없음 | 파일 존재·0만으로 driver가 모든 하드웨어 오류를 계측한다고 보장하지 않음 |
| Measurement 경로 없음; ethtool -S의 tx/rx_errors, rx_missed, align_errors, collision/aborted/underrun 통계 | driver별 누적 count | Agent 미수집; 현재 관련 오류각0 | 없음 | driver 정의에 의존하며 표준 sysfs와 일대일 대응·비중복 합산을 가정하지 않음 |

## L3·IP/Routing/ICMP/Traceroute

| 정확한 JSON 경로 / 출처 | 단위 | Agent 수집 및 #51 값 | Server 저장 | 측정 한계 |
|---|---|---|---|---|
| $.network.default_interface | 문자열 | enp1s0 | 있음 | 첫 default route의 dev이며 모든 target의 실제 정책 경로를 보존하지 않음 |
| $.network.local_ip | IPv4 문자열 | 192.168.0.4 | 있음 | default Interface의 첫IPv4; prefix/다중주소/IPv6는 Measurement에 없음 |
| $.network.gateway | IPv4 문자열 | 192.168.0.1 | 있음 | default gateway 정보이며 SERVER-B의 next-hop과 동일하다고 가정하지 않음 |
| $.network.dns_servers[] | IP 문자열 | 1.0.0.1, 8.8.4.4 | 있음 | 설정된 resolver 문맥이며 해당 서버의 도달성 시험 결과가 아님 |
| 등록 $.interfaces[i].ipv4[] | IPv4 문자열 배열 | Agent 수집·등록 전송 | 등록 계약 지원; #51에는 local_ip만 | 주소 prefix는 interface parser에서 보존하지 않음 |
| Measurement 경로 없음; ip route / ip route get | routing 정보 | Agent는 default route를 읽고 Probe가 SERVER-B 경로를 검증 | 전체 route/target route는 저장 안 됨 | 이번 readonly 조회: .3 dev enp1s0 src .4, via 없음; LAN 직접 경로 |
| $.metrics.gateway_ping.min_rtt_ms | ms | 0.325 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.gateway_ping.avg_rtt_ms | ms | 0.417 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.gateway_ping.max_rtt_ms | ms | 0.536 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.gateway_ping.packet_loss_pct | % | 0.0 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.gateway_ping.jitter_ms | ms | 0.059 | 있음 | 연속 성공 RTT의 절대 차이 평균; one-way jitter 또는 iperf UDP jitter와 다름 |
| $.metrics.internet_ping.min_rtt_ms | ms | 0.68 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.internet_ping.avg_rtt_ms | ms | 0.879 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.internet_ping.max_rtt_ms | ms | 2.37 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.internet_ping.packet_loss_pct | % | 0.0 | 있음 | 10회 ICMP echo 표본; ICMP 필터/우선순위와 RTT 왕복 경로 영향; TCP/UDP 성능을 대신하지 않음 |
| $.metrics.internet_ping.jitter_ms | ms | 0.214 | 있음 | 연속 성공 RTT의 절대 차이 평균; one-way jitter 또는 iperf UDP jitter와 다름 |
| $.metrics.traceroute.hop_count | hop count | 12 | 있음 | parser가 본 응답/timeout 줄 수; 실제 목적지 도달 hop 수가 아님 |
| $.metrics.traceroute.latency_jump_hop | hop index | null | 있음 | 인접한 유효 응답 RTT 차이30ms 기준; timeout 구간의 위치·지연은 확정 불가 |
| $.metrics.traceroute.latency_jump_ms | ms | null | 있음 | 인접 유효 RTT 차이이며 개별 링크의 단방향 지연이 아님 |
| $.metrics.traceroute.hops[].hop | index | 1~12 | 있음 | 기본 traceroute UDP probe의 L3 hop 관찰; 무응답은 라우터 장애·그 지점 패킷 손실의 확정 근거가 아님 |
| $.metrics.traceroute.hops[].address | IP/null | hop1 .1, 나머지null | 있음 | 기본 traceroute UDP probe의 L3 hop 관찰; 무응답은 라우터 장애·그 지점 패킷 손실의 확정 근거가 아님 |
| $.metrics.traceroute.hops[].avg_rtt_ms | ms/null | hop1 0.296, 나머지null | 있음 | 기본 traceroute UDP probe의 L3 hop 관찰; 무응답은 라우터 장애·그 지점 패킷 손실의 확정 근거가 아님 |
| $.metrics.traceroute.hops[].timeout | Boolean | hop1 false, 2~12 true | 있음 | 기본 traceroute UDP probe의 L3 hop 관찰; 무응답은 라우터 장애·그 지점 패킷 손실의 확정 근거가 아님 |

## L4·기존 TCP 분석과 Controlled Probe

| 정확한 JSON 경로 / 출처 | 단위 | Agent 수집 및 #51 값 | Server 저장 | 측정 한계 |
|---|---|---|---|---|
| $.metrics.tcp.captured_packets | TCP packet count | 30 | 있음 | 5초·example.com IPv4:443 필터의 관측값; 포트별 소유 흐름 고정 없음; capture 범위 밖의 일반 TCP 상태는 모름 |
| $.metrics.tcp.retransmissions | packet count | 0 | 있음 | 5초·example.com IPv4:443 필터의 관측값; 포트별 소유 흐름 고정 없음; capture 범위 밖의 일반 TCP 상태는 모름 |
| $.metrics.tcp.retransmission_pct | % | 0.0 | 있음 | 5초·example.com IPv4:443 필터의 관측값; 포트별 소유 흐름 고정 없음; capture 범위 밖의 일반 TCP 상태는 모름 |
| $.metrics.tcp.duplicate_ack | packet count | 0 | 있음 | 5초·example.com IPv4:443 필터의 관측값; 포트별 소유 흐름 고정 없음; capture 범위 밖의 일반 TCP 상태는 모름 |
| $.metrics.tcp.rst | packet count | 0 | 있음 | 5초·example.com IPv4:443 필터의 관측값; 포트별 소유 흐름 고정 없음; capture 범위 밖의 일반 TCP 상태는 모름 |
| $.metrics.tcp.zero_window | packet count | 0 | 있음 | 5초·example.com IPv4:443 필터의 관측값; 포트별 소유 흐름 고정 없음; capture 범위 밖의 일반 TCP 상태는 모름 |
| $.metrics.tcp.controlled_probe.status | 문자열 | ok | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.target | 문자열 | http://192.168.0.3:8000/health | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.duration_seconds | 초 | 16.077734905993566 | 있음 | Probe 전체 관찰 시간; 개별 연결 RTT가 아님 |
| $.metrics.tcp.controlled_probe.requested_connections | 연결 수 | 20 | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.successful_connections | 연결 수 | 20 | 있음 | 새 socket의 TCP 연결+HTTP200 응답 소비 성공 수; 순수 handshake 성공 수와 다름 |
| $.metrics.tcp.controlled_probe.captured_packets | TCP packet count | 236 | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.retransmissions | TCP packet count | 0 | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.retransmission_pct | % | 0.0 | 있음 | 이 Probe의 전체 캡처 TCP236패킷이 분모; 기존30개·iperf retransmits와 합산 금지 |
| $.metrics.tcp.controlled_probe.duplicate_ack | TCP packet count | 0 | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.rst | TCP packet count | 0 | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |
| $.metrics.tcp.controlled_probe.zero_window | TCP packet count | 0 | 있음 | 실제 .3:8000 /health의 확보한20개 local port TCP4tuple만 검증; 네트워크 전체 정상 판정으로 확장 금지 |

## L4·iperf-summary-v1 상세27필드

| 정확한 JSON 경로 / 출처 | 단위 | Agent 수집 및 #51 값 | Server 저장 | 측정 한계 |
|---|---|---|---|---|
| $.metrics.throughput.iperf_contract_version | 문자열 | iperf-summary-v1 | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.test_direction | 문자열 | agent_to_target | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.test_status | 문자열 | skipped | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.iperf_version | 문자열 | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음; receiver alias |
| $.metrics.throughput.tcp_receiver_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_sender_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_target_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_requested_duration_seconds | 초 | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_duration_seconds | 초 | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_streams | stream count | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_test_status | 문자열 | skipped | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.tcp_retransmits | count | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음; iperf sender 통계로 TShark와 수집 범위/분모가 다름 |
| $.metrics.throughput.udp_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음; receiver alias |
| $.metrics.throughput.udp_receiver_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_sender_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_target_mbps | Mbps (10^6 bit/s) | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_requested_duration_seconds | 초 | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_duration_seconds | 초 | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_streams | stream count | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_test_status | 문자열 | skipped | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_jitter_ms | ms | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음; 수신 packet transit 변동 기반이며 netem 설정 jitter·ping jitter와 다름 |
| $.metrics.throughput.udp_loss_pct | % | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_lost_packets | count | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |
| $.metrics.throughput.udp_total_packets | count | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음; 검증된iperf3.20/1stream/omit0에서 sender packets 우선, 불일치 시null |
| $.metrics.throughput.udp_receiver_packets | count | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음; receiver sequence counter이며 성공 도착 패킷 수가 아님 |
| $.metrics.throughput.udp_datagram_bytes | byte/datagram | 미측정null | 있음(null/skipped 포함) | 구현·기존 실측 통합 완료, 명시적 opt-in; #51에서는 미실행이며 null을0으로 해석하지 않음 |

## L7·DNS/HTTP와 L5/L6 관련 관측 한계

| 정확한 JSON 경로 / 출처 | 단위 | Agent 수집 및 #51 값 | Server 저장 | 측정 한계 |
|---|---|---|---|---|
| $.metrics.dns.system_ms | ms/null | 62 | 있음 | dig Query time; 실패는null, 성공0ms는0. 캐시/선택된resolver/경로의 영향 |
| $.metrics.dns.query_success.system | Boolean | true | 있음 | 실제 A answer가 있는NOERROR 결과; timeout/거부 등과 status를 함께 해석 |
| $.metrics.dns.resolver_results.system.status | 문자열/null | ok | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolver_results.system.rcode | 문자열/null | NOERROR | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolver_results.system.transport | 문자열/null | udp | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.google_ms | ms/null | 63 | 있음 | dig Query time; 실패는null, 성공0ms는0. 캐시/선택된resolver/경로의 영향 |
| $.metrics.dns.query_success.google | Boolean | true | 있음 | 실제 A answer가 있는NOERROR 결과; timeout/거부 등과 status를 함께 해석 |
| $.metrics.dns.resolver_results.google.status | 문자열/null | ok | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolver_results.google.rcode | 문자열/null | NOERROR | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolver_results.google.transport | 문자열/null | udp | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.cloudflare_ms | ms/null | null | 있음 | dig Query time; 실패는null, 성공0ms는0. 캐시/선택된resolver/경로의 영향 |
| $.metrics.dns.query_success.cloudflare | Boolean | false | 있음 | 실제 A answer가 있는NOERROR 결과; timeout/거부 등과 status를 함께 해석 |
| $.metrics.dns.resolver_results.cloudflare.status | 문자열/null | connection_refused | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolver_results.cloudflare.rcode | 문자열/null | null | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolver_results.cloudflare.transport | 문자열/null | udp | 있음 | 이번UDP만 시험; transport connection_refused와 DNS RCODE REFUSED(dns_error)는 구분 |
| $.metrics.dns.resolved_ip | IPv4/null | 172.66.147.243 | 있음 | 성공 resolver 중 첫 A주소; Resolver별 answer 전체·TTL·DNSSEC는 보존하지 않음 |
| $.metrics.http.dns_ms | ms/null | 58.724 | 있음 | curl time_namelookup 누적값; 별도 dig Resolver 시간과 동일 시험이 아님 |
| $.metrics.http.connect_ms | ms/null | 117.227 | 있음 | curl time_connect 누적값이므로 DNS 시간을 포함; 순수 TCP handshake RTT가 아님 |
| $.metrics.http.tls_ms | ms/null | 73.755 | 있음 | (time_appconnect-time_connect) 차이; TLS 암호/인증서/세션별 판정 정보 없음 |
| $.metrics.http.ttfb_ms | ms/null | 256.952 | 있음 | time_starttransfer 누적값; DNS/연결/TLS/요청/서버 처리/전송이 섞이며 서버 처리시간을 단독 분리하지 못함 |
| $.metrics.http.total_ms | ms/null | 259.403 | 있음 | 전체 요청 시간; redirect를 따르는 curl이므로 실제경로·cache·원격응답 영향 |
| $.metrics.http.status_code | HTTP code | 200 | 있음 | HTTP 최종 응답 code; 정상200만으로 다른 endpoint·서비스 전체 정상 판정 불가 |

## 현재 Ethernet 읽기 전용 조사

조회 시간은 2026-11-30 01:42:28~01:43:21 KST다. 현재값은 #51보다 뒤의 snapshot이며 과거 #51의 물리 상태라고 소급하지 않는다. ip -s link, ethtool, ethtool -S/-i/--show-fec/--show-eee, sysfs만 읽었다.

| 항목 | 실제 조회 | 분류/지원 여부 | Agent 수집·Measurement 저장 |
|---|---|---|---|
| carrier / operstate / flags | 1 / up / UP,LOWER_UP | 순간값·읽기 가능 | state만 내부수집; Carrier와 flags는 미수집/미저장 |
| speed / duplex / autonegotiation | 100Mbps / Full / on | 순간 협상값·읽기 가능 | speed만 등록metadata; Measurement 미저장 |
| MTU / tx_queue_len / ifindex | 1500 / 1000 / 2 | 현재 설정·식별값 | 현재 Measurement 미저장 |
| carrier_changes/up_count/down_count | 1 / 1 / 0 | netdev 생애주기의 누적 count | 미수집/미저장 |
| sysfs RX errors/dropped | 0 / 0 | 누적 count | 미수집/미저장 |
| sysfs TX errors/dropped | 0 / 0 | 누적 count | 미수집/미저장 |
| sysfs RX packets/bytes | 6056 / 1799959 | 누적 count/byte | 미수집/미저장 |
| sysfs TX packets/bytes | 6214 / 2070082 | 누적 count/byte | 미수집/미저장 |
| sysfs CRC/frame/missed/over/fifo/length、TX carrier/aborted/fifo/window/heartbeat、collisions | 이번 읽기 모두0 | 파일은 조회 가능; 실제 driver별 계측 범위는 별도 확인 필요 | 미수집/미저장 |
| ethtool -S | tx_packets6204, rx_packets6051, tx/rx_errors0, rx_missed0, align_errors0, single/multi collisions0, tx_aborted0, tx_underrun0 | r8169 driver가 통계를 제공함 | 미수집/미저장 |
| 드라이버 | r8169 / kernel7.0.0-44-generic | supports-statistics=yes | Measurement에 driver/version 없음 |
| FEC | privileged조회도 Operation not supported | 현재 driver/kernel API 미지원으로 확인; FEC 오류0이라고 기록하지 않음 | 미수집 |
| EEE | disabled, Tx LPI disabled, 지원100/1000Full | 조회 지원; disabled는 그 자체로 장애 아님 | 미수집 |
| MDI-X | Unknown | 현재 보고되지 않음; 물리 미지원이라고 단정하지 않음 | 미수집 |
| ethtool NIC self-test | supports-test=no | 지원하지 않는 것으로 보고; test 명령은 실행하지 않음 | 미수집 |

처음 일반 권한 ethtool 조회는 Operation not permitted 경고와 함께 주요 link 값을 반환했다. 설정을 바꾸지 않고 동일한 읽기 명령만 관리자 권한으로 재확인했으며 stderr 없이 성공했다. 이 권한 문제와 FEC의 Operation not supported는 별개다.

NIC는1000baseT/Full을 지원하지만 현재 link partner 광고에는10/100까지만 나타나고100Mbps Full로 협상돼 있다. 이 정보만으로 케이블 불량·협상 실패·성능 저하를 확정하지 않는다. ip -s/ethtool/sysfs의 packet/byte 숫자는 순차 조회 중 증가해 다르며, 동시 snapshot이나 오류율 계산의 근거로 합치지 않는다.

누적 error/drop은 부팅/장치 재초기화/driver reset 등의 영향을 받는다. 관측 시작·종료와 counter 연속성을 확보하지 않은 절대값만으로 지금 장애가 발생했거나 없다고 판정하지 않는다. counter가0인 경우도 전체 경로 무손실을 의미하지 않는다. hardware RX drop·driver software drop·qdisc drop·TCP retransmission·UDP loss는 서로 다른 위치의 관측이다.

## #51과 실험 scope 해석

기존 TShark30개는 enp1s0에서5초간 example.com의 선택된IPv4:443을 필터링하고 curl1회로 발생시킨 트래픽이다. 해당 대상의 다른 TCP 흐름도 필터 범위에 들어갈 수 있고, 원본에 tuple/stream이 남아 있지 않아 정확한 과거 흐름 수는 확정할 수 없다. Capture 준비 확인이 없는 시작 경쟁은 가능성이며 누락 수를 계산할 근거는 없다.

Controlled Probe236개는 .3:8000/health의20개 확보된 local port에 대한 정확한 양방향TCP4tuple다. 20/20 HTTP200 성공,16.077734905993566초, 재전송0·0.0%, Duplicate ACK/RST/ZeroWindow각0이다. 두 표본은 대상·시간·발생 트래픽·식별 방식이 다르므로 합산해266개의 단일 표본으로 만들지 않는다. Probe 성공도 서버 경로 전체 또는 모든 TCP서비스의 정상 판정은 아니다.

DNS는 System62ms/Google63ms의UDP NOERROR 성공, Cloudflare는UDP connection_refused·rcode/time null이다. dig exit9의 원문은 다음과 같으며 RCODE REFUSED는 관측하지 않았다.

```text
;; communications error to 1.1.1.1#53: connection refused
;; no servers could be reached
```

원격 resolver·공유기·ISP·호스트 방화벽 중 어느 위치가 거부했는지는 이 자료로 확정하지 못한다. DNS 오류는L7 요청에서 드러난 L4/경로 관련 가능성을 포함하므로 원인 계층을 고정하지 않는다.

#51 iperf3는 미실행이다. 기존 실제 유선 기준선 #46~50은 물리 SERVER-C→SERVER-B 결과이고, final_tcp_udp_validation 및 supplement의 isolated_lab는198.18.0.1↔198.18.0.2 private Namespace/veth/netem/TBF 결과다. metadata.scope와 physical_ethernet_measurement를 유지해 분리한다. 격리 실험은 물리 Ethernet 성능을 대표하지 않으며5/2Mbps 목표 시험은100Mbps 링크 최대 용량 시험이 아니다. JITTER_HIGH의28.804833/35.633956/30.470721ms도 격리 결과다.

iperf3 UDP receiver_packets는 parser가 명시한 receiver sequence counter이고 성공 수신 패킷 수로 해석하지 않는다. total_packets·lost_packets·loss_pct를 별도 사용하며 total-receiver를 손실 수로 재계산하지 않는다. netem delay 변동 설정·iperf jitter·ping jitter 역시 같은 Metric이 아니다.

## 독립 평가가 불가능한 영역

- L1: #51과 같은 시각의 Carrier/Duplex/상태 이력이 없다. 등록metadata의100Mbps를 모든 과거 Measurement의 물리 정상 증거로 사용하지 않는다.
- L2: frame 오류/drop 표본 구간과 드라이버 의미·수집 coverage가 없다. ARP/NDP 도달성, VLAN/스위치 포트/케이블 상태도 측정하지 않았다.
- L3: 전체·정책·IPv6 route, 주소 prefix, PMTU와 경로 비대칭을 보존하지 않는다. traceroute12는 목적지까지12hop 확정이 아니며2~12 무응답은 해당 장비 장애 증거가 아니다.
- L4: 제한된 TCP capture와 특정 probe/iperf endpoint의 관측이다. 서버 수신상태·socket error 유형·전 경로 성능이 모두 분리된 것은 아니다.
- L5/L6: 세션 계층·표현 계층을 독립 평가할 Collector와 계약이 없다. TLS 시간1개로 OSI L6를 정상/장애 판정하지 않는다. TLS version/cipher/certificate·세션 재개·인증 상태·인코딩 오류를 수집하지 않는다. TCP/IP 모델에서는 이 기능을 Application 문맥으로 설명한다.
- L7: dig는 제한된 A조회이고 resolver별 answer/TTL/cache/DNSSEC 및 TCP DNS 검증이 없다. HTTP는 한 진단 URL이며 서버 내부 처리 시간이나 전체 애플리케이션 정상 여부를 분리하지 못한다.

계층 Diagnosis는 관측 근거와 수집 불가/미실행/낮은 신뢰도를 함께 표시해야 한다. 원인 미확정은 unknown으로 남기고, 누락 Metric을0이나 normal로 채우지 않는다. 기존 Health Score100/LOW_CONFIDENCE·TCP low_sample30은 Probe236 때문에 변경하지 않는다.

## 최소 추가 수집 및 계약 제안 — 미구현·미전송

우선순위는 단일 선택 Interface의 L1 순간값과 L2 표준 누적 Counter를 **각 Measurement 시각에 맞춰** 저장하는 것이다. sysfs와 기존 ip JSON 읽기를 재사용하고 조회 실패 시 partial/error와 null을 보존한다. ethtool vendor별 전체 통계·새 capture·부하 시험은 최소 범위에 포함하지 않는다.

아래 $.metrics.link는 현재 계약에 없는 초안이다. SERVER-B와 OpenAPI 합의·테스트 후에만 구현/전송한다. null은 예시용 미수집 표시이며 #51에 필드를 추가하는 명령이 아니다.

```json
{
  "metrics": {
    "link": {
      "status": "skipped",
      "interface": "enp1s0",
      "sampled_at": null,
      "ifindex": null,
      "boot_id": null,
      "operstate": null,
      "carrier": null,
      "link_speed_mbps": null,
      "duplex": null,
      "rx_packets": null,
      "tx_packets": null,
      "rx_errors": null,
      "tx_errors": null,
      "rx_dropped": null,
      "tx_dropped": null
    }
  }
}
```

| 초안 경로 | 제안 자료형/단위 | 목적 |
|---|---|---|
| $.metrics.link.status | ok/partial/error/skipped 문자열 | 조회 coverage를 Metric값과 분리 |
| $.metrics.link.interface | nullable string | 현재 Measurement Interface와 일치 검증 |
| $.metrics.link.sampled_at | nullable UTC date-time | 누적값 관측 시각 |
| $.metrics.link.ifindex | nullable integer>=1 | Interface 재생성/변경 대조 |
| $.metrics.link.boot_id | nullable UUID string | 부팅 구간 구분; 인증정보 아님 |
| $.metrics.link.operstate | nullable string | kernel operational state |
| $.metrics.link.carrier | nullable Boolean | 순간 carrier;0을false로 매핑 |
| $.metrics.link.link_speed_mbps | nullable integer>0/Mbps | 불명 speed(-1 등)는null;0으로 치환하지 않음 |
| $.metrics.link.duplex | full/half/unknown 또는null | 보고된 협상값/불명 상태 분리 |
| $.metrics.link.rx_packets / tx_packets / rx_errors / tx_errors / rx_dropped / tx_dropped | 각 nullable integer>=0/누적count | 오류·drop의 표본 구간 해석에 필요한 최소 Counter |

boot_id/ifindex가 같아도 driver reset으로 Counter가 초기화될 수 있으므로 연속성을 보장하지 않는다. 초기 한 건으로 현재 error rate를 만들지 말고, 동일한 Interface/부팅 구간의 후속 관측에서 reset·감소·대조 실패를 점검한 뒤 유효한 delta/window만 별도 설계한다. Counter 정의와 분모가 맞는지 검증하기 전 임의 비율이나 Threshold를 만들지 않는다. CRC/driver별 counters와 link flap의 정규화는 선택 확장이다.

L3에는 필요 시 별도 초안 $.network.route_to_backend={target_ip,interface,source_ip,gateway}를 제안한다. 모두nullable 문자열이며 direct LAN route의gateway=null은 정상일 수 있다. 현재 Probe는 route를 확인하지만 이 경로 snapshot을 Measurement에 넣지 않는다. Interface mismatch나 DNS 실패를 자동으로 L1/L2 장애로 변환하지 않는다.

## 구현·테스트·보존 상태

Branch feature/tcp-udp-detail-contract, HEAD10137aecc505234f6e0bf23539fe4a1a5ebad75c다. 품질 개선10137ae와 Listener 개선c048b19는 별도 커밋에 존재한다. main/config/dns/tcp_probe 현 파일이 #51 실행 snapshot과 byte hash까지 일치한다. 최신 기존 테스트 기록은132 passed/failures0/errors0/skipped0이며109+신규23개다. 코드 변경이 없는 이번 점검에서는 재실행하지 않았다.

미커밋 tracked 파일은 .env.example, README.md, REPORT_AGENT.md, config.yaml, netdoctor/collectors/throughput.py, netdoctor/config.py, tests/test_throughput.py, tests/test_throughput_contract.py다. 기존 이전/실험 보고서·config.iperf-current.yaml·data/experiments·data/validation·netdoctor-migration-20261126의 미추적 자료도 그대로 유지했다. 이번에는 Git commit/push/reset/checkout과 기존 REPORT_AGENT.md 수정을 하지 않았다.

원본 SHA256SUMS는 final_tcp_udp_validation_2026-11-29의254개, final_tcp_udp_supplement_2026-11-30의526개, measurement_quality_2026-11-30의42개가 모두 통과했다. 기존20건 장애 실험과 TCP/UDP24회 원본의 별도 삭제/수정은 없으며 기존 보존 기록과 파일 해시 대조를 사용했다. Agent ID·code·미커밋 파일·실험 원본은 보존했다. 현재 조회한 counter 증가 자체는 파일 수정 또는 인위적인 장애 주입이 아니다.

최종 판정은 **WARNING — inventory/보존 점검 PASS, L1/L2 시점별 Metric 부재와 L5/L6 독립 평가 불가**다. 현재 자료로 L3/L4/L7의 관측 근거를 연결할 수 있지만, 미수집 계층의 정상/장애나 Cloudflare 거부 위치를 확정하지 않는다.


## 2026-11-30 L1/L2 계측 코어 준비 현황

새 link_layer.py 코어는 Measurement의 실제 default_interface를 받아 Carrier/operstate/speed/duplex와6개표준 Counter를 읽는다. UTC snapshot과monotonic구간, Interface identity 및 초기화 징후를 검사하고 Delta의0/null을 구분한다. 코어·테스트 commit은 09acc7e이며153/153 PASS다.

다만 현재 배포 Metrics 모델에는 link_layer가 없고 확정 계약을 확인하지 못해 main.diagnose·API serializer에는 연결하지 않았다. 따라서 앞선 표의 **Measurement 저장 여부는 여전히 미저장**이며, 신규 수집 라이브러리의 존재를 서버 통합 완료로 해석하지 않는다. 기존 $.metrics.link는 초안일 뿐이고 요청된 $.metrics.link_layer의 확정 계약을 대신하지 않는다. #51은 변경하지 않았다. 상세 차단 사유와 남은 작업은 [LINK_LAYER_MEASUREMENT_AGENT.md](LINK_LAYER_MEASUREMENT_AGENT.md)에 있다.


## 2026-11-30 최종 확장 — #52 link-layer-v1 저장 확인

이 문서의 기존표는#51당시의수집범위다.이제#52부터는실제metrics.link_layer계약을전체진단에연결했으므로,앞절의“main미연결/Measurement미저장”준비상태는해소됐다. 이전$.metrics.link제안은실제서버계약으로전송하지않았으며$.metrics.link_layer를사용한다.

| 실제 저장 경로 | 단위/의미 | #52 상태 |
|---|---|---|
| metrics.link_layer.interface | 실제종료snapshot Interface | enp1s0 |
| metrics.link_layer.carrier / operstate | L1 Boolean/상태문자열 | true/up |
| metrics.link_layer.speed_mbps / duplex | Mbps/협상duplex | 100/full |
| metrics.link_layer.sample_started_at / sample_finished_at | timezone-aware UTC | 진단측정구간시각 |
| metrics.link_layer.duration_seconds | monotonic초 | 41.13504068800012 |
| metrics.link_layer.counters_before / counters_after / counters_delta | 각rx/tx packets/errors/dropped의uint64누적/구간count | 전체6개지원; packets+1681/+2770, errors/drops+0 |
| metrics.link_layer.counter_interval_valid / counter_invalid_reason | 구간유효Boolean/사유 | true/null |
| metrics.link_layer.contract_version / status | 계약/수집성공상태 | link-layer-v1/ok |

#52의독립GET이일치하고network-layer-v1.1 L1/L2모두NO_VIOLATION/complete다. NIC전체Counter로background·관리트래픽을포함하며기존TShark/Probe의표본·재전송률과분리한다.상태값down이나carrierfalse도측정성공일수있고0/null을구분한다.이외기존L3/L4/L7·L5/L6한계는유지한다. source09acc7e의코어와177개통과한통합구현은별도Git에보존했다.상세는LINK_LAYER_MEASUREMENT_AGENT.md에있다.
