# Ražošanas cikls: no tēmas līdz melnrakstam (`cycle.py`)
Viena komanda izpilda visus soļus un pēc pārtraukuma turpina, kur palika. Neko nepublicē. Maksas pakalpojumus neizmanto.

```powershell
python cycle.py run content/gravity                    # preview
python cycle.py run content/gravity --mode production --clips MAPE_AR_GATAVIEM_KLIPIEM
python cycle.py status content/gravity
python cycle.py approve content/gravity                # tikai īpašnieks, terminālī
```

| Solis | Kas notiek | Programma |
|---|---|---|
| Izpēte | Saglabā avotu tekstu; ja avotu nav, atrod Wikipedia rakstus | `facts.py` |
| Scenārijs | Izmanto tavu `script.json` vai raksta ar lokālu Ollama modeli | `local_ai.py` |
| Fakti | Citātam avotā jābūt vārds vārdā, katram skaitlim vajag citātu vai aprēķinu, teksts nedrīkst būt norakstīts | `facts.py` |
| Balss | Supertonic 3 F1, teikumu laiki | `narrate.py` |
| Skaņa | Mūzika un efekti no koda, -14 LUFS | `sound.py` |
| 3D ainas | Sagataves vai filmas pašas ainas, ar atsākšanu | `blender/<renderer>/make_clip.py` |
| Montāža | Pārejas, subtitri, licences | `film.py` |
| Kvalitāte | Attēls, skaņa, subtitri, avoti; pēc izvēles runas pārbaude ar `--whisper` | `quality.py` |
| Eksports | MP4, SRT, `fakti.md`, `LICENCES.md`, kadru pārskats | mape `export/` |

Pirms `production` un `cinematic` renderēšanas īpašnieks izlasa `work/facts.md` un ar `approve` ieraksta filmas nosaukumu. Ja scenāriju maina, jāapstiprina vēlreiz. Programma nepārbauda, vai citāts tiešām nozīmē to, ko saka teikums; tas jāizlasa cilvēkam.

## Uzstādīšana
Python 3.13 un FFmpeg ar `drawtext`, tad `pip install -r requirements-media.txt -r blender/stage/requirements.txt`. Balss modeli vienreiz lejupielādē ar komandu, kas ir faila `narrate.py` sākumā. Ja Blender ir citā Python vidē, tās `python` ceļu ieraksta mainīgajā `ORION_BLENDER_PYTHON`.

## Jauna filma
Mapē ieliek `brief.json`:
```json
{
  "topic": "How flywheels store energy",
  "sources": ["https://en.wikipedia.org/wiki/Flywheel_energy_storage"],
  "seconds": 45,
  "model": {"tag": "MODELIS:TAG", "digest": "SHA256", "license": "modeļa lapa un licence"}
}
```
- Bez `model` pašam jāuzraksta `script.json`; paraugs ir `content/gravity/script.json`. Ainas `shot` ir `{"renderer": "stage", "spec": {...}}`, un visas `spec` iespējas ir faila `blender/stage/spec.py` sākumā.
- PDF vai nepieejamas lapas tekstu saglabā ar roku: `python facts.py add MAPE/work/sources ADRESE teksts.txt`.
- `cues.json` nav obligāts. Bez tā skaņu ieplāno pēc ainu garuma; `ambience` failā `brief.json` katrai ainai var izvēlēties `wind`, `water` vai `none`. Pilns paraugs ir `content/gravity/cues.json`.

## Robežas
- Spararatam, zobratiem un turbīnai piemērots fons ir `"backdrop": "hall"` (mašīnzāle). Vēja ģeneratoram un baterijām der `trees`.
- Priekšskatījuma kadrs uz 4 kodoliem bez GPU prasa ap 4 s laukā un ap 6,5 s mašīnzālē, tāpēc 32 s filma renderējas 1 līdz 2 stundas. `production` kadrs prasa no 13 s (diagramma) līdz 54 s (mašīnzāle), tātad tādai pašai filmai vajag ap 10 stundām. Pārtrauktu darbu var turpināt.
- Sīkāk izstrādātas ir piecas sagataves: spararats, zobrati, turbīna, vēja ģenerators un baterija. Pārējām septiņām ir jaunie materiāli, bet vecā forma.
- Sagataves ir vienkāršākas par gravitācijas filmas ainām, un to ir 12, galvenokārt par enerģiju un mašīnām. Citai tēmai jāpievieno savi objekti (`objects`) vai jauna sagatave.
- `content/gravity` ainas renderē `blender/gravity_film` ([apraksts](GRAVITY_FILM_LV.md)). Ar `--clips` renderēt nevajag.
- Neliela modeļa teksts ir melnraksts, ko pirms filmēšanas jāpārlasa: tas mēdz sagrozīt nozīmi arī tad, ja citāts un skaitļi ir pareizi (OR-030).
- Runas pārbaudei ar `--whisper` vajag `pip install faster-whisper==1.2.1` un lokālu modeļa mapi.
- Pārbaudīts tikai Linux vidē, Windows nav.
