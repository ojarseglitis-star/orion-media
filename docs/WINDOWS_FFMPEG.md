# FFmpeg setup on Windows (free, local)

`render.py` needs `ffmpeg.exe` and `ffprobe.exe` with the `libx264` encoder (and `aac` if you add narration).
No API keys, accounts or paid services are involved.

## Option A — winget (recommended, Windows 10/11)

```powershell
winget install --id Gyan.FFmpeg -e
# close and reopen PowerShell so PATH is refreshed
ffmpeg -version
ffprobe -version
ffmpeg -hide_banner -encoders | Select-String "libx264|aac"
```

## Option B — manual zip

1. Download the **release essentials** build from https://www.gyan.dev/ffmpeg/builds/ (`ffmpeg-release-essentials.zip`).
2. Extract to e.g. `C:\Tools\ffmpeg`, so that `C:\Tools\ffmpeg\bin\ffmpeg.exe` exists.
3. Either add `C:\Tools\ffmpeg\bin` to your user PATH (Settings → System → About → Advanced system settings →
   Environment Variables → Path → New), **or** pass the paths explicitly:

```powershell
python render.py content\pilot.json output --ffmpeg C:\Tools\ffmpeg\bin\ffmpeg.exe --ffprobe C:\Tools\ffmpeg\bin\ffprobe.exe
```

## Render

```powershell
# from the repository root
python render.py content\pilot.json output
# optional licensed narration (uncompressed 16/24/32-bit PCM WAV, not longer than the video)
python render.py content\pilot.json output --narration C:\path\narration.wav --narration-license "Recorded by Ojārs, own voice, 2026"
python -m unittest discover -s tests -v
```

Output: `output\video.mp4` (1080x1920, 30 fps, H.264) plus `output\render.json` (hashes, status, provenance).

## Notes

- FFmpeg is called with an argument list, never through `cmd.exe`/PowerShell, so spaces or special characters in
  file paths are not interpreted by a shell.
- If FFmpeg is missing the script stops with an error before writing any files (fail closed).
- Byte-for-byte identical output is guaranteed only with the same FFmpeg/x264 build; a different build still
  produces a valid file but its SHA-256 may differ. `render.json` records the FFmpeg version used.
- To convert an MP3/M4A you own into PCM WAV: `ffmpeg -i in.m4a -c:a pcm_s16le -ar 48000 narration.wav`.
