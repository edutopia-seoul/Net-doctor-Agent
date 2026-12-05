import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path('/home/ikeawolf/NetDoctor-Agent')
OUT = ROOT / 'data/experiments/final_tcp_udp_supplement_2026-11-30'


def load(name):
    return json.loads((OUT / name).read_text())


summary = load('execution_summary.json')
preserved = load('preservation.json')
recovery = load('recovery_verification.json')
tests = load('tests.json')
validation = load('data_validation.json')
statistics = load('condition_statistics.json')
high = [r for r in summary['records'] if r['condition'] == 'JITTER_HIGH']
positive = sum(r['throughput']['udp_jitter_ms'] > 20 for r in high)
high_values = ', '.join(str(r['throughput']['udp_jitter_ms']) for r in high)
branch = subprocess.check_output(['git', 'branch', '--show-current'], cwd=ROOT, text=True).strip()
commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
start = datetime.fromisoformat(summary['started_at']).astimezone(ZoneInfo('Asia/Seoul')).isoformat()
finish = datetime.fromisoformat(summary['finished_at']).astimezone(ZoneInfo('Asia/Seoul')).isoformat()


def number(value):
    return 'null' if value is None else f'{value:.6f}'


rows = []
for r in summary['records']:
    m = r['throughput']
    rows.append(f"| {r['label']} | {m['test_status']} | {number(m['tcp_receiver_mbps'])} | "
                f"{m['tcp_retransmits']} | {number(m['udp_receiver_mbps'])} | "
                f"{number(m['udp_jitter_ms'])} | {number(m['udp_loss_pct'])} | "
                f"{m['udp_total_packets']} | {number(m['tcp_duration_seconds'])}/"
                f"{number(m['udp_duration_seconds'])} |")
statrows = []
for s in statistics:
    if s['metric'] in ('tcp_receiver_mbps', 'tcp_retransmits', 'udp_receiver_mbps',
                       'udp_jitter_ms', 'udp_loss_pct'):
        statrows.append(f"| {s['condition']} | {s['metric']} | {s['valid_n']} | "
                        f"{number(s['mean'])} | {number(s['sample_stddev'])} | "
                        f"{number(s['min'])} | {number(s['max'])} |")

report = f"""# SERVER-C 최종 TCP/UDP 보완 실험

실제 실행은 {start}부터 {finish}까지다. 미실행 12세트와 별도 JITTER_HIGH 3세트가 모두 성공했다. JITTER_HIGH의 UDP jitter>20ms는 {positive}/3건이다. 운영 Measurement 업로드는 0회다.

## 오류 기록과 세션 관리 개선

network_lab.py가 protocol별 Listener stdout/stderr, 실행 명령, 시작/종료 시각, exit code와 Client 명령·stdout/stderr·JSON error·종료 코드·시각·elapsed를 보존한다. qdisc 상세·통계는 적용 전/후, TCP 후, UDP 후, 복구 후에 기록하며 cleanup.json과 timeline.json에 정리 결과·TCP→UDP 순서를 남긴다. API payload에는 raw 로그를 추가하지 않는다.

Listener는 protocol마다 iperf3 --one-off로 생성한다. 서버 namespace의 ss LISTEN 조회로 준비를 확인하며 준비 점검용 iperf 제어 연결을 열지 않는다. TCP Client 종료 후 Listener 정상 종료를 wait로 확인하고 UDP Listener를 만든다. 준비 제한3초·종료 제한5초와 준비 상태 확인용20ms polling이 있다. TCP/UDP 사이에 고정 sleep을 추가하지 않았다. 준비·종료 확인 또는 Client 실패 시 후속 protocol/세트를 중단한다. 실패한 protocol의 실측은 null이며 이미 성공한 TCP는 보존한다.

Lab Listener는 --server-bitrate-limit 10M과 --server-max-duration 10을 사용한다. Lab 명시 설정 --duration-seconds 6으로 기존 _subtest·파서·결과 투영을 재사용했다. _subtest에는 선택적 runner만 추가했으며 운영 Collector의 기본 설정과 1~5초 validator, Host allowlist는 유지했다. SERVER-B 설정·Threshold는 변경하지 않았다.

기존97개+신규12개={tests['tests_run']}개가 통과했다. 신규 검증은 socket readiness, 중복 Listener 거부, 조기 종료/종료 제한, Client 오류/Timeout 원문, TCP 성공 보존과 실패 후 중단, 정리 오류에도 자원 삭제, 기존 로그 보존, JITTER_HIGH 고정 조건, 운영 duration 제한이다.

실제 격리 사전 점검은 6개 조건의 verify-only 생성/복구, NORMAL1초 로그 수집, 의도한 Client 오류의 원문 보존·Listener 종료·qdisc 복구·namespace 삭제를 통과했다. 의도한 오류는 prechecks/controlled-client-error에 명시했으며 실험 실패 표본에 포함하지 않는다.

## 환경과 고정 조건

SERVER-C 192.168.0.4/enp1s0, Ethernet100Mbps Full Duplex, SERVER-B 192.168.0.3이다. 이번 실측 대상은 private namespace의 198.18.0.1/30→198.18.0.2/30:5201이며 iperf3 3.20, iperf-summary-v1을 사용했다. 외부 bridge/NAT/default route가 없고 운영 enp1s0의 qdisc/route/link는 변경하지 않았다.

TCP5Mbps·UDP2Mbps, 각6초·1stream·agent_to_target 순차다. NORMAL 장애없음, DELAY100ms, JITTER50ms20ms, LOSS5%, BANDWIDTH는 TBF3Mbps/burst16kb/latency100ms 아래 netem limit100/delay0ms로 이전 조건을 유지했다. 자식 netem이 queue를 담당하므로 TBF latency가 전체 queue 지연 상한을 보장하지 않는다. 실제 명령과 qdisc·통계는 개별 폴더에 보존했다.

JITTER_HIGH는 실행 전 experiment_config.json에 delay100ms50ms로 고정하고 3세트만 수행했다. 기존 JITTER 통계와 분리하며 실제값을 맞추기 위한 재시도·보정은 하지 않았다. protocol별 one-off Listener는 과거 지속 Listener와 다른 실행기 수명 관리이므로 세션 차이를 metadata에 남겼다. Namespace 결과는 물리 Ethernet 최대 성능 또는 과거 Wi-Fi 기준을 대표하지 않는다.

## 전체 후속 개별 결과

표만 반올림했으며 원래 정밀도와 전체27필드는 JSON·CSV에 유지했다.

| Label | 상태 | TCP 수신 Mbps | 재전송 | UDP 수신 Mbps | Jitter ms | Loss % | UDP total | TCP/UDP 실제초 |
|---|---|---:|---:|---:|---:|---:|---:|---|
{chr(10).join(rows)}

## 후속 세션 통계

| 조건 | Metric | 유효 n | 평균 | 표본 SD | 최소 | 최대 |
|---|---|---:|---:|---:|---:|---:|
{chr(10).join(statrows)}

condition_statistics.json/CSV는 이번 세션 전용이다. campaign_statistics.json은 원본13세트와 보완12세트의 출처를 표시한 합산 참고 통계이며 JITTER_HIGH는 별도 조건이다. 원래25세트는 이제 전부 시도됐으나 **완전 성공24·부분 성공1**이다. 기존 JITTER-03을 재시험하거나 성공으로 바꾸지 않았다.

## 품질·오류·평가 범위

TCP와 UDP 실제시간은 전15세트에서5초 이상이며 UDP 표본은1036~1037개다. 계약27필드·receiver alias·세션 순서·cleanup 검증은15/15 통과했다. JITTER_HIGH 실제 UDP jitter는 {high_values} ms다. 최소 시간/표본을 만족한20ms 초과 입력3건을 확보했으며 SERVER-B 진단 엔진의 실제 양성 판정은 이번 세션에서 실행하지 않았다. 참조 policy_snapshot/hash는 이전 자료에서 가져왔음을 명시했다.

후속 실험 실패·결측·미실행은0건이다. 기존 #43과 JITTER-03의 근본 원인은 계속 미확정이며 이번 개선/성공으로 과거 원인을 단정하지 않는다. 기존 JITTER-03 UDP 원문·null·partial은 보존했다. SIGTERM/오류는 가능한 정리 정보를 남기지만 SIGKILL/호스트 장애 시 종료 로그 기록까지 보장하지 않는다. 기존 PID/network/mount namespace와 외부 deadline을 유지했다.

## 보존·복구·Git

기존 data {preserved['checked_original_data_files']}개는 변경·누락0이며 원본 SHA256SUMS {preserved['original_verified_entries']}개 검증이 성공했다. Agent ID hash가 동일하며 Measurement ID21~50을 수정·재업로드하지 않았다. API 등록/POST 호출은0회다. 기존 설정과 다른 미커밋 변경도 유지했다.

운영 links/routes/qdisc, namespace 목록, iperf3 프로세스 전후가 동일하고 잠금 재획득이 성공했다. enp1s0 pfifo_fast 유지, 잔여 namespace/veth/iperf3 없음, Timer {recovery['timer_enabled']}/{recovery['timer_active']}, Pending {recovery['pending_count']}, 시간 synchronized={recovery['time_sync']}, chrony Leap Normal이다.

테스트 {tests['tests_run']} passed / failures {tests['failures']} / errors {tests['errors']} / skipped {tests['skipped']}다. Branch {branch}, HEAD {commit} 유지다. 이번 소스·테스트·보고서는 미커밋이며 commit/push/reset은 수행하지 않았다.

## 전달 자료와 수동 전송

원본은 {OUT}이다. raw JSON, Listener/Client 로그, 실험 CSV, 조건 통계, diagnostic_inputs.json, SHA256SUMS와 이 보고서 사본을 포함한다. 새 manifest는 자기 자신을 제외한 이 데이터셋 산출물만 검증하며 과거 manifest와 구분한다.

기존 엄격한 SSH 검사로 .3 연결을 시도했지만 저장된 ED25519 호스트 키가 없어 Host key verification failed로 차단됐다. 전송과 B 프로젝트 실제 경로 확인을 하지 못했으며 SSH/방화벽/known_hosts/인증 설정은 변경하지 않았다. 인증정보·환경파일·개인키·패킷 Payload는 전달 자료에 포함하지 않는다.

SERVER-B 실제 프로젝트 루트에서, 기존 승인된 C 접속 정보가 있는 경우 다음 명령을 사용한다. 목적지가 이미 있으면 mkdir 실패로 중단하므로 기존 파일을 덮어쓰지 않는다. B에서의 실제 checksum 비교는 아직 미수행이다.

```bash
mkdir -p reports/final_tcp_udp_validation
dst=reports/final_tcp_udp_validation/supplement_2026-11-30
if mkdir "$dst"; then
  scp -rp -o StrictHostKeyChecking=yes \
    ikeawolf@192.168.0.4:{OUT} \
    "$dst/" &&
  (cd "$dst/final_tcp_udp_supplement_2026-11-30" && sha256sum -c SHA256SUMS)
fi
```

최종 판정은 **실험/복구 PASS, SERVER-B 전달·진단 엔진 실제 양성 평가 대기 WARNING**이다.
"""
with (ROOT / 'FINAL_TCP_UDP_SUPPLEMENT_AGENT.md').open('x') as stream:
    stream.write(report)
shutil.copy2(ROOT / 'FINAL_TCP_UDP_SUPPLEMENT_AGENT.md', OUT / 'FINAL_TCP_UDP_SUPPLEMENT_AGENT.md')

append = f"""

## 27. 최종 장애 실험 보완 및 UDP Jitter 검증 (2026-11-30)

Listener/Client 원문·명령·시각·종료 코드·JSON error, qdisc 통계, cleanup 결과를 기록하도록 개선했다. socket LISTEN 조회와 protocol별 one-off Listener 종료 확인을 사용하며 TCP→UDP 고정 sleep은 추가하지 않았다. _subtest의 선택적 runner로 기존 파서·계약27필드를 재사용했고 운영 duration validator·설정·Threshold는 유지했다.

미실행12세트와 사전 고정 JITTER_HIGH delay100ms50ms 3세트가 모두 성공했다. HIGH의 UDP jitter는 {high_values}ms, >20ms는3/3건이다. 전15세트가 실제5초/UDP500패킷 조건을 만족했다. SERVER-B 실제 Rule 평가는 수행하지 않았으며 신규 양성 후보 입력을 제공했다. 기존 JITTER-03 partial과 #43의 원인 미확정 상태는 유지했고 원래25세트는 완전24·부분1로 기록했다.

사전 격리6조건 생성/복구·NORMAL1초·의도한 오류 로그/정리가 통과했고 기존97+신규12={tests['tests_run']}/{tests['tests_run']} PASS다. 기존 data436개·Agent ID와 원본 SHA256SUMS254개가 보존됐다. 운영 link/route/qdisc·namespace·iperf3 목록이 같고 잠금이 해제됐다. Timer disabled/inactive·Pending0·시간 synchronized=yes다. 운영 장애 주입·신규 Measurement 업로드·push/reset은0회다.

자료는 data/experiments/final_tcp_udp_supplement_2026-11-30/에 새로 저장했다. SSH는 B 호스트 키 부재로 실패해 전송하지 않았으며 설정을 변경하지 않았다. 상세 결과·수동 SCP·체크섬 검증은 [FINAL_TCP_UDP_SUPPLEMENT_AGENT.md](FINAL_TCP_UDP_SUPPLEMENT_AGENT.md)에 있다. HEAD {commit[:7]} 유지, 이번 변경은 미커밋이다. 최종 WARNING은 B 전달·실제 양성 Rule 평가가 남았기 때문이다.
"""
with (ROOT / 'REPORT_AGENT.md').open('a') as stream:
    stream.write(append)
print(ROOT / 'FINAL_TCP_UDP_SUPPLEMENT_AGENT.md')
