"""L3: faults in the NFs around the box, and on N4 (tests/scenarios/faults.sh).

Oracle (notes/adr/0005): the box must end where the separate NFs with the same code end (sem-scp): the same number of
sessions. Invariants on every arm: the process that runs the SMF is still up and started once, every other container
that was not stopped on purpose is up, and no fatal line. origem runs too, with its SCP, for the invariants only.
"""
import re
from datetime import datetime

import pytest

import lab

pytestmark = [pytest.mark.l3, pytest.mark.slow]

N_UES = 3
FAULTS = ['pause-udm', 'pause-pcf', 'loss-n4', 'restart-pcf', 'nrf-down']
# nrf-down stops the NRF, which the arms without it do not have (notes/adr/0007)
CASES = [(f, arm) for f in FAULTS for arm in lab.ARMS if not (f == 'nrf-down' and arm.endswith('sem-nrf'))]


def registration_wait(ue_log):
    """Seconds from the UE's first log line to its first successful registration."""
    ts = lambda l: datetime.strptime(re.match(r'\[(.*?)\]', l).group(1), '%Y-%m-%d %H:%M:%S.%f')
    lines = [l for l in ue_log.read_text().splitlines() if l.startswith('[')]
    done = [ts(l) for l in lines if 'Initial Registration is successful' in l]
    return (min(done) - ts(lines[0])).total_seconds() if done else -1


# What each fault leaves in the logs when it really happened, so that no test passes because nothing was injected
EVIDENCE = {
    'pause-udm': lambda out: registration_wait(out / 'ue.txt') >= 5,
    'pause-pcf': lambda out: any('Cannot receive SBI message' in f.read_text(errors='replace') for f in out.glob('*.log')),
    'loss-n4': lambda out: int((re.search(r'dropped (\d+)', (out / 'tc.txt').read_text()) or [0, 0])[1]) > 0,
    'restart-pcf': lambda out: (out / 'pcf.log').read_text().count('initialize...done') == 2,
    'nrf-down': lambda out: 'NRF terminate...done' in (out / 'nrf.log').read_text(),
}


@pytest.fixture(scope='module')
def runs(docker):
    lab.down()
    lab.ensure_subscribers(N_UES)
    lab.down()
    return {(f, arm): lab.fault(arm, f, N_UES) for f, arm in CASES}


@pytest.mark.parametrize('fault,arm', CASES)
def test_the_fault_happened(runs, fault, arm):
    assert EVIDENCE[fault](runs[(fault, arm)]['out']), f'no sign of {fault} in {runs[(fault, arm)]["out"]}'


@pytest.mark.parametrize('fault,arm', CASES)
def test_the_core_survives(runs, fault, arm):
    r = runs[(fault, arm)]
    assert r['smf_starts'] == '1' and not r['not_running'].strip(), r
    assert not r['bad'], r['bad']


@pytest.mark.parametrize('fault,arm', [c for c in CASES if c[1] in lab.BOX_ARMS])
def test_the_box_ends_where_separate_nfs_end(runs, fault, arm):
    box, sep = runs[(fault, arm)], runs[(fault, 'sem-scp')]
    assert box['sessions'] == sep['sessions'], f"sessions: {arm} {box['sessions']}, sem-scp {sep['sessions']}"


@pytest.mark.parametrize('fault,arm', [c for c in CASES if c[1] != 'origem'])
def test_every_session_is_set_up(runs, fault, arm):
    r = runs[(fault, arm)]
    assert int(r['sessions']) >= int(r['expected_sessions']), r
