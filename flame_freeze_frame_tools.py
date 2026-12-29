"""
Script Name: flame_freeze_frame_tools
Script Version: 1.0.1
Flame Version: 2026.2
Written by: Gordon Fischer
elbfischer.net/compositing
Creation Date: 04.02.26
Update Date: 12.29.26

Description:
Finds duplicate (frozen) frames in a file-based clip and either marks them
with markers or cuts them out into a new ProRes clip. Frames are compared by
image difference (MSE) instead of exact hashes, so duplicates that differ
slightly through compression (e.g. H.264) are detected as well. The original
clip is never modified. Requires ffmpeg and ffprobe (e.g. brew install ffmpeg)
and Terminal.app on macOS.

Menus:
Right-click in Media Panel -> Freeze Frame Tools -> 1 - Mark Freeze Frames
Right-click in Media Panel -> Freeze Frame Tools -> 2 - Start Decode
Right-click in Media Panel -> Freeze Frame Tools -> 3 - Import Result

Updates:
v1.0.1 12.29.26
- Renamed main script to match the repository name.
- Replaced eval() with ast.literal_eval() when reading the state file.
v1.0.0 12.29.26
- Initial release.
"""

import ast
import os
import re
import glob
import subprocess
import flame

SCRIPT_NAME = 'Freeze Frame Tools'
SCRIPT_VERSION = '1.0.1'

MSE_THRESHOLD = 0.5
FFMPEG = None
FFPROBE = None
STATE_FILE = '/tmp/freeze_remove_state.txt'

# -----------------------------------------
# ffmpeg helpers
# -----------------------------------------

def find_ffmpeg():
    global FFMPEG
    if FFMPEG:
        return FFMPEG
    try:
        result = subprocess.run(['which', 'ffmpeg'], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            FFMPEG = result.stdout.strip()
            return FFMPEG
    except Exception:
        pass
    search_paths = [
        '/opt/homebrew/bin/ffmpeg',
        '/usr/local/bin/ffmpeg',
        '/usr/bin/ffmpeg',
    ]
    search_paths += glob.glob('/opt/homebrew/Cellar/ffmpeg/*/bin/ffmpeg')
    search_paths += glob.glob('/usr/local/Cellar/ffmpeg/*/bin/ffmpeg')
    for path in search_paths:
        if os.path.exists(path):
            FFMPEG = path
            return FFMPEG
    return None

def find_ffprobe():
    global FFPROBE
    if FFPROBE:
        return FFPROBE
    try:
        result = subprocess.run(['which', 'ffprobe'], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            FFPROBE = result.stdout.strip()
            return FFPROBE
    except Exception:
        pass
    search_paths = [
        '/opt/homebrew/bin/ffprobe',
        '/usr/local/bin/ffprobe',
        '/usr/bin/ffprobe',
    ]
    search_paths += glob.glob('/opt/homebrew/Cellar/ffmpeg/*/bin/ffprobe')
    search_paths += glob.glob('/usr/local/Cellar/ffmpeg/*/bin/ffprobe')
    for path in search_paths:
        if os.path.exists(path):
            FFPROBE = path
            return FFPROBE
    return None

def get_file_path(clip):
    try:
        return str(clip.versions[0].tracks[0].segments[0].file_path)
    except Exception:
        return ''

def get_fps(clip):
    fps_str = str(clip.frame_rate)
    match = re.search(r'[\d.]+', fps_str)
    if match:
        return float(match.group())
    return 25.0

# -----------------------------------------
# PGM helpers
# -----------------------------------------

def read_pgm_pixels(path):
    with open(path, 'rb') as fp:
        raw = fp.read()
    header_end = 0
    newlines = 0
    for j, b in enumerate(raw):
        if b == 10:
            newlines += 1
            if newlines == 3:
                header_end = j + 1
                break
    return raw[header_end:]

# -----------------------------------------
# Core detection
# -----------------------------------------

def find_duplicate_frames(ffmpeg_bin, file_path, mse_threshold=MSE_THRESHOLD):
    tmp_dir = '/tmp/freeze_frames_work'
    done_flag = '/tmp/freeze_export_done.txt'

    if os.path.exists(tmp_dir):
        for f in os.listdir(tmp_dir):
            try:
                os.remove(os.path.join(tmp_dir, f))
            except Exception:
                pass
    else:
        os.makedirs(tmp_dir)
    if os.path.exists(done_flag):
        os.remove(done_flag)

    script_path = '/tmp/freeze_export.sh'
    out_pattern = os.path.join(tmp_dir, 'frame_%05d.pgm')
    with open(script_path, 'w') as f:
        f.write('#!/bin/bash\n')
        f.write(f'"{ffmpeg_bin}" \\\n')
        f.write(f'  -err_detect ignore_err \\\n')
        f.write(f'  -fflags +discardcorrupt \\\n')
        f.write(f'  -max_error_rate 1.0 \\\n')
        f.write(f'  -i "{file_path}" \\\n')
        f.write(f'  -vf scale=320:180 \\\n')
        f.write(f'  -pix_fmt gray \\\n')
        f.write(f'  -f image2 \\\n')
        f.write(f'  -y "{out_pattern}"\n')
        f.write(f'echo "DONE" > "{done_flag}"\n')
    os.chmod(script_path, 0o755)

    apple_script = f'tell application "Terminal" to do script "/bin/bash {script_path}"'
    subprocess.run(['osascript', '-e', apple_script])

    import time
    timeout = 300
    elapsed = 0
    while not os.path.exists(done_flag) and elapsed < timeout:
        time.sleep(2)
        elapsed += 2

    if not os.path.exists(done_flag):
        return [], 0

    frames = sorted([f for f in os.listdir(tmp_dir) if f.endswith('.pgm')])
    if not frames:
        return [], 0

    duplicates = []
    prev_path = None

    with open('/tmp/freeze_analysis_log.txt', 'w') as log:
        log.write(f'Frames: {len(frames)}\n')
        for i, fname in enumerate(frames):
            cur_path = os.path.join(tmp_dir, fname)
            if prev_path is not None:
                cur_pixels = read_pgm_pixels(cur_path)
                prev_pixels = read_pgm_pixels(prev_path)
                if len(cur_pixels) == len(prev_pixels):
                    mse = sum((a - b) ** 2 for a, b in zip(cur_pixels, prev_pixels)) / len(cur_pixels)
                    if mse < mse_threshold:
                        duplicates.append((i + 1, mse))
                        log.write(f'Frame {i+1}: FREEZE MSE={mse:.4f}\n')
                del cur_pixels, prev_pixels
            prev_path = cur_path
        log.write(f'Done. {len(duplicates)} duplicates.\n')

    for f in os.listdir(tmp_dir):
        try:
            os.remove(os.path.join(tmp_dir, f))
        except Exception:
            pass
    try:
        os.rmdir(tmp_dir)
    except Exception:
        pass

    return duplicates, len(frames)

# -----------------------------------------
# Scope
# -----------------------------------------

def scope_clip(selection):
    for item in selection:
        if isinstance(item, (flame.PyClip, flame.PySequence)):
            try:
                if item.versions[0].tracks[0].segments[0].file_path != '':
                    return True
            except Exception:
                pass
    return False

# -----------------------------------------
# Action 1: Mark freeze frames
# -----------------------------------------

def mark_freeze_frames(selection):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] ffmpeg not found!', 'error', 3)
        return

    for item in selection:
        if not isinstance(item, (flame.PyClip, flame.PySequence)):
            continue

        file_path = get_file_path(item)
        if not file_path or not os.path.exists(file_path):
            flame.messages.show_in_console(f'[{SCRIPT_NAME}] File not found: {file_path}', 'error', 3)
            continue

        flame.messages.show_in_console(f'[{SCRIPT_NAME}] Analysing: {item.name} ...', 'info', 5)
        duplicates, total = find_duplicate_frames(ffmpeg, file_path)

        if not duplicates:
            flame.messages.show_in_console(f'[{SCRIPT_NAME}] No freeze frames found in: {item.name}', 'info', 3)
            continue

        offset = item.start_frame - 1
        for frame_num, mse in duplicates:
            flame_frame = frame_num + offset
            marker = item.create_marker(flame_frame)
            try:
                marker.colour = (1.0, 0.5, 0.0)
            except Exception:
                pass
            try:
                marker.name = 'FREEZE'
            except Exception:
                pass
            try:
                marker.comment = f'Duplicate frame. MSE={mse:.4f}'
            except Exception:
                pass

        flame.messages.show_in_console(
            f'[{SCRIPT_NAME}] {len(duplicates)} freeze frame(s) marked in: {item.name}', 'info', 5
        )

# -----------------------------------------
# Action 2: Start decode (non-blocking)
# -----------------------------------------

def remove_freeze_frames(selection):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] ffmpeg not found!', 'error', 3)
        return

    for item in selection:
        if not isinstance(item, (flame.PyClip, flame.PySequence)):
            continue

        file_path = get_file_path(item)
        if not file_path or not os.path.exists(file_path):
            flame.messages.show_in_console(f'[{SCRIPT_NAME}] File not found: {file_path}', 'error', 3)
            continue

        flame.messages.show_in_console(f'[{SCRIPT_NAME}] Analysing: {item.name} ...', 'info', 5)
        duplicates, total_frames = find_duplicate_frames(ffmpeg, file_path)

        if not duplicates:
            flame.messages.show_in_console(f'[{SCRIPT_NAME}] No freeze frames found.', 'info', 3)
            continue

        duplicate_frame_numbers_1based = set(f for f, mse in duplicates)
        duplicate_frame_numbers_0based = set(f - 1 for f in duplicate_frame_numbers_1based)

        fps = get_fps(item)

        ffprobe = find_ffprobe()
        has_audio = False
        if ffprobe:
            probe_cmd = [ffprobe, '-v', 'error',
                         '-select_streams', 'a',
                         '-show_entries', 'stream=index',
                         '-of', 'csv=p=0', file_path]
            probe_result = subprocess.run(probe_cmd, capture_output=True, text=True)
            has_audio = bool(probe_result.stdout.strip())

        base, ext = os.path.splitext(file_path)
        tmp_prores = base + '_tmp_decode.mov'
        output_path = base + '_no_freeze.mov'
        done_flag = '/tmp/freeze_decode_done.txt'

        if os.path.exists(done_flag):
            os.remove(done_flag)
        if os.path.exists(tmp_prores):
            os.remove(tmp_prores)

        decode_script = '/tmp/freeze_decode.sh'
        with open(decode_script, 'w') as f:
            f.write('#!/bin/bash\n')
            f.write(f'"{ffmpeg}" \\\n')
            f.write(f'  -err_detect ignore_err \\\n')
            f.write(f'  -fflags +discardcorrupt \\\n')
            f.write(f'  -max_error_rate 1.0 \\\n')
            f.write(f'  -i "{file_path}" \\\n')
            f.write(f'  -c:v prores_ks -profile:v 3 \\\n')
            f.write(f'  -y "{tmp_prores}"\n')
            f.write(f'echo "YES" > "{done_flag}"\n')
            f.write(f'echo ""\n')
            f.write(f'echo "=== Decode complete. Return to Flame and run: 3 - Import Result ==="\n')
        os.chmod(decode_script, 0o755)

        with open(STATE_FILE, 'w') as f:
            f.write(f'file_path={file_path}\n')
            f.write(f'prores={tmp_prores}\n')
            f.write(f'output_path={output_path}\n')
            f.write(f'fps={fps}\n')
            f.write(f'has_audio={has_audio}\n')
            f.write(f'total_frames={total_frames}\n')
            f.write(f'duplicate_frames_0based={repr(sorted(duplicate_frame_numbers_0based))}\n')
            f.write(f'duplicate_count={len(duplicate_frame_numbers_0based)}\n')

        apple_script = f'tell application "Terminal" to do script "/bin/bash {decode_script}"'
        subprocess.run(['osascript', '-e', apple_script])

        flame.messages.show_in_console(
            f'[{SCRIPT_NAME}] Decoding {len(duplicate_frame_numbers_0based)} frames to remove. '
            f'Watch Terminal window - when done run "3 - Import Result".',
            'info', 10
        )
        return

# -----------------------------------------
# Action 3: Import result after decode
# -----------------------------------------

def import_freeze_result(selection):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] ffmpeg not found!', 'error', 3)
        return

    if not os.path.exists(STATE_FILE):
        flame.messages.show_in_console(
            f'[{SCRIPT_NAME}] No pending decode found. Run "2 - Start Decode" first.', 'error', 5
        )
        return

    try:
        with open(STATE_FILE) as f:
            state = dict(line.strip().split('=', 1) for line in f if '=' in line)
    except Exception as e:
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] Could not read state: {e}', 'error', 5)
        return

    tmp_prores = state.get('prores', '')
    output_path = state.get('output_path', '')
    has_audio = state.get('has_audio', 'False') == 'True'
    duplicate_count = int(state.get('duplicate_count', '0'))

    try:
        dup_frames_0based = ast.literal_eval(state.get('duplicate_frames_0based', '[]'))
    except Exception:
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] Could not parse state.', 'error', 5)
        return

    if not os.path.exists(tmp_prores):
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] ProRes not found: {tmp_prores}', 'error', 5)
        return

    size_mb = os.path.getsize(tmp_prores) / (1024 * 1024)
    if size_mb < 10:
        flame.messages.show_in_console(
            f'[{SCRIPT_NAME}] ProRes too small ({size_mb:.1f}MB) - decode may still be running.', 'error', 5
        )
        return

    flame.messages.show_in_console(
        f'[{SCRIPT_NAME}] ProRes ready ({size_mb:.0f}MB). Cutting {duplicate_count} frames...', 'info', 5
    )

    # Build select filter - exclude duplicate frames by 0-based frame number
    eq_parts = '+'.join([f'eq(n,{n})' for n in dup_frames_0based])
    select_expr = f"not({eq_parts})"
    vf_filter = f"select='{select_expr}',setpts=N/FRAME_RATE/TB"

    vf_file = '/tmp/freeze_vf.txt'
    with open(vf_file, 'w') as f:
        f.write(vf_filter)

    cut_done_flag = '/tmp/freeze_cut_done.txt'
    if os.path.exists(cut_done_flag):
        os.remove(cut_done_flag)

    cut_script = '/tmp/freeze_cut.sh'
    with open(cut_script, 'w') as f:
        f.write('#!/bin/bash\n')
        f.write(f'VF=$(cat "{vf_file}")\n')
        f.write(f'"{ffmpeg}" \\\n')
        f.write(f'  -err_detect ignore_err \\\n')
        f.write(f'  -fflags +discardcorrupt \\\n')
        f.write(f'  -max_error_rate 1.0 \\\n')
        f.write(f'  -i "{tmp_prores}" \\\n')
        f.write(f'  -vf "$VF" \\\n')
        if has_audio:
            f.write(f'  -af "aselect=\'{select_expr}\',asetpts=N/SR/TB" \\\n')
        f.write(f'  -c:v prores_ks -profile:v 3 \\\n')
        f.write(f'  -y "{output_path}" \\\n')
        f.write(f'  && echo "DONE" > "{cut_done_flag}" \\\n')
        f.write(f'  || echo "FAILED" > "{cut_done_flag}"\n')
        f.write(f'echo ""\n')
        f.write(f'echo "=== Cut complete. Return to Flame. ==="\n')
    os.chmod(cut_script, 0o755)

    apple_script = f'tell application "Terminal" to do script "/bin/bash {cut_script}"'
    subprocess.run(['osascript', '-e', apple_script])

    import time
    timeout = 300
    elapsed = 0
    while not os.path.exists(cut_done_flag) and elapsed < timeout:
        time.sleep(2)
        elapsed += 2

    if not os.path.exists(cut_done_flag):
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] Cut timed out.', 'error', 5)
        return

    with open(cut_done_flag) as f:
        cut_status = f.read().strip()
    if cut_status != 'DONE':
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] Cut failed - check Terminal output.', 'error', 5)
        return

    if not os.path.exists(output_path) or os.path.getsize(output_path) < 10 * 1024 * 1024:
        flame.messages.show_in_console(
            f'[{SCRIPT_NAME}] Cut failed - output missing or too small.', 'error', 5
        )
        return

    try:
        os.remove(tmp_prores)
    except Exception:
        pass

    for item in selection:
        if isinstance(item, (flame.PyClip, flame.PySequence)):
            parent = item.parent
            break
    else:
        flame.messages.show_in_console(f'[{SCRIPT_NAME}] No clip selected for import target.', 'error', 5)
        return

    try:
        imported = flame.import_clips(output_path, parent)
        if imported:
            try:
                os.remove(STATE_FILE)
            except Exception:
                pass
            flame.messages.show_in_console(
                f'[{SCRIPT_NAME}] Done: {os.path.basename(output_path)} imported.', 'info', 5
            )
        else:
            flame.messages.show_in_console(
                f'[{SCRIPT_NAME}] Import failed. File at: {output_path}', 'warning', 5
            )
    except Exception as e:
        with open('/tmp/freeze_import_error.txt', 'w') as f:
            f.write(str(e))
        flame.messages.show_in_console(
            f'[{SCRIPT_NAME}] Import error - see /tmp/freeze_import_error.txt', 'error', 5
        )

# -----------------------------------------
# Flame Menu
# -----------------------------------------

def get_media_panel_custom_ui_actions():
    return [
        {
            'name': 'Freeze Frame Tools',
            'actions': [
                {
                    'name': '1 - Mark Freeze Frames',
                    'isVisible': scope_clip,
                    'execute': mark_freeze_frames,
                    'minimumVersion': '2023.2'
                },
                {
                    'name': '2 - Start Decode',
                    'isVisible': scope_clip,
                    'execute': remove_freeze_frames,
                    'minimumVersion': '2023.2'
                },
                {
                    'name': '3 - Import Result',
                    'isVisible': scope_clip,
                    'execute': import_freeze_result,
                    'minimumVersion': '2023.2'
                }
            ]
        }
    ]
