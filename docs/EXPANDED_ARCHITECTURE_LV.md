# ORION MEDIA 2.0 — paplašinātā arhitektūra v1
2026-12-09 · īpašnieka apstiprināts virziens · ieviešanas plāns, nevis uzstādītu rīku saraksts.

## Bāze un avoti
STREETWORK paraugs (tikai lasīts): issues #24 security, #25 Dependabot, #26 browser CI, #27 Lighthouse, #28 n8n hub, #29 observability, #18 dispatcher. https://github.com/ojarseglitis-star/streetwork/issues/24 (pārējie numuri analogi). ORION: main ir offline editorial MVP; PR #4 render, PR #5 stacked Telegram; abi atvērti. Nekādas izmaiņas STREETWORK. AGENTS.md un CLAUDE.md paliek spēkā.

## Lomas un robežas
Ojārs apstiprina merge, publicēšanu, izmaksas un ārējo datu nodošanu. ChatGPT plāno un uztur issues. Claude īsteno atsevišķus uzdevumus ar testiem un PR; Codex neatkarīgi recenzē konkrēto head SHA. GitHub ir vienotais darba reģistrs. Telegram tikai statusi, privāts priekšskatījums un iekšējs lēmums. ChatGPT esošā dienas automācija paliek aktīva; Claude dispečera faktiskā konfigurācija vēl jāpārbauda. Nekādu autonomu merge, deploy, publish, maksas API vai noslēpumu.
Katrs issue: prioritāte, izpildītājs, atkarības, failu apjoms, pieņemšanas kritēriji, izmaksu/datu robežas. Zars no aktuālā main; nebalstīt uz nepabeigtiem PR, izņemot skaidri dokumentētu atkarību (esošais PR #5). Draft PR, testu pierādījumi, NODOŠANA, @codex review. Neapvienot bez īpašnieka apstiprinājuma; ja review nav pieejams, atzīmēt.

## Ieviešanas slāņi
1. P0: CI Python/FFmpeg; lokālie Gitleaks, Semgrep CE, actionlint; OSV tikai tad, kad ir pārbaudāms atkarību manifests; nesūtīt kodu vai noslēpumus ārēji. Piespraust Actions pilnam SHA; read-only, bez pull_request_target, secrets, OIDC; sintētiski dati, rediģēti logi, īslaicīgi privāti artefakti. Mērķis <=8 min/run; timeout <=15 min; concurrency; nepārsniegt bezmaksas kvotu.
2. P1: Dependabot GitHub Actions, Python pip tikai ja manifests faktiski eksistē. Bez Renovate dublēšanas, bez automātiskas merge; atkarību ievainojamības pārbaudīt atsevišķi.
3. P0: media E2E (Playwright/axe analogs) — editorial JSON, avoti, SRT, MP4, ffprobe, audio, fail-closed, Telegram mock, hash, apstiprinājums un noraidījums, bez dzīviem akreditācijas datiem.
4. P1: media quality/performance (Lighthouse analogs) — render wall time, video izmērs, ilgums, kodeks, audio klātbūtne, subtitru robežas, avotu/licenču manifests; fiksēts sintētisks pilots, baseline pirms regresijas sliekšņiem. Playwright/axe/Lighthouse tikai ja rodas lokāls web UI.
5. P2: n8n Community Edition neaktīvs lokāls šablons: GitHub normalizēts PR/CI/issue notikums -> filtrs -> dedupe (repo, PR, SHA, statuss) -> latvisks kopsavilkums. Telegram nosūtīšana izslēgta. GitHub Projects privāts board tikai pēc tiesību un izmaksu pārbaudes; issues paliek autoritatīvi. Webhook autentifikācija/replay aizsardzība; ja nav droša, bez webhook. Neizvietot, nepieslēgt kontus; atsevišķs ORION bots. n8n neaizstāj esošās automācijas pirms verifikācijas.
6. P2: observability plāns: OpenTelemetry vendor-neutral; lokāli strukturēti sanitizēti notikumi, render ilgums/kļūdas, rindas garums, pēdējais veiksmīgais darbs, paziņojumu kļūdas. Nekādu tokenu, chat ID, pairing kodu, scenāriju, failu pilnu ceļu vai privātu datu eksportu. Sentry tikai salīdzinājums; bez konta/SDK/ārējās telemetrijas.
7. P3: OpenHands (rezerves izstrāde), Ollama/Jan (lokālie modeļi), Google Antigravity (alternatīva izstrāde), NotebookLM (publisku/atļautu avotu analīze). Vēl neinstalēt, nepieslēgt privāto kodu vai kontus. Izmērīt RAM/CPU/elektrību un kvalitāti pirms lēmuma. Claude/Codex nedublēt.

## Satura ražošanas konveijers
Izpēte un avoti -> oriģināls scenārijs -> faktu/mediju tiesību pārbaude -> SRT un storyboard -> FFmpeg render -> ffprobe/hash un QA -> Telegram priekšskatījums -> īpašnieka iekšējs lēmums -> atsevišķi apstiprināta publicēšana nākotnē -> analītika. Melnraksts vienmēr publication_ready=false, apstiprinājums piesaistīts SHA. Nekādas auto-publicēšanas.
## Izmaksas un aktivizācija
0 EUR jaunu abonementu; GitHub Actions kvota, tīkla lietošana, aparatūra un elektrība nav beznosacījumu bezmaksas. Pārbaudīt licences, aktuālās versijas, kvotas un drošību pirms konfigurācijas. Sākumā lokāli, viens mazs PR katram darbam; skaidri nošķirt konfigurāciju, sekmīgu testu un faktisku aktivizāciju. Vispirms pabeigt PR #4/#5; pārējais neatkarīgi no main vai pēc atkarības merge. Bez rīku instalēšanas ārpus apstiprināta PR.
