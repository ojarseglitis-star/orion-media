# Gravitācijas filmas 3D ainas (`blender/gravity_film`)
Septiņas ainas 62 s filmai par gravitācijas enerģiju: `hook`, `charge`, `discharge`, `power`, `catch`, `scale`, `close`. Viena komanda izveido vienu gatavu klipu (1920×1080, 30 kadri/s, bez skaņas), ko pieņem [`film.py`](FILM_LV.md). Neko nepublicē un nesūta tīklā.

## Uzstādīšana
Vajag 64 bitu Python 3.13 un FFmpeg ar `drawtext` filtru ([uzstādīšana](WINDOWS_FFMPEG.md)). Blender atsevišķi nav jāuzstāda. Tas atnāk kā Python pakotne `bpy`, lejupielāde ir ap 340 MB.

```powershell
py -3.13 -m venv .venv-blender
.venv-blender\Scripts\python -m pip install -r blender/gravity_film/requirements.txt
```

## Palaišana
```powershell
.venv-blender\Scripts\python blender/gravity_film/make_clip.py --list
.venv-blender\Scripts\python blender/gravity_film/make_clip.py --scene charge --frames 1 150 --mode production --out output/kadri
.venv-blender\Scripts\python blender/gravity_film/make_clip.py --scene charge --mode production --out output/production
```

- `--list` parāda ainas un to garumu. Blender tam nav vajadzīgs.
- `--frames` saglabā tikai izvēlētos kadrus kā PNG. Ar to pārbauda izskatu pirms garas renderēšanas.
- Pēc pārrāvuma palaiž to pašu komandu. Derīgie kadri paliek, trūkstošos un bojātos rēķina no jauna.
- Ja pa vidu mainīts ainas kods vai Blender versija, komanda atsakās jaukt vecos kadrus ar jaunajiem. Tad vajag citu `--out` mapi.
- Rezultāts ir `<aina>.mp4` un `<aina>.json`. JSON lauku `clip` var likt `film.py` aprakstā bez izmaiņām. JSON uzraksta pēdējo, tāpēc, ja tas ir, klips ir pabeigts.
- Izejas kods 0 nozīmē gatavu klipu, 1 nozīmē kļūdu ar paskaidrojumu.

Ainu garums un kustība atbilst apstiprinātajam diktora tekstam. Citam garumam jāmaina `SCENES` failā `physics.py`.

## Režīmi un izmaksas
| Režīms | Izšķirtspēja | Paraugi pikselī | Laiks kadrā, 4 vCPU bez GPU |
|---|---|---|---|
| `preview` | 960×540 | 6 | 6–8 s |
| `production` | 1920×1080 | 8 | 20–50 s |
| `cinematic` | 1920×1080 | līdz 256 | 198 s (izmērīts viens kadrs) |

Visa filma `production` režīmā (1860 kadri) prasīja 16,5 h. Uz īpašnieka datora un uz Windows laiks nav mērīts.

## Faili
- `physics.py`: masa, ātrums, troses un kadrējumi. Visa kustība nāk no šejienes.
- `scene.py`, `hall.py`, `reservoir.py`, `people.py`: tornis, ģeneratoru zāle, ūdenskrātuves, strādnieki.
- `frames.py`: renderēšana pa kadriem ar atsākšanu. `post.py`: krāsas, putekļi, beigu teksts, MP4.
- `check_scene.py`: Blender testi, ko CI nepalaiž: `cd blender/gravity_film`, tad `python -m pytest -q check_scene.py`.
- `tests/test_gravity_film.py`: testi bez Blender, tos palaiž CI.

`blender/g01_frame_test.py` ir atsevišķa 5 s testa aina, un šis kods to neskar.

## Licences
| Kas | Kur | Licence | Avots |
|---|---|---|---|
| MakeHuman pamatmodelis | strādnieki, `assets/human.npz` | CC0 1.0 | https://github.com/makehumancommunity/makehuman, versija `a8bc2d54ff0ac92e78ff71431b1023eda42bf482` |
| Inter fonts | beigu teksts ainā `close` | OFL 1.1, `assets/fonts/Inter-LICENSE.txt` | https://github.com/rsms/inter |

Viss pārējais ir ģenerēts kodā. Ar Blender radītais video ir autora īpašums, bet publicētam kodam, kas izmanto Blender Python API, jābūt ar GPL ([Blender BUJ](https://www.blender.org/support/faq/)). Tas jāizlemj, pirms repozitoriju padara publisku. H.264 patentu nosacījumi komerciālai izplatīšanai nav pārbaudīti.

## Fizika
Betona bloks 5 × 5 × 7 m sver 420 t. Pie 2 m/s bruto jauda ir ap 8,2 MW. Tas ir ilustratīvs modelis, nevis reāla iekārta, un zudumi nav iekļauti.
