# ORION MEDIA Telegram — izmēģinājums Windows

Šis ir izstrādes zars, kas balstās uz PR #4. Nav apvienots ar main un nepublicē YouTube. Vajadzīgs Python 3.10+; Telegram daļai nav papildu Python bibliotēku. Video renderēšanai nepieciešams FFmpeg.

1. Izmanto šī zara Code > Download ZIP. Atarhivē un atver PowerShell projekta mapē (tur, kur telegram_control.py).
2. Ja nepieciešams video, palaid render_preview.cmd. Ja renderēšana nav iespējama, Telegram /status tik un tā strādā.
3. Palaid `python telegram_control.py` (vai `py telegram_control.py`).
4. Ievadi tieši @OrionMediaControl_bot tokenu lokālajā slēptajā uzvednē. Nekad nesūti tokenu čatā vai GitHub. Skripts pārbauda bota lietotājvārdu ar getMe; tokenu nesaglabā.
5. Telegram privātajā sarunā ar @OrionMediaControl_bot nosūti PowerShell parādīto svaigo /pair komandu 3 minūšu laikā. Nesūti šo kodu citam cilvēkam. Pēc savienošanas sūti /status un /preview. Pēc video saņemšanas izmanto tajā norādīto vienreizējo /approve vai /reject komandu.
6. Lēmums saglabājas lietotāja mājas mapē .orion-media/decision.json, piesaistīts video SHA-256. Tas ir tikai pēdējais iekšējais lēmums, nevis publicēšanas atļauja.
7. Atstāj PowerShell atvērtu. Ctrl+C aptur. Katru restartu jāievada tokens un jāveic savienošana no jauna (vai tokenu nodrošina lokāls ORION_MEDIA_TELEGRAM_TOKEN vides mainīgais). Šai versijai nav automātiskas atjaunošanās pēc tīkla kļūdas; restartē manuāli. Apturi citus procesus, kas izmanto tieši šo botu. Crypto Radar botu nemaini.

Drošība: ignorē citas personas un grupas, apstiprinājumi beidzas pēc 15 minūtēm un ir vienreizēji; video jāsakrīt ar render.json SHA-256. Sūta tikai fiksēto output/video.mp4, tikai pēc īpašnieka /preview, līdz 49 MB. Nekādas ārējas publicēšanas. Telegram privātais čats nav end-to-end šifrēts, tāpēc neizmanto sensitīviem video.

Testi: `python -m unittest discover -s tests -p test_telegram_control.py -v`. Testi izmanto viltotu API un nesūta pieprasījumus. Dzīvā savienojuma pārbaude jāveic īpašnieka datorā.
