# SERVER-C 최종 End-to-End 통합 검증

2026-11-30 KST에 실제 **Measurement #53를 정확히1건 생성**했다. 계측1회·Measurement POST1회·HTTP200이며, 새 레코드의 전체 입력 필드가 독립 GET과 일치했다. **ai-diagnosis-v2가 신규 Measurement 처리에서 자동 저장**됐고 source=ollama/첫생성검증성공이며 Fallback은 없다. 기존 DNS부분실패와 낮은TCP표본을 보존해 최종 판정은 **통합/안전성 PASS, 측정품질 WARNING**이다.

## 실행 환경과 재개 확인

SERVER-C는192.168.0.4/enp1s0,100Mbps Full Duplex, Backend는http://192.168.0.3:8000이다. 기존 Agent ID 파일을 유지했으며 비밀값·ID·개인식별정보를 이 문서에 출력하지 않는다. SERVER-B의 branch feature/ai-diagnosis-finalization, HEAD f411323/배포 b623821, Backend384/Frontend19PASS는 사용자 전달 운영 정보다. 이번 C작업에서는 B의Git/테스트를 재실행하지 않았고 실제health/OpenAPI/저장조회/AI응답을 확인했다.

continue 직후 기존 실행프로세스·E2E원본·Pending이 없어 이전 Measurement POST가 시작되지 않았음을 점검했다. 실제 실행 전 최신 서버ID는52, Pending0이었다. 첫 transient 실행은 systemctl is-enabled가disabled에서정상적으로exit1하는것을점검기가오류로오인해수집전종료했다. 수집표식이없고Collector/POST0임을확인한뒤해당점검만수정했다. 실패한점검실행기와기록을보존했다. 이후의실제진단/POST는각1회이며결과를맞추기위한재측정은없었다.

## 코드·릴리스 재현성

실측 runtime HEAD는 **5a01e001e9c6a374f97f700b6d22a8eb96f4cff5**다. 기존미커밋운영주소/allowlist/회귀테스트,현재프로파일,실행README를검토해최종실행에필요한21개파일만커밋했다. 소스·기본config·.env.example와current프로파일은.3을사용하고,.201/.202의과거실험원본·fixtures·smoke프로파일은역사자료로유지한다. 보호환경파일·개인자료·실험원본은커밋하지않았다.

별도detached worktree와새venv에외부다운로드없이editable설치를검증했다. 빌드시에만기존환경의setuptools를사용했고실행시PYTHONPATH를제거해실제모듈경로가깨끗한worktree임을확인했다. 운영환경은재설치하지않았다. 해당HEAD의테스트는**193 passed/failures0/errors0/skipped0**이며기존177개의검증범위를유지하고16개안전테스트를추가했다. 기존5초상한을전제로한테스트는사용자가요구한6초를지원하면서서버최대10초를거부경계로검증하도록갱신했다.

실제계측도이깨끗한HEAD의venv·모듈로실행했다. 최종문서커밋은기능소스변경없이별도보존하고,최종HEAD의설치/테스트재현기록은head_final_reproduction.json에기록한다. 원격push/최종릴리스tag/운영재설치는수행하지않았다.

## 실제 HTTP와 systemd Timeout

| 구분 | 실제 구현/설정 | 검증 |
|---|---|---|
| Measurement socket connect/TLS |5초|HTTPConnection/HTTPSConnection explicit connect|
| Measurement read/socket I/O |180초|서버응답대기·수신의inactivity제한|
| Measurement 전체HTTPdeadline |210초|부모프로세스가worker전체를communicate timeout으로제한;DNS/headers/body/drip포함|
| 등록POST |connect5/read10/전체15초|등록에는AI가없어oneshot예산을별도보호|
| 설치된oneshot |TimeoutStartSec600|기존unit의timeout drop-in과daemon-reload후TimeoutStartUSec=10min확인|
| 실제최종실행 |Typeoneshot/600초 transient unit|보호EnvironmentFile·일반운영계정·wireshark그룹으로실행,정상종료|

read timeout과전체deadline을구분한다. socket connect5초가DNS해석까지5초이내라고보장하는것은아니며,DNS도전체210초프로세스deadline에포함된다. deadline도달뒤프로세스kill/reap에작은정리오버헤드가있을수있다. 서버자체의처리시간상한은보장하지않는다.600초권장은Collector≤360초·단일업로드를전제로하며,실행기는수집후360초초과시POST를금지한다.360초가별도의Collector강제종료timer로제품에구현된것은아니다.

Timer는disabled유지,서비스재시작으로Measurement를생성하지않았고,필요한timeout drop-in만반영했다. 원래unit과drop-in전후근거를보존했다.

## 중복 저장 위험 대응

서버는Measurement/Rule/Score첫commit후동기AI분석과두번째commit을거쳐HTTP응답한다는전달된순서를전제로했다. timeout을미저장으로해석하지않는다. HTTP는직접단일요청이고retry/redirect가없다.

전송전에data/upload_state에Agent ID/timestamp기반로컬시도기록을파일flush/fsync후기록한다. sending/uncertain/acknowledged상태는같은후보의재POST를막으며파일명을바꿔도우회되지않는다. 응답유실·read/전체deadline·불완전응답·ID없는성공응답은Pending원본을유지한다. 일반diagnose는기존Pending이있으면계측을시작하지않고,batch replay도금지한다. 연결전실패가명확한not_sent만명시적인후속단일동작의대상이될수있고내부자동재시도는없다.

Timeout경로는인증GET으로Agent ID/timestamp와target/network/metrics/collector_status를대조한다. 정확히하나의후보를확인할때만Pending을저장확인처리하며,불확실하면원본·Queue·ledger를보존하고SERVER-B교차확인을요구한다. 응답없는상태의AI미완료가능성을구분한다. 이번실제POST에서는timeout/응답유실이없었다.

정상POST/저장후연결유실/저장후timeout/지속수신중전체deadline/불완전200/ID없는200/프로세스재개시unknown상태/이름바꾼복사본/Queue보존/정확한GET확인/무인batch차단은localhost Mock서버또는격리단위테스트로검증했다. 운영DB에의도적인중복POST를시험하지않았다. 이는**로컬클라이언트안전장치이며서버전체의영구idempotency가아니다.** 다른클라이언트·ledger손실·전원장애의모든상황을보장하지않고ledger를삭제해재시도하지않는다.

## 실제 수집 결과

전Collector가순차실행됐고TCP/UDP는각6초·1stream·목표5/2Mbps다. SERVER-B10Mbps/최대10초보호와Probe20연결/2Hz/20초예산을유지했다. 운영NIC장애주입과추가장애실험은없다.

| Collector | 상태 | 메시지 |
|---|---|---|
| interface | ok | — |
| link_layer | ok | — |
| gateway_ping | ok | — |
| internet_ping | ok | — |
| dns | partial | some resolver queries failed |
| traceroute | ok | — |
| http | ok | — |
| tshark | ok | — |
| tcp_controlled_probe | ok | — |
| iperf3 | ok | — |

성공9개, DNS partial1개, error/skipped0개다. TCP/UDP각subtest도ok다. Cloudflare는UDP connection_refused/rcode null/응답시간null이며실패를숨기지않았다. System25ms/Google54ms는NOERROR성공이다. Gateway평균RTT0.405ms/loss0%, Internet0.824ms/loss0%, HTTP200/TTFB239.550ms다. Traceroute중간무응답·legacyTCP저표본은실제품질한계로남긴다.

### L1/L2

구간은2026-11-30T09:28:20.876357+09:00~2026-11-30T09:29:13.874328+09:00, monotonic52.997975798초다. Carriertrue/up/100Mbps/full, interval_validtrue/reasonnull이다. Interface의ifindex/경로/inode/boot_id와구간Counter연속성검증을재사용했다.

| Counter | 시작 | 종료 | 증가량 |
|---|---:|---:|---:|
| rx_packets | 182644 | 186337 | 3693 |
| tx_packets | 220521 | 227393 | 6872 |
| rx_errors | 0 | 0 | 0 |
| tx_errors | 0 | 0 | 0 |
| rx_dropped | 0 | 0 | 0 |
| tx_dropped | 0 | 0 | 0 |

NIC전체통계이며NetDoctor전용트래픽이아니다. Counter증가를케이블/스위치장애나손실률로해석하지않는다. POST는이종료관측후에수행됐다.

### TCP/UDP와TCP표본

| 지표 | TCP | UDP |
|---|---:|---:|
| 목표Mbps |5|2|
| senderMbps |5.066503651920197|2.0014085124199505|
| receiverMbps |5.065981177936637|2.001272139576835|
| 실제초 |6.00253|6.002486|
| 재전송 |0|해당없음|
| jitterms |해당없음|0.056575318537256065|
| loss% |해당없음|0|
| lost/total/receiverCounter |해당없음|0/1037/1037|

성공Duration은모두5초이상,UDP표본은500개이상이다. receiver alias와sender를분리했고원래정밀도를JSON에보존했다. UDP receiverCounter는성공도착패킷수로재해석하지않는다.

기존TShark는**26개**,Controlled Probe는**240개/20연결성공**,각재전송0이다. Probe표본을기존26개에더하지않았고Health Score의LOW_CONFIDENCE도유지했다. 목표제한시험이며100Mbps링크최대대역폭시험이아니다.

## 서버처리와분석

POSTHTTP200의실제응답ID53으로독립GET했다. Agent원본의Agent ID/시각/target/network/모든metrics/collector_status가일치한다. UTC Z/+00:00은실제시점으로대조했다. 로컬ledger는acknowledged/id53이며같은timestamp후보1개,실행전후새ID목록은[53]한건뿐이다. 기존ID21~52의32개응답hash와#52전체진단이일치했다.

Rule normal/findings없음,Health Score health-score-v1.1=100/low_confidence,iperf-lab-v1=NO_VIOLATION이다. network-layer-v1.1은명시적으로조회했다.

| 계층 | 판정 | 품질 |
|---|---|---|
| L1 | NO_VIOLATION | complete |
| L2 | NO_VIOLATION | complete |
| L3 | NO_VIOLATION | partial |
| L4 | NO_VIOLATION | low_sample |
| L5 | NOT_ASSESSED | not_assessed |
| L6 | NOT_ASSESSED | not_assessed |
| L7 | WARNING | partial |

L7WARNING은DNS부분실패, L4low_sample은legacy26개문맥이다. L5/L6는독립평가하지않는다. 이조회는새평가의읽기전용결과이며기존진단을덮어쓰지않았다.

## AIv2자동저장·근거·Fallback

신규POST후저장된GET /diagnoses/53의ai_diagnosis.explanation.policy_version은**ai-diagnosis-v2**다. source=**ollama**, available=true,모델qwen3.5:4b-q4_K_M,첫생성attempt valid=true, Fallback없음이다. POST /ai-analysis를호출하지않았고이전AI를재생성하지않았다. v2조회가능성만확인한것이아니라새Measurement의자동저장결과를조회했다.

measured_facts**47개**를새저장Metric과대조했다. measurement종류Evidence8개도일치하며legacyTCP와Controlled Probe는별도Evidence다. 모든원문은ai_evidence.json/diagnosis.json,대조는ai_grounding_verification.json에보존했다. hypotheses/possible_causes는빈배열이다. 자연어summary/recommended_checks는관측에서만든설명·검사제안이며Cloudflare거부위치를확정한사실로취급하지않는다.

서버generation.elapsed_seconds는**58.639초**다. Ollama보고total_duration은58.594420599초, prompt_eval_count4373/eval_count100이다. 서버가impact문구를제약했다는server_constrained_fields=['impact']도보존했다. sourceollama라는표시는모든문구가서버후처리없이생성됐다는뜻이아니다. 순수DBcommit별소요시간은노출되지않아추정하지않았다.

## 실제소요시간

| 범위 | 초 |
|---|---:|
| Collector전체 |52.999249|
| 단일업로드호출/전체HTTP |58.801022|
| AI생성단계(서버metadata) |58.639000|
| 진단시작→POST결과 |111.802784|
| 독립조회검증포함전체E2E |112.944997|

Collector와HTTP를혼동하지않고,AI시간은서버가제공한해당단계값으로만표시한다. read180초이내HTTP200이라timeout경로는운영DB에서의도적으로유발하지않았다.

## 보존·최종상태·자료

기존1613개파일을대조했고선별승인된runtime/문서외변경·누락이없었다. 이전5개manifest883항목이모두일치했다. 기존Agent ID·실험원본·과거partial기록은보존했다. qdisc pfifo_fast/route/link전후동일,운영netem없음,Timerdisabled,Pending0,시간synchronized=yes,잔여iperf3/dumpcap/tshark없음이다. 의도한운영설정변경은C서비스Timeout600뿐이고환경파일비밀값은바꾸지않았다.

실제원본·서버전후목록·POST/GET·Rule/Score/LAB/OSI/AI·ledger·시간·cleanHEAD설치/테스트·source/archive·SHA256SUMS는 `data/validation/final_end_to_end_2026-11-30/`에있다. 실험원본일괄커밋·개인자료·API Key·비밀번호·보호환경파일은Git에넣지않았다.

최종**WARNING**: End-to-End기능·저장·AIv2·안전성·HEAD재현성은PASS이며,DNS Cloudflare부분실패와legacyTCP LOW_CONFIDENCE가남는다. 클라이언트안전장치를서버전체의영구중복저장방지로설명하지않는다. 새Collector/AI기능/HealthScore/Threshold/장애실험은추가하지않았다.
