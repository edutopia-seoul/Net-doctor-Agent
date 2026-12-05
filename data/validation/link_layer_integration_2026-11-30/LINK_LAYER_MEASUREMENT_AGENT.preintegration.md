# SERVER-C L1/L2 인터페이스 계측 준비 및 계약 확인

점검일은 2026-11-30 KST다. **조회·계산 코어 구현과153개 테스트는 완료했으나, 배포 OpenAPI에 link_layer가 없어 Measurement 통합·신규 진단·POST/GET 검증은 보류했다.** 완료된 통합으로 보고하지 않는다.

## 배포 계약 차단 사유

확인 대상은 http://192.168.0.3:8000/openapi.json이다. 직접 조회와 Cache-Control:no-cache를 사용한 query별 재조회에서 Metrics.properties는 gateway_ping/internet_ping/dns/traceroute/http/tcp/throughput의7개뿐이었다. 전체 OpenAPI에서 link_layer 문자열은0건이고 LinkLayer/Counter 모델도 없었다. Network Layer Diagnosis의 GET /api/v1/measurements/{measurement_id}/network-layers는 배포돼 있지만 이는 L1/L2 입력 계약의 배포 증거가 아니다.

로컬 확정 계약 문서도 찾지 못했다. NETWORK_LAYER_METRIC_INVENTORY.md의 $.metrics.link는 이전 제안일 뿐이며 새 서버의 확정 계약으로 사용하지 않았다. 사용자의 “실제 서버에 확정된 필드명과 자료형을 사용” 및 “의미가 불명확하면 해당 부분을 임의 구현하지 않는다” 지시를 따라 API mapping을 만들지 않았다. HTTP200만으로 미정 필드의 저장을 보장할 수 없으므로 시험용 POST도 하지 않았다.

시작 시점 OpenAPI SHA-256은 d5e233d06545fd2ec16dff181edd4912b5a570b911111ad9561b43112d025199다. 확인한 JSON과 계약 누락 기록은 data/validation/link_layer_2026-11-30/에 보존한다. SERVER-B의 최신 확정 필드/모델과 Counter 구간 의미가 제공되면 serializer·main.diagnose 통합과 신규 Measurement1회 검증을 이어갈 수 있다.

## 독립적으로 구현한 읽기·구간 계산 코어

netdoctor/collectors/link_layer.py는 Linux sysfs의 안전한 이름만 받아 읽기 전용 snapshot을 만든다. snapshot_network는 기존 network.default_interface를 사용하며 enp1s0을 고정하지 않는다. carrier/operstate/speed/duplex와 rx_packets/tx_packets/rx_errors/tx_errors/rx_dropped/tx_dropped를 읽고, 미지원·누락·잘못된 값은null로 유지한다. carrier0과 counter0은 실제false/0으로 보존한다. Wi-Fi·Ethernet·loopback·virtual/unknown을 내부 문맥으로 구분하며 Wi-Fi의 비지원 speed/duplex를 Ethernet 값이나 Tx bitrate로 대체하지 않는다.

Snapshot 내부의 Identity/Snapshot/Interval dataclass 이름은 **서버 JSON 계약이 아니다.** sampled_at은 UTC, 시간 차이는 monotonic clock으로 계산한다. ifindex·sysfs 경로/inode·boot_id를 snapshot 전후와 구간 양끝에서 비교한다. 불완전/불안정 식별자, Interface 변경, Counter 감소, carrier_changes 감소와 잘못된 monotonic 구간은 전체 Delta를null로 만든다. 단일 Counter가 누락/잘못된 값인 경우 해당 Delta를null로 두고 다른 유효 Counter 결과는 보존한다. 유효한0증가량은0이다.

Kernel counters는 초기화하지 않는다. Counter의 드라이버 reset 후 값이 이미 이전 값 이상까지 증가한 경우처럼 식별자·감소 징후가 없는 초기화는 완전히 탐지할 수 없다. sysfs6개 파일은 순차 읽기이므로 하드웨어 원자적 snapshot이 아니다. Carrier 변경이 증가했다는 사실만으로 Counter reset이나 물리 장애를 단정하지 않는다.

## 실제 읽기 전용 확인

실제 Interface는 enp1s0, Carrier True, operstate up, speed 100Mbps, duplex full다. 단일 readonly snapshot의 누적 Counter는 아래와 같다.

| Counter | 읽기값 |
|---|---:|
| rx_packets | 33144 |
| tx_packets | 37177 |
| rx_errors | 0 |
| tx_errors | 0 |
| rx_dropped | 0 |
| tx_dropped | 0 |

이것은 전체 진단의 시작/종료 실측이 아니며 Delta·관측 구간을 생성하지 않았다. 전체 NIC의 background/관리/API 트래픽도 포함하는 Counter이고 NetDoctor 발생 트래픽만의 값이 아니다. 절대 오류/drop0만으로 현재 물리 경로나 케이블/스위치의 정상·장애를 확정하지 않는다.

## 미완료 부분과 통합 순서

1. 확정된 metrics.link_layer의 필드명·자료형·Enum·required/null 조건, before/after/delta 구조, interval·reset·identity 표현을 배포 OpenAPI/계약으로 확인한다.
2. 기존 interface 탐지 후 첫 네트워크 측정 전에 시작 snapshot을 얻고, 마지막 Collector가 끝난 뒤 동일 Interface를 재확인해 종료 snapshot을 얻도록 main.diagnose에 연결한다. 이 연결은 아직 하지 않았다.
3. 서버 계약 serializer와 구형 payload 호환 테스트를 추가한다. 기존 TShark/Probe/iperf3 필드는 분리 유지한다.
4. 테스트 후 단일 정상 전체 진단을 실행하고, 종료 Counter 관측 이후에만 POST한다. POST timeout 시 Agent ID/timestamp로 저장을 확인하고 중복 전송하지 않는다.
5. 독립 GET에서 before/after/delta·시간·품질을 대조하고 network-layers/Rule/AI/Health Score를 확인한다.

현 단계의 신규 Measurement ID·POST·GET 신규 필드 일치·신규 L1/L2 API 판정은 **미수행/확인 불가**다. 기존 #51의 network-layers를 읽기 전용 조회한 결과 L1/L2는 모두 INSUFFICIENT_DATA/unavailable이었다. 이를 신규 계측 결과로 대체해 보고하지 않는다. 기존 Rule·AI·Health Score 로직과 결과는 수정하지 않았다.

## 테스트와 보존

기존132개를 먼저 재실행해 통과했고, 신규21개를 추가해 **153 passed, failures0/errors0/skipped0**다. 신규 테스트는 임시 sysfs 디렉터리·Mock을 사용하며 운영 링크를 끊지 않는다. Ethernet·자동 Interface 선택·Carrier/Duplex 미지원·Wi-Fi/없는Interface·누락/잘못된 Counter·0/null·Counter 증가/초기화·Interface index/inode/경로/boot 변경·비정상 시간·UTC와monotonic 분리 등을 검증했다. 배포 계약 미확인으로 신규 wire 계약 및 실제 업로드 테스트는 미완료다.

Branch feature/tcp-udp-detail-contract, 코어·테스트 보존 commit 09acc7e325412869622998dbe0f57d20a7acacf2다. main/config/기존 Collector 및 기존 미커밋 변경은 유지한다. 별도 push/reset/checkout은 수행하지 않았다. 요청한 기존 Agent ID와 Measurement ID21~51은 수정·재전송하지 않았고 신규 진단·iperf3·장애 주입은0회다. Timer disabled/inactive, Pending0, enp1s0 pfifo_fast와 기존 route/link는 유지한다.

## 결론

**WARNING — 로컬 계측 코어 PASS / 배포 계약 누락으로 전체 통합 미완료.** SERVER-B 계약 확인이 필요한 상태이며 새 필드나 상태를 추측해 송신하지 않았다. 보고서는 LINK_LAYER_MEASUREMENT_AGENT.md, 근거는 data/validation/link_layer_2026-11-30/다.
