# Lab tests

Tests that end in pass or fail, independent of the measurements (`notes/adr/0005`). Each test sets up and checks on its own.
Expectations come from outside the code under test: Open5GS as shipped, or a rule written down after the code review
(`notes/core/revisao-codigo.md`).

## Layers

| Layer | Where | Status |
|---|---|---|
| L0 static: patches, uncommitted code, review rules, image provenance | `lab/tests/test_l0_*.py` | 13 tests |
| L1 Open5GS's own tests (`meson test`), on the default build and on the box build (`notes/adr/0006`) | The fork's `tests/`, run by `lab/tests/test_l1_open5gs.py` and `scenarios/l1.sh` | 47 tests, about 11 min, no lab |
| L2 functional, on `origem`, `sem-scp` and the box (no NRF) | `lab/tests/test_l2_*.py` | Registration (16 tests, about 2.5 min), factory (14, about 11 min), mobility (10, about 15 min), the factory's whole story (23, about 63 min) |
| L3 faults | `lab/tests/test_l3_*.py`, `lab/tests/scenarios/` | Late PCF reply (6 tests, about 3 min); five faults around the box (41 tests, about 11 min) |
| L4 resources | Part of L2 and L3 | Unanswered T2 streams at stop; more to come |

## Running

Needs Python 3, pytest and PyYAML on the host (`python3 -m pip install --user pytest`), and Docker for the image
check. L2 and L3 bring the lab up and down, so nothing else may use it meanwhile; their captures and logs go to
`lab/tests/out/<date>/`, which git ignores.

```sh
cd lab
python3 -m pytest tests -m l0             # seconds
python3 -m pytest tests -m '(l2 or l3) and not slow'   # about 5 min, uses the lab
python3 -m pytest tests -m l1             # about 11 min, Docker only: Open5GS's own tests, two builds
python3 -m pytest tests -m 'slow and not l1'          # about 1 h 40 min: factory, mobility, story, faults
```

L1 copies the fork's working tree, builds it twice in the build image and deletes the builds at the end; it needs about
1.5 GB of free disk while it runs.

## L1 tests

`scenarios/l1.sh` builds the fork twice and runs each of the 15 suites on its own, killing any NF a suite leaves
running:
- **default:** separate NFs, the test configs as shipped;
- **box:** `-Dbox=true`. The 5GC suites start `open5gs-amfsmfd` in place of the first AMF and the SMF, with configs
  generated without SCP and with `box.sbi_in_process` (fork: `tests/app/`, `configs/box-test-config.py`). Since
  2026-12-07 the configs also drop the NRF and give every NF its peers, as the product runs, and the suites then start
  `open5gs-udmausfudrd` in place of the AUSF, the UDM and the UDR (`notes/adr/0009`). The suites that need the NRF keep
  it and run on the first box only, with the separate AUSF, UDM and UDR (Bruno, 2026-12-07; `KEEP_NRF` in
  `test_l1_open5gs.py`, `configs/meson.build` in the fork):
  - `vonr`: the test's own AF finds the PCF and the BSF through the NRF (`open5gs/tests/af/init.c:44-54`);
  - `transfer`, `transfer-error`: the box's SMF part sends to the AMF serving the session by its instance id
    (`open5gs/src/smf/sbi-path.c:272-274`), which can be the second AMF; with no NRF the box could know it only as a
    static AMF peer, which the box refuses (`open5gs/src/box/box.c`). Inference: their logs show only the outcome, a
    timeout and "Cannot receive SBI message" (`open5gs/src/amf/nnrf-handler.c:334`).

`scenarios/l1.sh` also records the NF binaries seen running during each suite (`<suite>.nfs`), because the NFs log
only errors in the tests: that is the evidence of which boxes ran.

| Test | Checks |
|---|---|
| `test_every_suite_ran` | All 15 suites ran on each build |
| `test_suite_ends_as_expected` | Each suite passes, or fails with exactly its known signature and nothing else; a known failure that starts passing fails too |
| `test_box_configs_run_the_product` | The box build's 5GC configs have no SCP client and turn T2 on; no NRF client and peers, except in `KEEP_NRF`; the default build's have no box section |
| `test_suite_ran_the_boxes` | In the 7 5GC suites: the box build ran `open5gs-amfsmfd`, and `open5gs-udmausfudrd` with no separate AUSF, UDM or UDR where the NRF is gone; elsewhere, and in the default build, the three separate NFs ran |

Known failures, box build only (`KNOWN` in `test_l1_open5gs.py`):

| Suite | Signature | Why |
|---|---|---|
| `transfer` | `Line 541: expected <29>, but saw <4>` | Item 28: a second, separate AMF finds no SMF, because the box registers only its AMF (ADR 0002) |
| `transfer-error` | `Line 553: expected <29>, but saw <4>` | Item 28 |
| `registration` | `Line 1822: expected <41>, but saw <4>` | Item 27: the upstream issue-4174 race in `guti-test`, which T2 always loses; documented, not fixed |

First run, 2026-11-11 (fork `v2.8.0-17-g76ce428c2` plus the uncommitted L1 change): 33/33, 9 min 20 s. The default
build passed 15/15 suites, and the box build 12/15 with the three known failures. Checked to fail when the box build
acts like the default one, when a known-failing suite shows a new assertion, and when a passing suite fails.

## L2 and L3 tests

Every scenario runs on each arm and leaves the lab down. Invariants on every arm: no container stopped or restarted
unless the scenario stops it, the process that runs the SMF started once, and no `FATAL`, `should not be reached`,
`Assertion` or `ogs_queue_push() failed` in any log.

| File | Scenario | Checks beyond the invariants | Origin |
|---|---|---|---|
| `test_l2_registration.py` | 5 UEs register and open a session | All register with a session; NGAP and PFCP equal to `origem`; 0 unanswered T2 streams at stop | N2 and N4 must not change; item 26 |
| `test_l2_factory.py` | 10 devices sleep and wake up to send every 30 s, for 90 s | Wake-ups and sleeps happen; NGAP and PFCP per procedure equal to `origem`; 0 unanswered T2 streams | Same |
| `test_l2_mobility.py` | 10 Xn and 10 N2 handovers (PacketRusher); paging and cell change over two gNBs | Every kind of event happens as often as in `origem`, with the same NGAP and PFCP | Same |
| `test_l2_story.py` | The three-device factory's whole story, T3512 = 60 s (`scripts/historia-fabrica.sh`) | NGAP per phase equal to `origem`; box PFCP per phase equal to the separate NFs; PFCP differs from `origem` only where a patch removes it on purpose; 0 unanswered T2 streams | Same; patch 0005 |
| `test_l3_late_reply.py` | PCF packets delayed past the SBI wait, so a reply arrives after its transaction is gone | The fault happened; the SMF or the box survives | Item 23 |
| `test_l3_faults.py` | UDM paused 6 s, PCF paused 12 s, one in three of the UPF's N4 packets lost (deterministic), PCF restarted, NRF stopped (`scenarios/faults.sh`) | The fault happened (evidence in the logs); the box ends with the same sessions as `sem-scp`; every session is set up | Item 23 and the review's failure paths |

The story runs `baseline` instead of `sem-scp`: its T3512 variant brings an `amf.yaml` with SCP, which would replace
`sem-scp`'s. A test that checks "the fault happened" exists so that no fault test passes because nothing was injected.

Since 2026-11-27 the arm `box` is the product: the box with T2 in a core with no NRF (`acesso-sessao` plus `sem-nrf`,
patch 0021, `notes/adr/0008`); the story uses `box-t3512`, its T3512 = 60 s form. The box with the NRF left the
tests (Bruno, 2026-11-27); its config, `BRACO=t2`, stays to reproduce the earlier numbers. `nrf-down` runs only on
the arms with an NRF (`lab.has_nrf`). The late-reply test also runs `box-t1`, technique T1 with the NRF, as before.
Since 2026-12-05 the product, so `box` and `box-t3512`, also has the second box, UDM+AUSF+UDR (`subscriber-security`,
patch 0022, `notes/adr/0009`): `pause-udm` pauses the whole second box. Since 2026-12-07 L1 starts it too, in the
suites with no NRF.

Since 2026-12-07 the first box can also stop registering with the UDM and subscribing to its data changes
(`box.no_udm_registration`, off by default; `notes/adr/0010`). The tests run without it unless asked:
- L1: `BUILDS=box BOX_NO_UDM_REGISTRATION=1 bash tests/scenarios/l1.sh tests/out/<dir>`; the fork's
  `configs/box-test-config.py` then adds the key to the box build's configs;
- L2 and L3: `BOX_NO_UDM_REGISTRATION=1 python3 -m pytest tests -m ...`; `box` and `box-t3512` then run with
  `BRACO` `t2-sem-nrf-no-udm-registration` and `t3512-60s-t2-sem-nrf-no-udm-registration` (`tests/lab.py`, configs in
  `variantes/subscriber-security/config/open5gs/`).

### Results, 2026-12-10 to 2026-12-17: the ADR 0011 fix

Fork `v2.8.0-24-g2447baf17` plus the uncommitted ADR 0011 change (patch 0025); image `core-simplified/open5gs:box`
built from that tree. After the fork commit (`v2.8.0-25-g6115133a4`), the image rebuilt from it: L0 13/13.

The change touches the AUSF and the AMF with the key off and on, so the whole regression ran again:
- Key off, as the tests run by default: L1 47/47 (`out/2026-12-10-113711`), fast L2/L3 22/22
  (`out/2026-12-10-115351`), slow L2/L3 88/88 (`out/2026-12-17-134831`, 1 h 40 min). Three earlier slow runs
  (`out/2026-12-10-134404`, `-144830`, `out/2026-12-16-151420`) were cut short when the session that started them
  ended; the fourth ran detached (`setsid nohup`).
- Key on: L1 box build through `scenarios/l1.sh` (`out/l1-no-udm-registration-5`), with no timeout and `dereg-test`
  passing. The registration suite failed only on item 27's `Line 1822` in `guti-test`, and `transfer` and
  `transfer-error` with their known signatures. Those two left 10 and 9 NF processes for `l1.sh` to kill, as in runs
  1, 3 and 4. Fast L2/L3 22/22 (`out/2026-12-10-115908`), slow L2/L3 88/88 (`out/2026-12-10-120412`, 1 h 40 min).
  The box logged "UDM registrations and SDM subscriptions: off" in every run of `box` and `box-t3512` (8 in the slow
  tests, 2 in the fast ones).
- "hash unset skipped", which now marks a race that was handled, appeared in none of these runs: the race did not
  happen by itself. The fix was checked with forced timing instead (`notes/adr/0011`, Consequences).

### Results, 2026-12-07 and 2026-12-08: the ADR 0010 key

Fork `v2.8.0-23-g313392876` plus the uncommitted ADR 0010 change (patch 0024), which changed during the runs
(`notes/adr/0010`, Consequences). Image `core-simplified/open5gs:box` built from the final tree. After the fork commit
(`v2.8.0-24-g2447baf17`), the image rebuilt from it: L0 13/13.

Key off, as the tests run by default: L1 47/47 on every tree (`out/2026-12-07-214613`, `-220859`, `-232421`, and
`-234952` on the final tree); on the final tree, fast L2/L3 22/22 (`out/2026-12-08-004630`) and slow L2/L3 88/88
(`out/2026-12-08-023715`, 1 h 40 min).

Key on, L1 box build only, through `scenarios/l1.sh` (`out/l1-no-udm-registration`, `-2`, `-3`, `-4`), so each run
was checked by hand against the known signatures. Runs 1 to 3 ran before the final tree, which skipped the AUSF
removal; runs 2 and 3 logged the AUSF's "hash unset skipped" in the registration suite (`notes/adr/0010`,
Consequences).

- Runs 1 and 3: the three known failures only. Run 1's registration suite left 5 NF processes for `l1.sh` to kill
  (0 with the key off).
- Run 2: also `Line 2178: expected <14>, but saw <4>` in `dereg-test`, a timing assumption of the test that also
  fails with the key off when the deregistration ends first (`notes/adr/0010`, Consequences); how L1 with the key on
  should treat it is open (Bruno).
- Run 4, the final tree: the registration suite timed out (30 s) in `dereg-test`, on a new authentication that
  overtakes the AUSF removal of the previous one (`notes/adr/0011`; fixed by patch 0025, see above), and
  `guti-test` failed at `Line 1786: expected <14>, but saw <41>`, in the same test as item 27's `Line 1822`
  (`test_issues4174_func`). `transfer` and `transfer-error` failed with their known signatures.

L2 and L3 with the key on: registration 16/16 on the first tree (`out/2026-12-07-215927`); on the final tree, fast
L2/L3 22/22 (`out/2026-12-08-005142`) and slow L2/L3 88/88 (`out/2026-12-08-005712`, 1 h 40 min). The box logged
"UDM registrations and SDM subscriptions: off" in every run of `box` and `box-t3512` (8 in the slow tests, the story
included), so NGAP and PFCP stayed as the tests require with the key on.

### Results, 2026-12-05 to 2026-12-07: `box` with both boxes

Fork working tree of 2026-12-05, then commit `v2.8.0-22-g63d65a47a` (patch 0022) for L0 and the story. L0 13/13.
L1 32/33, then 33/33: the default build's registration suite failed once because its gNB connected before the AMF
listened (`open5gs/tests/app/5gc-init.c:165` waits a fixed 3 s). Fast L2/L3 22/22. Slow L2/L3 87/88: the story's
return phase counted 119 NGAP on `box-t3512` against 116, because the phase ended while the slow sensor's periodic
service request was starting; the procedures were the same in every arm. With the fixed phase end
(`scripts/historia-fabrica.sh`, Bruno, 2026-12-07) the story passed 23/23 (1 h 03 min), 116 in every arm. Details:
`notes/experiencias/2026-12-05-box2-first-test/README.md`.

L1 with the second box, 2026-12-07 (fork `v2.8.0-22-g63d65a47a` plus the uncommitted L1 change): 47/47 after one fix
to the new test, 10 min 40 s. The run gave 47/49: `test_suite_ran_the_boxes` listed `non3gpp`, which is an EPC suite
(MME, HSS, SGW, PCRF), so it left the list, and the new tests were rechecked on that run's output. The box build's
registration, slice, 310014 and handover ran 6 NF processes with no NRF (`open5gs-amfsmfd`, `open5gs-udmausfudrd`,
BSF, NSSF, PCF, UPF), against 11 in the default build; the same three known failures as before, with the same
signatures. A first try with every 5GC suite on no NRF (`out/l1-box2-try1`) is how `vonr`, `transfer` and
`transfer-error` were found to need the NRF.

### Results, 2026-11-27: three arms, `box` with no NRF

Fork `v2.8.0-21-gba9834c97`, image built from it. L0 13/13. Late reply 6/6, factory 14/14, faults 41/41, mobility
10/10, registration 16/16, story 23/23 (1 h 03 min, on `origem`, `baseline` and `box-t3512`). The first story run
was stopped as it started, because the machine was needed; the second ran on its own.

Registration first failed twice, `test_ngap_is_what_origem_sends` for `sem-scp` and `box`: 50 against 52. The
three arms sent the same NGAP messages; `scripts/analisar.py` counted the messages of each packet by capture time,
and in `origem` two packets, the Authentication request and its response, had the same microsecond, so each counted
as two. The script now keeps each packet's own count, and the run passed. The same script serves the measurements
(`scripts/experiencia.sh`), so an earlier per-phase NGAP count could be 2 too high when two packets shared a
microsecond; the earlier experiments were not rechecked.

### Results, 2026-11-12: the box with no NRF

Fork `v2.8.0-20-g9aef8cc10` plus the code of patch 0021, not yet committed then. Every L2 and L3 test passed on
`box-sem-nrf` and `box-t3512-sem-nrf`: registration 23/23, late reply 8/8, factory 20/20, mobility 14/14, story
34/34, and the faults 58/61. The three failures were one run, `pause-pcf` on `box`, with the NRF: the gNB tried
SCTP 22 ms before the box listened, was refused and never tried again, so no session was set up. Since then the gNB
starts only when the `amf` service is healthy, which it is once SCTP 38412 listens (`docker-compose.yml`); in the
19 fault runs after the change the gNB connected 491-874 ms after `ngap_server()`, at the first try. L1 33/33. L0
12/13: the fork was not committed.

### Results, 2026-11-09

Registration, 5 UEs (16/16):

| Arm | NGAP registration / session | SBI registration / session |
|---|---|---|
| `origem` | 50 / 10 | 80 / 55 |
| `sem-scp` | 50 / 10 | 75 / 55 |
| box | 50 / 10 | 75 / 40 |

The SBI differences are intended and not asserted: patch 0001 removes one request per UE, and the box keeps three requests
per UE's session inside the process.

Factory, 10 devices, 90 s (14/14). Every arm costs 3.0 NGAP and 2.0 PFCP per procedure:

| Arm | Wake-ups / sleeps | NGAP | SBI on the bridge | PFCP |
|---|---|---|---|---|
| `origem` | 28 / 25 | 159 | 81 | 106 |
| `sem-scp` | 30 / 24 | 162 | 84 | 108 |
| box | 29 / 26 | 165 | 0 | 110 |

The factory's story, NGAP / SBI / PFCP per phase, three devices (23/23, after the correction below; two runs gave the
same counts):

| Phase | `origem` | `baseline` | box |
|---|---|---|---|
| Switch on | 45 / 84 / 18 | 45 / 81 / 18 | 45 / 69 / 18 |
| Normal, 7 min | 212 / 99 / 128 | 212 / 81 / 120 | 212 / 0 / 120 |
| Incidents | 126 / 87 / 86 | 126 / 87 / 86 | 126 / 24 / 86 |
| Return | 116 / 34 / 24 | 116 / 33 / 24 | 116 / 15 / 24 |

The 8 PFCP fewer in the normal phase are patch 0005's (no deactivation of a session already inactive after each
periodic registration). The box total, 499 / 108 / 248, is the same as the story run of
`notes/experiencias/2026-11-09-streams-locais/`.

Corrected after the first run: `test_every_container_stays_up` in the story expected every container running, but
the baseline's `ue` is never started there and the actuator's `nr-ue` exits after its switch-off
(`UERANSIM/src/ue.cpp:86-87`). The mobility scenarios first failed because the test ran the bash scripts with `sh`.

Mobility (10/10), NGAP / SBI / PFCP per event, the same on the three arms except SBI on the bridge, which is 0 in the
box. They match phase 2's measurements (`notes/core/fase2-mobilidade.md`):

| Event | `origem` | `sem-scp` | box |
|---|---|---|---|
| Xn handover (10) | 2 / 1 / 2 | 2 / 1 / 2 | 2 / 0 / 2 |
| N2 handover (10) | 7 / 3 / 2 | 7 / 3 / 2 | 7 / 0 / 2 |
| Paging over two gNBs | 7 / 4 / 4 | 7 / 2 / 4 | 7 / 0 / 4 |
| Serving gNB cut while connected | 5 / 2 / 2 | 5 / 2 / 2 | 5 / 0 / 2 |

L3, late reply (6/6) and five faults (45/45). Each fault left its mark: registration waited about 6.1 s for the UDM, the
AMF logged AM-policy timeouts with the PCF paused, N4 packets were dropped, the PCF started twice, and the NRF
terminated. With every fault the box ended with the same sessions as `sem-scp`.

## L0 tests and where each comes from

| Test | Checks | Origin |
|---|---|---|
| `test_each_patch_is_its_commit` | Each patch file is byte for byte the diff of its commit, one per commit since the tag, for the fork and UERANSIM | Patches are the record of what changed |
| `test_fork_has_no_uncommitted_changes` | No uncommitted change in either fork | Item 20: images were built from uncommitted code |
| `test_box_image_is_built_from_the_current_fork` | The `box` image's `org.opencontainers.image.revision` label matches `git describe` of the fork | Item 20 |
| `test_transactions_of_later_parts_name_their_part` | In every box (`src/box/*.c`), each `ogs_sbi_xact_add` of a part after the first sets that part's `requester_nf_type` | Item 17 |
| `test_smf_reads_of_self_are_known` | Reads of `ogs_sbi_self()->nf_instance` in `src/smf` match a reviewed list | Item 16 |
| `test_event_ranges_do_not_overlap` | AMF and SMF private events do not share numbers | Item 19 |
| `test_smf_routes_start_with_nsmf` | Every SMF route and callback starts with `nsmf`, or is `nnrf-nfm` | Decision 2 of patch 0015 |
| `test_box_configs_have_no_ignored_smf_keys` | No box YAML puts under `smf` a key the box ignores | Item 18 |
| `test_only_the_box_marks_a_client_in_process` | Only `src/box` turns on T2 | Patch 0016 |
| `test_first_part_is_self` | The first part of the box is self's NF type | Item 24 |
| `test_static_peer_table_is_what_each_nf_registers` | The services and API versions of `lib/sbi/peers.c`'s table are those each NF registers in `src/<nf>/sbi-path.c` | `notes/adr/0008` |

Every rule test was checked to fail when its code is broken in memory (2026-11-09): event ranges, first part, an SMF
route, the SMF's requester type, a new read of self, and an ignored YAML key.

## When L0 fails after a change

- `test_fork_has_no_uncommitted_changes`: commit in the fork.
- `test_each_patch_is_its_commit`: write the new patch file (header, then `git show --format= --binary <commit>`).
- `test_box_image_is_built_from_the_current_fork`: rebuild the image with `OPEN5GS_COMMIT` set.

## Adding a test

Name the review item or decision it comes from in the docstring. Check that it fails when the code it guards is broken.
