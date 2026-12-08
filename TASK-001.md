# TASK-001 — Render first offline pilot (Claude)
Status: ready after GitHub repository is created and integrations have access.

Use the existing engine.py and content/pilot.json. Preserve offline export and tests. Add a deterministic vertical 1080x1920 MP4 render using FFmpeg with original simple diagrams and text. Accept a locally provided licensed narration WAV as optional input; no paid services or internet calls. If narration is absent, mark result as silent preview; do not imply it is publication-ready. Document FFmpeg setup on Windows; avoid unsafe shell interpolation. Add tests for malformed inputs, missing tools and output validation. No uploads. Create a PR from feat/001-render-pilot, request Codex review if installed, report limitations. Owner merges.

## Codex independent review
Review PR for reproducibility, input validation, security, subtitle timing, asset provenance, output dimensions and duration. Run tests; distinguish blocking defects from suggestions. Do not merge. No publication.
