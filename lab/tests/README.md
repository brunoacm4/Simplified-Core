# Lab tests

Tests that end in pass or fail, independent of the measurements (`notes/adr/0005`). Each test sets up and checks on its own.
Expectations come from outside the code under test: Open5GS as shipped, or a rule written down after the code review
(`notes/core/revisao-codigo.md`).

## Layers

| Layer | Where | Status |
|---|---|---|
| L0 static: patches, uncommitted code, review rules, image provenance | `lab/tests/test_l0_*.py` | 12 tests |
| L1 Open5GS's own tests (`meson test`) | The fork | Spike passed 15/15 suites on tag and fork (`notes/experiencias/2026-11-09-testes-open5gs/`). The box is not covered yet |
| L2 functional, on `origem`, `sem-scp` and the box | `lab/tests/test_l2_*.py` | Registration and session of 5 UEs: 16 tests, about 2.5 min |
| L3 faults | `lab/tests/test_l3_*.py`, `lab/tests/scenarios/` | Late PCF reply on `sem-scp`, box T2 and box T1: 6 tests, about 2.5 min |
| L4 resources | Part of L2 and L3 | Unanswered T2 streams at stop; more to come |

## Running

Needs Python 3, pytest and PyYAML on the host (`python3 -m pip install --user pytest`), and Docker for the image
check. L2 and L3 bring the lab up and down, so nothing else may use it meanwhile; their captures and logs go to
`lab/tests/out/<date>/`, which git ignores.

```sh
cd lab
python3 -m pytest tests -m l0             # seconds
python3 -m pytest tests -m 'l2 or l3'     # about 5 min, uses the lab
```

## L2 and L3 tests

| Test | Checks | Origin |
|---|---|---|
| `test_every_ue_registers_with_a_session` | All 5 UEs register and get a session, on each arm | Invariant |
| `test_every_container_stays_up` | No container stopped or restarted by the end | Invariant |
| `test_no_fatal_lines` | No `FATAL`, `should not be reached`, `Assertion` or `ogs_queue_push() failed` in any log | Invariant |
| `test_ngap_is_what_origem_sends` | Registration and session send the gNB exactly what `origem` sends | N2 is the boundary that must not change |
| `test_pfcp_is_what_origem_sends` | Same PFCP messages as `origem` | No patch changes PFCP in this scenario |
| `test_box_leaves_no_local_stream_unanswered` | The box logs 0 unanswered T2 streams when it stops | Item 26 |
| `test_the_fault_happened` | PCF packets were delayed and a late reply reached the SMF, so the test cannot pass by injecting nothing | Item 23 |
| `test_the_smf_survives` | After the late reply, the SMF or the box is still running, started once, with no fatal line | Item 23; the separate SMF is the oracle |

First full run, 2026-11-09: L0 12/12, L2 16/16, L3 6/6. Counts behind L2, 5 UEs:

| Arm | NGAP registration / session | SBI registration / session |
|---|---|---|
| `origem` | 50 / 10 | 80 / 55 |
| `sem-scp` | 50 / 10 | 75 / 55 |
| box | 50 / 10 | 75 / 40 |

The SBI differences are intended and not asserted: patch 0001 removes one request per UE, and the box keeps three requests
per UE's session inside the process.

## L0 tests and where each comes from

| Test | Checks | Origin |
|---|---|---|
| `test_each_patch_is_its_commit` | Each patch file is byte for byte the diff of its commit, one per commit since the tag, for the fork and UERANSIM | Patches are the record of what changed |
| `test_fork_has_no_uncommitted_changes` | No uncommitted change in either fork | Item 20: images were built from uncommitted code |
| `test_box_image_is_built_from_the_current_fork` | The `box` image's `org.opencontainers.image.revision` label matches `git describe` of the fork | Item 20 |
| `test_smf_transactions_say_smf` | Every `ogs_sbi_xact_add` in `src/smf` sets `requester_nf_type = SMF` | Item 17 |
| `test_smf_reads_of_self_are_known` | Reads of `ogs_sbi_self()->nf_instance` in `src/smf` match a reviewed list | Item 16 |
| `test_event_ranges_do_not_overlap` | AMF and SMF private events do not share numbers | Item 19 |
| `test_smf_routes_start_with_nsmf` | Every SMF route and callback starts with `nsmf`, or is `nnrf-nfm` | Decision 2 of patch 0015 |
| `test_box_configs_have_no_ignored_smf_keys` | No box YAML puts under `smf` a key the box ignores | Item 18 |
| `test_only_the_box_marks_a_client_in_process` | Only `src/box` turns on T2 | Patch 0016 |
| `test_first_part_is_self` | The first part of the box is self's NF type | Item 24 |

Every rule test was checked to fail when its code is broken in memory (2026-11-09): event ranges, first part, an SMF
route, the SMF's requester type, a new read of self, and an ignored YAML key.

## When L0 fails after a change

- `test_fork_has_no_uncommitted_changes`: commit in the fork.
- `test_each_patch_is_its_commit`: write the new patch file (header, then `git show --format= --binary <commit>`).
- `test_box_image_is_built_from_the_current_fork`: rebuild the image with `OPEN5GS_COMMIT` set.

## Adding a test

Name the review item or decision it comes from in the docstring. Check that it fails when the code it guards is broken.
