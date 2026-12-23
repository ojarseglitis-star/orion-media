# Video no gataviem 3D klipiem (`film.py`)
Saliek vienā melnrakstā lokālus klipus, piemēram, Blender renderējumus. Neko nepublicē un nesūta tīklā. Vajag Python 3.10+ un FFmpeg ([uzstādīšana](WINDOWS_FFMPEG.md)).

```powershell
python film.py filma.json output --mode preview
python film.py filma.json output --mode production --narration balss.wav --narration-license "avots un licence"
```

## Filmas apraksts
```json
{
  "title": "Gravity energy storage",
  "description": "Draft",
  "sources": ["https://www.energy.gov/cmei/water/pumped-storage-hydropower"],
  "profile": "landscape_1080p30",
  "scenes": [
    {
      "seconds": 8,
      "voice": "Teksts, ko lasa diktors.",
      "visual": "Ko redz kadrā.",
      "clip": {
        "file": "klipi/aina_01.mp4",
        "sha256": "64 mazie heksadecimālie cipari",
        "source": "Pašu Blender aina, aina_01.blend",
        "license": "Pašu darbs",
        "assets": [{"name": "sky.hdr", "source": "https://...", "license": "CC0"}]
      }
    }
  ]
}
```
- Klipu mape ir tā pati, kur atrodas JSON, vai `--media`. Ceļi ārpus tās tiek noraidīti.
- SHA-256: Windows `certutil -hashfile klips.mp4 SHA256`, Linux `sha256sum klips.mp4`.
- `assets` uzskaita klipā izmantotos HDRI, materiālus un modeļus. Ja tādu nav, raksti `[]`. Bez avota un licences video netiek veidots.
- Kopējais ilgums ir 5–90 s, viena aina 1–60 s.

## Profili un režīmi

| Profils | Izvade |
|---|---|
| `landscape_1080p30` | 1920×1080, 30 kadri/s |
| `landscape_1080p24` | 1920×1080, 24 kadri/s |
| `vertical_1080p30` | 1080×1920, 30 kadri/s |

| Režīms | x264 | Mazāki klipi |
|---|---|---|
| `preview` | veryfast, CRF 28 | Palielina, ja malu attiecība sakrīt |
| `production` | medium, CRF 18 | Noraida |
| `cinematic` | slow, CRF 14 | Noraida |

Režīms nosaka salikšanas un kodēšanas kvalitāti. 3D attēla kvalitāti (paraugu skaitu, izšķirtspēju) nosaka Blender aina.

## Klipa prasības
MP4 vai MOV, nemainīgs profila kadru skaits sekundē, BT.709 vai sRGB, vai bez krāsu atzīmes, bez rindpārleces. Klipam jābūt vismaz tik garam kā ainai; lieko beigu daļu nogriež un manifestā ieraksta abus kadru skaitus. Klipa skaņu neizmanto.

## Ko tas vēl nedara
- Pārejas, krāsu korekcija, mūzika un skaņas efekti.
- Subtitri nav iededzināti; `captions.srt` seko ainu, nevis runas laikiem.
- Attēlā nav uzraksta DRAFT. Melnraksta statuss ir tikai `render.json`, kur `publication_ready` vienmēr ir `false`.
- Pārtrauktu salikšanu sāk no jauna. Garo darbu, 3D kadru renderēšanu, atsāk Blender pusē ar numurētiem kadriem.
