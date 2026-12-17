# Gravity pilot with phrase timing
Use Python 3.10+, FFmpeg with libx264 and AAC, and ffprobe. The Windows preview command in the root still generates a silent storyboard. For animation run:

    python gravity.py path/to/phrases output --narration-license "source and rights record"

Use a dedicated output folder and keep recordings outside Git. Supply twelve PCM WAV files, mono 16-bit 22050 Hz, with matching UTF-8 .txt files, one phrase per file. Name them p0-0, p0-1, p1-0, p1-1, p2-0, p2-1, p3-0, p3-1, p3-2, p4-0, p4-1, p4-2. Split the exact pilot text by scene at word counts (4,6), (6,9), (7,7), (5,6,7), (6,9,5). Trim excess leading and trailing silence. The tool distributes spare time between phrases. Check pronunciation and rights independently. SRT timings reflect PCM clip boundaries. The burn-in refreshes at 10 Hz inside a 30 fps stream. No uploads or publication. Verify output/render.json and the video before private review.

CI uses synthetic tones to check animation, FFmpeg, ffprobe and preview checksum verification. It cannot certify speech quality, rights or live Telegram delivery.
