import os
import json
import time
import urllib.parse
import subprocess
import asyncio
import requests
import edge_tts
from faster_whisper import WhisperModel
from PIL import Image, ImageDraw, ImageFont

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

MODEL = "gemini-3.5-flash-lite"
VOICE = "en-US-ChristopherNeural"  # Deep, moody narration voice
W, H = 1080, 1920


def generate_story():
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={GEMINI_API_KEY}"
    prompt = """
Write a chilling 40-50 second short-form horror story in the "strange town rule" style (like glowing footprints, midnight curfew, weird warnings, and a sudden cliffhanger twist).

Return ONLY valid JSON with no markdown fences, matching this exact schema:
{
  "title": "Short punchy thumbnail title (3-5 words, ALL CAPS)",
  "caption": "2-line engaging YouTube Shorts/Reels caption + 5 hashtags",
  "narration": "Full spoken story script (100-125 words, punchy short sentences, instant hook in sentence 1, creepy twist ending).",
  "scenes": [
    "Detailed dark moody horror illustration prompt for scene 1 (vertical 9:16, no text, cinematic lighting)",
    "Detailed dark moody horror illustration prompt for scene 2 (vertical 9:16, no text, cinematic lighting)",
    "Detailed dark moody horror illustration prompt for scene 3 (vertical 9:16, no text, cinematic lighting)",
    "Detailed dark moody horror illustration prompt for scene 4 (vertical 9:16, no text, cinematic lighting)"
  ]
}
""".strip()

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
        return json.loads(text)


def make_fallback_bg(out_path, index):
    img = Image.new("RGB", (W, H), (8, 8, 16))
    draw = ImageDraw.Draw(img)
    base = 10 + index * 4
    for y in range(H):
        shade = int(base + (y / H) * 28)
        draw.line([(0, y), (W, y)], fill=(shade, shade // 2, shade + 12))
    img.save(out_path, quality=90)


def download_image(prompt, out_path, index=0):
    encoded = urllib.parse.quote(prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&nologo=true"
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=120)
            if r.status_code in (429, 500, 502, 503, 504):
                print(f"Pollinations {r.status_code} on image {index + 1}, retrying in 30s (attempt {attempt + 1}/4)...")
                time.sleep(30)
                continue
            r.raise_for_status()
            with open(out_path, "wb") as f:
                f.write(r.content)
            return
        except requests.RequestException as e:
            print(f"Image {index + 1} request error: {e}")
            if attempt < 3:
                time.sleep(30)

    print(f"Image {index + 1} unavailable after 4 tries; using dark fallback background.")
    make_fallback_bg(out_path, index)


async def make_voiceover(text, out_path):
    communicate = edge_tts.Communicate(text, VOICE, rate="-5%", pitch="-4Hz")
    await communicate.save(out_path)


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


def build_yellow_word_ass(audio_path, ass_path):
    model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio_path, word_timestamps=True)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,84,&H0000FFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for seg in segments:
        if not seg.words:
            continue
        for w in seg.words:
            word = w.word.strip().upper().replace("{", "").replace("}", "")
            if not word:
                continue
            start = format_ass_time(w.start)
            end = format_ass_time(max(w.end, w.start + 0.08))
            lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{word}\n")

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_video(image_paths, audio_path, ass_path, out_mp4):
    total_dur = get_audio_duration(audio_path)
    per_scene = total_dur / len(image_paths)
    frames = int(per_scene * 30) + 1
    clip_paths = []

    for i, img in enumerate(image_paths):
        clip = f"clip_{i}.mp4"
        clip_paths.append(clip)
        if i % 2 == 0:
            zp = f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30"
        else:
            zp = f"zoompan=z='if(lte(zoom,1.0),1.15,max(1.001,zoom-0.0008))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30"

        cmd = [
            "ffmpeg", "-y", "-loop", "1", "-i", img,
            "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{zp}",
            "-t", f"{per_scene:.2f}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", clip
        ]
        subprocess.check_call(cmd)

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
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", out_mp4
    ])


def make_thumbnail(bg_path, title, out_path):
    img = Image.open(bg_path).convert("RGB").resize((W, H))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    font = ImageFont.truetype(font_path, 96)

    words = title.upper().split()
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
            "caption": f"{title}\n\n{caption}"
        }, files={"video": vf}, timeout=120).raise_for_status()

    with open(thumb_path, "rb") as tf:
        requests.post(f"{base}/sendPhoto", data={
            "chat_id": TELEGRAM_CHAT_ID,
            "caption": "Thumbnail"
        }, files={"photo": tf}, timeout=60).raise_for_status()


def main():
    story = generate_story()
    print("Generated:", story["title"])

    img_paths = []
    for i, scene_prompt in enumerate(story["scenes"][:4]):
        path = f"scene_{i}.jpg"
        print(f"Fetching image {i + 1}/4...")
        download_image(scene_prompt, path, i)
        img_paths.append(path)
        if i < len(story["scenes"]) - 1:
            time.sleep(50)

    asyncio.run(make_voiceover(story["narration"], "voice.mp3"))
    build_yellow_word_ass("voice.mp3", "subs.ass")
    build_video(img_paths, "voice.mp3", "subs.ass", "final_short.mp4")
    make_thumbnail(img_paths[0], story["title"], "thumbnail.jpg")
    send_telegram("final_short.mp4", "thumbnail.jpg", story["title"], story["caption"])
    print("Done! Sent to Telegram.")


if __name__ == "__main__":
    main()

                                     
