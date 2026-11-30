# Collector 수집 원리·JSON 경로·단위

제품 Collector 를 기준으로 정리했다. 모든경로는 schema1.0 의측정시점값이다.
null=미측정/실패, 0/false=실제관측이다. Agent 는 Rule/Score/AI 판정을대체하지않는다.

## Network 와 L1/L2

network.default_interface/local_ip/gateway/dns_servers 는 ip JSON 의첫 default route 와 resolver 관측이다.
등록 metadata 의 hostname/MAC/interface 목록은 Measurement 계측과구분하며공개사본에서제외한다.
metrics.link_layer.contract_version=link-layer-v1, interface 는선택된 NIC, status 는 ok/partial/error/skipped 다.
carrier 는 boolean, operstate 는 Linuxenum, speed_mbps 는 Mbps>0, duplex 는 full/half/unknown 이다. 미지원은 null.
시작/종료 UTC 와 monotonic 시간을관측하고시각차오차≤0.01 초를확인한다.
동일 Interface/부팅/ifindex/sysfs 경로/inode 확인과 Counter 감소·누락·시각이상을검증한다.
counters_before/after/delta 의 rx_packets/tx_packets/rx_errors/tx_errors/rx_dropped/tx_dropped 는각각정수개수다.
delta=after-before 이며유효구간에서만계산한다. reset/교체/감소/잘못된시간은 delta 객체전체 null 과사유다.
Counter 는 NIC 전체누적통계이고패킷손실률/초당비율이아니다. POST 는관측종료후수행한다.

## Ping·DNS·HTTP·Traceroute

| JSON 경로 | 수집/계산 | 단위·한계 |
|---|---|---|
| metrics.gateway_ping / internet_ping.*_rtt_ms | ping 응답의 min/mean/max | ms;단방향시간아님 |
| *.packet_loss_pct | ping 송수신요약의손실 | %;작은표본은설정확률과다름 |
| *.jitter_ms | 연속수신 RTT 차의평균절댓값 | ms;iperfUDPjitter 와다름 |
| metrics.dns.system_ms/google_ms/cloudflare_ms | system/8.8.8.8/1.1.1.1, dig +tries1/+time2 UDP | ms 정수;실제 0 보존, 실패 null |
| metrics.dns.query_success.* | resolver 별성공 boolean | 응답시간/RCODE 와함께해석 |
| metrics.dns.resolver_results.* | status, rcode, transport | ok/timeout/connection_refused/dns_error/no_answer/error/skipped |
| metrics.dns.resolved_ip | 첫성공 A 응답 | IPv4;개인브라우징수집아님 |
| metrics.http.dns_ms/connect_ms | curl time_namelookup/time_connect×1000 | 요청시작부터누적 ms |
| metrics.http.tls_ms | (time_appconnect-time_connect)×1000 | TLS 구간 ms, 미지원 null |
| metrics.http.ttfb_ms/total_ms | time_starttransfer/time_total×1000 | 누적 ms;TTFB 는순수서버시간아님 |
| metrics.http.status_code | curl HTTP 응답코드 | 정수상태 |
| metrics.traceroute.hops[] | traceroute -n -w1 -q1, 홉별주소/평균 RTT/timeout | ms/홉;무응답은장애확증아님 |
| metrics.traceroute.hop_count | 출력홉행개수 | 실제전체경로길이보증아님 |
| metrics.traceroute.latency_jump_hop/ms | 앞유효홉대비첫≥30ms 점프 | 정책판정과구분된 parser 힌트 |

DNS 질의는 UDP 명시/TCP 자동 fallback 없음, dig 외부 timeout5 초다. transport 거부와 RCODE REFUSED 는구분한다.

## 기존 TShark 와 Controlled TCP Probe

기존 metrics.tcp 의 captured_packets/retransmissions/retransmission_pct/duplicate_ack/rst/zero_window 는
HTTP 진단대상 IPv4+port 의 dumpcap→tshark 필드 pipe 분석이다. 기본 5 초, 허용 1..30 초, 진단 curl1 회로저표본일수있다.
일반/fast retransmission 이같은패킷에있으면합쳐 1 개로세고, 비율=재전송패킷/해당분석표본×100 이다.
기존 parser 는분석필드가전부빈행을제외할수있어완전한 wire 상의 packetcount 로과장하지않는다.

metrics.tcp.controlled_probe 는 status/target/duration_seconds/requested_connections/successful_connections 와
같은 6 개통계필드를독립저장한다. SERVER-B .3:8000/health 만허용하며 20 개의새 socket/순차/최대 2Hz/전체 20 초다.
캡처자체 16 초, packetcap4096, 연결/응답각 1 초이내의남은예산을사용한다.
로컬예약 source port 와양끝 IP/port4-tuple 로소유흐름만집계하고무관한 TCP 를제외한다.
Probe 재전송률분모는그 Probe 의캡처 TCP 패킷수이며기존 TShark 나 iperf 재전송수와섞지않는다.
HTTP 응답은성공판별후버리고 PCAP 는익명 pipe 로만전달한다. 원시 PCAP/HTTPpayload 는저장하지않는다.

## iperf-summary-v1 전체 실제 필드

TCP→UDP forward/1stream/순차, 대상 allowlist. 기본 3 초/최대 10 초, 목표상한 TCP5/UDP2Mbps 다.
표에서 alias 는 receiver 와정확히같다. 실패 protocol 실측은 null, 성공 protocol 은유지한다.

| metrics.throughput 필드 | 단위/의미 |
|---|---|
| iperf_contract_version | iperf-summary-v1 고정 |
| test_direction | agent_to_target |
| test_status | 전체 protocol 결합 상태 |
| iperf_version | 실제 client version |
| tcp_mbps | Mbps (10^6 bits/s); receiver alias |
| tcp_receiver_mbps | Mbps; receiver 수신 요약 |
| tcp_sender_mbps | Mbps; sender 송신 요약 |
| tcp_target_mbps | Mbps; 요청 목표 |
| tcp_requested_duration_seconds | 초; 요청시간 |
| tcp_duration_seconds | 초; receiver 실제시간 |
| tcp_streams | stream 수(1) |
| tcp_test_status | TCP 상태 |
| tcp_retransmits | sender retransmits 횟수 |
| udp_mbps | Mbps (10^6 bits/s); receiver alias |
| udp_receiver_mbps | Mbps; receiver 수신 요약 |
| udp_sender_mbps | Mbps; sender 송신 요약 |
| udp_target_mbps | Mbps; 요청 목표 |
| udp_requested_duration_seconds | 초; 요청시간 |
| udp_duration_seconds | 초; receiver 실제시간 |
| udp_streams | stream 수(1) |
| udp_test_status | UDP 상태 |
| udp_jitter_ms | receiver jitter(ms) |
| udp_loss_pct | receiver loss(%) |
| udp_lost_packets | lost sequence packet 수 |
| udp_total_packets | 검증된 loss 분모; 3.20/1stream/omit0 에서 sender packets 우선 |
| udp_receiver_packets | receiver sequence counter; 성공도착수 아님 |
| udp_datagram_bytes | 요청 datagram bytes |

총 27 필드다. reverse/bidir/omit profile 은별도검증없이지원하지않는다. UDP 분모정합성이불명확하면 null 과경고를남긴다.
성공실측 Duration≥5 초·UDP≥500 개여부는 LAB 평가의표본조건이며목표전송률을맞추도록값을수정하지않는다.

## 전송과서버분석

collector_status 는각수집상태이고진단 severity 와다르다. schema_version1.0 을유지한다.
HTTP/ledger/Queue 상세는 AGENT_OPERATION_GUIDE.md, Rule/Score/LAB/OSI/AI 실측은 FINAL_E2E_RESULTS.md 에있다.
