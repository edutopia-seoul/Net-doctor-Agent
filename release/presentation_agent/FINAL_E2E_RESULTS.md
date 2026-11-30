# Measurement #53 최종 통합 실측

2026-11-30 09:28 KST. 실제유선 C.4/enp1s0→B.3, 100MbpsFull.
실측소스 5a01e00/검증 HEAD931efa0. 전체 Collector1 회/Measurement POST1 회/새 ID53 한건.

| 항목 | 저장된 실제 결과 |
|---|---|
| POST/GET | HTTP200, 입력필드와독립 GET 일치, 동일 timestamp 후보 1 개 |
| Collector |9ok, DNSpartial1, error/skipped0 |
| L1 |carriertrue/up/100Mbps/full |
| L2 |RX182644→186337(+3693), TX220521→227393(+6872), errors/drops 증가 0 |
| 유효관측 |52.997975798 초, UTC 와 monotonic 정합, invalid reason null |
| Gateway/Internet |평균 RTT0.405/0.824ms, loss 각 0% |
| DNS |System25ms/Google54ms NOERROR UDP, Cloudflareconnection_refused/null |
| HTTP |200, TTFB239.550ms |
| 기존 TShark |26packets, 재전송 0 |
| ControlledProbe |240packets/20 성공연결, 재전송/dupACK/RST/zero-window0 |
| TCP |target5, sender5.066503651920197, receiver5.065981177936637Mbps, retrans0, 6.00253 초 |
| UDP |target2, sender2.0014085124199505, receiver2.001272139576835Mbps, 6.002486 초 |
| UDP 품질 |jitter0.056575318537256065ms, lost0/total1037/receiverCounter1037, loss0% |
| Rule/Score |normal, health-score-v1.1=100/low_confidence |
| LAB/OSI |iperf-lab-v1 NO_VIOLATION, L1/L2 NO_VIOLATION/complete, L7 WARNING/partial |
| AI |ai-diagnosis-v2 신규자동저장, ollama/availabletrue/Fallback 없음 |
| 근거 |measured_facts47 개, measurement evidence8 개대조;hypotheses/possible_causes 빈배열 |
| 시간 |Collector52.999249s, HTTP58.801022s, 진단 111.802784s, 조회검증포함 112.944997s |
| AI 단계 |서버 metadata58.639s, 모델 qwen3.5:4b-q4_K_M, 첫생성 validtrue, impact 서버후처리 |

#21~52 응답 hash 와#52 진단을그때대조해보존했다. 현재이패키지는저장자료를재사용하며서버에요청하지않았다.
판정은 E2E 기능 PASS/측정품질 WARNING 이다. DNS 실패위치나전체경로정상을확정하지않는다.
raw_json/measurement_53.deidentified.json 은 Agent ID 를대체한공유사본이며원본/API 재전송용이아니다.
원본과사본의각각다른 SHA-256 은 SANITIZATION.json/PROVENANCE.json 에있다.
