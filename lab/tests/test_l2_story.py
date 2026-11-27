"""L2: the three-device factory's whole story (scripts/historia-fabrica.sh), about 21 min per arm.

Phases: core start, three devices switch on, 7 min of normal traffic, incidents (coverage loss until implicit
deregistration, a switch-off), and return. T3512 is 60 s.

Arms: origem, baseline, the box with T2, and the box with T2 and no NRF (notes/adr/0007). The story's T3512 config brings an amf.yaml with SCP, which would replace
sem-scp's, so the separate-NF arm is baseline: our patches with the SCP.

Oracle (notes/adr/0005): NGAP per phase is what origem sends. PFCP per phase is what the separate NFs with the same code
send; baseline differs from origem only where a patch removes messages on purpose (INTENDED).
"""
import pytest

import lab

pytestmark = [pytest.mark.l2, pytest.mark.slow]

ARMS = ['origem', 'baseline', 'box-t3512', 'box-t3512-sem-nrf']
BOX_ARMS = ['box-t3512', 'box-t3512-sem-nrf']
PHASES = ['ligar', 'normal', 'incidentes', 'regresso']

# Differences from origem on purpose, from the functional runs of 2026-11-03 (notes/experiencias/2026-11-03-box-funcional):
# patch 0005 leaves out the PFCP that deactivated a session already inactive, after each periodic registration.
INTENDED = {('normal', 'PFCP'): 'patch 0005'}


@pytest.fixture(scope='module')
def runs(docker):
    lab.down()
    return {arm: lab.story(arm) for arm in ARMS}


# Containers that end the story stopped on purpose (variantes/fabrica3/compose.yml): the baseline's 'ue' is created and
# never started, and the actuator switches off ("deregister switch-off" ends nr-ue) and has no restart policy.
ON_PURPOSE = {'ue': 'created', 'atuador': 'exited'}


@pytest.mark.parametrize('arm', ARMS)
def test_every_container_stays_up(runs, arm):
    wrong = {s: st for s, st in runs[arm]['states'].items() if st != ON_PURPOSE.get(s, 'running')}
    assert not wrong, f'unexpected state at the end: {wrong}'


@pytest.mark.parametrize('arm', ARMS)
def test_no_fatal_lines(runs, arm):
    assert not runs[arm]['bad'], f'in the logs of {lab.OUT}: {runs[arm]["bad"]}'


@pytest.mark.parametrize('arm', ARMS[1:])
@pytest.mark.parametrize('phase', PHASES)
def test_ngap_is_what_origem_sends(runs, arm, phase):
    assert runs[arm]['phases'][phase]['NGAP'] == runs['origem']['phases'][phase]['NGAP']


@pytest.mark.parametrize('arm', BOX_ARMS)
@pytest.mark.parametrize('phase', PHASES)
def test_box_pfcp_is_what_separate_nfs_send(runs, phase, arm):
    assert runs[arm]['phases'][phase]['PFCP'] == runs['baseline']['phases'][phase]['PFCP']


@pytest.mark.parametrize('phase', PHASES)
def test_pfcp_differs_from_origem_only_on_purpose(runs, phase):
    ours, origem = runs['baseline']['phases'][phase]['PFCP'], runs['origem']['phases'][phase]['PFCP']
    if (phase, 'PFCP') in INTENDED:
        assert ours < origem, f'{INTENDED[(phase, "PFCP")]} should remove PFCP here: ours {ours}, origem {origem}'
    else:
        assert ours == origem


@pytest.mark.parametrize('arm', BOX_ARMS)
def test_box_leaves_no_local_stream_unanswered(runs, arm):
    assert runs[arm]['streams'] == 0, 'the box logged no count, or a count above 0 (revisao-codigo item 26)'
