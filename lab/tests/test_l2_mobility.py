"""L2: mobility, on the three arms.

- handover: 10 Xn and 10 N2 handovers with PacketRusher (scripts/medir-handover.sh).
- dois-gnb: paging over two gNBs, a cell change while idle and while connected (scripts/testar-dois-gnb.sh).

Oracle (notes/adr/0005): every kind of event happens as often as in origem, with the same NGAP and PFCP. No patch
changes these counts on purpose. Invariants: the process that runs the SMF started once, and no fatal line.
"""
import pytest

import lab

pytestmark = [pytest.mark.l2, pytest.mark.slow]

KINDS = ['handover', 'dois-gnb']


@pytest.fixture(scope='module')
def runs(docker):
    lab.down()
    lab.ensure_subscribers(1)
    lab.down()
    return {(k, arm): lab.mobility(arm, k) for k in KINDS for arm in lab.ARMS}


@pytest.mark.parametrize('arm', lab.ARMS)
@pytest.mark.parametrize('kind', KINDS)
def test_the_core_survives(runs, kind, arm):
    r = runs[(kind, arm)]
    assert r['smf_starts'] == 1, f"the SMF's process started {r['smf_starts']} times"
    assert not r['bad'], r['bad']


@pytest.mark.parametrize('arm', ['sem-scp', 'box'])
@pytest.mark.parametrize('kind', KINDS)
def test_events_and_messages_are_what_origem_has(runs, kind, arm):
    """[events, NGAP, PFCP] per kind of event. SBI is left out: the box keeps its AMF-SMF requests inside."""
    ours = {k: (v[0], v[1], v[3]) for k, v in runs[(kind, arm)]['events'].items()}
    origem = {k: (v[0], v[1], v[3]) for k, v in runs[(kind, 'origem')]['events'].items()}
    assert origem, 'origem produced no events'
    assert ours == origem
