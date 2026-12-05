# 안전·복구·데이터 보존

실험격리는 private net/mount/PID namespace, 검증된 veth, 외부연결부재, 전역 flock, 새출력디렉터리,
90 초외부 deadline/worker85 초 alarm/TERM 후 KILL 과 PID 수명을조합한다.
운영 enp1s0 의 qdisc/route/link 는변경하지않는다. 알수없는 root/child/parent/class/filter 구성에서는거부한다.
원래설정·qdisc 통계·각명령·Client/Listener 시각/exit/stdout/stderr·timeline·cleanup 을보존한다.
ss 로준비확인→TCP 종료→Listener 종료확인→UDPListener 시작순서이며임의고정 sleep 으로오류를숨기지않는다.

성공/오류후소유 qdisc 복구동등성, namespace/veth 와 iperf3 잔여부재, lock 재획득,
운영 qdisc/route/link 전후동일을검증한기존결과가있다. 실제운영 pfifo_fast 복원을증명한것은아니다.
SIGKILL/전원장애에서 trap/마지막로그를보장하지않는다. SSH 보호는관리 NIC 비변경범위이지모든호스트장애의부재보증이아니다.

업로드는단일 Measurement POST, connect5/read180/전체 210 초, oneshot600 초를사용한다.
전송전 Agent ID/timestamp 기반로컬 ledger 를기록한다. Timeout/응답유실은미저장증거가아니다.
Pending/ledger/원본을유지하고인증 GET 의정확히한후보를실제 Metric 까지대조한다. 불확실하면중단한다.
자동 POST/무인 Queue/AI 재생성은금지하고서버전체영구중복방지로과장하지않는다.

원본 manifest 와공유사본 manifest 는별개다. 공개자료는 PROVENANCE/SANITIZATION 에따라비식별화했고
실제 Agent ID/환경파일/API Key/개인키/패킷 Payload/PCAP 는넣지않았다. 숫자와 null 을보존했다.
현재 Timerdisabled/Pending0/pfifo_fast/시간정상을유지한다. 복구명령으로모르는 host 자원을일괄삭제하지않는다.
