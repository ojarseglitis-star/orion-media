# Python CI — AUTO 1, pirmais posms

Šī konfigurācija pārbauda esošo offline Python MVP. Palaidieni: PR ar Python/satura/workflow izmaiņām, push uz main un manuāli (pēc apvienošanas). Viens Ubuntu 24.04 runner, 10 min timeout, novecojušu PR palaidienu atcelšana. Checkout v6.1.0 piesprausts pilnam SHA (https://github.com/actions/checkout/commit/d23441a48e516b6c34aea4fa41551a30e30af803), contents:read, persist-credentials:false, bez secrets un pull_request_target. Nekādi jauni pip/apt instalējumi vai artefaktu augšupielāde.

Ja render.py ir klāt, ffmpeg un ffprobe ir obligāti; ja nav, žurnālā skaidri norāda ka renderēšana netiek testēta. Nulle atklātu testu, neveiksmīgs tests vai izlaists tests ir kļūme. Testu apjoms mainīsies pēc PR #4 un #5 apvienošanas. Pagaidām nevar uzskatīt par video/Telegram pilnas integrācijas pārbaudi. Pirms šo PR apvienošanas atjaunot zarus ar CI un pārbaudīt faktisko izpildi.

Lokāli: python -m unittest discover -s tests -v. GitHub Actions rezultāts jāpārbauda konkrētajam head SHA. Runner versijas un ilgums jāreģistrē pēc pirmās izpildes. Bezmaksas minūšu atlikums nav verificēts; nepieslēgt norēķinus. Ja kvota nepietiek, atstāt lokālo testēšanu un prasīt lēmumu. Rollback: īpašnieka apstiprināts revert, nevis vēstures pārrakstīšana.

Atlikums issue #6: atsevišķs drošības workflow Gitleaks, Semgrep CE, actionlint un OSV tikai pie reāla manifesta; pārbaudītas versijas un licences, bez privātā koda eksporta. Šis PR #6 neaizver. Avots: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax.
