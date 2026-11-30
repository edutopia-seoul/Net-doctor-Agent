# 발표에서 사용할 확정 사실

- Agent 는 Linux 네트워크관측·Collector·구조화전송, SERVER-B 는 Rule/Score/LAB/OSI/AI 를담당한다.
- 현재환경: C192.168.0.4/enp1s0/Ethernet100MbpsFull, B192.168.0.3:8000/5201.
- 실측소스 5a01e00, 이전검증 HEAD931efa0, 최종 tag v3.0.0-demo. 정확한릴리스 ID 는 ZIP 내 RELEASE_IDENTITY.json.
- 전체 193 테스트 PASS 와깨끗한 HEAD 설치재현. Python 배포 metadata0.1.0 은그대로다.
- #53 신규 1 건, HTTP200/독립 GET 일치, Collector9ok+DNSpartial1.
- Link up/100/full, RX+3693/TX+6872, errors/drops0, 유효 52.998 초.
- TCP 수신 5.065981Mbps/재전송 0, UDP2.001272Mbps/Jitter0.056575ms/loss0%/1037 개.
- 기존 TCP26 개와 Probe240 개/20 연결은별도표본이다. Score100/LOW_CONFIDENCE 를그대로보존했다.
- AIv2 신규자동저장, Ollama/Fallback 없음, 사실 47 개대조, AI58.639 초. 전체검증약 112.94 초.
- 기존 20 건/Wi-Fi12 세트/유선 5 건/격리 28 세트를환경별구분한다. 격리는 27ok+JITTER-03partial1.
- JITTER_HIGH 실측 28.804833/35.633956/30.470721ms 로 3/3 이 20ms 초과다. 실제 Rule 양성평가와입력확보는별개다.
- 이번릴리스정리는신규측정/업로드/장애주입/운영변경없이저장자료만사용했다.
