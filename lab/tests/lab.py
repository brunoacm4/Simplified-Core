"""Running the lab for L2 and L3 tests: arms, scenarios and what to read afterwards (notes/adr/0005)."""
import json
import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

from conftest import LAB

OUT = LAB / 'tests' / 'out' / datetime.now().strftime('%Y-%m-%d-%H%M%S')

# The arms of every box measurement: Open5GS as shipped, separate NFs with our patches, and the product: the box with
# T2, in a core with no NRF (notes/adr/0007, 0008). Since 2026-11-27 the box with the NRF is no longer tested (Bruno);
# its config, BRACO=t2, stays to reproduce the earlier numbers. Since 2026-12-05 the product also has the second box,
# UDM+AUSF+UDR (notes/adr/0009).
ARMS = ['origem', 'sem-scp', 'box']
BOX_ARMS = [a for a in ARMS if a.startswith('box')]

NO_NRF = 'variantes/sem-nrf/compose.yml'
PRODUCT = f'{NO_NRF}:variantes/subscriber-security/compose.yml'

# How each arm is built. The factory story brings an amf.yaml with SCP, which would replace sem-scp's, so there the
# separate-NF arm is baseline (with SCP and our patches), and the box uses its T3512 = 60 s config. box-t1 is the box
# with technique T1 and the NRF, as it was, for the late-reply test only.
VARIANTS = {
    'origem': {'VARIANTE': 'origem'},
    'sem-scp': {'VARIANTE': 'sem-scp'},
    'box': {'VARIANTE': 'acesso-sessao', 'BRACO': 't2-sem-nrf', 'VARIANTE_EXTRA': PRODUCT},
    'baseline': {'VARIANTE': 'baseline'},
    'box-t3512': {'VARIANTE': 'acesso-sessao', 'BRACO': 't3512-60s-t2-sem-nrf', 'VARIANTE_EXTRA': PRODUCT},
    'box-t1': {'VARIANTE': 'acesso-sessao', 'BRACO': 'ref'},
}


# BOX_NO_UDM_REGISTRATION=1 runs the product's arms with box.no_udm_registration (notes/adr/0010): the AMF+SMF box
# neither registers with the UDM nor subscribes to its data changes.
if os.environ.get('BOX_NO_UDM_REGISTRATION') == '1':
    for _arm in ('box', 'box-t3512'):
        VARIANTS[_arm]['BRACO'] += '-no-udm-registration'


def has_nrf(arm):
    return NO_NRF not in VARIANTS[arm].get('VARIANTE_EXTRA', '').split(':')

# Lines that must never appear in a core log
BAD_LINES = re.compile(r'FATAL|should not be reached|ogs_queue_push\(\) failed|Assertion')


def compose_file(arm):
    v = VARIANTS[arm]['VARIANTE']
    if v == 'baseline':
        return 'docker-compose.yml'
    extra = VARIANTS[arm].get('VARIANTE_EXTRA')
    return f'docker-compose.yml:variantes/{v}/compose.yml' + (f':{extra}' if extra else '')


def env(arm, **extra):
    e = dict(os.environ, **VARIANTS[arm], COMPOSE_FILE=compose_file(arm))
    e.update({k: str(v) for k, v in extra.items()})
    return e


def sh(args, arm=None, check=True, **extra):
    """Runs a command from lab/, with the arm's compose files. Returns stdout as text."""
    r = subprocess.run(args, cwd=LAB, env=env(arm, **extra) if arm else None, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} exited {r.returncode}: {r.stderr[-2000:]}")
    return r.stdout


def down():
    subprocess.run(['docker', 'compose', 'down', '--remove-orphans'], cwd=LAB, capture_output=True,
                   env=dict(os.environ, COMPOSE_FILE='docker-compose.yml'))


def ensure_subscribers(n):
    """The scenarios need n subscribers with consecutive IMSIs in the lab's MongoDB volume."""
    base = dict(os.environ, COMPOSE_FILE='docker-compose.yml')
    subprocess.run(['docker', 'compose', 'up', '-d', 'mongodb'], cwd=LAB, env=base, check=True, capture_output=True)
    # MongoDB refuses connections for a few seconds after it starts
    for _ in range(30):
        ping = subprocess.run(['docker', 'compose', 'exec', '-T', 'mongodb', 'mongosh', '--quiet', '--eval',
                               'db.runCommand({ping: 1}).ok'], cwd=LAB, env=base, capture_output=True, text=True)
        if ping.stdout.strip().endswith('1'):
            break
        time.sleep(1)
    subprocess.run(['sh', 'scripts/add-subscribers.sh', str(n)], cwd=LAB, env=base, check=True, capture_output=True)


def states(arm):
    """Service name -> state, for every container of the arm."""
    out = sh(['docker', 'compose', 'ps', '-a', '--format', '{{.Service}} {{.State}}'], arm)
    return dict(l.split(' ', 1) for l in out.splitlines() if l)


def logs(arm, service):
    return re.sub(r'\x1b\[[0-9;]*m', '', sh(['docker', 'compose', 'logs', '--no-log-prefix', service], arm, check=False))


def bad_lines(folder):
    """{log file: [bad lines]} over a folder of saved logs."""
    found = {}
    for f in sorted(Path(folder).glob('*.log')):
        hits = [l.strip()[:160] for l in f.read_text(errors='replace').splitlines() if BAD_LINES.search(l)]
        if hits:
            found[f.name] = hits[:5]
    return found


def unanswered_local_streams(arm):
    """Stops the box and reads how many T2 local streams were never answered (patch 0017). None if not logged."""
    sh(['docker', 'compose', 'stop', 'amf'], arm)
    m = re.findall(r'Local streams never answered: (\d+)', logs(arm, 'amf'))
    return int(m[-1]) if m else None


def pfcp_messages(pcap):
    """PFCP messages in a capture, without heartbeats."""
    out = subprocess.run(['docker', 'run', '--rm', '-v', f'{pcap.parent}:/cap', '-w', '/cap', 'core-simplified/tshark:jammy',
                          'tshark', '-r', pcap.name, '-Y', 'pfcp && !(pfcp.msg_type == 1 || pfcp.msg_type == 2)',
                          '-T', 'fields', '-e', 'pfcp.msg_type'], capture_output=True, text=True, check=True).stdout
    return len([l for l in out.splitlines() if l])


def factory(arm, n_ues, duration):
    """Scenario S2, short: n devices register, sleep, and send every 30 s for duration seconds
    (scripts/cenario-fabrica.sh, with the gNB's inactivity timer). Leaves the lab down."""
    out = OUT / 'fabrica' / arm
    out.mkdir(parents=True, exist_ok=True)
    sh(['sh', 'scripts/cenario-fabrica.sh', str(out), arm], arm, N_UES=n_ues, PERIODO=30, DURACAO=duration)
    result = {'states': states(arm), 'streams': None}
    if arm.startswith('box'):
        result['streams'] = unanswered_local_streams(arm)
    down()
    sh(['python3', 'scripts/analisar-fabrica.py', str(out / f'{arm}.pcapng')], check=True)
    result['factory'] = json.loads((out / f'{arm}.fabrica.json').read_text())
    result['bad'] = bad_lines(out / f'{arm}-logs')
    return result


def fault(arm, name, n_ues):
    """One L3 fault (tests/scenarios/faults.sh). Leaves the lab down. Returns the scenario's result as a dict."""
    out = OUT / 'falhas' / name / arm
    service = 'amf' if arm.startswith('box') else 'smf'
    sh(['bash', 'tests/scenarios/faults.sh', str(out), name, service], arm, N_UES=n_ues)
    result = dict(l.split('=', 1) for l in (out / 'result').read_text().splitlines() if '=' in l)
    result['bad'] = bad_lines(out)
    result['out'] = out
    return result


def story(arm):
    """The three-device factory's whole story, about 21 min (scripts/historia-fabrica.sh). Leaves the lab down.
    Returns NGAP, SBI and PFCP per phase, summed over devices, as scripts/analisar-historia.py splits them."""
    out = OUT / 'historia'
    out.mkdir(parents=True, exist_ok=True)
    sh(['sh', 'scripts/historia-fabrica.sh', str(out), arm], arm, MANTER_LAB=1)
    result = {'states': states(arm), 'streams': None}
    if arm.startswith('box'):
        result['streams'] = unanswered_local_streams(arm)
    down()
    sh(['python3', 'scripts/analisar-historia.py', str(out / f'{arm}.pcapng')], check=True)
    phases = {}
    for phase, v in json.loads((out / f'{arm}.historia.json').read_text())['fases'].items():
        phases[phase] = {k: sum(c.get(k, 0) for g, c in v['por'].items() if g != 'fundo') for k in ('NGAP', 'SBI', 'PFCP')}
    result['phases'] = phases
    result['bad'] = bad_lines(out / f'{arm}-logs')
    return result


def event_table(text):
    """{event kind: [events, NGAP, SBI, PFCP]} from scripts/analisar-grupo1.py's table, numbering removed."""
    kinds = {}
    for line in text.splitlines():
        m = re.match(r'^(\S+)\s+[\d.]+\s+(\d+)\s+(\d+)\s+(\d+)\s*$', line)
        if not m:
            continue
        kind = re.sub(r'-10\.100\.\d+\.\d+$', '', re.sub(r'-\d+-\d+$', '', m.group(1)))
        k = kinds.setdefault(kind, [0, 0, 0, 0])
        k[0] += 1
        for i in range(3):
            k[i + 1] += int(m.group(i + 2))
    return kinds


def mobility(arm, kind):
    """Handover with PacketRusher (kind handover, 10 Xn and 10 N2) or two gNBs (kind dois-gnb). Leaves the lab down."""
    out = OUT / kind / arm
    out.mkdir(parents=True, exist_ok=True)
    script = {'handover': 'scripts/medir-handover.sh', 'dois-gnb': 'scripts/testar-dois-gnb.sh'}[kind]
    sh(['bash', script, str(out)], arm, N=10)
    text = sh(['python3', 'scripts/analisar-grupo1.py', str(out / f'{kind}.pcapng')], check=True)
    (out / f'{kind}.txt').write_text(text)
    logs_dir = out / f'{kind}-logs'
    service = 'amf' if arm.startswith('box') else 'smf'
    starts = len(re.findall(r'initialize\.\.\.done', (logs_dir / f'{service}.log').read_text(errors='replace')))
    return {'events': event_table(text), 'bad': bad_lines(logs_dir), 'smf_starts': starts}


def registration(arm, n_ues):
    """Scenario S1: the core starts, n UEs register and open a session (scripts/capturar-registo.sh). Leaves the lab
    down. Returns what the tests read."""
    out = OUT / 'registo' / arm
    out.mkdir(parents=True, exist_ok=True)
    sh(['sh', 'scripts/capturar-registo.sh', str(out), arm], arm, N_UES=n_ues)
    result = {'states': states(arm), 'streams': None}
    if arm.startswith('box'):
        result['streams'] = unanswered_local_streams(arm)
    down()
    sh(['python3', 'scripts/analisar.py', str(out / f'{arm}.pcapng')], check=True)
    result['metrics'] = json.loads((out / f'{arm}.metricas.json').read_text())
    result['bad'] = bad_lines(out / f'{arm}-logs')
    result['pfcp'] = pfcp_messages(out / f'{arm}.pcapng')
    return result
