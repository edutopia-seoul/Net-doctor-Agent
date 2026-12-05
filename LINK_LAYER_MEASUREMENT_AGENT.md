# SERVER-C L1/L2 계측 최종 통합 결과

2026-11-30 KST에 기존 계측 코어를 재사용해 link-layer-v1을 전체 진단과 연동했다. 신규 **Measurement #52**, POST HTTP200, 독립 GET 일치, network-layer-v1.1의 L1/L2 NO_VIOLATION/complete를 확인했다. 이전 배포 미확인 단계 보고서는 data/validation/link_layer_integration_2026-11-30/LINK_LAYER_MEASUREMENT_AGENT.preintegration.md에 보존했다.

## 계약 확인

http://192.168.0.3:8000/openapi.json을 새로 조회했다. POST /api/v1/measurements의 requestBody $ref→MeasurementIn→metrics $ref→Metrics→link_layer.anyOf의 LinkLayerMetrics와 nullable 항목을 확인했다. counters_before/after/delta는 LinkCounters를 참조한다. 사용자 전달 확정 계약과 구조·필드·Enum이 일치하며 cross-field 의미도 제공된 계약을 기준으로 적용했다. 로컬 문서 유무를 재개 조건으로 삼지 않았다.

contract_version=link-layer-v1과 status만 필수이며 선택값은null을 보존한다. link_layer15필드 외의 ifindex·inode·boot_id·kind·scope 등은 API에 추가하지 않는다. Counter는 strict integer0~18446744073709551615이고 carrier/interval_valid는 strictBoolean이다. OpenAPI의 maximum 표시가 부동소수점으로 반올림될 수 있어 정확한uint64 상한은 전달된 문서의 정수를 사용했다. nullable/구형 생략도 fixture로 검증했다. schema_version1.0을 유지했다.

실제 OpenAPI SHA-256은 f8999429a8875b85622be96d105552904d9a14533366bff9d754eca0128ebadf이며 원문과 추출 fixture를 보존했다. error/skipped 정규화, status 수집 성공과 실제 down 관측의 구분, UTC/monotonic 정합성 및 partial Counter 구간 규칙을 계약에 맞췄다.

## 기존 코어 재사용과 진단 구간 연결

09acc7e의 link_layer.py와 기존153개 테스트는 유지했다. 새 link_layer_payload.py는 wire adapter·구간 연결만 담당한다. 기존 interface 탐지 결과의 network.default_interface로 시작 snapshot을 얻는다. Gateway/Internet Ping, DNS, Traceroute, HTTP, 기존 TShark, opt-in Controlled Probe, opt-in iperf3가 모두 끝난 뒤 default route를 읽기 전용으로 재확인하고 종료 snapshot을 얻는다. Interface 이름을 코드에 고정하지 않았다. Counter 종료 이후 diagnose가 반환돼 queue/POST를 수행한다.

동일 ifindex/sysfs 경로·inode/boot_id, snapshot 내 안정성, Counter 감소·carrier_changes 감소 등 기존 코어의 검증을 재사용한다. Counter의 재초기화가 식별자 변화나 감소를 남기지 않으면 완전히 검출할 수 없으며 순차sysfs읽기는 원자적 snapshot이 아니다. 이번 before/after Identity는 동일했다.

시간은 monotonic으로 계산하고 timezone-aware UTC 시각 차이와0.01초 이내인지 별도 확인한다. 실제 차이는 -0.000004688000초다. 시계 보정·잘못된 시간·Interface 변경/재생성 징후·Counter 감소가 있으면 Delta 객체 전체를null로 만들고 확인된 사유만 보낸다. 단순 감소를 counter_reset으로 확정하지 않는다.

일부 Counter 누락은 해당 필드만null로 둔다. 다른 정상 쌍이 있으면 counter_interval_valid=true/partial을 허용하고 invalid_reason은null이다. 유효한 구간에서만 after-before를 계산하고 실제0·false를 보존한다. error는 물리 상태·Counter 관측을 모두null로 보내고 skipped는 시각·시간까지null로 보낸다. 종료 관측이 실패하면 확보된 시작 관측을partial로 보존한다. L1은 최신 성공 snapshot에서 가져오며, 종료 시 Interface가 바뀌면 최종 Interface 이름을 사용해 기존 network.default_interface와의 불일치를 서버가 확인할 수 있게 한다.

collector_status에는 link_layer와 payload동일 status를 넣고, 기존 Collector 항목의 상대 순서를 유지했다. sysfs Counter는 NIC전체 background·관리/API 트래픽까지 포함한다. 기존 TShark·Probe·iperf3 통계를 대체하거나 합산하지 않는다.

## 실제 Measurement #52

SERVER-C192.168.0.4/enp1s0→SERVER-B192.168.0.3이다. Agent ID549dc09b-4438-4e02-ad3b-2e70c4110b95를 유지했다. 전체 진단1회이며 Controlled Probe를 함께 검증하고 iperf3는 비활성화했다. 운영 Interface에 장애를 주입하지 않았다.

관측 구간은 **2026-11-30T02:48:40.026508+09:00~2026-11-30T02:49:21.161544+09:00**, monotonic **41.135040688초**다. Carrier=true, operstate=up, speed100Mbps, duplex=full, status=ok, counter_interval_valid=true, counter_invalid_reason=null이다.

| Counter | 시작 | 종료 | 증가량 |
|---|---:|---:|---:|
| rx_packets | 61701 | 63382 | 1681 |
| tx_packets | 73799 | 76569 | 2770 |
| rx_errors | 0 | 0 | 0 |
| tx_errors | 0 | 0 | 0 |
| rx_dropped | 0 | 0 | 0 |
| tx_dropped | 0 | 0 | 0 |

Counter는 패킷·오류/drop 누적 count 또는 구간 증가량이며 손실률이나 초당 비율이 아니다. errors/drops 증가0은 이번 유효 관측 구간의 결과이며 케이블·스위치·전 경로의 완전 정상을 증명하지 않는다.100Mbps는 협상 속도이고 최대 처리량 시험 결과가 아니다.

```json
{
  "contract_version": "link-layer-v1",
  "interface": "enp1s0",
  "status": "ok",
  "sample_started_at": "2026-11-29T17:48:40.026508+00:00",
  "sample_finished_at": "2026-11-29T17:49:21.161544+00:00",
  "duration_seconds": 41.13504068800012,
  "carrier": true,
  "operstate": "up",
  "speed_mbps": 100,
  "duplex": "full",
  "counters_before": {
    "rx_packets": 61701,
    "tx_packets": 73799,
    "rx_errors": 0,
    "tx_errors": 0,
    "rx_dropped": 0,
    "tx_dropped": 0
  },
  "counters_after": {
    "rx_packets": 63382,
    "tx_packets": 76569,
    "rx_errors": 0,
    "tx_errors": 0,
    "rx_dropped": 0,
    "tx_dropped": 0
  },
  "counters_delta": {
    "rx_packets": 1681,
    "tx_packets": 2770,
    "rx_errors": 0,
    "tx_errors": 0,
    "rx_dropped": 0,
    "tx_dropped": 0
  },
  "counter_interval_valid": true,
  "counter_invalid_reason": null
}
```

## 저장과 독립 조회

POST 시작은 2026-11-29T17:49:21.163659+00:00이며 sample_finished_at 이후임을 실제 시각으로 검증했다. POST는1회, HTTP200이고 실제 응답의 id=52로 독립 GET했다. 타임아웃은 없었으며, 실행기는 timeout이어도 Agent ID/timestamp로 저장을 대조하고 추가POST하지 않도록 구성했다. 확인된 자기 pending파일만 제거해 Pending0이다.

GET의 UTC Z와 송신 +00:00은 실제 시각으로 비교했다. link_layer, 기존 다른 metrics, collector_status가 모두 일치했고 Counter 정수0·Boolean true/false·null이 계약대로 유지됐다. History에서도 신규ID를 확인했다.

## network-layer-v1.1과 기존 진단

GET /api/v1/measurements/52/network-layers?policy_version=network-layer-v1.1을 명시했다. 응답 policy_version과 link_layer를 확인했으며 L1/L2는 각각 NO_VIOLATION/complete다. L1은 Carrier/operstate에서down 징후 없음, L2는 유효한 구간에서RX/TX errors/drops 증가 없음에 근거한다.100Mbps/Full만으로 판단한 결과가 아니다. 파라미터 생략 시의v1 호환 동작을 변경하지 않았다.

Rule severity=normal, AI available=True, Health Score100/low_confidence 유지다. 기존 TCP표본은26개, 별도 Probe는240개이고 이들을 링크 Counter나Health Score의기존표본과혼합하지 않았다. 기존 DNS Cloudflare 상태는 connection_refused이며 이번 계측 개선으로 원인·설정을 임의 변경하지 않았다. AI 기능·Health Score·Severity Guard·LAB 정책은 개발/변경하지 않았다.

## 테스트·보존·Git

기존153개+신규24개=177 PASS, failures0/errors0/skipped0이다. 배포 fixture/typed payload·uint64/Boolean/Enum·UTC와monotonic불일치·부분지원·감소/재생성·0/null·error/skipped·구형 생략·진단 전체Collector 순서·queue/POST 직렬화·종료 route조회Timeout을 검증했다. Timeout 예외 안전 처리는 실측 후 Mock회귀로 추가 확인했으며 이를 이유로 새 Measurement를 반복하지 않았다. 실측 당시 adapter와 최종 adapter를 별도로 보존했다.

기존 1568개 파일을 해시로 대조했고 허용한main/보고서 변경 외에는 변경·누락이 없었다. 기존 코어·다른 미커밋작업과 실험 원본·SHA256SUMS·Agent ID를 유지했다. 서버ID21~51의31개 응답 hash도 전후 일치했다. 운영link/route/pfifo_fast, Timerdisabled/inactive, 시간동기화yes가 유지됐고 Pending0·잔여dumpcap/tshark/iperf3없음이다. 장애주입·추가iperf3시험은0회다.

Branch feature/tcp-udp-detail-contract, 통합 코드commit **9e7283ac41108477d44c34b064af87cfbd8f8b33**다. 관련 adapter/main/계약fixture/테스트4개 파일만 검토 후 커밋했고 기존 config/IP이전·보고서·다른 테스트의 미커밋 변경은 그대로 유지했다. push/reset/checkout은 수행하지 않았다.

상세 근거는 /home/ikeawolf/NetDoctor-Agent/data/validation/link_layer_integration_2026-11-30/에 있다. measurement.json·collector_diagnostics.json·post_response/get_measurement·post_get_comparison·network_layers_v1_1·diagnosis·health_score·history·tests·preservation·원본OpenAPI·실행기/소스·SHA256SUMS를 보존한다. API Key·환경파일·원시PCAP·HTTP Payload를 자료에 저장하지 않았다.

최종 판정은 **PASS — L1/L2 실측·저장·v1.1분석 통합 완료**다. 기존 DNS거부와LOW_CONFIDENCE는 별도 관측 한계로 남으며 이번 결과를 링크 전체의 정상 확증으로 확대하지 않는다.
