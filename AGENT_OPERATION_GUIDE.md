# Agent 운영·단일 진단·복구 가이드

현재 SERVER-C .4/enp1s0, SERVER-B .3:8000/5201. Timer disabled, Pending 0, pfifo_fast 유지.
이 문서는 시연 절차이며 이번 릴리스 정리에서는 실행하지 않았다.

## 먼저 읽기 전용으로 확인

```bash
git status --short
git describe --tags --always
test -s data/agent-id
find data/pending -maxdepth 1 -name '*.json' -type f
systemctl is-enabled netdoctor-agent.timer
systemctl is-active netdoctor-agent.timer
systemctl show netdoctor-agent.service -p TimeoutStartUSec
timedatectl show -p NTPSynchronized
ip -br addr
ip route get 192.168.0.3
tc -s qdisc show dev enp1s0
```

`is-enabled`의 disabled, `is-active`의 inactive 는 exit code 가 0 이 아닐 수 있다. 출력 상태로 판정한다.
기존 ID 를 새로 만들지 않는다. Pending 이 있거나 시간/경로가 불명확하면 실제 진단을 시작하지 않는다.
모든 부하 Collector 는 순차 실행한다. 운영 qdisc/Route/DNS/Link 를 바꾸지 않는다.

## 기존 #53 조회 기반 시연

공유 패키지의 비식별 measurement_53/GET/diagnosis/score/LAB/network-layers JSON 을 읽어 보여 줄 수 있다.
실제 인증 GET 시에는 보호 EnvironmentFile 을 사용하고 X-NetDoctor-Key 를 인수나 화면에 출력하지 않는다.
시연용 안전한 GET 명령은 `release/presentation_agent/DEMO_COMMANDS.md`에 있다.
이전 AI 재생성 또는 분석 POST 는 하지 않는다. v1.1 OSI query parameter 를 명시한다.

## 승인된 경우에만 신규 전체 진단 1 회

일반 CLI 는 `diagnose --config config.final-e2e.yaml --with-tcp-probe --with-throughput`이다.
이는 Agent 등록 POST 를 별도로 시도할 수 있다. **Measurement POST 만 1 회로 제한**하며,
등록까지 제외한 엄격한 단일 POST 시연은 아래 기존 함수 호출 예를 사용한다.
이미 등록된 기존 ID, 보호 환경, capture 권한을 전제로 한다. 새 runtime 기능이나 재시도 루프가 아니다.

다음 Python 본문은 운영 환경을 로딩한 단일 프로세스에서 한 번만 실행한다.
`data/demo-final-release-once`는 재실행 방지 표식이다. 기존 디렉터리를 지워 재시연하지 않는다.
새 측정은 별도 승인을 받아 새 원본 디렉터리에서 수행한다.

```python
import json, time, subprocess
from pathlib import Path
from netdoctor import main
from netdoctor.config import load
from netdoctor.api import client, upload_guard

config = load('config.final-e2e.yaml')
assert config['server_url'] == 'http://192.168.0.3:8000'
assert config['iperf_host'] == '192.168.0.3'
assert config['iperf_allowed_hosts'] == '192.168.0.3'
identity_file = config['data_dir'] / 'agent-id'
assert identity_file.is_file(), 'restore the existing private Agent ID first'
identity = identity_file.read_text().strip()
assert not list((config['data_dir'] / 'pending').glob('*.json'))
assert subprocess.run(['systemctl','is-enabled','netdoctor-agent.timer'], capture_output=True, text=True).stdout.strip() == 'disabled'
assert subprocess.run(['systemctl','is-active','netdoctor-agent.timer'], capture_output=True, text=True).stdout.strip() == 'inactive'
assert subprocess.check_output(['timedatectl','show','-p','NTPSynchronized','--value'], text=True).strip() == 'yes'
qdisc = json.loads(subprocess.check_output(['tc','-j','qdisc','show','dev','enp1s0']))
assert len(qdisc) == 1 and qdisc[0]['kind'] == 'pfifo_fast'
info = main.interface.collect(config)
assert info['network']['default_interface'] == 'enp1s0'
assert info['network']['local_ip'] == '192.168.0.4'
assert client.get(config, '/api/v1/agents/' + identity).body['agent_id'] == identity
before = client.get(config, '/api/v1/measurements?agent_id=' + identity + '&limit=200').body
out = config['data_dir'] / 'demo-final-release-once'
out.mkdir(mode=0o700, exist_ok=False)
def save(name, value):
    with (out / name).open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
    (out / name).chmod(0o600)
save('server-before.json', before)
config.update(iperf_enabled=True, tcp_probe_enabled=True)
start = time.monotonic()
measurement = main.diagnose(config, identity, info)
save('measurement.json', measurement)
pending = main.queue(config, measurement)
assert time.monotonic() - start <= 360, 'collector budget exceeded; retain raw/queue; do not POST'
try:
    response = upload_guard.upload_one(config, pending)  # exactly one Measurement POST
except (OSError, RuntimeError, ValueError):
    raise SystemExit('Storage uncertain. Retain original/queue/ledger; authenticated GET only; no repeat POST.')
mid = response.body['id']
stored = client.get(config, '/api/v1/measurements/' + str(mid)).body
save('get-measurement.json', stored)
assert upload_guard.matches_measurement(measurement, stored)
after = client.get(config, '/api/v1/measurements?agent_id=' + identity + '&limit=200').body
save('server-after.json', after)
assert {r['id'] for r in after} - {r['id'] for r in before} == {mid}
print('Measurement', mid, 'HTTP', response.status, 'GET match; one new ID')
```

실행은 DEMO_COMMANDS 의 systemd-run --pipe/EnvironmentFile/wireshark/600 초 wrapper 에서 수행한다.
통합 검증의 기존 소요시간은 약 112 초이며 재현 시간 상한은 아니다.
수집 예산 360 초는 위 예에서 수집 후 검사하며 제품 Collector 의 별도 강제 종료 timer 는 아니다.
정상 수치를 얻으려는 반복 실행, 무인 Queue 재전송, DB 중복 요청 시험을 금지한다.

## 실제 Timeout 과 모호한 저장 결과

HTTP connect/TLS 5 초, read/socket I/O 180 초, 부모 worker 전체 deadline 210 초다.
DNS 가 별도 5 초 이내라고 보장하지 않으며 전체 deadline 안에 포함된다. read 는 inactivity 기준이다.
등록 요청은 5/10/15 초, oneshot600 초는 Collector≤360 초·단일 업로드를 전제로 한다.
서버 처리 상한이나 kill/reap 오버헤드까지 0 으로 보장하지 않는다.

서버는 Measurement/Rule/Score commit → 동기 AI → 두 번째 commit → HTTP 응답 순서다.
Timeout 을 미저장으로 보지 않는다. 같은 Agent ID+timestamp 후보를 인증 GET 으로 찾고,
target_profile/network/metrics/collector_status 까지 원본과 일치하는 정확히 한 건인지 확인한다.
확실할 때만 기존 `upload_guard.confirm_saved`로 원래 Pending 을 저장 확인 처리한다.
불명확하거나 후보가 여러 개면 원본/Queue/ledger 를 보존하고 SERVER-B 와 교차 확인한다.
AI 가 아직 완료되지 않았을 수 있다. 자동 POST/AI 재생성은 하지 않는다.

## 복구와 데이터 보존

Pending JSON 과 upload_state 를 함께 백업한다. sending/uncertain/acknowledged 는 replay 를 차단한다.
명확한 전송 전 연결 실패 not_sent 도 내부 자동 재시도 대상이 아니며 별도 확인 후 수동 단일 동작만 가능하다.
ledger 를 지우거나 파일명을 바꿔 보내지 않는다. 로컬 보호는 서버 영구 idempotency 가 아니다.
NIC/qdisc 장애는 운영 복구 명령으로 무조건 지우지 않고 상태·소유 관계를 먼저 확인한다.
실험 복구와 알려진 강제 종료 한계는 NETWORK_LAB_GUIDE.md 를 따른다.
