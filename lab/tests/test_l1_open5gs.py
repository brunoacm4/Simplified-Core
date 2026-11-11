"""L1: Open5GS's own tests (meson test) on two builds of the fork (notes/adr/0005, 0006; tests/scenarios/l1.sh).

- default: separate NFs, the test configs as shipped.
- box: -Dbox=true, so the 5GC suites start the AMF+SMF box with T2 and no SCP, as the product runs.

Oracle: every suite passes, except the known failures below, which must fail with their signature and nothing else. A
known failure that starts passing fails its test too, so that a fix, ours or upstream, is noticed and the list updated.
"""
import re

import pytest

import lab

pytestmark = [pytest.mark.l1, pytest.mark.slow]

SUITES = ['core', 'crypt', 'sctp', 'unit', 'registration', 'vonr', 'slice', 'attach', 'volte', 'csfb', '310014',
          'handover', 'non3gpp', 'transfer', 'transfer-error']
BUILDS = ['default', 'box']

# Known failures: build -> suite -> (the one assertion that fails, why). notes/core/revisao-codigo.md items 27 and 28.
KNOWN = {
    'default': {},
    'box': {
        'transfer': ('Line 541: expected <29>, but saw <4>',
                     'item 28: the second AMF finds no SMF, because the box registers only its AMF (ADR 0002)'),
        'transfer-error': ('Line 553: expected <29>, but saw <4>',
                           'item 28: the second AMF finds no SMF, because the box registers only its AMF (ADR 0002)'),
        'registration': ('Line 1822: expected <41>, but saw <4>',
                         "item 27: the upstream issue-4174 race in guti-test, which T2's speed always loses"),
    },
}

ASSERTION = re.compile(r'Line \d+: expected <[^>]*>, but saw <[^>]*>')


@pytest.fixture(scope='module')
def runs(docker):
    out = lab.OUT / 'l1'
    lab.sh(['bash', 'tests/scenarios/l1.sh', str(out)])
    result = {}
    for b in BUILDS:
        suites = {}
        for line in (out / b / 'results').read_text().splitlines():
            suite, rc, left = line.split()
            text = (out / b / f'{suite}.txt').read_text(errors='replace')
            suites[suite] = {'rc': int(rc), 'left': int(left), 'assertions': sorted(set(ASSERTION.findall(text)))}
        result[b] = {'suites': suites, 'configs': out / b / 'configs'}
    return result


@pytest.mark.parametrize('build', BUILDS)
def test_every_suite_ran(runs, build):
    assert sorted(runs[build]['suites']) == sorted(SUITES)


@pytest.mark.parametrize('suite', SUITES)
@pytest.mark.parametrize('build', BUILDS)
def test_suite_ends_as_expected(runs, build, suite):
    r = runs[build]['suites'][suite]
    if suite in KNOWN[build]:
        signature, why = KNOWN[build][suite]
        assert r['rc'] != 0, f'known failure no longer happens ({why}): update KNOWN'
        assert r['assertions'] == [signature], f'expected only "{signature}" ({why}), got {r["assertions"]}'
    else:
        assert r['rc'] == 0, f'failed: {r["assertions"] or "no assertion line, see the suite log"}'


def test_box_configs_run_the_product(runs):
    """The box build's 5GC configs have no SCP client and turn T2 on; the default build's are as shipped."""
    for name in ['sample', 'vonr', 'slice', 'transfer', 'transfer-error-case', '310014']:
        box = (runs['box']['configs'] / f'{name}.yaml').read_text()
        live = [l for l in box.splitlines() if not l.lstrip().startswith('#')]
        assert not [l for l in live if '127.0.0.200:7777' in l], f'{name}: SCP client left'
        assert '    no_scp: true' in live and 'box:' in live and '  sbi_in_process: true' in live, name
        default = (runs['default']['configs'] / f'{name}.yaml').read_text()
        assert '\nbox:' not in default, f'{name}: the default build got the box section'
