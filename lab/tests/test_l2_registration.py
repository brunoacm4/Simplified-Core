"""L2: registration and session of a few UEs from a cold core, on the three arms (scenario S1).

Oracle (notes/adr/0005): N2 is the boundary that must not change, so every arm must send the gNB exactly what Open5GS as
shipped sends. PFCP must match too: no patch changes it in this scenario. Invariants: every UE registered with a
session, every container still up, no fatal line, and no T2 stream left unanswered.
"""
import pytest

import lab

pytestmark = pytest.mark.l2

N_UES = 5


@pytest.fixture(scope='module')
def runs(docker):
    lab.down()
    lab.ensure_subscribers(N_UES)
    lab.down()
    results = {arm: lab.registration(arm, N_UES) for arm in lab.ARMS}
    return results


@pytest.mark.parametrize('arm', lab.ARMS)
def test_every_ue_registers_with_a_session(runs, arm):
    ue = runs[arm]['metrics']['ue']
    assert (ue['n_ues_pedidos'], ue['n_ues_registados'], ue['n_ues_com_sessao']) == (N_UES, N_UES, N_UES)


@pytest.mark.parametrize('arm', lab.ARMS)
def test_every_container_stays_up(runs, arm):
    down = {s: st for s, st in runs[arm]['states'].items() if st != 'running'}
    assert not down, f'not running at the end: {down}'


@pytest.mark.parametrize('arm', lab.ARMS)
def test_no_fatal_lines(runs, arm):
    assert not runs[arm]['bad'], f'in the logs of {lab.OUT}: {runs[arm]["bad"]}'


@pytest.mark.parametrize('arm', lab.ARMS[1:])
@pytest.mark.parametrize('phase', ['registo', 'sessao'])
def test_ngap_is_what_origem_sends(runs, arm, phase):
    assert runs[arm]['metrics'][phase]['ngap'] == runs['origem']['metrics'][phase]['ngap']


@pytest.mark.parametrize('arm', lab.ARMS[1:])
def test_pfcp_is_what_origem_sends(runs, arm):
    assert runs[arm]['pfcp'] == runs['origem']['pfcp']


@pytest.mark.parametrize('arm', lab.BOX_ARMS)
def test_box_leaves_no_local_stream_unanswered(runs, arm):
    assert runs[arm]['streams'] == 0, 'the box logged no count, or a count above 0 (revisao-codigo item 26)'
