# NetDoctor Agent

Current SERVER-C is `192.168.0.4`, using its detected default interface (`enp1s0` on this host). The authorized Backend is `http://192.168.0.3:8000`; iperf3 is `192.168.0.3:5201`. Historical `.201/.202`, `wlp1s0`, reports, fixtures and experiment originals describe earlier environments and must not be mass-rewritten. `config.iperf-smoke.yaml` is historical and is not a current deployment profile.

The Agent collects measurements and uploads schema `1.0`. Rule, Health Score, network-layer and AI diagnosis run on SERVER-B. It does not run an LLM or change routes, DNS, NIC settings or live qdiscs. The timer stays **disabled** during controlled validation.

## Installation and identity

Python >=3.10 and Linux are required. The application uses the standard library; an editable build needs setuptools >=68. Validated host tools are Python, iproute2 (`ip/tc/ss`), iputils-ping, traceroute, bind9-dnsutils (`dig`), curl, ethtool, tshark/wireshark-common, iperf3 and chrony. `iw` is optional for Wi-Fi. Namespace experiments additionally use util-linux, coreutils, mount, sudo and procps.

From a clean checkout on an installation target:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m unittest discover -s tests -v
```

Do not reinstall the current operating environment for routine validation. Running `.venv/bin/python -m netdoctor.main` from the checkout also works. An isolated HEAD installation/test record is retained with the final validation artifacts.

Restore the existing private `data/agent-id` and data before running any CLI command: `info/status` can create an ID if it is missing. Do not operate two machines with the same ID simultaneously. Restore `/etc/netdoctor-agent.env` through the protected deployment procedure, root-owned mode 600. Its variable names are `NETDOCTOR_SERVER_URL`, `NETDOCTOR_API_KEY`, and `NETDOCTOR_DATA_DIR`; values do not belong in Git, shell history or reports. Neither `.env` nor that protected file is loaded automatically by ordinary Python CLI; systemd loads its EnvironmentFile.

For nonroot capture, the operating account needs the wireshark group and dumpcap capabilities `cap_net_admin,cap_net_raw=eip`. Verify `id -nG` and `getcap /usr/bin/dumpcap`. Installation-time group changes require a new login. No raw PCAP/HTTP payload is written by the Agent's TCP measurement pipelines.

## Configuration and CLI

`config.yaml` is a deliberately flat YAML subset. Defaults keep throughput and Controlled Probe disabled. Current runtime allowlists permit only SERVER-B `.3`; IP relocation is committed in source, config and the current example profile.

```bash
.venv/bin/python -m netdoctor.main info
.venv/bin/python -m netdoctor.main status
# The following creates and uploads a new Measurement, only when deliberately authorized:
.venv/bin/python -m netdoctor.main diagnose --with-tcp-probe
```

`config.iperf-current.yaml` selects `.3`, with throughput disabled until `--with-throughput`. `config.final-e2e.yaml` explicitly requests sequential TCP 5Mbps / UDP 2Mbps, each 6 seconds, one forward stream. Both optional collectors still require opt-in flags:

```bash
.venv/bin/python -m netdoctor.main diagnose --config config.final-e2e.yaml \
  --with-tcp-probe --with-throughput
```

Production and lab durations are bounded to 1..10 seconds, default 3. TCP is at most 5Mbps and UDP at most 2Mbps; the server's 10Mbps / maximum10-second protection is not changed. These are bounded tests, not maximum link-capacity tests. Probe is SERVER-B `/health` only, at most20 distinct sequential connections, at most2Hz, with a20-second budget. It runs after ordinary collectors and before iperf3.

Link-layer sampling is automatic: it brackets all active Collectors with sysfs snapshots, validates interface identity/Counter lifecycle, uses monotonic elapsed time and checks UTC consistency within0.01seconds. `metrics.link_layer` uses `link-layer-v1`. Whole-NIC counters include background/management traffic and are separate from legacy TShark, Controlled Probe and iperf3 statistics. Missing values stay null; measured0/false stay0/false. Invalid intervals have a null delta object with a reason.

Other collectors include Gateway/Internet RTT/loss, per-resolver DNS time/status/rcode/transport, Traceroute, HTTP timing/status and legacy focused TShark analysis. TCP/UDP `iperf-summary-v1` keeps sender/receiver, alias, packet denominator, duration and partial-failure details. Resolver transport refusal differs from DNS RCODE REFUSED. A traceroute timeout does not locate a fault; HTTP TTFB is cumulative; a large Probe sample does not replace legacy TCP quality.

## Upload safety and actual timeouts

The HTTP transport makes exactly one direct exchange: no retry and no redirect. A separate worker uses connect timeout5seconds and socket read/I/O timeout180seconds. The parent enforces an overall210-second deadline across startup/connect/headers/body; this is distinct from read inactivity timeout. Socket connect/TLS has the five-second limit; DNS resolution is covered by the overall deadline rather than a guaranteed five-second DNS limit. Cleanup may add small process-reaping overhead. Registration has a smaller connect5/read10/deadline15 budget. SERVER-B itself has no guaranteed processing-time upper bound.

Before network transmission, `data/upload_state/` records a durable local attempt keyed by Agent ID/timestamp. Success needs a Measurement ID. Timeout, response loss, incomplete response or unknown sending state preserves the Pending JSON and blocks replay, including renamed copies. An exact authenticated GET match can confirm storage without sending another POST. A known connection failure before sending any request bytes is recorded as `not_sent`; any later attempt is an explicit single action, never an internal retry.

`diagnose` refuses to start while Pending is nonempty. `upload` permits at most one queued item and refuses uncertain/acknowledged attempts. It is not an unattended batch replay command. Preserve both Pending and upload_state across restarts and backups. Do not delete the ledger to force a retry. This is local client protection, **not server-wide permanent idempotency**; another client or loss of the local ledger can still create duplicates.

On Timeout, do not infer that storage failed. Compare authenticated server data by Agent ID, timestamp and actual network/target/metrics/status values. If there is not exactly one certain match, retain queue/originals and stop for SERVER-B verification. AI may still be running after the first database commit. Do not regenerate previous AI results to make a validation pass.

## systemd

`scripts/install_service.sh` installs templates without enabling the timer. The oneshot template uses `TimeoutStartSec=600`, the protected EnvironmentFile and an ordinary operating user with wireshark supplementary group. Current deployment may carry the matching timeout drop-in. This budget assumes Collector time <=360seconds and one upload; it does not bound server processing. No timer activation is part of release validation.

```bash
# Installation target only; do not reinstall a functioning host merely to test:
sudo bash scripts/install_service.sh
sudo systemctl disable --now netdoctor-agent.timer
systemctl show netdoctor-agent.service -p TimeoutStartUSec -p NeedDaemonReload
systemctl is-enabled netdoctor-agent.timer
```

A deliberately requested `sudo systemctl start netdoctor-agent.service` runs one normal diagnosis; optional Probe/throughput remain disabled unless explicitly configured. Inspect Collector status, Pending and independent GET rather than interpreting a service exit alone as complete measurement success.

## Experiments and restoration

Live-interface shaping and reset remain disabled in `scripts/fault_test.sh`; its `normal` operation still performs a real diagnosis/upload. Do not use the historical `.201` profile or delete the operating pfifo_fast qdisc.

Use `scripts/network_lab.py` only for separately approved private Namespace/veth experiments. Supported conditions are NORMAL, DELAY100ms, JITTER50ms20ms, JITTER_HIGH100ms50ms, LOSS5% and BANDWIDTH_LIMIT. Choose a fresh output directory, inspect result/cleanup/logs after each run and stop on failure. TBF's default is1Mbps; the historical comparison explicitly selected3Mbps. Namespace results are not physical Ethernet measurements and must not be queued as operating Measurement data.

The tool validates private namespaces/owned veth/qdisc hierarchy, uses a process deadline and flock, preserves Listener/Client originals and checks cleanup. No generic trap guarantees logs after SIGKILL or host failure. Recovery means inspecting owned resources and before/after qdisc/route/link; do not remove unknown host settings. Details and historical data are preserved in the project reports.

## Release evidence and remaining limits

See `AGENT_RELEASE_READINESS.md` and `FINAL_END_TO_END_AGENT.md`. Historic low TCP sample, Cloudflare UDP refusal, earlier UDP partial failures, Counter reset detectability, OSI L5/L6 independence and absent IPv6/policy-routing coverage remain explicit limits. Optional iperf3 may be skipped in ordinary runs; health100/low_confidence is not proof that every Collector succeeded.

Keep original experiments, manifests, private ID and Pending/attempt state. Commit reviewed runtime/config/tests/docs separately from raw experiments, migration backups and personal files. No release tag, Git push, old-AI regeneration or operating-NIC impairment is performed by these procedures.
