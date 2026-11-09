"""L0: the patch files in lab/patches reproduce the forks, one patch per commit, and the forks are committed."""
import pytest

from conftest import LAB, OPEN5GS, UERANSIM, run

pytestmark = pytest.mark.l0

FORKS = {
    'open5gs': (OPEN5GS, 'v2.8.0', LAB / 'patches' / 'open5gs'),
    'UERANSIM': (UERANSIM, 'v3.3.0', LAB / 'patches' / 'ueransim'),
}


def diff_of(data):
    """The diff part of a patch file or of `git show`: what follows the header."""
    return data[data.find(b'diff --git '):]


@pytest.mark.parametrize('fork', FORKS)
def test_each_patch_is_its_commit(fork):
    repo, tag, folder = FORKS[fork]
    commits = run(['git', 'rev-list', '--reverse', f'{tag}..HEAD'], cwd=repo).decode().split()
    patches = sorted(folder.glob('*.patch'))
    assert len(patches) == len(commits), (
        f'{len(commits)} commits on {tag} and {len(patches)} patch files: write the missing patch '
        f'(header, then git show --format= --binary <commit>)')
    wrong = [p.name for c, p in zip(commits, patches)
             if diff_of(p.read_bytes()) != diff_of(run(['git', 'show', '--format=', '--binary', c], cwd=repo))]
    assert not wrong, f'these patches differ from their commit: {wrong}'


@pytest.mark.parametrize('fork', FORKS)
def test_fork_has_no_uncommitted_changes(fork):
    """Images are built from the working tree, so uncommitted code ends up in measurements (revisao-codigo item 20)."""
    repo = FORKS[fork][0]
    changed = run(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=repo).decode().split('\n')
    changed = [l for l in changed if l]
    assert not changed, f'uncommitted in {fork}: {changed}'
