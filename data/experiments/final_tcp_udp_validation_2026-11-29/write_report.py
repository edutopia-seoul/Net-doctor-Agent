from pathlib import Path
from datetime import datetime
import json
ROOT=Path('/home/ikeawolf/NetDoctor-Agent');D=ROOT/'data/experiments/final_tcp_udp_validation_2026-11-29'
rows=json.loads((D/'measurements.json').read_text());stats=json.loads((D/'condition_statistics.json').read_text())
eval_summary=json.loads((D/'evaluation_summary.json').read_text());execution=json.loads((D/'execution-summary.json').read_text())
preserve=json.loads((D/'preservation.json').read_text());test=json.loads((D/'tests.json').read_text())
physical=[r for r in rows if r['scope']=='physical_ethernet'];isolated=[r for r in rows if r['scope']=='isolated_veth']
lookup={(r['scope'],r['condition'],r['metric']):r for r in stats}

def number(v):return 'null' if v is None else f'{v:.6f}'
def cell(scope,condition,metric):
    s=lookup[(scope,condition,metric)]
    return f'{number(s["mean"])} ± {number(s["sample_sd"])} / {number(s["min"])}~{number(s["max"])} / n={s["valid_n"]}'
lines=['# SERVER-C 최종 TCP/UDP 진단 검증용 실험', '',
'실행일은 2026-11-29 KST다. 실제 SERVER-B 대상 유선 전체 진단 5회는 완료했다. 격리 veth 실험은 계획25세트 중13세트를 시도했고, JITTER-03 UDP 오류에서 후속12세트를 중단했다. 완전 성공12세트와 부분 성공1세트의 원본을 별도 보존했다.', '',
'## 사전 보존과 실행 방식','',
f'안전 실험 도구·관련 테스트·운영 장애 차단·설계서 4개 파일을 `{preserve["tool_commit"]}` commit으로 보존했다. 다른 기존 미커밋 변경은 별도로 유지했고 push/reset은 수행하지 않았다.', '',
'운영 Collector와 network_lab.py의 기본3초/최대5초 설정은 유지했다. 사용자 지정6초 시험은 별도 experiment_runner.py에서 명시적 -t6 명령을 실행하고 기존 _subtest/파서/ThroughputResult 및 Namespace lifecycle을 재사용했다. 전체 진단에는 이 프로세스의 throughput callback만 주입했다. 운영 설정이나 Threshold를 영구 변경하지 않았다.', '',
'TCP5Mbps·UDP2Mbps, 각6초, 1stream, TCP→UDP 순차다. SERVER-B의 최대10Mbps·시험10초 보호 정책은 유지했다. 한 pair의 합계 요청시간은12초이며 각 protocol 요청은6초다.', '',
'## 현재 정책과 환경','',
'SERVER-C는192.168.0.4/enp1s0, Ethernet100Mbps Full Duplex이며 실제 SERVER-B는192.168.0.3:5201이다. 시간 동기화·timer disabled·pending0·운영pfifo_fast를 확인했다. 격리 peer는198.18.0.1/30↔198.18.0.2/30이며 외부 bridge/NAT/default route를 만들지 않았다.', '',
'서버 GET /api/v1/measurements/45/performance에서 iperf-lab-v1 정책을 확인했다. Receiver/Target<0.90, UDP loss>3%, jitter>20ms, 최소실측5초, UDP총500패킷, 최소손실3패킷이며 TCP retransmit 경고는 disabled다. 실제 policy_snapshot/hash는 server-before.json과 diagnostic_inputs.json에 보존했다.', '',
'## 실제 유선 기준선','',
'다음 측정은 이전 POST와 저장 진단/AI 조회가 끝난 뒤 순차 실행했다. 운영 NIC에는 장애를 주입하지 않았다.', '',
'| 순서 | ID | TCP receiver Mbps | UDP receiver Mbps | TCP/UDP 실제초 | UDP 총패킷 | LAB | AI |',
'|---|---:|---:|---:|---|---:|---|---|']
for r in sorted(physical,key=lambda r:r['repeat']):
    lines.append(f'| {r["repeat"]} | {r.get("measurement_id")} | {number(r.get("tcp_receiver_mbps"))} | {number(r.get("udp_receiver_mbps"))} | {number(r.get("tcp_duration_seconds"))}/{number(r.get("udp_duration_seconds"))} | {r.get("udp_total_packets")} | {r.get("actual_lab_status")} | {r.get("ai_available")} |')
lines += ['', 'Gateway/Internet RTT·loss, DNS, HTTP TTFB, TShark sample, Rule/AI/Health Score는 physical 각 Measurement 원본과 server.json, 전체 CSV에 함께 기록했다. 이는 현재 유선 환경의 초기 baseline5건이며 정상분포나 링크 최대용량을 확정하는 자료로 해석하지 않는다.', '',
'## 격리 조건과 qdisc','',
'NORMAL, DELAY100ms, JITTER50±20ms, LOSS5%, BANDWIDTH3Mbps를 각5세트를 계획했다. 실제 시도는 NORMAL3/DELAY3/JITTER3/LOSS2/BANDWIDTH2세트다. 시간 순서의 편향을 줄이기 위해 반복 번호마다5개 조건을 교차했다. 각 세트의 TCP/UDP 원본 JSON·stderr·명령·시각·요청/실측시간, qdisc-before/applied/restored와 통계를 저장했다.', '',
'BANDWIDTH는 TBF root1/3Mbps/burst16kb와 netem child10/parent1:1/limit100/delay0ms다. TCP목표5Mbps는 제한3Mbps보다 높고 UDP목표2Mbps는 제한보다 낮다. 자식 netem이 있으므로 TBF latency100ms를 결합 queue의 보장된 전체 대기 상한으로 해석하지 않는다.', '',
'## 조건별 기술 통계','',
'각 셀은 평균 ± 표본표준편차 / 최솟값~최댓값 / 유효n이다. SD는 n−1 분모다. 실패·null은 원본에서 보존하고 해당 지표의 valid_n/missing_n을 함께 기록했다. SD의 n은 실제 유효값 수이며, 미실행 세트는 not_executed_n으로 별도 기록했다. 계획5회가 모두 완료된 통계로 해석하지 않는다.', '',
'| 환경·조건 | TCP receiver Mbps | TCP retransmits | UDP receiver Mbps | UDP jitter ms | UDP loss % |',
'|---|---|---|---|---|---|']
for scope,conditions in [('physical_ethernet',['NORMAL']),('isolated_veth',['NORMAL','DELAY','JITTER','LOSS','BANDWIDTH'])]:
    for c in conditions:
        values=[cell(scope,c,k) for k in ('tcp_receiver_mbps','tcp_retransmits','udp_receiver_mbps','udp_jitter_ms','udp_loss_pct')]
        lines.append('| '+('실제유선' if scope=='physical_ethernet' else '격리')+' '+c+' | '+' | '.join(values)+' |')
lines += ['', 'Sender/receiver·ratio·duration·lost/total/receiver packet과 실제 유선의 일반 진단 지표 전체 통계는 condition_statistics.csv 및 JSON에 있다. 격리 환경에서 측정하지 않은 Gateway/DNS/HTTP 값은 JSON에 만들지 않았으며 전체 CSV의 해당 열은 비워 뒀다.', '',
'## 평가 조건과 Rule 탐지 구분','',
'실제 유선은 SERVER-B performance API의 실제 iperf-lab-v1 응답을 기록했다. 격리13건은 PostgreSQL에 올리지 않았으며 아래 수치는 정책 스냅샷에 대한 local candidate 비교다. 서버 엔진의 격리 실행 결과로 주장하지 않는다.', '',
'| 환경·조건 | 완전성공/시도/계획 | TCP 평가가능 | UDP 평가가능 | TCP 비율<0.90 | UDP 비율<0.90 | UDP loss>3% 및 lost≥3 | UDP jitter>20ms |',
'|---|---|---:|---:|---:|---:|---:|---:|']
for e in eval_summary:
    c=e['candidates'];lines.append(f'| {e["scope"]}/{e["condition"]} | {e["success"]}/{e["attempted"]}/{e["sets"]} | {e["tcp_eligible"]} | {e["udp_eligible"]} | {c["candidate_tcp_below_target"]} | {c["candidate_udp_below_target"]} | {c["candidate_udp_loss_high"]} | {c["candidate_udp_jitter_high"]} |')
lines += ['', 'JITTER 설정의 variation20ms는 iperf3 receiver jitter20ms와 같은 값이 아니다. 고정지연·변동지연을 현재 Throughput/Loss/Jitter 후보가 모두 탐지해야 한다고 가정하지 않는다. TCP 재전송은 원본대로 기록하고 경고 기준은 활성화하지 않았다.', '',
'100Mbps는 물리 링크 협상 속도이고 이번5/2Mbps는 시험 송신 목표다. 격리 결과에는 같은커널·sender-egress·timer·queue·TCP Small Queues 영향이 있으며 물리 Ethernet 장비의 성능을 대표하지 않는다. 과거 Wi-Fi/현재유선/격리veth는 별도 scope로 보존한다.', '',
'## 실패·결측·보존·종료','',
'JITTER-03에서 TCP는 exit0/receiver0.8642949965851077Mbps로 완료됐지만, 직후 UDP는 약0.0905초 만에 exit1이었다. JSON error 원문은 `unable to receive control message - port may not be available, the other side may have stopped running, etc.: Connection reset by peer`다. stderr는 빈 문자열이다. UDP 실측은 null로 보존하고 TCP 성공값은 통계에 포함했다.', '',
'확인된 것은 UDP 제어 연결 오류다. listener stdout/stderr는 기존 도구가 /dev/null로 보내므로 server측 원인은 확인 불가다. 이 오류를 #43의 근본 원인과 동일하다고 단정하지 않는다. sleep추가·재시도·조건변경을 하지 않고 cleanup성공을 확인한 뒤 후속12세트를 중단했다.', '',
'실제 유선5건의 DNS Cloudflare 값은 null이다. TCP 표본도 원본의 low_sample 상태를 유지했다. 이 결측을 성능시험 실패나0ms로 바꾸지 않았다.', '',
f'실행 요약 오류는 `{execution["error"]}`다. 기존 데이터{preserve["old_data_files_checked"]}개와 Agent ID가 보존됐고, 실험 전 서버 Measurement의 hash도 유지됐다. source 설정 변경은0회다.', '',
f'종료 검증은 {json.dumps(execution["host_unchanged"],ensure_ascii=False)}이며 운영 qdisc·route·links·namespace 목록·iperf3 process가 전후 동일하다. lock은 해제 후 재획득했고 시간동기화{execution["synchronized"]}, pending{execution["pending"]}, timer disabled/inactive다.', '',
f'기존 테스트{test["run"]}개가 통과했고 실패{test["failures"]}/오류{test["errors"]}/Skipped{test["skipped"]}다. 이전 실험 자료와 #43~45를 수정하거나 재전송하지 않았다.', '',
'## SERVER-B 전달 자료','',
'- diagnostic_inputs.json은 실제유선5건과 격리13건을 분리한 iperf-summary-v1 throughput 및 실제 meta다. 격리 항목을 운영 Measurement POST에 넣지 않고 읽기 전용/격리 평가에 사용한다.',
'- all_experiments.csv와 measurements.json은 계획30행(실제시도18·중단후미실행12)을 포함한 전체 세트, condition_statistics.csv/JSON은 조건별 통계, evaluation_summary.json은 sample조건·candidate 비교다.',
'- physical/ 및 isolated/ 하위의 tcp.json·udp.json과 stderr·*-run.json은 원본·오류·시간·명령 증거다. iperf tool session cookie가 들어갈 수 있어 raw 파일은 private로 보존한다. API키는 포함하지 않는다.',
'- SHA256SUMS는 이 데이터셋 산출물과 보존한 실행기/집계기의 SHA-256 목록이다. 재검증은 데이터셋 폴더에서 sha256sum -c SHA256SUMS로 수행한다.', '',
f'데이터셋 경로는 `{D}`다. 이 보고서는 `{ROOT/"FINAL_TCP_UDP_VALIDATION_AGENT.md"}`이며 누적 개발 기록은 REPORT_AGENT.md의 마지막 절에 추가했다.', '',
'최종 판정은 WARNING이다. 실제 유선 기준선5회와 데이터 보존·복구는 완료했으나 격리25세트 중12세트가 미실행이다. JITTER의 UDP jitter>20ms 양성 표본도 확보하지 못했다. 추가 실험은 실패 원인과 listener 로그 확보 방안을 검토한 뒤 별도 실행해야 한다. 조건 설정을 보고 측정값이나 Rule 결과를 맞추는 보정은 수행하지 않았다.']
report=ROOT/'FINAL_TCP_UDP_VALIDATION_AGENT.md'
with report.open('x') as f:f.write('\n'.join(lines)+'\n')
print(report)
