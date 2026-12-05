# NetDoctor Agent 최종 Release Candidate 준비

기준:2026-11-30, branch feature/tcp-udp-detail-contract. 기능runtime commit은5a01e001e9c6a374f97f700b6d22a8eb96f4cff5이며최종문서만후속커밋한다. 기존readiness보고서는최종검증근거폴더의 AGENT_RELEASE_READINESS.md.before-e2e에보존했다.

## 최종판정

**기능/단일저장/AIv2/HEAD재현성PASS, DNS부분실패·legacyTCP표본품질WARNING**이다. 신규Measurement#53한건을실제로저장했고HTTP200/독립GET일치/AIv2자동저장을확인했다. sourceollama/Fallback없음이다. 기존#21~52와Agent ID/실험원본을보존했다.

## 재현성정리완료

기존미커밋8개중runtime/주소/config/회귀테스트/README를선별정리했고,REPORT_AGENT의과거기록은일괄커밋하지않았다. current/final-e2e프로파일도source에보존했다. 깨끗한detachedworktree와새venv에서외부다운로드없이설치/193개테스트를재현하고,실측도그HEAD코드에서수행했다. runtime PYTHONPATH는제거했고운영venv를재설치하지않았다. 과거보고서/실험원본/migration자료는미추적/private로보존한다.

최종HEAD의재현기록은data/validation/final_end_to_end_2026-11-30/head_final_reproduction.json이며기능runtime commit과문서commit의소스동일성을검증한다. release tag나push는하지않았다.

## 현재운영과설치

SERVER-C.4/enp1s0/Ethernet100MbpsFull,SERVER-B.3:8000및iperf3.3:5201이다. config.yaml의throughput는기본비활성,Probe도기본비활성이고L1/L2는전체진단에포함된다. config.final-e2e.yaml은6초TCP5/UDP2Mbps/1stream을명시하며opt-in이필요하다. 이전.201/.202·wlp1s0원본과config.iperf-smoke.yaml은역사자료로구분한다.

Linux/Python>=3.10·표준라이브러리,buildsetuptools>=68,iproute2/iputils-ping/traceroute/bind9-dnsutils/curl/ethtool/tshark/wireshark-common/iperf3/chrony및격리도구util-linux/coreutils가필요하다. 보호환경파일의변수명은NETDOCTOR_SERVER_URL/NETDOCTOR_API_KEY/NETDOCTOR_DATA_DIR이고값을Git/문서/CLI인수에넣지않는다. 데이터와기존Agent ID를복원한뒤CLI를실행한다. 비rootcapture는wireshark그룹과dumpcapcapability가필요하다. 설치·실행·실험·복구명령의현재기준은README.md다.

## Timeout과재전송안전성

업로드socketconnect/TLS5초/read I/O180초/전체HTTP210초가별도로구현됐다. DNS까지5초로보장하지않지만부모workerdeadline210초에포함된다. 등록은5/10/15초로별도제한한다. 설치unit과현재timeoutdrop-in은oneshot600초다. 실제전체Collector53초·업로드58.80초로권장예산내에완료했다. 서버전체처리상한이나독립Collector360초강제timer가있다는뜻은아니다.

일반diagnose는기존Pending이있으면멈추고,unattendedbatch도차단한다. 전송전localattemptledger,단일HTTP/no retry/no redirect,응답유실/timeout후Queue보존과재전송거부를테스트했다. 응답/저장이불명확하면Agent ID/timestamp/실제Metric을정확히대조한인증GET후에만확인처리한다. ledger삭제/무인재전송은금지한다. 이보호는clientlocal이며서버전체영구idempotency가아니다.

## 시연과남은한계

기본시연은data/validation/final_end_to_end_2026-11-30의원본을읽어#53/POST200/Collector/Score/LAB/OSI/AIv2를표시한다. 새진단은추가승인없이반복하지않는다. timer는disabled/Pending0/pfifo_fast/시간정상을유지한다. 운영NIC장애/reset은미지원이며Namespace결과는물리Ethernet으로해석하지않는다. 수집한netdevCounter는NIC전체트래픽이며Probe/TShark/iperf와분리한다.

DNSCloudflare UDPrefusal위치·과거#43/JITTER-03근본원인·legacy26packet LOW_CONFIDENCE·L5/L6독립평가·IPv6전체경로관측등의기존한계는남는다. HealthScore100은전Collector성공이나전체경로정상확증이아니다. 최종수치는FINAL_END_TO_END_AGENT.md와원본JSON을사용한다.

## 최종 릴리스 확정 단계 (2026-11-30)

사용자가 annotated tag 생성을 명시적으로 승인했다. 제품 소스는 실측5a01e00과 동일하게 동결하고,
최종 기술 문서·발표용 선별 사본만 문서 커밋으로 보존한 뒤 v3.0.0-demo를 로컬 생성한다.
충돌·재현성 문제가 있으면 강제 생성하지 않으며 push는 하지 않는다. 이번 단계에서 측정/업로드/운영 설정 변경은 없다.
최종 문서: FINAL_PROJECT_AGENT.md, RELEASE_NOTES.md, AGENT_INSTALLATION_GUIDE.md,
AGENT_OPERATION_GUIDE.md, NETWORK_LAB_GUIDE.md, KNOWN_LIMITATIONS.md. 발표 자료는 release/presentation_agent/.
최종 HEAD·tag·재현성·보존·ZIP hash는 release/FINAL_PACKAGE_METADATA.json 및 압축 내부 RELEASE_IDENTITY.json에 기록한다.
