"""L0: rules from the code review of the box (notes/core/revisao-codigo.md). Each test names its item."""
import re

import pytest
import yaml

from conftest import LAB, OPEN5GS, section, source

pytestmark = pytest.mark.l0


def box_tables():
    """The NF types of each box's table of parts, in order, from src/box/*.c."""
    tables = {}
    for path in sorted((OPEN5GS / 'src' / 'box').glob('*.c')):
        text = path.read_text()
        if re.search(r'box_part_t parts\[\] = \{', text):
            block = section(text, r'box_part_t parts\[\] = \{', r'\n\};')
            tables[path.name] = re.findall(r'\{\s*OpenAPI_nf_type_(\w+),', block)
    return tables


def test_transactions_of_later_parts_name_their_part():
    """Item 17: a transaction is tagged with self's type, which in a box is the first part's. Every transaction of a
    later part must name that part's type, or its responses reach the first part's state machine."""
    tables = box_tables()
    assert tables.get('amf-smf.c') == ['AMF', 'SMF'], tables
    missing = []
    for box, types in tables.items():
        for nf in types[1:]:
            folder = OPEN5GS / 'src' / nf.lower()
            assert folder.is_dir(), f'{box}: no source folder for part {nf}'
            for path in sorted(folder.glob('*.c')):
                lines = path.read_text().split('\n')
                for i, line in enumerate(lines):
                    if re.search(r'=\s*ogs_sbi_xact_add\(', line):
                        after = '\n'.join(lines[i:i + 25])
                        if f'requester_nf_type = OpenAPI_nf_type_{nf}' not in after:
                            missing.append(f'{box}: src/{nf.lower()}/{path.name}:{i + 1}')
    assert not missing, f'transactions of a later part without its requester_nf_type: {missing}'


# Reads of self's instance in the SMF, as of 2026-11-09. In the box self is the AMF, so each new read is a question:
# should it use smf_nf_instance()? (item 16)
SMF_SELF_READS = {'context.c': 1, 'nsmf-build.c': 1, 'nudm-build.c': 2, 'sbi-path.c': 2, 'smf-sm.c': 1}


def test_smf_reads_of_self_are_known():
    found = {}
    for path in sorted((OPEN5GS / 'src' / 'smf').glob('*.c')):
        n = len(re.findall(r'ogs_sbi_self\(\)->nf_instance\b', path.read_text()))
        if n:
            found[path.name] = n
    assert found == SMF_SELF_READS, (
        f'reads of ogs_sbi_self()->nf_instance in src/smf changed: {found}. In the box self is the AMF: check whether '
        f'a new read should use smf_nf_instance(), then update SMF_SELF_READS')


def enum_entries(text, name):
    block = section(text, r'typedef enum \{', rf'\}} {name};')
    return re.findall(r'^\s*([A-Z0-9_]+)\s*(?:=[^,]*)?,', block, re.M)


def test_event_ranges_do_not_overlap():
    """Item 19 and decision 4 of patch 0014: the box tells private events apart by number."""
    amf = enum_entries(source('src/amf/event.h'), 'amf_event_e')
    assert amf[0] == 'AMF_EVENT_BASE' and amf[-1] == 'MAX_NUM_OF_AMF_EVENT'
    amf_top = len(amf) - 1
    smf_base = int(re.search(r'SMF_EVT_BASE = OGS_MAX_NUM_OF_PROTO_EVENT \+ (\d+)', source('src/smf/event.h')).group(1))
    assert amf_top <= smf_base, f'AMF events reach base + {amf_top}, SMF events start at base + {smf_base}'


def test_smf_routes_start_with_nsmf():
    """The box sends a request to the SMF only if its path starts with /nsmf- (src/box/amf-smf.c). Everything else,
    including nnrf-nfm, goes to the AMF. Decision 2 of patch 0015."""
    server = section(source('src/smf/smf-sm.c'), r'case OGS_EVENT_SBI_SERVER:', r'case OGS_EVENT_SBI_CLIENT:')
    # The first switch only picks the API version (nudm_sdm is v2): the routes are in the second
    switches = server.split('switch (service_name_id)')
    assert len(switches) >= 3, 'expected a version switch and a route switch'
    services = set(re.findall(r'case OpenAPI_service_name_(\w+):', switches[2]))
    assert services, 'no SMF server routes found'
    stray = sorted(s for s in services if s != 'nnrf_nfm' and not s.startswith('nsmf_'))
    assert not stray, f'SMF routes the box would hand to the AMF: {stray}'
    callbacks = set()
    for path in (OPEN5GS / 'src' / 'smf').glob('*.c'):
        callbacks |= set(re.findall(r'header\.service\.name =\s*\(char \*\)OGS_SBI_SERVICE_NAME_(\w+);', path.read_text()))
    stray = sorted(c for c in callbacks if not c.startswith('NSMF_'))
    assert not stray, f'SMF callbacks the box would hand to the AMF: {stray}'


# Keys under smf that the box does not use, because the libraries read only amf (item 18). The box warns about the
# first seven at start-up (box_warn_ignored_keys); the SMF's parser calls time and serving unknown keys
IGNORED_SMF_KEYS = {'sbi', 'nrf', 'scp', 'default', 'service_name', 'discovery', 'metrics', 'time', 'serving'}


def test_box_configs_have_no_ignored_smf_keys():
    configs = sorted((LAB / 'variantes' / 'acesso-sessao' / 'config' / 'open5gs').glob('amfsmf-*.yaml'))
    assert configs
    bad = {}
    for c in configs:
        keys = set((yaml.safe_load(c.read_text()).get('smf') or {}).keys()) & IGNORED_SMF_KEYS
        if keys:
            bad[c.name] = sorted(keys)
    assert not bad, f'keys under smf that the box ignores: {bad}'


def test_only_the_box_marks_a_client_in_process():
    """Patch 0016: separate NFs never reach the T2 path, because only the box sets in_process. Since step 5 the setter
    is box_self_client() in src/box/box.c, which only the boxes' executables compile (src/box/meson.build)."""
    setters = []
    for folder in ('src', 'lib'):
        for path in (OPEN5GS / folder).rglob('*.c'):
            if re.search(r'in_process\s*=\s*true', path.read_text(errors='replace')):
                setters.append(str(path.relative_to(OPEN5GS)))
    assert setters == ['src/box/box.c'], f'files that set in_process = true: {setters}'


def registered_services(nf):
    """{service: (version, full version)} that an NF registers in its *_sbi_open() (src/<nf>/sbi-path.c)."""
    text = source(f'src/{nf}/sbi-path.c')
    services = {}
    for m in re.finditer(r'ogs_sbi_nf_service_build_default\(\s*nf_instance,\s*OpenAPI_service_name_(\w+)\);'
                         r'(.*?)(?=ogs_sbi_nf_service_build_default|\Z)', text, re.S):
        versions = re.findall(r'ogs_sbi_nf_service_add_version\(\s*service,\s*(OGS_SBI_API_V\d+),\s*'
                              r'(OGS_SBI_API_V[\d_]+)', m.group(2))
        assert len(versions) == 1, f'src/{nf}/sbi-path.c: {m.group(1)} has {len(versions)} versions'
        services[m.group(1)] = versions[0]
    return services


def test_static_peer_table_is_what_each_nf_registers():
    """ADR 0008: a static peer gets the services and versions of lib/sbi/peers.c's table, which must be what Open5GS's
    own NF of that type registers, or a request finds no client."""
    block = section(source('lib/sbi/peers.c'), r'peer_types\[\] = \{', r'\n\};')
    table = {}
    for chunk in block.split('OpenAPI_nf_type_')[1:]:
        nf = re.match(r'(\w+)', chunk).group(1)
        table[nf] = {s: (v, f) for s, v, f in re.findall(
            r'OpenAPI_service_name_(\w+),\s*(OGS_SBI_API_V\d+),\s*(OGS_SBI_API_V[\d_]+)', chunk)}
    assert set(table) == {'AMF', 'SMF', 'AUSF', 'UDM', 'UDR', 'PCF', 'NSSF', 'BSF'}, sorted(table)
    wrong = {nf: (services, registered_services(nf.lower())) for nf, services in table.items()
             if services != registered_services(nf.lower())}
    assert not wrong, f'table entries that differ from src/<nf>/sbi-path.c (table, NF): {wrong}'


def test_first_part_is_self():
    """Item 24: the first part gets NRF management and whatever has no owner. It must be the NF type that self has,
    in every box."""
    tables = box_tables()
    assert set(tables) == {'amf-smf.c', 'udm-ausf-udr.c'}, tables
    for name, types in tables.items():
        box = source(f'src/box/{name}')
        self_type = re.search(r'ogs_sbi_context_init\(OpenAPI_nf_type_(\w+)\)', box).group(1)
        assert types[0] == self_type, f'{name}: the first part is {types[0]}, self is {self_type}'
