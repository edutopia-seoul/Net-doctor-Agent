"""One-off controlled experiment, not an Agent feature or upload command."""
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import pwd
import re
import shlex
import signal
import socket
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
import urllib.request

sys.dont_write_bytecode = True
PROJECT = Path('/home/ikeawolf/net-proj-agent/NetDoctor-Agent')
DATA = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
from netdoctor.collectors.throughput import validate_settings
from netdoctor.parsers.measurements import parse_iperf3_tcp_result, parse_iperf3_udp_result

IFACE = 'wlp1s0'
HOST = '192.168.0.201'
SOURCE = '192.168.0.202'
HANDLE = '7d13:'
UNIT = 'netdoctor-fault-safety-20261013'
USER = pwd.getpwnam('ikeawolf')
CONDITIONS = [('NORMAL', []), ('DELAY', ['delay', '100ms']),
              ('JITTER', ['delay', '50ms', '20ms']), ('LOSS', ['loss', '5%'])]
FIELDS = ['label', 'condition', 'timestamp', 'environment_valid',
          'tcp_timestamp', 'tcp_sender_mbps', 'tcp_receiver_mbps', 'tcp_retransmits',
          'tcp_sender_duration_s', 'tcp_receiver_duration_s', 'tcp_exit_code', 'tcp_status', 'tcp_error', 'tcp_raw_json',
          'udp_timestamp', 'udp_sender_mbps', 'udp_receiver_mbps', 'udp_jitter_ms',
          'udp_lost_packets', 'udp_total_packets', 'udp_sender_packets', 'udp_total_packets_source',
          'udp_loss_pct', 'udp_sender_duration_s', 'udp_receiver_duration_s',
          'udp_exit_code', 'udp_status', 'udp_error', 'udp_raw_json']
METRICS = ['tcp_receiver_mbps', 'tcp_retransmits', 'udp_receiver_mbps', 'udp_jitter_ms', 'udp_loss_pct']
rows, recovery, events, qdiscs = [], [], [], []
current_process = None


def stamp():
    return datetime.now(timezone.utc).isoformat()


def own(path):
    os.chown(path, USER.pw_uid, USER.pw_gid)
    os.chmod(path, 0o700 if path.is_dir() else 0o600)


def output(name, content):
    path = DATA / name
    path.parent.mkdir(parents=True, exist_ok=True)
    own(path.parent)
    path.write_text(content)
    own(path)


def save_json(name, value):
    output(name, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def command(args, timeout=10, user=False):
    kwargs = {'user': USER.pw_uid, 'group': USER.pw_gid,
              'extra_groups': os.getgrouplist(USER.pw_name, USER.pw_gid)} if user else {}
    return subprocess.run(args, cwd=PROJECT, text=True, capture_output=True,
                          timeout=timeout, check=False, **kwargs)


def checked(args, **kwargs):
    proc = command(args, **kwargs)
    if proc.returncode:
        raise RuntimeError(f'{args[0]} failed ({proc.returncode}): {proc.stderr.strip()}')
    return proc.stdout


def event(kind, **details):
    value = {'timestamp': stamp(), 'kind': kind, **details}
    events.append(value)
    save_json('errors_and_events.json', events)


def qdisc_snapshot(label):
    value = {'timestamp': stamp(), 'label': label,
             'text': checked(['tc', '-s', 'qdisc', 'show', 'dev', IFACE]),
             'json': json.loads(checked(['tc', '-j', '-s', 'qdisc', 'show', 'dev', IFACE]))}
    qdiscs.append(value)
    save_json('qdisc_snapshots.json', qdiscs)
    return value


def owned_netem():
    entries = json.loads(checked(['tc', '-j', 'qdisc', 'show', 'dev', IFACE]))
    return any(item.get('kind') == 'netem' and item.get('handle') == HANDLE for item in entries)


def reset_network():
    if owned_netem():
        proc = command(['/bin/bash', str(PROJECT / 'scripts/fault_test.sh'), 'reset', IFACE, '--yes'])
        if proc.returncode:
            # Route loss can make the existing reset guard reject the interface.
            # Only the explicitly owned root qdisc may be removed as fallback.
            if owned_netem():
                checked(['tc', 'qdisc', 'del', 'dev', IFACE, 'root'])
    text = checked(['tc', 'qdisc', 'show', 'dev', IFACE])
    if 'netem' in text:
        raise RuntimeError('netem remains or belongs to another operation; manual review required')
    return text


def state():
    link = checked(['iw', 'dev', IFACE, 'link'])
    signal_level = re.search(r'signal:\s*([-\d.]+)\s*dBm', link)
    route = json.loads(checked(['ip', '-j', 'route', 'get', HOST]))
    return {'timestamp': stamp(),
            'synchronized': checked(['timedatectl', 'show', '-p', 'NTPSynchronized', '--value']).strip(),
            'tracking': checked(['chronyc', 'tracking']),
            'timer_enabled': command(['systemctl', 'is-enabled', 'netdoctor-agent.timer']).stdout.strip(),
            'timer_active': command(['systemctl', 'is-active', 'netdoctor-agent.timer']).stdout.strip(),
            'wifi_associated': 'Connected to ' in link,
            'wifi_signal_dbm': float(signal_level.group(1)) if signal_level else None,
            'route_interface': route[0].get('dev') if route else None,
            'route_source': route[0].get('prefsrc') if route else None,
            'pending_count': len(list((PROJECT / 'data/pending').glob('*.json')))}


def guard(condition):
    value = state()
    if value['synchronized'] != 'yes' or 'Leap status     : Normal' not in value['tracking']:
        raise RuntimeError('time synchronization lost')
    if value['timer_enabled'] != 'disabled' or value['timer_active'] != 'inactive':
        raise RuntimeError('automatic Agent execution is not disabled')
    if not value['wifi_associated'] or value['route_interface'] != IFACE or value['route_source'] != SOURCE:
        raise RuntimeError('Wi-Fi association or target route changed')
    if value['wifi_signal_dbm'] is not None and value['wifi_signal_dbm'] < -80:
        raise RuntimeError('Wi-Fi signal became unstable; stopping')
    text = checked(['tc', 'qdisc', 'show', 'dev', IFACE])
    if condition in ('NORMAL', 'RECOVERY'):
        if 'netem' in text:
            raise RuntimeError('unexpected impairment during normal measurement')
    elif not owned_netem():
        raise RuntimeError('expected experiment qdisc missing')
    return value


def server_credentials():
    values = {}
    for line in Path('/etc/netdoctor-agent.env').read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, value = line.split('=', 1)
        if key in ('NETDOCTOR_SERVER_URL', 'NETDOCTOR_API_KEY'):
            words = shlex.split(value)
            values[key] = words[0] if words else ''
    if values.get('NETDOCTOR_SERVER_URL', '').rstrip('/') != 'http://192.168.0.201:8000' or not values.get('NETDOCTOR_API_KEY'):
        raise RuntimeError('existing server credentials unavailable')
    return values


def server_snapshot():
    values = server_credentials()
    req = urllib.request.Request(values['NETDOCTOR_SERVER_URL'] +
        '/api/v1/measurements?agent_id=549dc09b-4438-4e02-ad3b-2e70c4110b95&limit=200&score_version=health-score-v1.1',
        headers={'X-NetDoctor-Key': values['NETDOCTOR_API_KEY']}, method='GET')
    with urllib.request.urlopen(req, timeout=10) as response:
        measurements = json.load(response)
    hashes = {str(row['id']): hashlib.sha256(json.dumps(row, sort_keys=True,
              separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
              for row in measurements if 21 <= row['id'] <= 42}
    if len(hashes) != 22:
        raise RuntimeError('could not establish unchanged ID 21-42 baseline')
    return {'count': len(measurements), 'ids_21_to_42_hashes': hashes}


def csv_text(values, fields):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for value in values:
        writer.writerow({key: 'null' if value.get(key) is None else value[key] for key in fields})
    return stream.getvalue()


def persist_tables():
    output('measurements.csv', csv_text(rows, FIELDS))
    output('recovery_measurement.csv', csv_text(recovery, FIELDS))
    save_json('measurements.json', rows)
    save_json('recovery_measurement.json', recovery)
    summaries = []
    for condition, _args in CONDITIONS:
        selected = [r for r in rows if r['condition'] == condition]
        item = {'condition': condition, 'sets_recorded': len(selected),
                'tcp_success': sum(r.get('tcp_status') == 'ok' for r in selected),
                'udp_success': sum(r.get('udp_status') == 'ok' for r in selected)}
        for metric in METRICS:
            valid = [r[metric] for r in selected if r['environment_valid'] and
                     isinstance(r.get(metric), (int, float)) and math.isfinite(r[metric])]
            item[metric + '_n'] = len(valid)
            item[metric + '_mean'] = statistics.mean(valid) if valid else None
            item[metric + '_sd'] = statistics.stdev(valid) if len(valid) >= 2 else None
        summaries.append(item)
    normal = summaries[0]
    for item in summaries:
        for metric in METRICS:
            mean = item[metric + '_mean']; baseline = normal[metric + '_mean']
            item[metric + '_delta_from_normal'] = mean - baseline if mean is not None and baseline is not None else None
    save_json('condition_summary.json', summaries)
    output('condition_summary.csv', csv_text(summaries, list(summaries[0])))


def run_protocol(label, protocol):
    global current_process
    bitrate = '5M' if protocol == 'tcp' else '2M'
    args = ['/usr/bin/iperf3', '-4', '-c', HOST, '-p', '5201', '-P', '1',
            '-t', '3', '-b', bitrate, '-J', '--connect-timeout', '2000']
    if protocol == 'udp':
        args.append('-u')
    prefix = f'raw/{label}_{protocol}'
    record = {'label': label, 'protocol': protocol, 'timestamp': stamp(), 'command': args,
              'target_bitrate_mbps': 5 if protocol == 'tcp' else 2, 'duration_requested_s': 3,
              'exit_code': None, 'status': 'error', 'error': None, 'details': {}, 'raw_json': prefix + '.json'}
    env = {key: value for key, value in os.environ.items() if not key.startswith('NETDOCTOR_')}
    raw, stderr = '', ''
    started = time.monotonic()
    try:
        current_process = subprocess.Popen(args, cwd=PROJECT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=env, user=USER.pw_uid, group=USER.pw_gid,
            extra_groups=os.getgrouplist(USER.pw_name, USER.pw_gid), start_new_session=True)
        try:
            raw, stderr = current_process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(current_process.pid, signal.SIGKILL)
            raw, stderr = current_process.communicate()
            record['error'] = 'TimeoutExpired after 15s'
        record['exit_code'] = current_process.returncode
    except OSError as exc:
        record['error'] = type(exc).__name__
    finally:
        if current_process and current_process.poll() is None:
            os.killpg(current_process.pid, signal.SIGKILL)
            current_process.communicate()
        current_process = None
        record['elapsed_s'] = time.monotonic() - started
        output(prefix + '.json', raw)
        output(prefix + '.stderr.txt', stderr)
    try:
        data = json.loads(raw)
        record['raw_json_valid'] = True
        record['iperf_version'] = data.get('start', {}).get('version')
        if data.get('error'):
            record['error'] = record['error'] or str(data['error'])
        if record['exit_code'] != 0 or record['error']:
            raise ValueError(record['error'] or f'iperf3 exited with code {record["exit_code"]}')
        detail = parse_iperf3_tcp_result(raw) if protocol == 'tcp' else parse_iperf3_udp_result(raw)
        # Preserve full original precision for this standalone dataset; Agent API projection is unchanged.
        for role in ('sender', 'receiver'):
            summary = data['end'].get('sum_sent' if role == 'sender' else 'sum_received', {})
            bits = summary.get('bits_per_second')
            detail[role + '_mbps'] = bits / 1_000_000 if bits is not None else None
        record['details'] = detail
        needed = ['receiver_mbps', 'retransmissions'] if protocol == 'tcp' else ['receiver_mbps', 'jitter_ms', 'loss_pct']
        missing = [key for key in needed if detail.get(key) is None]
        record['status'] = 'partial' if missing else 'ok'
        record['error'] = ('missing: ' + ', '.join(missing)) if missing else None
    except (ValueError, TypeError, KeyError) as exc:
        record['error'] = record['error'] or str(exc)
        if not raw:
            record['raw_json_valid'] = False
    save_json(prefix + '.summary.json', record)
    if record['status'] != 'ok':
        event('protocol_error', label=label, protocol=protocol, status=record['status'], error=record['error'])
    print(f'{label} {protocol.upper()}: {record["status"]}; {json.dumps(record["details"])}', flush=True)
    return record


def one_set(label, condition, is_recovery=False):
    guard(condition)
    row = {key: None for key in FIELDS}
    row.update(label=label, condition=condition, timestamp=stamp(), environment_valid=True)
    destination = recovery if is_recovery else rows
    destination.append(row)
    persist_tables()
    qdisc_snapshot(label + ':before')
    for protocol in ('tcp', 'udp'):
        guard(condition)
        result = run_protocol(label, protocol)
        row.update({protocol + '_timestamp': result['timestamp'], protocol + '_exit_code': result['exit_code'],
                    protocol + '_status': result['status'], protocol + '_error': result['error'],
                    protocol + '_raw_json': result['raw_json']})
        for field in ('sender_mbps', 'receiver_mbps', 'sender_duration_s', 'receiver_duration_s'):
            row[protocol + '_' + field] = result['details'].get(field)
        if protocol == 'tcp':
            row['tcp_retransmits'] = result['details'].get('retransmissions')
        else:
            for field in ('jitter_ms', 'lost_packets', 'sender_packets', 'loss_pct'):
                row['udp_' + field] = result['details'].get(field)
            row['udp_total_packets'] = result['details'].get('receiver_packets')
            row['udp_total_packets_source'] = 'end.sum_received.packets'
        persist_tables()
        error = (result['error'] or '').lower()
        if any(word in error for word in ('bitrate limit', 'duration limit', 'server is busy', 'server busy', 'server rejected', 'exceeds')):
            raise RuntimeError('SERVER-B protection or busy refusal; no retries allowed')
        try:
            guard(condition)
        except RuntimeError:
            row['environment_valid'] = False
            persist_tables()
            raise
        time.sleep(1)
    qdisc_snapshot(label + ':after')


def stop_signal(_signum, _frame):
    raise KeyboardInterrupt('experiment interrupted')


def main():
    if os.geteuid() != 0:
        raise SystemExit('explicit sudo is required only for the controlled qdisc changes')
    os.umask(0o077)
    if '--cleanup-only' in sys.argv:
        if owned_netem():
            reset_network()
        return
    if DATA.name != 'tcp_udp_fault_comparison_' + datetime.now().astimezone().date().isoformat():
        raise SystemExit('experiment directory date differs from actual execution day')
    if (DATA / 'config.json').exists():
        raise SystemExit('existing experiment data found; never overwrite or repeat implicitly')
    signal.signal(signal.SIGINT, stop_signal)
    signal.signal(signal.SIGTERM, stop_signal)
    validate_settings(HOST, 5201, 3, 5, 3, 2)
    before = guard('NORMAL')
    baseline = server_snapshot()
    tracked = checked(['git', 'ls-files', '-z'], user=True).split('\0')
    local_hashes = {name: hashlib.sha256((PROJECT / name).read_bytes()).hexdigest()
                    for name in tracked if name and (PROJECT / name).is_file()}
    local_hashes['TIME_SYNC_RECOVERY_C.md'] = hashlib.sha256((PROJECT / 'TIME_SYNC_RECOVERY_C.md').read_bytes()).hexdigest()
    initial_qdisc = qdisc_snapshot('initial')
    if ' noqueue ' not in initial_qdisc['text']:
        raise RuntimeError('baseline qdisc is not noqueue; preserving unknown configuration')
    configuration = {'started_at': stamp(), 'interface': IFACE, 'source': SOURCE, 'host': HOST, 'port': 5201,
        'protocol_order': ['tcp', 'udp'], 'parallel_streams': 1, 'tcp_target_mbps': 5, 'udp_target_mbps': 2,
        'duration_seconds': 3, 'process_timeout_seconds': 15, 'connect_timeout_ms': 2000,
        'cooldown_seconds': 1, 'conditions': dict(CONDITIONS), 'repeats_per_condition': 3,
        'sample_sd_ddof': 1, 'raw_files_private_mode': '0600', 'upload_measurements': False,
        'server_protection_operator_supplied': {'aggregate_mbps': 10, 'averaging_window_s': 1, 'max_duration_s': 10},
        'server_management_verification': 'SSH host key unavailable; strict verification retained; TCP listener and test responses used',
        'before': before, 'server_before': baseline, 'local_before_hashes': local_hashes}
    save_json('config.json', configuration)
    # Independent transient timer is a backstop for SIGKILL, loss of terminal, or a hung runner.
    checked(['systemd-run', '--unit=' + UNIT, '--on-active=5min', '--timer-property=AccuracySec=1s',
             '/usr/bin/python3', str(Path(__file__).resolve()), '--cleanup-only'])
    completed = False
    try:
        for condition, args in CONDITIONS:
            reset_network()
            qdisc_snapshot(condition + ':after_previous_reset')
            if args:
                guard('NORMAL')
                print('APPLY', condition, IFACE, ' '.join(args), flush=True)
                checked(['tc', 'qdisc', 'replace', 'dev', IFACE, 'root', 'handle', HANDLE, 'netem', *args])
            applied = qdisc_snapshot(condition + ':applied')
            guard(condition)
            print('QDISC', applied['text'].strip(), flush=True)
            for index in range(1, 4):
                one_set(f'{condition}-{index:02d}', condition)
            qdisc_snapshot(condition + ':before_reset')
            reset_network()
            qdisc_snapshot(condition + ':after_reset')
        completed = True
    except BaseException as exc:
        event('experiment_aborted', error_type=type(exc).__name__, error=str(exc))
        print('EXPERIMENT ABORTED:', type(exc).__name__, str(exc), flush=True)
    finally:
        try:
            reset_network()
            qdisc_snapshot('final_reset')
            checked(['systemctl', 'stop', UNIT + '.timer'])
        except BaseException as exc:
            event('cleanup_error', error_type=type(exc).__name__, error=str(exc))
            raise
    if completed:
        one_set('RECOVERY-01', 'RECOVERY', is_recovery=True)
    persist_tables()
    after = state()
    server_after = server_snapshot()
    unchanged = {name: hashlib.sha256((PROJECT / name).read_bytes()).hexdigest() == digest
                 for name, digest in local_hashes.items()}
    with socket.create_connection((HOST, 5201), timeout=5):
        port_ok = True
    with urllib.request.urlopen('http://192.168.0.201:8000/health', timeout=5) as response:
        health = response.status
    final = {'finished_at': stamp(), 'completed_main_sets': completed, 'main_set_count': len(rows),
        'main_tcp_ok': sum(r.get('tcp_status') == 'ok' for r in rows),
        'main_udp_ok': sum(r.get('udp_status') == 'ok' for r in rows),
        'recovery_sets': len(recovery), 'after': after, 'qdisc': checked(['tc', 'qdisc', 'show', 'dev', IFACE]),
        'server_after': server_after, 'server_rows_21_to_42_unchanged': baseline['ids_21_to_42_hashes'] == server_after['ids_21_to_42_hashes'],
        'local_files_unchanged': unchanged, 'tcp_5201_connected': port_ok, 'backend_health_http': health,
        'retry_count': 0, 'measurement_upload_count': 0,
        'iperf_processes_remaining': command(['pgrep', '-a', '-x', 'iperf3']).stdout.strip(),
        'safety_timer_active': command(['systemctl', 'is-active', UNIT + '.timer']).stdout.strip()}
    save_json('final_checks.json', final)
    print('FINAL_JSON=' + json.dumps(final, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
