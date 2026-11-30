# Agent 설치 및 복원 가이드

이 절차는 새 설치 대상 또는 격리 검증 환경용이다. 현재 운영 SERVER-C 에는 재설치·업그레이드하지 않는다.

## 요구 환경

Linux/Ubuntu, Python >=3.10, setuptools >=68(빌드), Python 표준 라이브러리(runtime).
외부 도구: iproute2(ip/tc/ss), iputils-ping, traceroute, bind9-dnsutils(dig), curl,
ethtool, tshark/wireshark-common(dumpcap), iperf3, chrony, util-linux(unshare/mount),
coreutils(timeout), procps. Wi-Fi 확장 시 iw 가 선택적으로 필요하다.
Namespace/PID/mount namespace, netem/TBF 커널 지원이 필요하며 일반 컨테이너에서는 권한이 제한될 수 있다.
iperf3 3.20 의 UDP denominator 해석을 검증했다. 버전별 차이를 임의 보정하지 않는다.

새 대상에서 필요한 패키지만 설치하는 예:

```bash
sudo apt-get install python3 python3-venv python3-pip python3-setuptools \
  iproute2 iputils-ping traceroute bind9-dnsutils curl ethtool \
  tshark wireshark-common iperf3 chrony util-linux coreutils procps
```

프로젝트 소스 루트(ZIP 의 source/ 또는 정식 checkout)에서:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m unittest discover -s tests -v
```

빌드 격리는 setuptools 를 다운로드할 수 있다. 오프라인에서는 승인된 로컬 wheel/build backend 를 준비한 뒤
`--no-index --no-build-isolation`을 사용한다. 이번 재현성 검사는 기존 로컬 setuptools 를 빌드 때만 공유하고
runtime PYTHONPATH 를 제거한 새 venv 에서 수행했다. 새 OS 전체를 재설치해 검증한 것은 아니다.

## 기존 ID·데이터 복원

실행 전 기존 비공개 `data/agent-id`와 데이터/Pending/`data/upload_state`를 승인된 보호 경로에서 복원한다.
공개 패키지에는 실제 ID·API Key 가 없다. `info/status`도 ID 파일이 없으면 새 ID 를 만들 수 있으므로 먼저 확인한다.
같은 ID 로 두 호스트를 동시에 운영하지 않는다. 기존 실험 디렉터리·manifest 는 원본 이름을 유지한다.
대상 WorkingDirectory 와 NETDOCTOR_DATA_DIR 의 일치를 확인한다.

보호 환경파일 `/etc/netdoctor-agent.env`는 root 소유 600 으로 별도 배포한다.
필요한 변수명은 NETDOCTOR_SERVER_URL, NETDOCTOR_API_KEY, NETDOCTOR_DATA_DIR 다.
현재 URL 은 http://192.168.0.3:8000 이다. 실제 Key 를 CLI 인수·Git·문서·화면 출력에 넣지 않는다.
일반 CLI 는 이 파일이나 .env 를 자동 로딩하지 않는다. systemd 의 EnvironmentFile 이 로딩한다.

## 권한과 systemd

측정 계정의 wireshark 그룹, dumpcap 의 cap_net_admin/cap_net_raw 를 배포 정책에 따라 설정한다.
그룹 변경 후 새 로그인으로 반영한다. 확인 명령은 `id -nG`, `getcap /usr/bin/dumpcap`이다.
캡처 권한을 해결하려고 Agent 전체를 상시 root 로 실행하지 않는다.

새 설치 대상에만:

```bash
sudo bash scripts/install_service.sh
sudo systemctl disable --now netdoctor-agent.timer
systemctl cat netdoctor-agent.service
systemctl show netdoctor-agent.service -p TimeoutStartUSec -p NeedDaemonReload
```

템플릿은 실제 설치 사용자/경로를 치환하고 oneshot 600 초를 사용한다. 설치 스크립트는 기존 unit 파일을
덮어쓸 수 있으므로 동작 중인 호스트에서 재현성 검증 목적으로 실행하지 않는다. Timer 는 disabled 를 유지한다.
환경파일·WorkingDirectory·기존 ID 를 확인하기 전 서비스를 시작하지 않는다.

## 설정 구분

config.yaml 은 flat YAML subset 이며 기본 throughput/Probe 는 비활성이다.
config.iperf-current.yaml 은 .3 대상 현재 예제, config.final-e2e.yaml 은 TCP5/UDP2Mbps·각 6 초 예제다.
선택 Collector 는 opt-in 이 필요하다. 실제 Interface 는 자동 탐지하며 enp1s0 을 제품 코드에 고정하지 않는다.
config.iperf-smoke.yaml 과 과거 .201/.202/wlp1s0 기록은 역사 자료이며 현 운영에 사용하지 않는다.
정상 운영·시연 명령은 AGENT_OPERATION_GUIDE.md 를 따른다.
