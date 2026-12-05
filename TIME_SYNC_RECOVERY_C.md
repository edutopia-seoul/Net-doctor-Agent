# SERVER-C chrony 시간 동기화 재발 진단 및 복구 상태 검증

작성일: 2026-10-13, Asia/Seoul. 이번 직접 점검 시작 19:56:55 KST.
대상: IKEAWOLF-SERVER-C / 192.168.0.202 / wlp1s0.

최종 판정: **시간 동기화 PASS / NTS 보안·근본 경로 문제 WARNING**.

중요한 작업 구분: 이번 점검 시작 전에 이미 19:27 KST의 영구 일반 NTP 전환이 적용되어 있었다. 정상 동기화를 불필요하게 중단하거나 설정을 다시 덮어쓰지 않았다. 기존 복구 기록·백업·journal을 대조하고, 현재 NTS-KE 실패를 직접 재검사했으며 6분 동안 7개 표본으로 일반 NTP의 안정성을 검증했다. 이번 턴의 추가 파일 변경은 이 보고서뿐이다. Agent 코드, iperf3, Schema, Rule/Health Score, Measurement, timer, firewall, timezone, RTC, chrony 설정은 변경하지 않았다. Git commit/push도 하지 않았다.

## 1. 장애 재발 현상

- 이전 정상 기록: 2026-09-28의 `/home/ikeawolf/TIME_SYNC_REPORT_C.md`. 선택 source ntp-nts-1.ps6.canonical.com, NTS 인증 Yes, local stratum 3, RMS 약 2.046 ms.
- 이후 journal에 NTS-KE timeout 및 no selectable sources가 반복된다. 예: 2026-10-12 02:40:11 KST, 10 unreachable sources; 2026-10-13 15:08:10~14 KST, Ubuntu pool/bootstrap 6개 IP의 NTS-KE timeout.
- 10월 8~9일 임시 Google NTP로 동기화한 뒤 원래 NTS 구성을 복원하면 다시 미동기화됐다. 임시 source만 제거했을 뿐 NTS-KE 장애는 해결하지 않았기 때문이다.
- `/home/ikeawolf/TIME_SYNC_REPAIR_C_2026-10-13.txt`의 사전 복구 기록: 19:22 KST no / refid 00000000 / stratum 0 / Not synchronised / 모든 기존 source reach 0. 이는 이번 턴의 최초 실측 상태와 구분한다.
- 그 기록에는 시각을 수정하지 않는 chronyd -Q로 약 0.77초 느린 clock을 관측했다고 적혀 있다. 이번 턴에서 그 당시 offset을 재측정한 것은 아니다.
- 파일 mtime, 백업 diff, journal로 19:27:35 설정 변경 → 19:27:39 chrony 시작 → 19:27:44 일반 Ubuntu source 선택 → 19:28:49 Cloudflare 선택을 독립 확인했다. 변경 수행 주체는 이번 점검 자료만으로 확정하지 않는다.

## 2. 초기 timedatectl

이번 직접 점검의 최초 상태(2026-10-13 19:56:55 KST):

```text
Local time: Tue 2026-10-13 19:56:55 KST
Universal time: Tue 2026-10-13 10:56:55 UTC
RTC time: Tue 2026-10-13 10:56:55
Time zone: Asia/Seoul (KST, +0900)
System clock synchronized: yes
NTP service: active
RTC in local TZ: no
```

이미 정상인 clock을 강제로 설정하지 않았다. date -s, 수동 makestep, timezone/RTC 변경은 하지 않았다.

## 3. 초기 chronyc tracking

```text
Reference ID    : A29FC87B (time.cloudflare.com)
Stratum         : 4
Ref time (UTC)  : Tue Oct 13 10:54:44 2026
System time     : 0.001446461 seconds slow of NTP time
Last offset     : -0.000945095 seconds
RMS offset      : 0.005250141 seconds
Frequency       : 17.848 ppm slow
Residual freq   : -0.115 ppm
Skew            : 2.316 ppm
Root delay      : 0.141426951 seconds
Root dispersion : 0.002766503 seconds
Update interval : 130.5 seconds
Leap status     : Normal
```

이 값은 이미 복구된 현재 최초 표본이다. 과거 미동기화 때 tracking에 나온 offset/RMS 0을 실제 clock 정확도로 해석하면 안 된다.

## 4. 초기 NTP/NTS sources

19:56:55 KST의 `chronyc -n sources`:

```text
^+ 185.125.190.122   Stratum 2  Poll 7  Reach 377  LastRx 4
^+ 91.189.91.112     Stratum 2  Poll 6  Reach 373  LastRx 198
^* 162.159.200.123   Stratum 3  Poll 8  Reach 377  LastRx 131
```

`activity`: 3 online / 0 offline / 0 unknown. Selected source는 time.cloudflare.com이다. Source stratum 3과 local stratum 4를 구분한다. Reach는 8진수 표기다.

Ubuntu IP의 reverse DNS 이름에 ntp-nts가 나타나더라도 현재 NTS를 사용하는 증거는 아니다. 활성 설정과 authdata/ntpdata를 함께 확인했다.

## 5. NTS 인증 및 NTS-KE 상태

현재 `sudo chronyc authdata -a`: 세 source 모두 Mode '-', KeyID 0, Atmp 0, NAK 0, Cook 0. `selectdata` Auth N, `ntpdata` Authenticated No. 이는 **일반 NTP 구성의 정상 상태**이지 현재 Cookie 장애가 아니다.

현재 NTS-KE를 진단하는 최소 1회 요청을 이전 Ubuntu source, bootstrap, Cloudflare에 각각 실행했다. DNS 조회 → TCP 4460 → TLS 1.3(호스트명/인증서 검증) → ALPN ntske/1 → NTPv4/AEAD 15/EOM으로 이루어진 16바이트 NTS-KE 요청을 순서대로 확인했다. 정상 TLS 이후 응답 read timeout은 8초로 제한했다. Cookie/키/원시 패킷은 출력·저장하지 않았다. [NTS-KE 표준 RFC 8915](https://www.rfc-editor.org/rfc/rfc8915.html#section-4)

검사 시작 19:59:45 KST:

| 대상 | IPv4 | DNS | TCP 4460 | TLS | ALPN | NTS-KE 결과 |
|---|---|---|---|---|---|---|
| 1.ntp.ubuntu.com | 185.125.190.122 | OK | OK | TLS 1.3 / 인증서 OK | ntske/1 | TimeoutError, 8.960 s |
| ntp-bootstrap.ubuntu.com | 91.189.91.111 | OK | OK | TLS 1.3 / 인증서 OK | ntske/1 | TimeoutError, 8.653 s |
| time.cloudflare.com | 162.159.200.123 | OK | OK | TLS 1.3 / 인증서 OK | ntske/1 | TimeoutError, 8.109 s |

따라서 TCP 및 TLS 성공을 NTS 인증 성공으로 보고하지 않는다. 완전한 NTS-KE 응답과 Cookie 획득은 확인되지 않았다. NTS로 인증된 유효 UDP NTP 응답 역시 이번 검사에서는 확인하지 못했다.

현재 daemon은 NTS source가 비활성이라 최근 2시간 중 재시작 이후의 NTS-KE timeout 로그가 새로 늘지 않는다. 대신 이전 누적 journal의 반복 timeout과 위 현재 직접 검사로 장애 지속을 확인했다. [chrony authdata/ntpdata 의미](https://chrony-project.org/doc/4.8/chronyc.html)

## 6. UDP 123 통신

현재 daemon의 실제 `ntpdata`에서 세 endpoint가 일반 NTP 응답을 받았다:

| Endpoint | Remote port | Total TX | Total RX | Valid RX | Good RX | Authenticated |
|---|---:|---:|---:|---:|---:|---|
| Ubuntu 185.125.190.122 | 123 | 25 | 24 | 24 | 24 | No |
| Ubuntu 91.189.91.112 | 123 | 31 | 30 | 30 | 16 | No |
| Cloudflare 162.159.200.123 | 123 | 24 | 24 | 24 | 24 | No |

이는 해당 조회 시점 counter다. Valid와 Good은 구분하며 모든 경로가 무손실/무지터라고 주장하지 않는다. Cloudflare를 선택한 상태에서 새 응답 및 Ref time 갱신도 확인했다.

일반 UDP 123의 정상 동작은 확인됐다. 그러나 NTS-KE가 실패해 NTS 인증 패킷을 시험하지 못했으므로, 모든 형태의 NTS UDP 경로까지 정상이라고 일반화하지 않는다.

## 7. 원인

| 분류 | 판단 | 근거 / 한계 |
|---|---|---|
| A. NTS-KE / TLS | NTS-KE 응답 단계 실패 확인, TLS는 성공 | 세 endpoint에서 DNS/TCP/TLS/ALPN 성공 후 NTS-KE timeout |
| B. NTS Cookie | Cookie 문제로 확정 불가 | 과거 Cook 0 기록은 협상 미완료와 일치하지만 손상 Cookie/NAK를 원인으로 입증하지 못함 |
| C. UDP 123 | 일반 NTP 정상, 전체 UDP 차단 아님 | 실제 valid RX 및 source 선택; NTS 확장 패킷 경로는 미검증 |
| D. DNS | 현재 정상 | 세 probe 해석 성공, activity unknown 0 |
| E. Source selection | 과거 실패는 확인, 현재 해소 | 기존 NTS 미도달/no selectable; 일반 source는 ^* / + |
| F. 설정 변경 | 임시 복구만으로는 지속 복구 불가 | 10/9 재시작이 원래 NTS pool만 재로드; 10/13에는 영구 일반 source가 저장됨 |
| G. 일시적인 source 장애 | 짧은 단일 source 장애로 단정 불가 | 여러 날 반복, Ubuntu/bootstrap/Cloudflare 현재 검사도 실패 |
| H. 시스템 offset | 현재 주원인 증거 없음 | 인증서 검증 성공, 현재 동기화 정상; 과거 약 0.77초는 기존 기록에서 확인 |
| I. daemon 충돌 | 발견하지 못함 | timesyncd unit 없음, ntp/ntpd/openntpd inactive, chronyd는 한 서비스의 부모/보조 프로세스 |
| J. 경로/중간 장비 | 가능성만 있음 | NTS-KE 단계 장애는 확정하지만 공유기/ISP/원격 endpoint 중 원인 장비는 확인 불가 |

읽기 전용 방화벽 검사: UFW는 이번 작업 전부터 inactive이며 nft INPUT/OUTPUT/FORWARD 정책은 accept, drop/reject rule 0개였다. 이번에 방화벽을 끄거나 규칙을 바꾸지 않았다. 이 결과만으로 모든 중간 네트워크 정책을 배제할 수는 없다.

직접 재발 구조는 **NTS-KE 미복구 상태에서 임시 NTP를 제거하고 원래 NTS-only source로 복원 → 동작하는 source 부재 → clock discipline 중단**이다. iperf3 Collector나 Measurement Schema 변경 때문에 실패했다는 증거는 없다.

## 8. 수정한 설정

이번 직접 점검에서 추가 설정 수정/chrony 재시작은 **없음**. 이미 성공한 영구 복구 구성을 그대로 유지했다.

사전 복구 작업으로 적용되어 있던 변경(백업 diff와 mtime/journal 확인):

1. `/etc/chrony/sources.d/ubuntu-ntp-pools.sources`: 4개 NTS pool과 bootstrap pool의 활성 줄을 주석 처리, 사유/백업 경로 기록.
2. `/etc/chrony/sources.d/server-c-ntp.sources` 신규 작성:

```text
server time.cloudflare.com iburst
server 1.ntp.ubuntu.com iburst
server 3.ntp.ubuntu.com iburst
```

`/etc/chrony/chrony.conf`와 `conf.d/ubuntu-nts.conf`의 해시는 과거 원본과 같다. makestep 1 3, rtcsync, Asia/Seoul, RTC UTC를 유지한다. NTS CA 설정을 삭제하지 않았다. 활성 source만 일반 NTP로 바뀌었다.

chrony는 enabled이고 19:27 재시작 때 위 세 source를 파일에서 로드한 로그가 있다. 따라서 임시 런타임 source에만 의존하는 상태는 아니다. 이번 턴에 재부팅/재시작을 반복해서 정상 clock을 끊지는 않았다.

보안 차이: 현재 source에 **NTS 암호학적 인증이 없다**. 여러 source의 일치성은 관찰할 수 있지만 NTS의 인증/위변조 보호를 대체하지 않는다.

## 9. 백업 경로

기존 복구 전 백업을 확인했다:

- `/home/ikeawolf/time-sync-backup-20261013/chrony.conf`
- `/home/ikeawolf/time-sync-backup-20261013/ubuntu-ntp-pools.sources`

Directory 0700, 두 파일은 사용자 소유 0644. 백업 내용에 credential/key 값은 없고 상위 디렉터리가 접근을 제한한다. 백업 sources hash는 10/9 기존 설정 hash와 동일하다.

| 파일 | SHA-256 |
|---|---|
| 원본/백업 chrony.conf | 3d3bb53ddee1a78de319508913c08b34891b66e5e168356f2d9ca217ab85ba68 |
| 유지된 ubuntu-nts.conf | 4355f44d20dc1bda2db04ea005910c7742cd244aa6f688a0da75aca3544c157a |
| 원본/백업 NTS sources | e5eb19e7e5dd56164698bfd44b24a76d40f517de84245726b953c4a681c8f095 |
| 현재 주석 처리 sources | b5d28e842b9f4998fe1df83e828df2fd6ad36060be624d4f1d6bb1a1cd9b073d |
| 현재 server-c-ntp.sources | 62296ea43989dbf285458b05f458f00b0c62b389c97f03bd213938fd80aa934b |

이번 턴에 설정을 수정하지 않아 추가 백업은 만들지 않았다. 이후 source 변경 전에는 현재 정상 구성을 별도 백업해야 한다.

## 10. 최종 tracking

6분 안정성 관찰의 마지막 표본: **2026-10-13T20:04:50.421109+09:00**.

```text
Reference ID    : A29FC87B (time.cloudflare.com)
Stratum         : 4
Ref time (UTC)  : Tue Oct 13 11:03:23 2026
System time     : 0.002379145 seconds slow of NTP time
Last offset     : -0.000220857 seconds
RMS offset      : 0.004793378 seconds
Frequency       : 17.887 ppm slow
Residual freq   : +0.035 ppm
Skew            : 1.837 ppm
Root delay      : 0.143904299 seconds
Root dispersion : 0.002476189 seconds
Update interval : 259.9 seconds
Leap status     : Normal
```

## 11. 최종 sources

```text
MS Name/IP address         Stratum Poll Reach LastRx Last sample               
===============================================================================
^+ 1.ntp.ubuntu.com              2   7   373    91  +3496us[+3275us] +/-  143ms
^+ 3.ntp.ubuntu.com              2   7   357   157    +14ms[  +13ms] +/-  130ms
^* time.cloudflare.com           3   8   377    86    +11ms[  +11ms] +/-   83ms
```

```text
200 OK
3 sources online
0 sources offline
0 sources doing burst (return to online)
0 sources doing burst (return to offline)
0 sources with unknown address
```

Source 세 개는 online, 선택 source는 time.cloudflare.com, Reach 377. Ubuntu source의 Reach는 373/357로 일부 누락·변동을 보인다. 선택 source의 새 응답과 Ref time 갱신을 확인했다.

## 12. 실제 Offset

- 초기 system time: **1.446461 ms slow**.
- 마지막 system time: **2.379145 ms slow**.
- 초기 RMS offset: **5.250141 ms**.
- 마지막 RMS offset: **4.793378 ms**.
- 마지막 Last offset: **-0.220857 ms**.
- Root delay: 143.904299 ms, Root dispersion: 2.476189 ms.

System time은 chrony가 보고하는 보정 잔량이며 UTC에 대한 독립적인 절대 오차 인증이 아니다. RMS도 추정 offset의 통계다. 네트워크 경로의 오차 범위가 있으므로 microsecond 정밀 timestamp를 microsecond 수준의 실제 정확도로 해석하지 않는다.

## 13. 시간 안정성 재확인

동일 상태를 60초 간격으로 7회, 실제 elapsed **360.803초** 동안 관찰했다. 동기화 yes, Leap Normal, local stratum 4, Ref ID A29FC87B 및 selected source가 모든 표본에서 유지됐다.

| KST | Sync | Leap | System time ms | RMS ms | Selected Reach (octal) | Ref time UTC |
|---|---|---|---:|---:|---|---|
| 19:58:49 | yes | Normal | 1.226064 slow | 5.250141 | 377 | Tue Oct 13 10:54:44 2026 |
| 19:59:49 | yes | Normal | 3.639861 slow | 5.052127 | 377 | Tue Oct 13 10:59:04 2026 |
| 20:00:49 | yes | Normal | 3.329468 slow | 5.052127 | 377 | Tue Oct 13 10:59:04 2026 |
| 20:01:50 | yes | Normal | 3.019331 slow | 5.052127 | 377 | Tue Oct 13 10:59:04 2026 |
| 20:02:50 | yes | Normal | 2.709083 slow | 5.052127 | 377 | Tue Oct 13 10:59:04 2026 |
| 20:03:50 | yes | Normal | 2.640773 slow | 4.793378 | 377 | Tue Oct 13 11:03:23 2026 |
| 20:04:50 | yes | Normal | 2.379145 slow | 4.793378 | 377 | Tue Oct 13 11:03:23 2026 |

Ref time이 10:54:44 → 10:59:04 → 11:03:23 UTC로 갱신돼, 단순히 기존 yes flag가 남아 있는 경우와 구분했다. journal에는 19:27:44의 source 선택 이후 성공이 이어져 왔으며 현재는 약 37분 뒤 재확인한 상태다. 무기한 안정성을 보장하거나 실제 재부팅을 시험했다고 주장하지 않는다.

## 14. Measurement #42 timestamp 영향

원본은 수정/삭제하지 않았고 새 Measurement도 생성하지 않았다. 현재 Server GET `/api/v1/measurements/42` HTTP 200에서 id/agent_id/timestamp/target_profile/network/metrics/collector_status/created_at이 기존 저장 증거와 모두 동일했다.

| KST 시점 | 근거 | 확인 |
|---|---|---|
| 10/9 01:06:03 | chrony journal | 임시 Google 216.239.35.8 선택 |
| 01:08:32.296346 | smoke.json baseline | synchronized true, Leap Normal, system 0.057021 ms fast, RMS 0.087657 ms |
| 01:09:54.300488 | measurement.json / Server GET | #42 timestamp = 2026-10-08T16:09:54.300488Z |
| 01:11:18.191104 | measurement.json checked_at | synchronized after measurement true, Leap Normal; Ref time 01:11:17 KST |
| 01:12:57.860556 | server_checks.json | synchronized true |
| **01:13:45** | chrony journal | 임시 source 제거, no selectable sources, chrony 재시작 및 원래 NTS pools 로드 |
| 01:13:59 | chrony journal | 10 unreachable sources / no selectable |
| 01:14:01~02 | chrony journal | 원래 NTS source NTS-KE timeout |
| 01:15:02.727752 | final_checks.json | 복원 후 synchronized no / stratum 0 / Not synchronised |

시작 **동일 순간** 01:09:54.300488의 별도 tracking/timedatectl raw snapshot은 저장돼 있지 않다. 가장 가까운 저장된 전단 상태는 01:08:32이며, 측정 종료와 그 이후 true 기록 및 source 제거 시각은 직접 확인된다. 모든 순간의 상태를 완전 재구성하거나 빈 기록을 추정값으로 채우지 않는다.

종료 후 tracking은 system 0.160625 ms slow, RMS 0.111818 ms였다. journal에는 측정 구간에 source 해제/clock step이 없고, 해제는 측정/POST 종료 이후다. **#42 timestamp는 당시 동기화된 clock에서 생성된 것으로 신뢰할 근거가 있으며, 이후 미동기화가 과거 timestamp를 소급 변경하지 않는다.** 다만 당시도 일반 NTP(비인증)였으므로 NTS 수준의 위변조 보호나 UTC 절대 오차 보장은 없었다.

TCP receiver 5.236 Mbps, UDP receiver 2.002 Mbps, jitter 0.4101799845633257 ms, loss 0은 원본과 동일하다. 이번 재검사에서 timestamp나 metric을 보정하지 않았다.

근거 파일:
`data/validation/iperf3_integration_2026-10-09_{smoke,measurement,server_checks,final_checks}.json`, chrony journal 10/9 01:00~01:16. 기존 `IPERF3_AGENT_INTEGRATION.md`도 참조했다.

## 15. NetDoctor 회귀 점검

- Git 시작 상태 clean. 추적 파일 59개의 SHA-256을 종료 시 재비교해 **전부 동일**함을 확인했다. Git 변경은 새 보고서 한 파일뿐이다.
- Agent ID 일치, production iperf_enabled false / iperf_host null, pending 0.
- Server TCP 8000/5201 연결 성공, Backend /health HTTP 200.
- 인증 설정 URL/Key 존재 확인 및 실제 인증 GET HTTP 200. Key 값은 출력/저장하지 않았다.
- Measurement #42 core 필드가 과거 응답과 동일. 기존 파일/코드/설정은 수정하지 않았다.
- iperf3 version 3.20, 기존 Collector 코드 유지. 새 iperf3 부하 시험/Measurement POST는 **0회**.
- Agent service inactive, timer disabled/inactive 유지, wlp1s0 default route 및 noqueue 유지.
- 다른 clock daemon 충돌 없음: systemd-timesyncd unit 없음, ntp/ntpd/openntpd inactive. chronyd 두 PID는 같은 서비스의 부모/보조 프로세스다.
- UFW/nft, timezone, RTC localtime은 변경하지 않았다. 이전 홈 디렉터리 보고서/백업도 덮어쓰지 않았다.
- 현재 chrony 설정 4개 파일도 최초 점검 hash와 모두 동일했다. 보고서에 실제 API Key가 포함되지 않았음을 값 출력 없이 검사했고, credential 파일 0600을 유지했다.

## 16. 재발 방지 및 남은 위험

1. 현재 영구 일반 NTP source 파일을 유지한다. NTS 경로가 미복구인 상태에서 원래 NTS-only 구성으로 무조건 되돌리면 다시 source를 잃을 수 있다.
2. 추후 NTS 복원 전 DNS/TCP/TLS뿐 아니라 **NTS-KE 완료, Cookie 확보, 인증된 유효 NTP 응답, 지속 source 선택**을 각각 확인한다. source 파일 변경 전 현재 정상 설정부터 백업한다.
3. 일반 NTP에는 암호학적 인증이 없으며 여러 source 사용만으로 악의적인 시간 위변조를 막을 수 없다. 장기적으로 NTS 경로 또는 승인된 내부 인증 시간 기준을 검토해야 한다.
4. 관리 지표는 chrony 서비스 active만이 아니라 synchronized, Leap, selected source, Reach 및 새 Ref time이다. 모두 단절되면 alarm을 발생시키는 운영 방안을 검토할 수 있으나 이번에 새 timer/service는 설치하지 않았다.
5. 지금 확인한 NTS-KE 실패를 공유기/ISP/원격 특정 장비 탓으로 단정하지 않는다. 경로의 장비별 packet 전달/차단 여부는 별도 조사다.
6. Ubuntu 대체 경로에는 일부 loss/filter 변동이 있고 선택 source의 root delay도 있다. 이번 6분의 정상 관찰이 모든 향후 네트워크 상태를 보장하지는 않는다.
7. #42와 과거 실험 결과를 보존한다. 이후 동기화 장애를 이유로 timestamp 변경/삭제/Backfill을 하지 않는다.
8. 금지 작업(date -s, timezone/RTC 변경, UFW 비활성화, chrony 제거·재설치, timesyncd 추가, NetDoctor 변경)은 수행하지 않았다.

**최종: 정상 시간 동기화의 지속 동작 확인 PASS. NTS 인증 부재와 NTS-KE 근본 경로 미복구는 WARNING. 이번에는 이미 적용된 복구를 검증·유지했으며 추가 시스템 설정 변경 없이 보고서를 작성했다.**
