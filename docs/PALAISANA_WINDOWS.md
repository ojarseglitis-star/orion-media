# ORION priekšskatījums operētājsistēmā Windows — 3 soļi

Viss notiek tikai jūsu datorā: nekas netiek augšupielādēts vai publicēts, un nav vajadzīgas API atslēgas vai maksas pakalpojumi.

## 1. Vienreizēja uzstādīšana

Atveriet **PowerShell** un izpildiet:

```powershell
winget install --id Python.Python.3.12 -e
winget install --id Gyan.FFmpeg -e
winget install --id Git.Git -e
```

Pēc tam aizveriet PowerShell un atveriet to no jauna, lai tiktu atjaunināts `PATH`.
Pārbaude: `python --version` un `ffmpeg -version` abas parāda versiju.

## 2. Lejupielādējiet kodu

```powershell
cd $HOME\Documents
git clone https://github.com/ojarseglitis-star/orion-media.git
cd orion-media
git checkout feat/001-render-pilot
```

Ja mape jau ir, pietiek ar `git pull`.

## 3. Palaidiet

Failu pārlūkā (Explorer) veiciet dubultklikšķi uz **`render_preview.cmd`** vai izpildiet PowerShell logā:

```powershell
.\render_preview.cmd
```

Skripts pārbauda, vai ir uzstādīti Python un FFmpeg, palaiž testus, izveido `output\video.mp4` un atver to.
Tas aizņem apmēram 1–2 minūtes.

Rezultāts: `output\video.mp4` — 1080×1920, 30 kadri/s, 43 s, ar zīmi **SILENT PREVIEW** (bez skaņas, nav paredzēts publicēšanai).
Blakus tiek izveidoti `captions.srt`, `script.txt`, `storyboard.md`, `metadata.json` un `render.json` (kontrolsummas un statuss).

## Ar ierunātu tekstu (pēc izvēles)

Vajadzīgs jūsu pašu vai licencēts WAV fails, ne garāks par 43 s:

```powershell
ffmpeg -i balss.m4a -c:a pcm_s16le -ar 48000 balss.wav
python render.py content\pilot.json output --narration balss.wav --narration-license "Ierunāja Ojārs, 2026"
```

## Ja kaut kas neizdodas

| Ziņojums | Ko darīt |
| --- | --- |
| `Python ... not found` | Uzstādiet Python (1. solis) un atveriet jaunu logu |
| `ffmpeg not found` | `winget install --id Gyan.FFmpeg -e`, tad atveriet jaunu logu |
| `Tests failed` | Nokopējiet loga tekstu un ielieciet to komentārā pie PR #4 |
| `Unsupported characters` | Ekrāna fontā nav latviešu garumzīmju; tekstā `content\pilot.json` izmantojiet angļu valodu |

Detalizētāka FFmpeg uzstādīšanas instrukcija (angliski): [WINDOWS_FFMPEG.md](WINDOWS_FFMPEG.md).
