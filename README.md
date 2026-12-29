# Freeze Frame Tools for Autodesk Flame

A Flame Python hook that finds duplicate ("frozen") frames in a clip and either marks them or cuts them out into a new clip.

It was built for stock footage that arrives with repeated frames, for example 6 fps material padded to 29.97 fps, or a bad frame-rate conversion. Because it compares frames by image difference (MSE) instead of exact hashes, it also catches duplicates that differ slightly through compression, which is typical for H.264.

Original clips are never modified.

## Requirements

- macOS with Autodesk Flame (written for 2026.2.2, hook minimum version is set to 2023.2)
- ffmpeg and ffprobe, e.g. `brew install ffmpeg` (tested with ffmpeg 8.1)
- Terminal.app (the script opens it to run ffmpeg)
- The clip must be file-based media, i.e. the clip's first segment must have a file path on disk (MOV, MP4, ...)

## Installation

1. Copy `freeze_frame_tools.py` to a Flame hooks folder, for example:

   ```
   /opt/Autodesk/shared/python/freeze_frame_tools.py
   ```

2. Restart Flame, or reload the Python hooks.
3. Right-click a clip in the Media Panel. You should see **Freeze Frame Tools**.

If the menu does not appear, check the Flame console for a Python error about the file. A copy/paste error or a stray non-ASCII character in the script is the usual cause.

## Usage

Right-click a clip in the Media Panel, then **Freeze Frame Tools**:

| Menu item | What it does |
|---|---|
| **1 - Mark Freeze Frames** | Analyses the clip and sets an orange marker named `FREEZE` on every duplicate frame. Non-destructive. |
| **2 - Start Decode** | Analyses the clip, remembers which frames are duplicates, and converts the source to a temporary ProRes file in a Terminal window. |
| **3 - Import Result** | Run this after the Terminal window shows `Decode complete`. Cuts the duplicate frames out and imports the result as a new clip into the same library. |

Typical workflow:

1. Run **1** to check that the markers sit where you expect.
2. Run **2**, wait until the Terminal window says `=== Decode complete ===`.
3. Run **3**. The new clip appears next to the original.

Output file: `<original name>_no_freeze.mov` (ProRes 422 HQ), written next to the source file. The temporary `<original name>_tmp_decode.mov` is deleted after a successful cut.

Notes:

- Terminal windows open during the run and stay open. Close them manually.
- Flame waits while the ffmpeg steps run (up to 5 minutes per step), so the UI may feel busy for longer clips.
- The marker is placed on the repeated frame, not on the original it repeats.
- Step 2 and step 3 handle one clip at a time.
- macOS may ask once whether Flame is allowed to control Terminal. Allow it.

## Settings

At the top of the script:

```python
MSE_THRESHOLD = 0.5
```

This is the maximum mean squared error between two consecutive frames (320x180 grayscale) for the second one to count as a duplicate.

- On the test clip (H.264), real duplicates measured below 0.1, while normal moving footage measured in the tens to hundreds.
- If real duplicates are missed, raise the value carefully.
- If unique frames are marked as duplicates (very static shots, fades), lower it.

## How it works

1. ffmpeg exports every frame as a small grayscale PGM image into `/tmp/freeze_frames_work`.
2. Python compares each frame with the previous one using MSE.
3. For the cut, the source is first converted to ProRes, then ffmpeg removes the duplicate frames with an exact `select='not(eq(n,...)+...)'` filter. This is frame-accurate. A `trim` plus `concat` approach produced one extra frame per segment, so it is not used.

ffmpeg runs through Terminal (`osascript`) on purpose. Run directly from Flame's Python, ffmpeg was stopped partway through on some clips, which gave incomplete frame lists and truncated output.

## Troubleshooting

| Symptom | Check |
|---|---|
| `ffmpeg not found!` | The script looks for ffmpeg via `which` and in the usual Homebrew locations. If yours is elsewhere, add the path to `find_ffmpeg()` and `find_ffprobe()`. |
| Menu entries missing | Python error in the hook. Look at the Flame console output. |
| `File not found` | The network volume is not mounted. Open it once in Finder and try again. |
| `ProRes too small` | Step 2 has not finished. Wait for the Terminal window to say `Decode complete`. |
| Result looks wrong | Inspect the temporary files `/tmp/freeze_analysis_log.txt` (detected frames with MSE values) and `/tmp/freeze_cut.sh` (the exact ffmpeg command). |

## Known limitations

- macOS and Terminal.app only.
- Audio handling is included but has not been tested. The test clips had no audio.
- Only the first segment of a clip is read. Multi-segment clips are not supported.
- Clips with a Flame start frame other than 1 are only handled by the marker step. The cut step works on the source file's own frame numbering.
- Whole-frame comparison at low resolution: tiny local changes (for example a small moving element on a static background) can be classified as a duplicate.
- Always compare the result with the original before using it in a delivery.
