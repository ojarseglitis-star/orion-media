# ORION MEDIA 2.0 — MVP 0.1
Offline prototype. Python 3.10+, no third-party packages, no API keys, no publication.

Run from the repository root:

```powershell
python engine.py content/pilot.json output
python -m unittest discover -s tests -v
```

Outputs: script.txt, captions.srt, storyboard.md, metadata.json. Captions are provisional timings, not audio-aligned. The pilot requires editorial approval, original/licensed visuals, voice and render before publication. No video rendering in this version.

Read AGENTS.md and TASK-001.md before development. Never merge or publish without Ojārs's approval.
