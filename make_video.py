import os
import json
import time
import re
import base64
import urllib.parse
import subprocess
import requests
from faster_whisper import WhisperModel
from PIL import Image, ImageDraw, ImageFont

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

MODE = os.environ.get("VIDEO_MODE", "english")
MODEL = "gemini-3.5-flash-lite"
TTS_MODEL = "gemini-3.1-flash-tts-preview"
TTS_VOICE = "Charon"
W, H = 1080, 1920

HISTORY_FILE = "history.json"
THEMES = {
    "hindi": [
        "Garuda Purana warning or forbidden afterlife rule",
        "Jinn or spirit folklore in an old Indian house or terrace",
        "Hostel, PG, or late-night train compartment horror",
        "Grandmother's midnight curfew rule that gets broken",
        "Mirror, photograph, or shadow acting on its own at 3 AM",
        "Cursed heirloom, temple bell, or village well legend",
    ],
    "english": [
        "13-night survival challenge with one strict rule",
        "Mirror rule or reflection behaving slightly wrong",
        "Elevator game or late-night apartment hallway ritual",
        "Phone call, baby monitor, or voicemail from inside the house",
        "House-sitting list of bizarre rules left on the fridge",
        "Sleep paralysis figure or knocking pattern after midnight",
    ],
}


def load_history(limit=25):
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [h for h in data if h.get("mode") == MODE][-limit:]
    except Exception:
        return []


def save_history(title, narration, theme=""):
    data = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = []
    data.append({
        "date": time.strftime("%Y-%m-%d"),
        "mode": MODE,
        "theme": theme,
        "title": title,
        "hook": narration.split(".")[0][:120],
    })
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(data[-60:], f, ensure_ascii=False, indent=2)

YT_API_KEY = os.environ.get("YT_API_KEY", "")

def refresh_yt_stats():
    if not YT_API_KEY or not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    ids = [h["video_id"] for h in data if h.get("mode") == MODE and h.get("video_id")]
    if not ids:
        return data

    try:
        for i in range(0, len(ids), 50):
            batch = ",".join(ids[i:i + 50])
            url = f"https://www.googleapis.com/youtube/v3/videos?part=statistics&id={batch}&key={YT_API_KEY}"
            r = requests.get(url, timeout=20)
            r.raise_for_status()
            for item in r.json().get("items", []):
                stats = item.get("statistics", {})
                vid = item["id"]
                for h in data:
                    if h.get("video_id") == vid:
                        h["views"] = int(stats.get("viewCount", 0))
                        h["likes"] = int(stats.get("likeCount", 0))
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Stats refresh skipped: {e}")

    return data
    
def score_story(story):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={GEMINI_API_KEY}"
    check_prompt = (
        f"Rate this short-form horror story from 1 to 10 on: instant hook, originality, and twist.\n"
        f"Title: {story['title']}\nScript: {story['narration']}\n"
        f'Return ONLY JSON: {{"score": 8, "reason": "short reason"}}'
    )
    try:
        r = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": check_prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=30,
        )
        r.raise_for_status()
        data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        if isinstance(data, list):
            data = data[0] if data else {}
        if not isinstance(data, dict):
            return {"score": 8, "reason": "fallback"}
        return {"score": int(data.get("score", 8)), "reason": str(data.get("reason", ""))}
        
    except Exception as e:
        print(f"Scorer skipped: {e}")
        return {"score": 8, "reason": "fallback"}
        
def generate_story():
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={GEMINI_API_KEY}"

    if MODE == "hindi":
        prompt = """
Write a chilling 45-55 second short-form horror story in natural spoken Hindi written strictly in DEVANAGARI script (like Indian horror Reels/Shorts) based on Indian mythology, Garuda Purana, Jinn, Yakshini, or forbidden rural folklore rituals.
Start with an instant creepy hook in sentence 1 and end with a sharp twist.

Make sure the 4 image prompts match the story IN EXACT ORDER:
- Scene 1 = opening hook (first 25%)
- Scene 2 = warning or strange rule (25-50%)
- Scene 3 = creepy reveal (50-75%)
- Scene 4 = final twist (75-100%)

Every scene prompt MUST be in English, describe concrete Indian characters, objects, and exact locations (bedroom, terrace/rooftop, window, courtyard, corridor, stairs, etc. — do NOT use foggy forests or trees unless the story is literally in a forest), and end with this exact style:
"dark eerie 2D animated horror illustration, detailed characters and exact indoor or rooftop setting, warm dim lamp or moonlight shadows, graphic novel art style, vertical 9:16, no text, no watermark, no foggy forest"

Return ONLY valid JSON with no markdown fences:
{
  "title": "Short punchy thumbnail title (2-4 words in Hindi Devanagari)",
  "caption": "2-line engaging Reels/Shorts caption in Hinglish + 5 hashtags",
  "narration": "Full spoken story script strictly in Devanagari Hindi (95-120 words, short punchy sentences, creepy twist ending).",
  "scenes": ["scene 1 prompt", "scene 2 prompt", "scene 3 prompt", "scene 4 prompt"]
}
""".strip()
    else:
        prompt = """
Write a chilling 45-55 second short-form horror story about a universal forbidden ritual, mirror rule, or 13-night challenge.
Start with an instant creepy hook in sentence 1 and end with a sharp twist.

Make sure the 4 image prompts match the story IN EXACT ORDER:
- Scene 1 = opening hook (first 25%)
- Scene 2 = the warning or rule being broken (25-50%)
- Scene 3 = the creepy detail or reveal (50-75%)
- Scene 4 = the final twist (75-100%)

Every scene prompt MUST describe concrete characters, objects, and exact settings (do NOT use foggy forests unless the story is literally in a forest) and end with this exact style:
"dark eerie 2D animated horror illustration, detailed characters and exact setting, dramatic dim lamp or moonlight shadows, graphic novel art style, vertical 9:16, no text, no watermark, no foggy forest"

Return ONLY valid JSON with no markdown fences:
{
  "title": "Short punchy thumbnail title (3-5 words, ALL CAPS)",
  "caption": "2-line engaging YouTube Shorts/Reels caption + 5 hashtags",
  "narration": "Full spoken story script (100-125 words, punchy short sentences, instant hook, creepy twist ending).",
  "scenes": ["scene 1 prompt", "scene 2 prompt", "scene 3 prompt", "scene 4 prompt"]
}
""".strip()
    recent = load_history()
    pool = THEMES.get(MODE, THEMES["english"])
    used_themes = [h.get("theme") for h in recent if h.get("theme")]
    unused = [t for t in pool if t not in used_themes[-len(pool) + 1:]]
    chosen_theme = unused[0] if unused else pool[len(recent) % len(pool)]
    prompt += f"\n\nTheme for this story: {chosen_theme}."

    if recent:
        avoid = "\n".join(f"- {h['title']} ({h['hook']})" for h in recent)
        prompt += f"\n\nDo NOT repeat these recent stories, hooks, or settings:\n{avoid}"
    scored = [h for h in recent if "views" in h]
    if len(scored) >= 4:
        ranked = sorted(scored, key=lambda x: x.get("views", 0), reverse=True)
        top = "\n".join(f"- {h['title']} ({h.get('views', 0)} views, theme: {h.get('theme', '')})" for h in ranked[:3])
        low = "\n".join(f"- {h['title']} ({h.get('views', 0)} views, theme: {h.get('theme', '')})" for h in ranked[-3:])
        prompt += (
            f"\n\nAudience performance data (lean toward the pacing, tone, and hooks of the winners, avoid what flopped):\n"
            f"TOP PERFORMERS:\n{top}\nLOW PERFORMERS:\n{low}"
        )
        
        
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }

    for attempt in range(3):
        r = requests.post(url, json=payload, timeout=60)
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            print(f"Gemini {r.status_code} busy, retrying in 15s (attempt {attempt + 1}/3)...")
            time.sleep(15)
            continue
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        story = json.loads(text)
        story["theme"] = chosen_theme
        return story
        


def make_fallback_bg(out_path, index):
    img = Image.new("RGB", (W, H), (8, 8, 16))
    draw = ImageDraw.Draw(img)
    base = 10 + index * 6
    for y in range(H):
        shade = int(base + (y / H) * 32)
        draw.line([(0, y), (W, y)], fill=(shade, shade // 2, shade + 16))
    img.save(out_path, quality=90)


def download_image(prompt, out_path, index=0):
    encoded = urllib.parse.quote(prompt)
    seed = int(time.time()) + index * 137
    url = (
        f"https://image.pollinations.ai/prompt/{encoded}"
        f"?width=768&height=1344&nologo=true&seed={seed}"
    )
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=120)
            if r.status_code in (429, 500, 502, 503, 504):
                print(f"Pollinations {r.status_code} on image {index + 1}, retrying in 30s (attempt {attempt + 1}/4)...")
                time.sleep(30)
                continue
            r.raise_for_status()
            if len(r.content) < 5000:
                print(f"Image {index + 1} response too small ({len(r.content)} bytes), retrying...")
                time.sleep(20)
                continue
            with open(out_path, "wb") as f:
                f.write(r.content)
            with Image.open(out_path) as check:
                check.verify()
            print(f"Image {index + 1} saved ({len(r.content)} bytes, seed={seed})")
            return
        except Exception as e:
            print(f"Image {index + 1} error: {e}")
            if attempt < 3:
                time.sleep(30)

    print(f"Image {index + 1} unavailable after 4 tries; using dark fallback background.")
    make_fallback_bg(out_path, index)


def make_voiceover(text, out_path):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{TTS_MODEL}:generateContent?key={GEMINI_API_KEY}"

    if MODE == "hindi":
        directions = [
            "Read the following Hindi suspense story like a chilling, low-voiced late-night storyteller. Speak naturally in a native Indian Hindi accent, with tense pauses. Read ONLY the story text:\n\n",
            "Read the following Hindi story slowly in a calm, deep voice. Read ONLY the story text:\n\n",
            "",
        ]
    else:
        directions = [
            "Read the following suspense story like a chilling, low-voiced late-night narrator. Slow, deliberate pacing with tense pauses. Read ONLY the story text:\n\n",
            "Read the following story slowly in a calm, deep voice. Read ONLY the story text:\n\n",
            "",
        ]

    for attempt in range(3):
        direction = directions[attempt]
        payload = {
            "contents": [{"parts": [{"text": direction + text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": TTS_VOICE
                        }
                    }
                }
            }
        }

        r = requests.post(url, json=payload, timeout=120)
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            print(f"Gemini TTS {r.status_code} busy, retrying in 15s (attempt {attempt + 1}/3)...")
            time.sleep(15)
            continue
        r.raise_for_status()

        data = r.json()
        candidates = data.get("candidates", [])
        if not candidates or "content" not in candidates[0] or "parts" not in candidates[0]["content"]:
            reason = candidates[0].get("finishReason", "UNKNOWN") if candidates else "NO_CANDIDATES"
            print(f"Gemini TTS missing content on attempt {attempt + 1}/3 (finishReason={reason})")
            if attempt < 2:
                time.sleep(10)
                continue
            raise RuntimeError(f"Gemini TTS failed after 3 attempts: {json.dumps(data)[:500]}")

        part = candidates[0]["content"]["parts"][0]["inlineData"]
        raw_pcm = base64.b64decode(part["data"])

        with open("voice_raw.pcm", "wb") as f:
            f.write(raw_pcm)

        subprocess.check_call([
            "ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1",
            "-i", "voice_raw.pcm",
            "-c:a", "libmp3lame", "-q:a", "2",
            out_path
        ])
        return


def get_audio_duration(path):
    cmd = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path
    ]
    return float(subprocess.check_output(cmd).decode().strip())


def format_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_yellow_word_ass(audio_path, ass_path, narration_text):
    model = WhisperModel("base", device="cpu", compute_type="int8")
    lang = "hi" if MODE == "hindi" else "en"
    segments, _ = model.transcribe(audio_path, word_timestamps=True, language=lang)

    font_name = "Noto Sans Devanagari" if MODE == "hindi" else "DejaVu Sans"

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},84,&H0000FFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    word_events = []

    if MODE == "hindi":
        # Collect Whisper's real word timestamps (preserves dramatic pauses!)
        whisper_times = []
        for seg in segments:
            if not seg.words:
                continue
            for w in seg.words:
                st, en = float(w.start), float(w.end)
                if en <= st:
                    en = st + 0.08
                whisper_times.append((st, en))

        script_words = [w.strip() for w in narration_text.split() if w.strip()]
        n_script = len(script_words)
        n_whisper = len(whisper_times)

        if n_whisper > 0 and n_script > 0:
            # Map each exact Devanagari script word to the real Whisper timestamp
            # so pauses in Charon's voice keep subtitles in sync.
            print(f"Aligning {n_script} Devanagari words to {n_whisper} Whisper timestamps...")
            # Group script word indices by their mapped Whisper word index
            buckets = {}
            for i in range(n_script):
                j = min(int(i * n_whisper / n_script), n_whisper - 1)
                buckets.setdefault(j, []).append(i)

            for j in sorted(buckets.keys()):
                w_st, w_en = whisper_times[j]
                idxs = buckets[j]
                if len(idxs) == 1:
                    span_times = [(w_st, w_en)]
                else:
                    sub_dur = max(w_en - w_st, 0.08 * len(idxs)) / len(idxs)
                    span_times = [(w_st + k * sub_dur, w_st + (k + 1) * sub_dur) for k in range(len(idxs))]

                for i, (t_st, t_en) in zip(idxs, span_times):
                    raw_w = script_words[i]
                    display_word = raw_w.replace("{", "").replace("}", "")
                    lines.append(
                        f"Dialogue: 0,{format_ass_time(t_st)},{format_ass_time(max(t_en, t_st + 0.08))},Default,,0,0,0,,{display_word}\n"
                    )
                    clean_hi = re.sub(r"[।,.?!\"'—\-:;]", "", raw_w).lower()
                    if clean_hi:
                        word_events.append((clean_hi, t_st))
        else:
            # Fallback if Whisper returns no words
            audio_dur = get_audio_duration(audio_path)
            per_w = audio_dur / max(n_script, 1)
            for i, raw_w in enumerate(script_words):
                t_st = i * per_w
                t_en = max((i + 1) * per_w, t_st + 0.08)
                display_word = raw_w.replace("{", "").replace("}", "")
                lines.append(f"Dialogue: 0,{format_ass_time(t_st)},{format_ass_time(t_en)},Default,,0,0,0,,{display_word}\n")
                clean_hi = re.sub(r"[।,.?!\"'—\-:;]", "", raw_w).lower()
                if clean_hi:
                    word_events.append((clean_hi, t_st))
    else:
        for seg in segments:
            if not seg.words:
                continue
            for w in seg.words:
                raw_word = w.word.strip()
                display_word = raw_word.upper().replace("{", "").replace("}", "")
                if not display_word:
                    continue
                start = format_ass_time(w.start)
                end = format_ass_time(max(w.end, w.start + 0.08))
                lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{display_word}\n")

                clean = re.sub(r"[^a-z]", "", raw_word.lower())
                if clean:
                    word_events.append((clean, float(w.start)))

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    return word_events


def synthesize_sfx(sfx_type, out_path):
    if sfx_type == "tap":
        expr = (
            "0.75*sin(2*PI*420*t)*exp(-42*t)"
            "+0.65*gt(t,0.19)*sin(2*PI*460*(t-0.19))*exp(-45*(t-0.19))"
            "+0.80*gt(t,0.38)*sin(2*PI*400*(t-0.38))*exp(-40*(t-0.38))"
        )
        af = "lowpass=f=1800,volume=0.9"
        dur = 0.7
    elif sfx_type == "scratch":
        subprocess.check_call([
            "ffmpeg", "-y", "-f", "lavfi",
            "-i", "anoisesrc=color=pink:amplitude=0.6:duration=0.65",
            "-af", "bandpass=f=1400:width_type=h:w=900,tremolo=f=9:d=0.8,afade=t=in:d=0.05,afade=t=out:st=0.45:d=0.2,volume=0.9",
            "-ar", "44100", "-ac", "2", out_path
        ])
        return
    elif sfx_type == "footstep":
        expr = (
            "0.75*sin(2*PI*95*t)*exp(-22*t)"
            "+0.7*gt(t,0.45)*sin(2*PI*88*(t-0.45))*exp(-22*(t-0.45))"
        )
        af = "lowpass=f=450,volume=0.9"
        dur = 0.85
    elif sfx_type == "creak":
        expr = "0.5*sin(2*PI*(180+70*sin(2*PI*2.2*t))*t)*sin(PI*t/0.9)"
        af = "bandpass=f=520:width_type=h:w=400,volume=0.7"
        dur = 0.9
    else:
        expr = "0.95*sin(2*PI*65*t)*exp(-7*t)"
        af = "lowpass=f=220,volume=0.95"
        dur = 0.9

    safe_expr = expr.replace(",", r"\,")
    subprocess.check_call([
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", f"aevalsrc={safe_expr}:s=44100:d={dur}",
        "-af", af,
        "-ar", "44100", "-ac", "2", out_path
    ])


def build_mixed_audio(voice_path, word_events, out_audio):
    total_dur = get_audio_duration(voice_path)

    drone_path = "drone.wav"
    drone_expr = "0.08*sin(2*PI*55*t)+0.05*sin(2*PI*82.4*t)+0.03*sin(2*PI*110*t)+0.02*sin(2*PI*58*t)"
    subprocess.check_call([
        "ffmpeg", "-y", "-f", "lavfi",
        "-i", f"aevalsrc={drone_expr}:s=44100:d={total_dur:.2f}",
        "-af", f"lowpass=f=260,afade=t=in:d=1.2,afade=t=out:st={max(total_dur - 1.5, 0):.2f}:d=1.5,volume=0.45",
        "-ar", "44100", "-ac", "2", drone_path
    ])

    keyword_map = {
        "tap": "tap", "taps": "tap", "tapped": "tap", "tapping": "tap",
        "knock": "tap", "knocks": "tap", "knocked": "tap", "knocking": "tap",
        "दस्तक": "tap", "खटखटाया": "tap", "खटखटाने": "tap", "खटखट": "tap",
        "scratch": "scratch", "scratches": "scratch", "scratched": "scratch", "scratching": "scratch",
        "खरोंच": "scratch",
        "footstep": "footstep", "footsteps": "footstep", "steps": "footstep",
        "कदम": "footstep", "कदमों": "footstep",
        "creak": "creak", "creaks": "creak", "creaked": "creak", "creaking": "creak",
        "चरमराई": "creak", "चरमराने": "creak",
        "slam": "boom", "slammed": "boom", "bang": "boom", "banged": "boom", "boom": "boom",
        "धमाका": "boom", "धड़ाम": "boom",
    }

    triggers = []
    last_time = {}
    for word, ts in word_events:
        if word in keyword_map:
            sfx_type = keyword_map[word]
            if ts - last_time.get(sfx_type, -10.0) >= 2.5:
                triggers.append((sfx_type, ts))
                last_time[sfx_type] = ts
                print(f"SFX cue: '{word}' -> {sfx_type} at {ts:.2f}s")
            if len(triggers) >= 6:
                break

    sfx_files = {}
    inputs = ["-i", voice_path, "-i", drone_path]
    filter_parts = ["[0:a]volume=1.0[v]", "[1:a]volume=0.5[d]"]
    mix_labels = ["[v]", "[d]"]

    for idx, (sfx_type, ts) in enumerate(triggers):
        if sfx_type not in sfx_files:
            p = f"sfx_{sfx_type}.wav"
            synthesize_sfx(sfx_type, p)
            sfx_files[sfx_type] = p

        inputs.extend(["-i", sfx_files[sfx_type]])
        input_idx = idx + 2
        delay_ms = int(ts * 1000)
        label = f"s{idx}"
        filter_parts.append(f"[{input_idx}:a]adelay={delay_ms}|{delay_ms},volume=1.1[{label}]")
        mix_labels.append(f"[{label}]")

    n_inputs = len(mix_labels)
    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={n_inputs}:duration=first:normalize=0,alimiter=limit=0.95[out]"
    )

    subprocess.check_call([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[out]",
        "-c:a", "aac", "-b:a", "160k",
        out_audio
    ])


def build_video(image_paths, audio_path, ass_path, out_mp4):
    total_dur = get_audio_duration(audio_path) + 0.5
    per_scene = total_dur / len(image_paths)
    frames = int(per_scene * 30) + 1
    clip_paths = []

    for i, img in enumerate(image_paths):
        clip = f"clip_{i}.mp4"
        clip_paths.append(clip)
        if i % 2 == 0:
            zp = f"zoompan=z='min(zoom+0.0010,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30"
        else:
            zp = f"zoompan=z='if(lte(zoom,1.0),1.18,max(1.001,zoom-0.0010))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30"

        vf = (
            f"crop=iw:ih*0.92:0:0,scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},setsar=1,{zp},vignette=PI/5,format=yuv420p"
        )

        print(f"Building {clip} from {img} ({per_scene:.2f}s)...")
        subprocess.check_call([
            "ffmpeg", "-y", "-loop", "1", "-i", img,
            "-vf", vf,
            "-t", f"{per_scene:.2f}",
            "-r", "30",
            "-video_track_timescale", "15360",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-an", clip
        ])

    with open("clips.txt", "w") as f:
        for c in clip_paths:
            f.write(f"file '{c}'\n")

    subprocess.check_call([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "clips.txt",
        "-c", "copy", "raw_video.mp4"
    ])

    subprocess.check_call([
        "ffmpeg", "-y", "-i", "raw_video.mp4", "-i", audio_path,
        "-vf", f"ass={ass_path}",
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "160k",
        out_mp4
    ])


def make_thumbnail(bg_path, title, out_path):
    raw = Image.open(bg_path).convert("RGB")
    raw = raw.crop((0, 0, raw.width, int(raw.height * 0.92)))
    img = raw.resize((W, H))

    draw = ImageDraw.Draw(img)
    deva_font = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    latin_font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    font_path = deva_font if (MODE == "hindi" and os.path.exists(deva_font)) else latin_font
    font = ImageFont.truetype(font_path, 96)

    display_title = title if MODE == "hindi" else title.upper()
    words = display_title.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=font) > W - 120 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = test
    if cur:
        lines.append(cur)

    total_h = len(lines) * 115
    y = (H - total_h) // 2
    for line in lines:
        tw = draw.textlength(line, font=font)
        x = (W - tw) // 2
        draw.text((x, y), line, font=font, fill=(255, 255, 0), stroke_width=10, stroke_fill=(0, 0, 0))
        y += 115

    img.save(out_path, quality=92)


def send_telegram(video_path, thumb_path, title, caption):
    base = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
    with open(video_path, "rb") as vf:
        requests.post(f"{base}/sendVideo", data={
            "chat_id": TELEGRAM_CHAT_ID,
            "caption": f"[{MODE.upper()}] {title}\n\n{caption}"
        }, files={"video": vf}, timeout=120).raise_for_status()

    with open(thumb_path, "rb") as tf:
        requests.post(f"{base}/sendPhoto", data={
            "chat_id": TELEGRAM_CHAT_ID,
            "caption": f"Thumbnail ({MODE})"
        }, files={"photo": tf}, timeout=60).raise_for_status()


def main():
    refresh_yt_stats()
    story = None
    for attempt in range(2):
        candidate = generate_story()
        verdict = score_story(candidate)
        print(f"Attempt {attempt + 1} score: {verdict.get('score')}/10 ({verdict.get('reason')})")
        story = candidate
        if verdict.get("score", 0) >= 8:
            break
    save_history(story["title"], story["narration"], story.get("theme", ""))


    print("Mode:", MODE)
    print("Generated:", story["title"])

    raw_title = story["title"].strip()
    yt_title = raw_title if "#shorts" in raw_title.lower() else f"{raw_title} #shorts"
    with open("title.txt", "w", encoding="utf-8") as f:
        f.write(yt_title[:100])
    with open("description.txt", "w", encoding="utf-8") as f:
        f.write(story["caption"].strip())

    img_paths = []
    for i, scene_prompt in enumerate(story["scenes"][:4]):
        path = f"scene_{i}.jpg"
        print(f"Fetching image {i + 1}/4...")
        download_image(scene_prompt, path, i)
        img_paths.append(path)
        if i < len(story["scenes"]) - 1:
            time.sleep(50)

    make_voiceover(story["narration"], "voice.mp3")
    word_events = build_yellow_word_ass("voice.mp3", "subs.ass", story["narration"])
    build_mixed_audio("voice.mp3", word_events, "mixed_audio.m4a")
    build_video(img_paths, "mixed_audio.m4a", "subs.ass", "final_short.mp4")
    make_thumbnail(img_paths[0], story["title"], "thumbnail.jpg")
    send_telegram("final_short.mp4", "thumbnail.jpg", story["title"], story["caption"])
    print("Done! Sent to Telegram.")


if __name__ == "__main__":
    main()
    
