# 실험 방법과 재현 범위

## 환경과 세션을 분리한다

2026-09-28 장애 20 건, 2026-10-13 Wi-Fi TCP/UDP, 2026-11-29 실제유선기준선,
2026-11-29 격리원본, 2026-11-30 보완/별도 JITTER_HIGH, 51~53 통합검증을구분한다.
기존 Wi-Fi3 초시험과유선/격리 6 초시험을같은모집단으로평균내지않는다.

유선 5 건은이전 POST/AI 완료후순차진단했다. 운영 NIC 에장애를넣지않았다.
격리시험은 TCP5Mbps→UDP2Mbps, 각 6 초, 1stream, agent_to_target 이다.
원본 13 세트뒤 JITTER-03 오류에서미실행 12 세트를중단했고후속세션에서 12 세트를보완했다.
따라서원조건 25 세트는 24 완전성공+1partial, 별도 JITTER_HIGH3 세트를합하면 28 시도/27 완전성공/1partial 다.
초기 CSV 의 12 개 not_executed 는그날계획이력으로남겨두고후속 CSV 로보완한다.

| 조건 | 설정 |
|---|---|
| NORMAL | 장애없음 |
| DELAY | sender-egress delay100ms |
| JITTER | delay50ms variation20ms |
| LOSS | random loss5% |
| BANDWIDTH | TBF3Mbps→netem delay0/limit100 |
| JITTER_HIGH | 별도 delay100ms variation50ms, 사전고정 3 세트 |

원본세션의지속 Listener 와보완의 protocol 별 one-off Listener 는수명관리가다르다.
CSV/JSON 에 session 을남기며합산통계는해당조건의기술적요약이다. 인과추론/동일분포보증이아니다.
오류를재실행으로덮지않고 TCP 성공/UDPnull 을유지했다. measured0 과미측정을구분한다.

## 평가와 통계

저장된 campaign_statistics 의평균/표본 SD(n−1)/min/max/valid_n 을사용했다.
partial 의성공 TCP 는포함하고실패 UDP 는 metric 별 missing_n 에남긴다.
후보정책은 Receiver/Target<0.90, UDPloss>3%, jitter>20ms, 실측≥5 초, UDP≥500packets 다.
당시 snapshot 에는 loss 평가의최소 lost3 개도있다. TCP 재전송경고는비활성이다.
격리데이터의로컬후보비교와 SERVER-B 실제 Rule 결과를구분하며이번자료정리에서는엔진을호출하지않았다.
목표제한 5/2Mbps 와협상 100Mbps 는서로다르다. 설정 variation20ms 와실측 jitter20ms 도동일하지않다.
원본정밀도/null/조건/명령/qdisc 를공유 JSON 과 CSV 에유지했다. 미측정 Gateway/DNS/HTTP 를생성하지않았다.
