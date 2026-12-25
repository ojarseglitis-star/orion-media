# ORION MEDIA 2.0 — Lessons learned / kļūdu reģistrs
2026-12-10. Īpašnieka pieprasījums: saglabāt projekta kļūdas un nepieļaut atkārtošanos. Dzīvs dokuments, nevis apgalvojums, ka visas iespējamās kļūdas ir atklātas. Statusi: INCIDENT (pierādīta kļūda), PROCESS (novērota procesa problēma), RISK (vēl nepierādīta kļūda vai ierobežojums). Labojuma esamība ≠ verificēts release.

| ID | Tips | Notikums / pierādījums | Obligātā profilakse un pārbaude |
|---|---|---|---|
| OR-001 | INCIDENT | PR #4 sākotnēji pieņēma saīsinātu WAV: galvene 24000 kadri, faktiski 8000. Claude labojums 12d3601. | Nolasīt faktiskos PCM datus, salīdzināt ar galveni; test_truncated_wav_rejected. |
| OR-002 | INCIDENT | PR #4 43.25 s WAV pieņemts 43 s video, atrim nogrieza runu. Claude labojums 12d3601. | Noraidīt pārsniegumu, nepazaudēt runu; test_any_overrun_rejected un test_exact_length_accepted. |
| OR-003 | INCIDENT | PR #4 render kļūme atstāja jaunu scenāriju/SRT ar vecu MP4/manifesta hash. Labojums 12d3601. | Staging un pilnas pakotnes validācija; test_failed_rerender_keeps_previous_package_intact. |
| OR-004 | INCIDENT | PR #4 atkārtoti reproducēta jauktas pakotnes kļūda, ja os.replace neizdodas pēc dažu failu aizvietošanas. 22410f2 rollback, ad6614b trīs testi, dc3b6b9 CI. 3 izolētie testi PASS pēc autora ziņojuma. | Pārbaudīt kļūmi katrā aizvietošanas posmā, saglabāt backup, manifestu atjaunot pēdējo, bloķēt nederīgu izvadi. Crash-atomic un concurrent-writer garantija vēl nav pierādīta. Pārbaudīt Windows failu bloķēšanu. |
| OR-005 | PROCESS | 2026-12-10 pirms P0 pārslēgšanas 5 atvērti PR, 13 issues, neapvienota sistēma. | Maksimums 1 kritiskā ceļa integrācijas darbs + 1 neatkarīgs paralēls; pabeigšana pirms jaunas funkcijas. KPI = pārbaudīti un nodoti posmi. |
| OR-006 | PROCESS | Recenziju API saraksts neatspoguļoja Codex kopsavilkumus PR komentāros. Iepriekš kļūdaini ziņots, ka #5/#13/#15 recenzijas nav saņemtas. | Pārbaudīt reviews, inline threads, top-level komentārus (review receipt/summary), autoru, aktuālo head SHA un unresolved; code review nav atsevišķa security review vai testu apliecinājums. |
| OR-007 | PROCESS | Testi sagatavoti, bet #5/#15 izpilde nebija verificēta; #13 sākotnējais CI 4/4, renderer absent. | Nolasīt konkrētā SHA CI run/log un testu skaitu, skipped, vidi; 0 tests vai neparedzēts skip = fail. Neapgalvot plašāku pārklājumu. |
| OR-008 | RISK | Linux render testi un dokumentēta Windows palaišana, Windows faktiski nav testēts. | Atsevišķi testēt Windows un FFmpeg versiju, failu ceļus, locks, palaišanu. |
| OR-009 | PROCESS | Vizuālais un eSpeak audio demonstrējums atsevišķā rendererī nav PR #4 E2E pierādījums. | Atšķirt demonstrējumu, reproducējamu koda testu, integrāciju, izvietošanu un ekspluatāciju. Norādīt avota SHA. |
| OR-010 | PROCESS | ORION ikdienas automatizācija bija paused; atjaunota 2026-12-10. | Pārbaudīt is_enabled, next/last run, rezultātu un faktiskās aģentu tiesības; komentārs/issue nav aģenta izpilde. |
| OR-011 | PROCESS | Sākotnējā Codex konfigurācijas laikā īpašnieks ieslēdza automatic review citam repo; pēc tam apstiprināja ORION. Issue #2 arī ziņoja par nepieciešamu vidi. | Pārbaudīt pareizo repo, vidi un reālu recenziju; nepārprasīt jau apstiprinātu konfigurāciju bez jauna pierādījuma. |
| OR-012 | PROCESS | Telegram BotFather sākotnēji tukšs/nederīgs username; vēlāk screenshot apstiprināja @OrionMediaControl_bot. | Pārbaudīt konkrēto botu ar getMe, lietotāja un privātā čata ID; tokeni tikai lokāli, vienreizēja pairing, mock negatīvie testi. Dzīvs savienojums vēl nav apstiprināts. |
| OR-013 | RISK | Piper modeļa/training datu licences nav vienādas; eSpeak demonstrācija nav profesionāla balss. | Pārbaudīt precīzu modeli, versiju, SHA, komerciālās izmantošanas un attiecinājuma noteikumus; nepublicēt bez licences. |
| OR-014 | RISK | SRT ainu laiki nav runas līmeņa sinhronizācija; eSpeak 10 fragmenti pēc segmenta ilguma nav Whisper verifikācija. | Mērīt audio, pārbaudīt SRT robežas un runas atbilstību, vizuāls QA; neapgalvot vārdu līmeņa saskaņu bez pierādījuma. |
| OR-015 | RISK | Ollama loopback/inventory nepierāda servera offline režīmu; n8n/SAMO/Claude dispečers nav faktiski verificēti. | Opt-in lokāls modelis, pārbaudīt digest/licenci, offline konfigurāciju, runtime, piekļuves un izmaksas; bez privāta koda eksporta un automātiska pull. |
| OR-016 | PROCESS | Ieplānotie uzdevumi, dokumenti un novērtējuma procenti nav gatava produkta pierādījums. | Uzrādīt faktiskus artefaktus, pārbaudītas saites, statusus un mērāmus pieņemšanas kritērijus; procentus marķēt kā aplēsi. |

| OR-017 | INCIDENT | PR #4 CI run 48638770347, job 149482270249: preflight failed on missing FFmpeg before any tests ran. Original workflow assumed runner tooling. Fix in 02a819e provisions Ubuntu FFmpeg only if needed. Full CI still pending. | Explicitly provision/check tools on clean runner, use trusted OS packages, record versions, fail on missing tools or skipped tests; verify actual run and cost/time. |

## Pierādījumi
- PR #4: https://github.com/ojarseglitis-star/orion-media/pull/4 ; rollback pierādījums https://github.com/ojarseglitis-star/orion-media/pull/4#issuecomment-7599253737 ; aktuālā Codex code review https://github.com/ojarseglitis-star/orion-media/pull/4#issuecomment-7599302017 .
- PR #5 review https://github.com/ojarseglitis-star/orion-media/pull/5#issuecomment-7544605622 ; PR #13 review https://github.com/ojarseglitis-star/orion-media/pull/13#issuecomment-7558417792 ; PR #15 review https://github.com/ojarseglitis-star/orion-media/pull/15#issuecomment-7564937809 .
- CI 4/4, zero skipped: https://github.com/ojarseglitis-star/orion-media/actions/runs/48350904767 ; issue #2 https://github.com/ojarseglitis-star/orion-media/issues/2 .
- Demonstrējumi: https://github.com/ojarseglitis-star/orion-media/issues/1#issuecomment-7589043870 ; https://github.com/ojarseglitis-star/orion-media/issues/16#issuecomment-7597536553 .
- Uzdevumu vadības centrs: https://chatgpt.com/space/page_2a3a1db87e4c8191ba125151f9d0afe6 .
## Obligātā darba procedūra
Pirms katra uzdevuma lasīt AGENTS.md un šo reģistru, identificēt attiecināmos OR-ID, pārbaudīt esošos uzdevumus/PR. Katram jaunam incidentam saglabāt datumu, pierādījumu, ietekmi, cēloni (vai nezināms), labojumu, regresijas testu, SHA, testa rezultātu, statusu un atkārtotas pārbaudes vajadzību. Ja nav piekļuves vai pierādījuma, skaidri norādīt. NODOŠANA: attiecināmie OR-ID, testi, review, nezināmais, nākamais lēmums. Nesaglabāt tokenus, sensitīvus logus vai privātas ziņas. Neapvienot un nepublicēt bez īpašnieka apstiprinājuma. Šis reģistrs papildināms esošā darba zarā vai apstiprinātā dokumentācijas PR; nevairot PR tikai reģistra dēļ.

## 2026-12-16 — OR-018, OR-017 un OR-014
PR #4 un main neatkarīgi pievienoja python-ci.yml. Konflikta dēļ nebija jaunas CI izpildes. cc4abb4c6ace1994d386ced872529422d8a42039 saglabā FFmpeg instalēšanu un abu zaru testus. https://github.com/ojarseglitis-star/orion-media/actions/runs/49663242756 — 67/67, 0 izlaisti. Turpmāk pārbaudīt mergeable, precīzo head un izlaistos testus. Windows lokāli nav FFmpeg, api.telegram.org DNS neizdevās. Diviem Windows Media Foundation priekšskatījumiem identiski mdat un SRT, MP4 metadati atšķiras. Frāžu WAV robežas nav vārdu laiki. Jaunajam animācijas kodam vajadzīgs atsevišķs CI un recenzija. Balss komerctiesības un dzīvais bota savienojums neapstiprināti.

## 2026-12-22 — OR-019 un OR-020 (issue #8)
- OR-019 INCIDENT. `engine.py`, palaists atsevišķi, pieņēma ainas tekstu ar rindu pārtraukumiem vai `-->`, un `captions.srt` varēja rasties viltotas vai sadalītas subtitru rindas. `render.py` rindu pārtraukumus jau noraidīja fonta pārbaudē, bet `-->` pieņēma. Labojums 8a64c7eec37750cb61101744180dff262b086f87; regresija `test_text_that_would_break_srt_rejected` pirms labojuma krita visos 6 gadījumos.
- OR-020 INCIDENT. Telegram sasaistes termiņu pārbaudīja tikai pirms `getUpdates`, tāpēc kodu, kas pienāca gaidīšanas laikā pēc 180 s, pieņēma. Ietekme maza, jo kods ir nejaušs un vienreizējs. Labojums tajā pašā commit; regresija `test_code_arriving_after_deadline_rejected` pirms labojuma krita.
- Pārbaude: Linux, Python 3.13.18, FFmpeg 6.1.1-3ubuntu5, 82/82, 0 izlaisti. GitHub CI šim zaram nav palaists, neatkarīgas recenzijas nav. Windows un dzīvais Telegram nav pārbaudīti.

## 2026-12-22 — OR-021, OR-022 un OR-023
- OR-021 INCIDENT, atvērts. `gravity.py`: ja FFmpeg kodēšanas laikā apstājas (piemēram, pilns disks), lietotājs redz `BrokenPipeError`, nevis `RenderError`. Reproducēts uz 9f5bd04 ar skriptu no `docs/AUDIT_2026-12-22_LV.md`. Labojuma un regresijas testa vēl nav.
- OR-022 INCIDENT, atvērts. Pēc piespiedu apturēšanas vai strāvas zuduma `render.py` atstāj `.orion-staging-*` un `orion-frames-*` mapes; `film.py` līdzīgi atstāj `.orion-film-*`. Iepriekšējā gatavā pakotne netiek bojāta. Pagaidām mapes jādzēš ar roku, kad renderēšana nenotiek.
- OR-023 INCIDENT, izlabots pirms PR pārskatīšanas. `film.py` sākotnēji noraidīja klipu ar sRGB pārneses atzīmi, ko FFmpeg pieliek no PNG kadriem veidotam video. Sintētiskie testi to neatklāja, jo tiem krāsu atzīmju nebija; atklāja izmēģinājums ar īstu renderētu attēlu. Regresija `test_srgb_transfer_is_accepted`. Profilakse: katru jaunu ievades pārbaudi izmēģināt ar īstu failu.

## 2026-12-23 — OR-024 (issue #22)
- OR-024 INCIDENT. Atsākot 3D renderēšanu, skripts jau gatavus kadrus uzskatīja par bojātiem un piecus renderēja vēlreiz. Cēlonis: failu glabātuve katram PNG pievieno izcelsmes metadatu bloku `caBX`, tāpēc mainās faila SHA-256, bet ne attēls. Labojums: kadru pārbauda pēc attēla datiem, nevis visa faila; regresija `test_resume_repeats_missing_and_damaged_frames`. Visu 120 kadru attēli pārbaudīti un ir neskarti. Pievienotos metadatus neizņemt.

## 2026-12-24 — OR-025 (PR #26)
- OR-025 INCIDENT, atrasts Codex pārbaudē pirms apvienošanas. `g01_frame_test.py --frames` pilna klipa mapē pārrakstīja `frames.json`, tāpēc nākamā `--animation` palaišana būtu no jauna renderējusi 117 gatavus kadrus. Cēlonis: esošo sarakstu ielasīja tikai ar `--animation`, un tests pārbaudīja `pending()`, nevis `main()`. Labojums: sarakstu ielasa un pārbauda vienmēr; regresija `test_selected_frames_keep_the_record_of_a_full_render` pirms labojuma krita. Profilakse: jaunu režīmu pārbaudīt caur `main()` mapē, kur jau ir rezultāti.

## 2026-12-24 — OR-026 un OR-027 (issue #22)
- OR-026 INCIDENT, izlabots. Filmas renderēšana apstājās, jo kadru rezerves kopijas (ap 10 GB) piepildīja koplietojamo mapi (`errno 28`, lai gan `df` rādīja brīvu vietu) un kopēšanas kļūda apturēja visu darbu. Gatavie kadri nezuda. Profilakse: `make_clip.py` rezerves kopijas neveido; kopēšanu veic atsevišķi, un tās kļūda nedrīkst apturēt renderēšanu.
- OR-027 INCIDENT, izlabots pirms commit. `make_clip.py` visi CI testi bija zaļi, bet īstā palaišana krita, jo `OpenEXR.File` nepieņem `Path`. Cēlonis: testi aizvieto `post.py`. Regresija `test_encoder_reads_real_frames` failā `check_scene.py` (vajag `bpy`, CI to nepalaiž). Profilakse: ja CI testi aizvieto renderētāju, pirms PR vismaz vienu klipu izveidot ar īsto.

## 2026-12-24 — OR-028 (PR #30)
- OR-028 INCIDENT, izlabots pirms PR. `facts.py`, saglabājot tīmekļa lapu kā tekstu, izmeta augšrakstus, tāpēc "10^5 cikli" kļuva par "10 cikli" un pierādījumā būtu nepareizs skaitlis. Mākslīgie testi to neatklāja; atklāja īsta Wikipedia lapa. Labojums: izmet tikai atsauču augšrakstus; regresija `test_page_is_saved_once_as_text`. Profilakse: teksta ieguvi izmēģināt ar īstu lapu.

## 2026-12-25 — OR-029 un OR-030 (pirmā filma par jaunu tēmu)
- OR-029 INCIDENT, izlabots. Runas pārbaude `--whisper` krita ar `TypeError`, jo faster-whisper 1.2.1 neder kopā ar jaunāku PyAV. Labojums: skaņu nolasa FFmpeg. Pārbaudīts ar īstu modeli; CI to nepalaiž.
- OR-030 RISK. Lokālais modelis (Qwen3 4B) no citāta par gadu desmitiem ilgu kalpošanu uzrakstīja, ka spararati enerģiju glabā gadu desmitiem. Citāts bija īsts, tāpēc `facts.py` to pieņēma. Profilakse: pirms renderēšanas `facts.md` izlasa cilvēks; `production` bez `approve` nesākas.
