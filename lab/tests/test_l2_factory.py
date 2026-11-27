"""L2: the factory scenario, short (S2): devices that sleep and wake up to send every 30 s, on the three arms.

Oracle (notes/adr/0005): each wake-up and each sleep must cost the gNB and the UPF the same messages as in Open5GS as
shipped, that is the same NGAP and PFCP per procedure. Invariants: every container still up, no fatal line, no T2
stream left unanswered, and procedures actually happened.
"""
import pytest

import lab

pytestmark = [pytest.mark.l2, pytest.mark.slow]

N_UES = 10
DURATION = 90


@pytest.fixture(scope='module')
def runs(docker):
    lab.down()
    lab.ensure_subscribers(N_UES)
    lab.down()
    return {arm: lab.factory(arm, N_UES, DURATION) for arm in lab.ARMS}


def per_procedure(run, kind):
    f = run['factory']
    return f['mensagens'][kind] / f['procedimentos']['total']


@pytest.mark.parametrize('arm', lab.ARMS)
def test_devices_wake_up_and_sleep(runs, arm):
    p = runs[arm]['factory']['procedimentos']
    assert p['service_request'] > 0 and p['libertacao'] > 0, p


@pytest.mark.parametrize('arm', lab.ARMS)
def test_every_container_stays_up(runs, arm):
    down = {s: st for s, st in runs[arm]['states'].items() if st != 'running'}
    assert not down, f'not running at the end: {down}'


@pytest.mark.parametrize('arm', lab.ARMS)
def test_no_fatal_lines(runs, arm):
    assert not runs[arm]['bad'], f'in the logs of {lab.OUT}: {runs[arm]["bad"]}'


@pytest.mark.parametrize('arm', lab.ARMS[1:])
@pytest.mark.parametrize('kind', ['ngap', 'pfcp'])
def test_messages_per_procedure_are_what_origem_sends(runs, arm, kind):
    # A procedure cut by the window's edges can shift the ratio slightly, so 0.02 of slack
    assert abs(per_procedure(runs[arm], kind) - per_procedure(runs['origem'], kind)) < 0.02, (
        f'{kind} per procedure: {arm} {per_procedure(runs[arm], kind):.3f}, '
        f'origem {per_procedure(runs["origem"], kind):.3f}')


@pytest.mark.parametrize('arm', lab.BOX_ARMS)
def test_box_leaves_no_local_stream_unanswered(runs, arm):
    assert runs[arm]['streams'] == 0, 'the box logged no count, or a count above 0 (revisao-codigo item 26)'
