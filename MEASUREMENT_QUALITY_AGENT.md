# SERVER-C TShark 및 DNS 측정 품질 개선

검증일은 2026-11-30 KST이며 Measurement #51의 timestamp는 2026-11-29T16:26:01.085495+00:00다. 전체 진단1회, Measurement POST1회로 HTTP200 저장을 확인했다. 신규 Probe/DNS 상세와 기존 TCP 필드는 독립 GET에서 모두 일치했다. 추가 iperf3 시험은 수행하지 않았다.

## 기존 TShark 저표본 원인과 유지 범위

기존 tcp.collect는 실제 default Interface enp1s0에서 5초간 동작한다. 설정 HTTP URL example.com의 IPv4주소와 TCP443만 capture filter로 선택하고, curl1회로 트래픽을 발생시킨다. 캡처 프로세스를 생성한 직후 curl을 시작하며 별도의 캡처 준비 확인은 없다. 이전28~33개와 이번30개는 짧은 단일 HTTP/TLS 요청 중심의 제한된 표본이다. 과거 원본에 stream/tuple와 정밀 시작 로그가 없어 과거 실제 흐름 수 또는 놓친 패킷 수를 확정할 수 없으며, 시작 경쟁은 가능성으로만 기록한다.

기존 Capture Window·Filter·Interface 탐지·통계 계산은 변경하지 않았다. 기존 재전송은 TCP analysis retransmission/fast_retransmission 중 하나라도 표시된 패킷을1회 세고, 수집된 TCP 패킷으로 나눈 비율이다. 새 Probe와 iperf3 retransmits를 합산하지 않는다.

## 신규 통제 Probe

기본 비활성화 상태이며 diagnose --with-tcp-probe로 해당 실행만 활성화한다. 설정 파일을 영구 변경하지 않았다. 대상은 정확히 http://192.168.0.3:8000/health만 허용하며 redirect·다른 host/path/scheme을 허용하지 않는다. HTTP 요청에 API Key를 넣지 않는다.

최대20개의 서로 다른 socket을 먼저 local IPv4/임시 port에 bind해 확보한다. 각 socket은 connect1회와 Connection:close 요청1회만 수행한다. 연결·수신 timeout과 요청당2초 예산, 응답16KiB 한도, 전체20초 예산을 두고 순차 실행한다. 시작 간격은 최소0.5초로 제한하며 이번 실제 최소 간격은 0.500164769초다. 성공 연결은 TCP 연결 후 HTTP200 응답을 소비한 경우로 정의했다.

준비 상태는 dumpcap의 File:- 출력을 확인한다.16초·4096패킷 한도, promiscuous mode 비활성, 실제 SERVER-B 경로와 Interface 일치 확인을 사용한다. BPF는 localIP/SERVER-B/8000/확보한 임시port로 범위를 제한하며 분석 후에도 양방향 TCP4tuple를 다시 검증한다. 캡처에서 확인한 고유 임시port도20개로, 각 요청의 독립 TCP 흐름을 대조했다. 일반 ping/DNS/HTTP·기존 TShark가 종료된 뒤 실행하고 iperf3보다 앞에 배치했다.

raw PCAP는 dumpcap→tshark 익명 pipe를 통과하며 파일로 저장하지 않는다. tshark 출력은 IP/port와 분석 flag만 메모리에서 처리하고 집계·소유 port·제한 검증 정보만 남긴다. HTTP body/header·인증정보·개인 browsing 자료를 기록하지 않는다. 정상·오류 모두 socket과 자식 프로세스를 정리하며 미측정 통계는 null로 유지한다.

## 배포 계약 확인

직접 GET한 /home/ikeawolf/NetDoctor-Agent/data/validation/measurement_quality_2026-11-30/openapi.json과 추출한 fixtures/measurement_quality_openapi.json을 기준으로 구현했다. 원본 OpenAPI SHA-256은 fb6df1279d0dde389bb88dea156e23f7a539889cdf646b93dd3e4b856b17b55f다. SERVER-B Branch/Commit feature/measurement-quality/b5fa339는 사용자 전달 정보이며 여기서 원격 Git 상태를 별도 확인한 것은 아니다.

- metrics.dns.query_success는 system/google/cloudflare의 nullable Boolean 객체다. Agent는 실행 결과를 실제 Boolean으로 유지한다.
- resolver_results는 같은 세 Resolver 키만 사용한다. 각 결과는 status 필수, rcode nullable string(1~64자), transport는 udp/tcp/unknown 또는null이며 추가 필드를 허용하지 않는다.
- DNS status는 ok/timeout/connection_refused/dns_error/no_answer/error/skipped다.
- controlled_probe의 status는 ok/partial/error/skipped이며 필수다. target은 nullable string(1~2048자), duration_seconds는 nullable number>0, 요청/성공/캡처/재전송/ACK/RST/window 계수는 nullable integer>=0, retransmission_pct는 nullable number0~100이다. 추가 필드를 허용하지 않는다.

schema_version1.0과 기존 필드를 유지했다. 측정값과 null은 로컬 계약 검사 및 실제 POST/GET으로 검증했다. runtime에 서버 전체 validator를 복제하지 않았다.

## 실제 #51 결과

기존 TCP sample=30, retransmissions0, retransmission_pct0.0, duplicate_ack/RST/zero_window0이다. 신규 Probe는 아래 값이며 기존 sample과 분리한다.

```json
{
  "status": "ok",
  "target": "http://192.168.0.3:8000/health",
  "duration_seconds": 16.077734905993566,
  "requested_connections": 20,
  "successful_connections": 20,
  "captured_packets": 236,
  "retransmissions": 0,
  "retransmission_pct": 0.0,
  "duplicate_ack": 0,
  "rst": 0,
  "zero_window": 0
}
```

재전송률은0/236×100=0.0%다. 236개는 이 Probe의 TCP패킷 수이며 네트워크 전체 트래픽이나 iperf3 지표가 아니다. 성공20/요청20, 실제시간16.077735초, 캡처된 고유 흐름20개다. 무제한 재시도·표본 보정은 하지 않았다.

## DNS 구현과 실측

각 Resolver에 dig1회, +tries1/+time2, 명시적 UDP(+notcp/+ignore)로 시험한다. 자동 TCP fallback을 하지 않으므로 이번 transport는 모두 UDP이며 TCP 접근 가능성을 검증한 것으로 해석하지 않는다. +comments로 RCODE를 수집한다. RCODE REFUSED/SERVFAIL/NXDOMAIN은 dns_error이며 소켓 connection refused와 구분한다. NOERROR에 A answer가 없으면 no_answer다. 실패 시간은 null, 실제 성공한0ms는0으로 유지하며 전체 실패에서도 상세 결과가 Measurement에 남는다.

| Resolver | status | rcode | transport | 응답 ms | query_success |
|---|---|---|---|---:|---|
| System | ok | NOERROR | udp | 62 | true |
| Google | ok | NOERROR | udp | 63 | true |
| Cloudflare | connection_refused | null | udp | null | false |

Cloudflare exit9, stderr는 빈 문자열이며 stdout 원문은 다음과 같다.

```text
;; communications error to 1.1.1.1#53: connection refused
;; no servers could be reached
```

해당 출력은 UDP 전송 계층의 연결 거부이며 DNS RCODE REFUSED 응답이 아니다. ISP/공유기/서버 방화벽 중 어느 지점이 원인인지는 확인하지 못했다. DNS·방화벽 설정을 변경하지 않았다. 원문은 collector_diagnostics.json에 보존하고 raw 오류를 계약 외 필드로 API에 추가하지 않았다.

## 서버 저장·Rule·AI·Health Score

POST는1회, HTTP200이며 응답까지 약42.57초였다. timeout/중복 전송은 발생하지 않았다. POST timeout 시에는 Agent ID/timestamp로 서버 저장을 조회하고 재POST하지 않도록 이번 실행기를 구성했다. 확인된 자신의 pending 파일만 삭제했으며 기존 queue를 일괄 전송하지 않았다. Pending0이다.

Rule severity=normal, findings/triggered_rules 없음, AI available=True, model=qwen3.5:4b-q4_K_M이다. Health Score v1.1은100, overall quality=low_confidence, TCP low_sample=true/sample_size30이다. Probe236개를 기존 sample에 더하거나 신뢰도를 올리지 않았다. Health Score·Rule 기준은 변경하지 않았다. History에51이 포함됐다.

최초 Health Score 조회에서 축약된 score_version=v1.1을 사용해404가 있었으며, 서버가 반환한 정확한 health-score-v1.1로 재조회해 HTTP200을 확인했다. 기존 오류 파일health_score.json과 정정 조회health_score_confirmed.json을 모두 보존했다. 이 정정은 읽기 전용 조회이며 추가 Measurement 업로드는 없었다.

## 테스트·보존·Git

기존109개+신규23개=132 passed, failures0/errors0/skipped0이다. 연결 수/대상 제한·2Hz·시간 예산·정확한 흐름 필터·무관한 트래픽 제외·부분 실패/Timeout·재전송 분모와 중복 flag·null/0ms·DNS 오류 분류·배포 계약·기존 schema·실행 순서·단발 CLI·queue/POST 직렬화를 검증했다.

기존 data963개 파일과 Agent ID hash가 일치한다. 서버 ID21~50의30개 응답 hash도 전후 일치했다. 과거 SHA256SUMS를 포함한 원본은 변경하지 않았다. enp1s0 link/qdisc(pfifo_fast), 전체route·namespace 목록은 전후 동일하며 dumpcap/tshark 잔여 프로세스가 없다. Timer disabled, Pending0, NTP synchronized=yes다.

Branch는 feature/tcp-udp-detail-contract다. 직전 Listener 로그 개선3개 파일만 c048b19로 분리 커밋했다. 이번 품질 소스·테스트·계약 fixture·이 보고서는 별도 커밋으로 보존하며 기존 설정/IP 이전·문서·테스트의 다른 미커밋 변경은 유지한다. 원격 push/reset은 수행하지 않았다.

상세 자료는 /home/ikeawolf/NetDoctor-Agent/data/validation/measurement_quality_2026-11-30/에 있다. measurement.json·post_response.json·get_measurement.json·post_get_comparison.json, collector_diagnostics.json, diagnosis.json, health_score_confirmed.json, history_confirmed.json, preservation.json, tests.json, OpenAPI와 새 SHA256SUMS를 포함한다. 문서·API Key·환경파일·원시 capture를 실험 원본에 덧붙이지 않았다.

최종 판정은 구현/계약/저장/복구 PASS, **Cloudflare UDP 거부 원인 미확정 및 기존 low_confidence 유지에 따른 WARNING**이다.
