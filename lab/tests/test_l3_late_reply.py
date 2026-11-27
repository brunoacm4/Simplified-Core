"""L3: a PCF reply that reaches the SMF after its transaction is gone (revisao-codigo item 23).

Oracle: the separate SMF logs the late reply and carries on, so every arm must do the same: still running, started
once, no fatal line. The test also checks that the fault really happened (packets delayed, a reply dropped), so that it
cannot pass by not injecting anything. origem is not run: there the PCF answers through the SCP, so this delay would not
reproduce the same case.
"""
import pytest

import lab

pytestmark = pytest.mark.l3

ARMS = {
    'sem-scp': ('sem-scp', '10.100.1.4', 'smf'),
    'box': ('box', '10.100.1.5', 'amf'),
    'box-t1': ('box', '10.100.1.5', 'amf'),
    'box-sem-nrf': ('box-sem-nrf', '10.100.1.5', 'amf'),
}


def late_reply(name):
    arm, smf_sbi, service = ARMS[name]
    out = lab.OUT / 'resposta-tardia' / name
    extra = {'BRACO': 'ref'} if name == 'box-t1' else {}
    lab.sh(['bash', 'tests/scenarios/late-reply.sh', str(out), smf_sbi, service], arm, **extra)
    return dict(l.split('=', 1) for l in (out / 'result').read_text().split() if '=' in l)


@pytest.fixture(scope='module')
def runs(docker):
    lab.down()
    return {name: late_reply(name) for name in ARMS}


@pytest.mark.parametrize('name', ARMS)
def test_the_fault_happened(runs, name):
    r = runs[name]
    assert int(r['delayed_packets'] or 0) > 0, f'no PCF packet was delayed: {r}'
    assert int(r['dropped_late_replies']) > 0, f'no late reply reached the SMF: {r}'


@pytest.mark.parametrize('name', ARMS)
def test_the_smf_survives(runs, name):
    r = runs[name]
    assert (r['state'], r['starts'], r['fatal_lines']) == ('running', '1', '0'), r
