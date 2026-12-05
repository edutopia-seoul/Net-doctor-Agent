# 최종 시연 순서와 명령

이번자료정리에서는실제시연/GET/진단을실행하지않았다. A 는저장된#53 조회, B 는추가승인된새진단이다.
패키지 source/또는정식프로젝트루트에서실행한다. 비식별 Payload 를 POST 하지않는다.

## A1. 서버 요청 없이 저장된 #53 보기

프로젝트루트에서:

```bash
python3 - <<'PY'
import json
from pathlib import Path
p=Path('release/presentation_agent/raw_json')
m=json.loads((p/'measurement_53.deidentified.json').read_text())
print('Measurement #53: stored, deidentified copy')
for key in ('link_layer','dns','tcp','throughput'):
    print(key,json.dumps(m['metrics'][key],ensure_ascii=False,indent=2))
PY
```

ZIP 에서실행할때는 presentation 폴더위치를 release/presentation_agent 로유지한다.
수치→Collector 상태→Score 품질→LAB/OSI→AI 근거순서로설명한다.
기존 TShark26 개와 Probe240 개를합치지않고 Cloudflarepartial 을공개한다.

## A2. 승인된 보호환경에서 실제 #53 읽기 전용 조회

```bash
sudo systemd-run --wait --collect --pipe --unit=netdoctor-demo-read-53 \
  -p Type=oneshot -p User="$(id -un)" \
  -p EnvironmentFile=/etc/netdoctor-agent.env -p WorkingDirectory="$PWD" \
  -p TimeoutStartSec=600 /usr/bin/python3 - <<'PY'
import json
from netdoctor.config import load
from netdoctor.api import client
c=load()
for path in (
    '/api/v1/measurements/53',
    '/api/v1/diagnoses/53',
    '/api/v1/measurements/53/health-score?score_version=health-score-v1.1',
    '/api/v1/measurements/53/performance',
    '/api/v1/measurements/53/network-layers?policy_version=network-layer-v1.1'):
    r=client.get(c,path)
    if path=='/api/v1/measurements/53':
        print(json.dumps({'id':r.body['id'],'metrics':r.body['metrics'],
                          'collector_status':r.body['collector_status']},ensure_ascii=False,indent=2))
    else:
        # Responses are viewed privately, not an automatic public presentation export.
        print(path,'HTTP',r.status)
PY
```

Key 는 보호 EnvironmentFile 에서 worker 의 stdin pipe 로 전달하며 명령 인수나 화면에 출력하지 않는다.
실제조회와로컬공유사본을구별한다. 이명령은 GET 뿐이며 AI 를재생성하지않는다.

## B. 승인 후 신규 전체 진단 1 회

먼저운영가이드의 read-onlypreflight 를실행한다. Pending0/Timerdisabled/시간동기화/기존 ID/
qdisc pfifo_fast/route .3/eth100full/Key 환경을확인한다.
AGENT_OPERATION_GUIDE.md 의 Python 본문을아래 stdin 에붙여넣어한번만실행한다.
표준 CLI 는등록 POST 를추가할수있으므로엄격한단일 POST 시연은기존함수본문을사용한다.

```bash
sudo systemd-run --wait --collect --pipe --unit=netdoctor-demo-single-post \
  -p Type=oneshot -p User="$(id -un)" -p SupplementaryGroups=wireshark \
  -p EnvironmentFile=/etc/netdoctor-agent.env -p WorkingDirectory="$PWD" \
  -p TimeoutStartSec=600 /usr/bin/python3 -
# 위 명령 stdin에 운영가이드의 Python 본문을 넣고 EOF로 끝낸다.
```

TCP5Mbps6 초→UDP2Mbps6 초/1stream, Probe20 연결/최대 2Hz/20 초, 모든부하순차다.
기존소요시간약 112 초는참고치이며서버 AI 처리상한은없다. 결과를맞추려고반복하지않는다.
정상응답은실제 ID 와독립 GET/AIv2 자동저장을확인한다. Timeout/응답유실이면원본/Queue/ledger 를보존하고
인증 GET 으로 Agent ID/timestamp/Metric 을대조한다. **자동재전송·무인 Queue·AI 재생성금지.**
불확실하면중단하고 SERVER-B 교차검증을요청한다. 실제신규건수가정확히 1 인지마지막에대조한다.

종료후 qdisc/route/link, Timerdisabled/Pending, 시간, 잔여 iperf/captureprocess 를확인한다.
실제측정원본은별도날짜디렉터리에보존하고기존 53/실험원본을덮어쓰지않는다.
