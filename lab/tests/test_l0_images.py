"""L0: the box image says which commit of the fork it was built from (revisao-codigo item 20)."""
import json

import pytest

from conftest import OPEN5GS, run

pytestmark = pytest.mark.l0

IMAGE = 'core-simplified/open5gs:box'


def test_box_image_is_built_from_the_current_fork(docker):
    want = run(['git', 'describe', '--tags', '--always', '--dirty'], cwd=OPEN5GS).decode().strip()
    labels = json.loads(run(['docker', 'image', 'inspect', '--format', '{{json .Config.Labels}}', IMAGE])) or {}
    got = labels.get('org.opencontainers.image.revision', 'no label')
    assert got == want, (
        f'{IMAGE} was built from {got}, and the fork is at {want}. Rebuild it from lab/ with '
        f'OPEN5GS_COMMIT=$(git -C ../open5gs describe --tags --always --dirty) docker compose build')
