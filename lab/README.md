# Laboratório 5G SA — Open5GS + UERANSIM

Open5GS **v2.8.0** e UERANSIM **v3.3.0**, compilados a partir dos clones locais
(`../open5gs`, `../UERANSIM`), sobre Ubuntu **jammy**.

## Topologia

Um contentor por componente e uma rede Docker por interface 3GPP.

| Rede | Sub-rede | Bridge no host | Quem está ligado |
|---|---|---|---|
| sbi | 10.100.1.0/24 | `br-sbi` | NRF .10, SCP .200, AMF .5, SMF .4, AUSF .11, UDM .12, PCF .13, NSSF .14, BSF .15, UDR .20, MongoDB .100 |
| n2 | 10.100.2.0/24 | `br-n2` | AMF .5, gNB .50 |
| n3 | 10.100.3.0/24 | `br-n3` | UPF .7, gNB .50 |
| n4 | 10.100.4.0/24 | `br-n4` | SMF .4, UPF .7 |
| ran | 10.100.5.0/24 | `br-ran` | gNB .50, UE .60 |

Pool de IPs dos UEs: `10.45.0.0/16` (gateway `10.45.0.1` na `ogstun` do UPF).
PLMN 999/70, TAC 1, SST 1. SEPP não incluído. N6 não configurado.

## Utilização

```bash
cd lab
docker compose build              # compila as imagens (necessário após alterar código)
docker compose up -d              # arranca tudo
./scripts/add-subscriber.sh       # regista o assinante por defeito e reinicia o UE
docker compose logs -f ue         # ver o registo e a sessão PDU
docker compose exec ue ping -c 4 -I uesimtun0 10.45.0.1   # validar plano de utilizador
docker compose down               # parar (o assinante fica no volume mongodb-data)
```

Capturar uma interface no host: `dumpcap -i br-n2 -w n2.pcapng` (sem sudo se o utilizador estiver no
grupo `wireshark`), ou Wireshark na bridge.

Tests that pass or fail (`notes/adr/0005`): `python3 -m pytest tests -m l0` (seconds) and `-m 'l2 or l3'` (about 5 min,
uses the lab). See `tests/README.md`. To record the fork's commit in the image, build with
`OPEN5GS_COMMIT=$(git -C ../open5gs describe --tags --always --dirty) docker compose build`.

## Forks (`patches/`)

Os dois projetos são compilados a partir dos clones locais, cada um no seu ramo. As nossas
alterações estão em `patches/<projeto>/`, uma por ficheiro, com a justificação e os valores
medidos no cabeçalho.

| Projeto | Clone | Ramo | Publicado em |
|---|---|---|---|
| Open5GS | `../open5gs` | `panic/v2.8.0` | https://github.com/brunoacm4/Open5GS |
| UERANSIM | `../UERANSIM` | `panic/v3.3.0` | https://github.com/brunoacm4/UERANSIM |

### Open5GS (`patches/open5gs/`)

| Patch | O que faz | Porquê |
|---|---|---|
| `0001-remover-ue-context-in-smf-data.patch` | O AMF deixa de pedir `ue-context-in-smf-data` à UDM durante o registo | A UDM responde sempre um objeto vazio e o AMF nunca lê a resposta. Medido: registo passa de 16 para 15 pedidos SBI e de 64 para 60 mensagens HTTP, sem alterar N1/N2/N3 |
| `0002-t3512-dinamico.patch` | T3512 por dispositivo: com `amf.time.t3512.dynamic`, cada registo periódico é respondido com o dobro do valor, até `max` (1 hora); os temporizadores de alcançabilidade acompanham o valor de cada dispositivo | Numa fábrica com dispositivos de ritmos diferentes nenhum T3512 fixo serve a todos: baixo gasta rádio em registos periódicos nos lentos, alto atrasa a deteção de dispositivos mortos. TS 23.501 §5.3.2 (valor por UE, política local). **Desligado por omissão** |
| `0003-hexdump-so-quando-mostrado.patch` | `ogs_log_hexdump_func` sai logo se o nível do log não mostra o dump | Formatava sempre o dump (um snprintf por byte) e só depois o descartava; o servidor SBI faz um em cada escrita HTTP/2. Medido: log do ciclo acordar/adormecer 252 → 86 µs; CPU por UE no registo −11 a −17% |
| `0004-smf-sem-novo-registo-no-udm.patch` | Numa ativação provocada pela rede (paging), o SMF já registado no UDM responde ao AMF e marca o plano de utilizador ativo, sem novo `Nudm_UECM_Registration` | Reutilizava o caminho do fim do estabelecimento da sessão: 2 SBI a mais por comando a um dispositivo adormecido e uma "sessão criada" a mais nas métricas. TS 23.502 §4.2.3.3 não tem Nudm_UECM. Medido: ciclo pela rede 9/5/6 → 9/3/6 (NGAP/SBI/PFCP) |
| `0005-smf-sessao-ja-inativa.patch` | O SMF responde sem PFCP a um pedido para desativar uma sessão já inativa | O AMF pede a desativação de todas as sessões em cada adormecer, mesmo as que nada ativou (por exemplo depois de um registo periódico). Medido: esse adormecer 3/1/2 → 3/1/0. **Precisa da 0004** |
| `0006-pcf-ligacao-bsf-por-sessao.patch` | Cada sessão apaga a sua ligação no BSF ao terminar a política | Uma verificação de 2021 mantinha a ligação quando havia outra sessão para a mesma DNN e slice; o BSF guarda-as pelo endereço do UE, por isso as das sessões libertadas ficavam lá. Medido: 4 criações e 0 remoções → 4 e 3 |
| `0007-desregisto-implicito-configuravel.patch` | Prazo do desregisto implícito configurável (`amf.time.implicit_deregistration`: segundos depois de inalcançável, ou `never`) | Fase 1: numa população conhecida, um dispositivo horas sem cobertura não deve voltar com registo inicial e sessão nova. Guardá-lo custa ~33 KiB de heap e um lugar por pool. Medido: regresso + 1.º envio 23/27/6 → 14/4/4; com 100 UEs, latência do core 84 → 3,2 ms. **Desligado por omissão; usar com a 0008 e a 0009** |
| `0008-amf-ue-not-reachable-sem-paging.patch` | PPF por UE; com `amf.reachability.reject_when_unreachable`, um N1N2MessageTransfer para um UE inalcançável recebe 504 UE_NOT_REACHABLE em vez de paging | O Open5GS fazia paging a UEs já dados como inalcançáveis (TS 23.502 §4.2.3.3). Medido: 1.º pacote 3/2/2 (3 Paging) → 0/1/2. **Desligado por omissão** |
| `0009-smf-upf-deitar-fora-buffer.patch` | Com `smf.dl_buffering.drop_when_unreachable`, o SMF manda o UPF deitar fora os pacotes guardados (PFCP DROBU) quando o UE está inalcançável ou o paging falha | O UPF só avisa do primeiro pacote guardado: sem isto, depois do regresso os comandos da rede ficavam no UPF ("sessão muda") e o UE recebia os velhos de uma vez. Medido: comando depois do regresso perdido → entregue; 7 pacotes velhos → 0; cada pacote para um UE inalcançável custa 0/1/4. **Desligado por omissão** |
| `0010-base-contexto-persistente.patch` | `ogs_pool_alloc_node` (reservar um elemento concreto de um pool); AMF e SMF ligados à libogsdbi; `amf.persistence.enabled` / `smf.persistence.enabled` com `db_uri` | Base da fase 1b: devolver depois de um reinício o M-TMSI, o índice da sessão e o IP que já existiam. **Desligado por omissão** |
| `0011-amf-contexto-persistente.patch` | O AMF guarda no MongoDB a parte estável de cada UE registado (identidade, contexto de segurança, slices, sessões; ~700 bytes), reconstrói-a no arranque e apaga-a no desregisto | Fase 1b: um reinício do core não obriga a frota a registar-se de novo. Precisa da 0012 |
| `0012-amf-kamf-novo-no-regresso.patch` | Na primeira mensagem de um UE restaurado, Security Mode Command com K_AMF novo (TS 33.501 A.13, K_AMF_change_flag); retoma o registo periódico ou o Service Request sem o registo no UDM | Os contadores NAS guardados podem estar atrasados: com a chave antiga repetiriam valores. Precisa do 0006 do UERANSIM |
| `0013-smf-contexto-persistente.patch` | O SMF guarda cada sessão (índice, DNN, QoS, IPv4), reconstrói-a no arranque com o mesmo índice e IP e recria a sessão N4 quando a associação PFCP sobe; a montagem das regras sai do handler do PCF | Fase 1b. Medido (0010–0013, 100 UEs, reinício do core): 26,5/28,0/6 → 14/6/10 por dispositivo, 0 autenticações, mesmo IP, CPU do primeiro envio −73%; no cenário fábrica 0 escritas e o mesmo CPU e latência. **Desligado por omissão** |
| `0014-amf-smf-startup-steps.patch` | Prepares the AMF and the SMF to share a process: their start-up is split into exported steps (`part.h`), the SMF's event range moves, the clashing symbols go, and the requester type is explicit where the SMF sends | Phase 3, no change of behaviour with separate NFs. Measured (100 UEs): same counts, latency and memory; CPU per procedure +3%, cause unknown |
| `0015-amf-smf-box.patch` | Binary `open5gs-amfsmfd`: AMF and SMF in one process and one thread, HTTP/2 still between them (technique T1). `src/box/` holds a generic dispatcher and a table of parts | Phase 3, first box. Measured (factory, 100 devices): CPU per procedure −13%, memory at rest −6.6 MiB. A procedure alone is faster (wake-up 1.25 → 1.13 ms), one that overlaps is slower (1.82 → 2.41 ms); mass registration + session at 100 UEs 327 → 395 ms. Restart still 14 NGAP and 10 PFCP per device. **Off by default** (`-Dbox=false`) |
| `0016-sbi-in-process-shortcut.patch` | Technique T2: with `box.sbi_in_process: true` in the YAML, the requests between the box's parts skip HTTP/2 and sockets, and keep the SBI structures and JSON. The NF handlers do not change (`notes/adr/0004`) | Phase 3. Measured (factory, 100 devices, `notes/experiencias/2026-11-03-campanha`), `origem` / `sem-scp` → box: CPU per procedure 2.32 / 1.46 → 0.84 ms, wake-up p95 2.17 / 1.46 → 0.70 ms. **Off by default**, and separate NFs never reach it |
| `0017-box-review-fixes.patch` | The box drops a reply whose transaction is gone, instead of handing it to the AMF; a T2 box logs at stop how many local streams were never answered; the comment on the SMF's subscription is corrected | Code review (`notes/core/revisao-codigo.md` items 13, 23, 26). A PCF reply arriving after the SMF's 10 s wait aborted the box in 2 of 2 runs; with the fix it kept running in 3 of 3 (`notes/experiencias/2026-11-05-resposta-tardia`) |
| `0018-tests-start-the-box.patch` | With `-Dbox=true`, Open5GS's 5GC test suites start the AMF+SMF box in place of the SMF and the first AMF, with configs generated without SCP and with T2; the default build does not change | Layer L1 on the box (`notes/adr/0006`). Default build 15/15 suites; box build 12/15, the other three are the known failures of review items 27 and 28 (`lab/tests/test_l1_open5gs.py`) |
| `0019-box-sees-the-nf-headers.patch` | The box includes the AMF's and SMF's own headers instead of only `part.h`: 22 one-line wrappers gone, the table of parts holds each NF's event constants and state machine, and the event ranges are also checked at compile time | Code review (`notes/core/revisao-codigo.md` items 2, 11, 12, 14, 19), before step 5 repeats the pattern for three NFs. Lines differing from v2.8.0: `src/amf/init.c` 105 -> 58, `src/smf/init.c` 185 -> 140. All lab tests pass (L1 33/33, L2 and L3 unchanged) |
| `0020-box-warns-ignored-keys.patch` | The box warns at start-up about each key under `smf` that only the first part's section (`amf`) can set: `default`, `sbi`, `nrf`, `scp`, `service_name`, `discovery`, `metrics` | Code review (`notes/core/revisao-codigo.md` item 18): these keys silently did nothing in the box. Reusable by the second box. L1 33/33 |
| `0021-sbi-static-peers.patch` | With `global.parameter.no_nrf`, an NF runs with no NRF and no SCP client and finds its peers in `sbi.client.peers` (type and URI). `lib/sbi/peers.c` gives each peer the services and API versions that Open5GS's own NF of that type registers; an NF without an NRF client does not start the NRF state machine | `notes/adr/0007` (no NRF) and `0008` (peer format). Without `no_nrf` nothing changes. The whole core ran with no NRF container (`notes/experiencias/2026-11-12-sem-nrf/`); arms `box-sem-nrf` and `box-t3512-sem-nrf` pass every L2 and L3 test they take part in; L1 33/33 |
| `0022-box-udm-ausf-udr.patch` | The UDM, the AUSF and the UDR in one process, `open5gs-udmausfudrd`: one YAML, SBI server and client under `udm`, only with no NRF and no SCP. Its parts reach each other through static peers at the box's own address, in-process with `box.sbi_in_process`; `box_start()` refuses a peer of a part's type that is not the box itself (both boxes). The AUSF names itself as requester; `get_ue_load` prefixed per NF | `notes/adr/0009`. Step 5. SBI on the bridge per UE 23 -> 14, NGAP unchanged (`notes/experiencias/2026-12-05-box2-first-test/`); L1 33/33, L2/L3 all, the story after a fix to its last phase. 100 UEs at once: registration with a session 500 -> 513 ms (ranges overlap), registration alone +17%, net CPU -23%, memory -15% (`notes/experiencias/2026-12-07-box2-measurement/`) |
| `0023-tests-subscriber-box.patch` | L1 only: with `-Dbox=true` the generated test configs also drop the NRF and give every NF its static peers, and the test app starts `open5gs-udmausfudrd` in place of the AUSF, the UDM and the UDR. `vonr`, `transfer` and `transfer-error-case` keep the NRF (`--keep-nrf`, reasons in the fork's `configs/meson.build`) | `notes/adr/0009` (Bruno, 2026-12-07). No change to the binaries. L1 47/47: 4 of the 7 5GC suites run both boxes, 6 NF processes against 11 (`lab/tests/README.md`) |
| `0024-box-no-udm-registration.patch` | With `box.no_udm_registration: true`, off by default, the AMF+SMF box neither registers its AMF and SMF parts with the UDM (Nudm_UECM) nor subscribes to the UDM's data changes (Nudm_SDM), and skips the matching deregistrations and unsubscriptions; a deregistration goes on as the UDM's answer would (the AUSF removal, the sessions' release, the AM policy's deletion). Late answers of a deregistration overtaken by a new registration are ignored in four more places. The test configs get the key with `BOX_NO_UDM_REGISTRATION=1` | `notes/adr/0010` (Bruno, 2026-12-07), phase 2 option B. SBI on the bridge per UE 14 -> 10, NGAP unchanged. 100 UEs at once, against the product without the key: registration 353 -> 324 ms, with a session 486 -> 436 ms, net CPU -15%, memory -2% (`notes/experiencias/2026-12-07-no-udm-registration/`). Key off: L1 47/47, L2/L3 110/110. Key on: L2/L3 110/110, the story included; L1's deregistration could hang at the AUSF, fixed by patch 0025 (`notes/adr/0011`) |
| `0025-ausf-removal-race.patch` | A new authentication of a SUCI or SUPI whose removal is still in flight at the AUSF gets its own context, instead of the one that the UDM's answer to the removal frees. In the registered state, the AMF ignores the AUSF's DELETE answer of a deregistration by the UE (or with no state) that a new registration overtook | `notes/adr/0011` (Bruno, 2026-12-09), option A. Fixes L1's hang with the `no_udm_registration` key on, and the same upstream race, rarer there. Forced timing: both fixes 10/10 and 10/10, against 3/3 aborted and 5/5 hung with one fix alone. Key off: L1 47/47, L2/L3 110/110. Key on: L2/L3 110/110, L1 with only the known failures |

### UERANSIM (`patches/ueransim/`)

| Patch | O que faz | Porquê |
|---|---|---|
| `0001-reverter-selecao-amf-por-slice.patch` | Reverte a seleção de AMF por slice no gNB (commits upstream `2da35a6` e `ef42482`) | Sem isto um UE não consegue voltar do modo idle: o gNB falha a seleção de AMF num Service Request. Afeta as tags v3.2.7 a v3.3.0; corrigido só no master. O commit também punha o UE a enviar o Requested NSSAI sem proteção, contra a TS 24.501 §4.4.6 |
| `0002-ngksi-no-registo-de-mobilidade.patch` | `sendMobilityRegistration()` passa a preencher o ngKSI a partir do contexto de segurança atual | Sem isto o UE declara não ter chave (ngKSI = 7) em todos os registos de mobilidade e periódicos: o core faz uma autenticação 5G-AKA completa e destrói as sessões PDU. Medido: 9 NGAP e ~21 pedidos SBI, contra 5 NGAP e 0 SBI com o patch. Por corrigir no upstream |
| `0003-temporizador-de-inatividade-no-gnb.patch` | Acrescenta ao gNB um temporizador de inatividade: liberta o contexto do UE ao fim de N segundos sem tráfego do utilizador (causa NGAP `user inactivity`) | Sem isto o UE nunca vai a CM-IDLE e os procedimentos do ciclo de inatividade não existem. **Desligado por omissão** (`inactivityTimer: 0`), para não alterar as medições já feitas; liga-se na variante `idle` |
| `0004-limpar-dados-pendentes-ao-ligar.patch` | Limpa o estado "dados de subida pendentes" ao entrar em CM-CONNECTED | Sem isto um dispositivo que transmita um pacote de cada vez só acorda **uma vez**: o sinalizador fica preso a `true` e os pacotes seguintes já não pedem ligação. Sintoma: `ps-list` mostra `data-pending: true` com o UE em CM-IDLE. Por corrigir no upstream |
| `0005-gnb-voltar-a-ligar-ao-amf.patch` | Com `amfReconnect: N` no gnb.yaml, o gNB volta a ligar ao AMF de N em N segundos depois de perder a associação SCTP (ou se a primeira ligação falhar) e refaz o NG Setup, sem desligar as células | Sem isto, depois de um reinício do core o gNB fica sem AMF até ser reiniciado, ao contrário de um gNB real. Necessário para medir o reinício do core (fase 1b). **Desligado por omissão**; `amfReconnect: 2` na variante `idle` |
| `0006-smc-derivacao-horizontal.patch` | Security Mode Command com K_AMF_change_flag conforme a TS 33.501: K_AMF' com o contador da mensagem enviada, contentor do Service Request certo, lista de números de sequência limpa com a chave nova | Três desvios que impediam o K_AMF novo do patch 0012 do Open5GS. Por corrigir no upstream |
| `0007-inactivity-check-every-10ms.patch` | The gNB checks the inactivity timer of 0003 every 10 ms instead of every second | At 1 s, every UE that expired within the same second was released together, so the core saw sleeps in groups (`notes/experiencias/2026-11-03-tique-gnb`) |
| `0008-sctp-nodelay.patch` | The gNB sets `SCTP_NODELAY` on its socket | The kernel held the gNB's messages until the AMF's delayed SACK, up to 200 ms: arrivals clustered and every arm's tail grew. Registration + session of 1 UE on `origem` 225.3 → 23.9 ms. Chosen over a 1 ms SACK delay in the AMF so that `origem` stays as shipped (`notes/decisoes.md` §7.5) |

### Montar a partir de uma máquina limpa

```bash
git clone -b panic/v2.8.0 https://github.com/brunoacm4/Open5GS.git open5gs
git clone -b panic/v3.3.0 https://github.com/brunoacm4/UERANSIM.git UERANSIM
cd lab && docker compose build
```

Ou, partindo dos clones do upstream, aplicando os patches à mão:

```bash
cd ../open5gs && git checkout -b panic/v2.8.0 v2.8.0
for p in ../lab/patches/open5gs/*.patch; do git apply "$p"; done
cd ../UERANSIM && git checkout -b panic/v3.3.0 v3.3.0
for p in ../lab/patches/ueransim/*.patch; do git apply "$p"; done
cd ../lab && docker compose build
```

Verificação: uma corrida de registo tem de dar **9 mensagens NGAP e 15 pedidos SBI**
(eram 16 antes do patch 0001 do Open5GS).

## Variantes

Uma variante é um conjunto de alterações por cima da baseline, em `variantes/<nome>/`, aplicado com um
compose adicional (`docker compose -f docker-compose.yml -f variantes/<nome>/compose.yml ...`).

| Variante | O que muda | Código? |
|---|---|---|
| `origem` | Open5GS as distributed: tag v2.8.0 with none of our patches, in the baseline's default configuration (with SCP), image `core-simplified/open5gs:v2.8.0-origem`. Reference for "against Open5GS as shipped" | No (image only) |
| `sem-scp` | Sem SCP: as NFs falam diretamente entre si e usam a NRF (modelo B, TS 23.501 Anexo E) | Não (só configuração) |
| `idle` | `inactivityTimer: 10` no gNB: os UEs adormecem 10 s depois do último pacote e acordam com um Service Request. Exercita o ciclo de inatividade | Sim (patch 0003 no UERANSIM) |
| `t3512-30min` | T3512 de 30 min, acima do período de reporte dos dispositivos (candidato C10a) | Não (só configuração) |
| `t3512-60s` | T3512 de 1 min, para gerar registos periódicos densos e medir o custo de cada um | Não (só configuração) |
| `smf-sem-diameter` | SMF sem a ligação Diameter (freeDiameter) do EPC | Não (só configuração) |
| `t3512-dinamico` | Cada dispositivo começa com T3512 de 9 min; a cada registo periódico o AMF duplica-lhe o valor, até 1 hora (`amf.time.t3512.dynamic`/`max`) | Sim (patch do T3512 dinâmico no Open5GS) |
| `fase1` | T3512 de 1 min (como a `t3512-60s`) e as opções dos patches 0007–0009 em braços cumulativos escolhidos com `BRACO=` (`ref`, `0007`, `0008`, `0009`, e `persist` = 0009 + contexto persistente) | Sim (patches 0007–0013 no Open5GS) |
| `persistente` | A baseline com o contexto persistente ligado no AMF e no SMF (`db_uri`) | Sim (patches 0010–0013 no Open5GS) |
| `dois-gnb` | Fase 2: segundo gNB do UERANSIM na mesma TA (NCI 0x20, IPs .51) e os UEs a verem os dois; a mudança de célula faz-se cortando um gNB com `tc netem` no contentor dos UEs. Exige a `idle` | Não (só configuração) |
| `duas-ta` | Fase 2, caso secundário: como a `dois-gnb`, mas o gNB 2 no TAC 2 e o AMF com duas áreas de registo. Exige a `idle` e a `dois-gnb` | Não (só configuração) |
| `packetrusher` | Fase 2: o PacketRusher v2.0.0 (clone `../PacketRusher`, tag v2.0.0) em vez do gNB e do UE do UERANSIM, com N gNBs (IPs .70, .71, …) e um socket de controlo para handovers Xn e N2 | Não (outra ferramenta) |
| `acesso-sessao` | Phase 3: the AMF and the SMF in one process (`open5gs-amfsmfd`, image `core-simplified/open5gs:box`), no SCP. The service keeps the name `amf`; `BRACO=ref` (no-SCP values, technique T1), `t2` (technique T2), `persist` (the options of the `fase1` variant's persist arm) or `persist-t2` | Yes (patches 0014-0016 in Open5GS, `-Dbox=true`) |
| `sem-nrf` | The box with no NRF (`notes/adr/0007`, `0008`); the tests' `box` arm from 2026-11-27, with `subscriber-security` on top since 2026-12-05. Stack it after `acesso-sessao` (`VARIANTE_EXTRA=variantes/sem-nrf/compose.yml` in the scripts) with `BRACO=t2-sem-nrf`, or `t3512-60s-t2-sem-nrf` for the story. The NRF is off; every NF has `global.parameter.no_nrf` and lists the peers it uses in `sbi.client.peers`: the box AUSF, UDM, NSSF and PCF, the AUSF the UDM, the UDM the UDR, the PCF the UDR and the BSF | Yes (patch 0021) |
| `subscriber-security` | Step 5: the UDM, the AUSF and the UDR in one process, the "Subscriber and Security" box (`open5gs-udmausfudrd`, image `core-simplified/open5gs:box`, `notes/adr/0009`); the tests' `box` arm since 2026-12-05. Stack it after `acesso-sessao` and `sem-nrf` (`VARIANTE_EXTRA=variantes/sem-nrf/compose.yml:variantes/subscriber-security/compose.yml`), with `BRACO=t2-sem-nrf` or `t3512-60s-t2-sem-nrf`. The service keeps the name `udm` and its address; `ausf` and `udr` are off. Its parts reach each other through static peers at the box's own address, in-process with `box.sbi_in_process`; the first box's AUSF peer and the PCF's UDR peer point at it. `BRACO=t2-sem-nrf-no-udm-registration` or `t3512-60s-t2-sem-nrf-no-udm-registration` also sets the first box's `box.no_udm_registration` (`notes/adr/0010`) | Yes (patches 0022, 0024, 0025) |
| `sem-scp-box` | Regression arm for the box: `sem-scp` with the separate NFs built from the box's code. Must behave like `sem-scp` on the current image | Yes (patch 0014) |
| `sem-scp-box-1nucleo` | `sem-scp-box` with the AMF and the SMF pinned to one logical CPU: separate processes that cannot run at the same time. Tests whether the box's overlap penalty comes from sharing one thread | Yes (patch 0014) |
| `vitimas` | Não é uma variante do core: contentor extra de UEs (IMSIs a partir de …021) que o cenário "fábrica" desliga de repente para medir o tempo de deteção. Ligado com `VITIMAS=` | Não |
| `fabrica3` | Not a core variant: three UE containers (fast sensor, actuator, slow sensor, IMSIs …001 to …003) for the factory's whole story (`scripts/historia-fabrica.sh`); the baseline's `ue` is not started. Combine with `t3512-60s` and `idle` | No (configuration only) |
| `o0` | The Open5GS image built without optimisation (`-O0 -g`, meson's default), as in every lab measurement up to 2026-10-15; only to reproduce those. Image only, combines with any variant | No (same code, another build) |

## Medições

```bash
# uma corrida "do zero" (derruba o lab, captura desde o arranque, mede CPU/memória, arranca o UE)
[VARIANTE=sem-scp] ./scripts/capturar-registo.sh <pasta> corrida1
./scripts/analisar.py <pasta>/corrida1.pcapng            # métricas -> corrida1.metricas.json

# experiência completa: N corridas alternadas baseline/variante + comparação
./scripts/experiencia.sh ../notes/experiencias/<data>-<variante> <variante> 5
./scripts/comparar.py <pasta>/baseline <pasta>/<variante> [--md resultados.md]

# cenário "fábrica" (S2): dispositivos que transmitem e adormecem pelo meio
[VARIANTE=sem-scp] N_UES=20 PERIODO=30 DURACAO=300 \
  ./scripts/cenario-fabrica.sh <pasta> corrida1
./scripts/analisar-fabrica.py <pasta>/corrida1.pcapng    # -> corrida1.fabrica.json

# população mista, fase de aprendizagem e vítimas (experiência do T3512 dinâmico)
VARIANTE=t3512-dinamico N_UES=20 POPULACAO="30:10 900:10" APRENDIZAGEM=1800 DURACAO=3600 \
  VITIMAS="30:2 900:2" ./scripts/cenario-fabrica.sh <pasta> corrida1
./scripts/analisar-t3512.py <pasta>/corrida1.meta          # por classe e vítimas -> corrida1.t3512.json

# procedimentos isolados, 1 dispositivo: acordar pela rede (paging) e perda de rede com regresso
# antes/depois do desregisto implícito (tc netem no UE); mensagens por acontecimento
[N=5] [CORRIDAS="paging regresso"] ./scripts/medir-grupo1.sh <pasta>
./scripts/analisar-grupo1.py <pasta>/paging.pcapng
[N=3] ./scripts/medir-grupo2.sh <pasta>                      # segunda sessão PDU e libertação
./scripts/analisar-grupo1.py <pasta>/sessoes.pcapng

# história completa de uma fábrica de 3 dispositivos (variante fabrica3, tempo acelerado, ~21 min)
./scripts/historia-fabrica.sh <pasta>
./scripts/analisar-historia.py <pasta>/historia.pcapng       # -> historia.historia.json

# perfil de CPU do ciclo acordar/adormecer (perf com DWARF num contentor auxiliar, images/perf/)
docker build --build-arg BASE=core-simplified/open5gs:v2.8.0-o2 -t core-simplified/perf:o2 images/perf   # e :o0 com BASE=...:v2.8.0
[IMAGEM=o2] [VARIANTE=sem-scp|baseline] ./scripts/perfil-ciclo.sh <pasta> <nome>
./scripts/analisar-perfil.py <pasta>/<nome>.meta              # µs de CPU por ciclo, por categoria

# fase 1 (dispositivos ausentes): memória por dentro das funções (gdb no contentor perf: heap talloc,
# mallinfo2, pools), perda de cobertura com tc netem; corridas frota, dl, ausencia, manutencao,
# reinicio, ciclos e reinicio-core (reinício do core inteiro, fase 1b; descritas no cabeçalho)
[N=100] [CORRIDAS="frota dl"] [AMF_VARIANTE=fase1 BRACO=0009] ./scripts/medir-fase1.sh <pasta> [sufixo]
./scripts/analisar-fase1.py <pasta>/<nome>.meta              # tabelas por amostra, CPU, latência, logs
./scripts/analisar-grupo1.py <pasta>/<nome>.pcapng           # mensagens por acontecimento

# fase 2 (mobilidade): dois gNBs do UERANSIM na mesma TA (paging, mudança de célula em idle e ligado)
./scripts/testar-dois-gnb.sh <pasta>
# handover Xn e N2 com o PacketRusher (imagem: no clone ../PacketRusher, tag v2.0.0,
#   docker build -f docker/Dockerfile --build-arg VERSION=v2.0.0 -t core-simplified/packetrusher:v2.0.0 .)
[N=10] ./scripts/medir-handover.sh <pasta>                   # mensagens, latência no core, pings perdidos
```

**Build -O2 (desde 2026-10-15).** Até essa data a imagem do Open5GS foi compilada com o buildtype por
omissão do meson ("debug", -O0, imagem `core-simplified/open5gs:v2.8.0`). As contagens de mensagens não
dependem disso; o CPU sim (−19% por ciclo com -O2). A baseline passou a ser
`core-simplified/open5gs:v2.8.0-o2` (`docker compose build` já passa os `MESON_ARGS`). Para reproduzir
as medições antigas: variante `o0` (só troca a imagem; combina com qualquer outra).

**Dois cenários:**

| | O que é | Para que serve |
|---|---|---|
| S1 "arranque" | N UEs registam-se e ficam ligados (`capturar-registo.sh`) | Comparável com tudo o que já medimos e com a literatura |
| S2 "fábrica" | Temporizador de inatividade ligado; cada dispositivo transmite de PERIODO em PERIODO segundos durante DURACAO | O realista: é o ciclo que domina a carga de uma rede industrial |

**Duas referências**, reportadas lado a lado em cada experiência: **Open5GS por omissão** (referência
externa, para os totais acumulados) e **sem SCP** (base de trabalho, para o ganho da SCP não
contaminar cada passo novo).

Métricas por corrida: mensagens NGAP e pedidos/mensagens SBI por fase (arranque, registo, sessão PDU),
pedidos de gestão na NRF, latência do lado do core, bytes por interface (em repouso e com UE),
CPU e memória por serviço (lidas nos cgroups do host; CPU "líquida" = janela com UE − janela em repouso).

A análise usa a imagem `core-simplified/tshark:jammy` (`images/tshark/`), para não instalar nada no host.
(`scripts/analisar-captura.sh` é a versão anterior, usada na validação de `notes/registo/02-captura.md`.)

## Ficheiros

- `images/` — Dockerfiles em duas fases (build + runtime).
- `config/` — configurações baseadas nos templates do upstream; só mudam endereços
  (e o logging do Open5GS vai só para stdout).
- `scripts/` — criação da `ogstun` no UPF e registo de assinantes.
