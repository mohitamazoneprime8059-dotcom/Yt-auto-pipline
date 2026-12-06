import asyncio
import io
import math
import os
import random
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import wave

for pkg in [
    "numpy",
    "Pillow",
    "moviepy==1.0.3",
    "edge-tts",
    "google-genai",
    "google-api-python-client",
    "google-auth",
    "google-auth-oauthlib",
]:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=False)

import edge_tts
import numpy as np
from google import genai
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, CompositeAudioClip, VideoClip, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TARGET_DURATION = 40.0
TOTAL_SHOTS = 80
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
FPS = 24
FRAME_W = 1080
FRAME_H = 1920

VOICES = [
    "hi-IN-MadhurNeural",
    "hi-IN-SwaraNeural",
]

THEMES = [
    [(18, 8, 36), (72, 24, 96), (255, 165, 60), (10, 5, 20)],
    [(8, 18, 38), (22, 68, 118), (80, 220, 255), (5, 10, 22)],
    [(38, 10, 14), (115, 25, 35), (255, 110, 75), (14, 4, 6)],
    [(10, 28, 22), (24, 88, 68), (110, 255, 180), (4, 14, 10)],
    [(32, 20, 8), (105, 62, 18), (255, 215, 110), (14, 8, 3)],
]

FALLBACK_TOPICS = [
    "कलयुग का अंतिम युद्ध और भगवान कल्कि",
    "रात 12 बजे बजने वाली रहस्यमयी घंटी",
]

FALLBACK_STORIES = [
    (
        "प्राचीन मंदिर के बंद दरवाज़े का रहस्य #shorts #mystery",
        "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है जिसे कोई नहीं खोल पाया। "
        "सदियों पहले ऋषियों ने वहां असीम ऊर्जा को छिपाया था। "
        "जो भी उस द्वार के पास गया वहां अचानक तेज़ हवाएं चलने लगीं। "
        "आधुनिक तकनीक भी उस दीवार के पार कुछ नहीं देख सकी। "
        "जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।",
    ),
    (
        "रात 12 बजे बजने वाली रहस्यमयी घंटी #shorts #mystery",
        "एक पुराने खंडहर के पास हर रात ठीक बारह बजे एक घंटी की आवाज़ सुनाई देती है। "
        "आसपास कोई मंदिर या इंसान मौजूद नहीं है फिर भी वह गूंज साफ आती है। "
        "गांव के बुजुर्ग कहते हैं यह किसी अनदेखे समय का संकेत है। "
        "जो भी आधी रात को वहां गया उसका अनुभव हमेशा के लिए बदल गया। "
        "आज भी इस आवाज़ का असली कारण कोई नहीं जान पाया।",
    ),
]

MOTIONS = [
    (1.03, 1.24, 0.50, 0.50, 0.50, 0.46),
    (1.24, 1.04, 0.52, 0.48, 0.48, 0.52),
]

STYLE_ANCHORS = [
    (
        "hand-painted 2D cinematic illustration, rich gouache and ink brushwork, "
        "consistent expressive character design, dramatic volumetric lighting, deep atmospheric depth, "
        "vertical 9:16 composition, no text, no watermarks, no 3D render"
    ),
    (
        "cinematic 2D mythic concept art, expressive characters and atmospheric temples, "
        "warm golden and deep shadow contrast, rich painterly textures, "
        "vertical 9:16 composition, no text, no watermarks, no 3D render"
    ),
]


def _get_genai_client():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    try:
        return genai.Client(api_key=key)
    except Exception as e:
        print("GenAI client fallback:", e)
        return None


def get_story(client=None):
    if client is None:
        client = _get_genai_client()
    fb_title, fb_story = random.choice(FALLBACK_STORIES)
    topic = random.choice(FALLBACK_TOPICS)
    if client is None:
        return fb_title, fb_story, topic
    try:
        ideas_res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                "Give 5 gripping Hindi YouTube Shorts story topics on mystery or mythology. "
                "Only plain topic titles, one per line, no numbers, no bullets."
            ),
        )
        ideas = [
            re.sub(r"^[0-9.\-*#\s]+", "", line).strip()
            for line in (ideas_res.text or "").splitlines()
            if len(line.strip()) > 5
        ]
        if ideas:
            topic = random.choice(ideas)

        prompt = (
            f"Write a gripping 100-word Hindi YouTube Shorts narration on '{topic}' "
            "with short sentences ending in '।'. No emojis, no markdown, no scene notes."
        )
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        txt = re.sub(r"[*#\[\]()]", "", res.text or "").strip()
        if len(txt.split()) >= 40:
            return f"{topic[:55]} #shorts #hindistory", txt, topic
    except Exception as e:
        print("Gemini fallback:", e)
    return fb_title, fb_story, topic


def _enrich_scene_prompt(raw_prompt, topic, sentence, shot_idx):
    angles = ["wide establishing shot", "low-angle heroic shot"]
    lights = [
        "golden rim light with deep shadow contrast",
        "moonlit mist with glowing ember highlights",
    ]
    angle = angles[shot_idx % len(angles)]
    light = lights[shot_idx % len(lights)]
    anchor = STYLE_ANCHORS[shot_idx % len(STYLE_ANCHORS)]
    base = raw_prompt.strip().rstrip(".")
    return (
        f"{angle} of {base}. Scene action for line: '{sentence}' in story '{topic}'. "
        f"Lighting: {light}. Style: {anchor}."
    )


def generate_scene_prompts(client, topic, sentences):
    count = min(6, max(4, len(sentences)))
    selected = sentences[:count]
    raw_prompts = []

    if client is not None:
        try:
            res = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    f"Topic: {topic}\n"
                    f"Lines: {selected}\n"
                    f"Write {count} detailed visual 2D scene prompts in English.\n"
                    "Each prompt must describe: character appearance/clothing/expression, "
                    "background setting (ancient temple, house, misty valley, glowing portal, etc.), "
                    "and dramatic atmosphere. Keep character consistency across shots. "
                    "Output only one prompt per line, no numbers, no bullets."
                ),
            )
            raw_prompts = [
                re.sub(r"^[0-9.\-*#\s]+", "", line).strip()
                for line in (res.text or "").splitlines()
                if len(line.strip()) > 15
            ]
        except Exception as e:
            print("Scene prompt fallback:", e)

    if len(raw_prompts) < count:
        raw_prompts = [
            f"Expressive main character in scene for '{s}' around '{topic}', "
            "detailed attire, dramatic surroundings, flying dust and atmospheric light"
            for s in selected
        ]

    enriched = [
        _enrich_scene_prompt(raw_prompts[i], topic, selected[i], i)
        for i in range(count)
    ]
    for idx, ep in enumerate(enriched):
        print(f"Scene {idx + 1} Prompt: {ep}")
    return enriched


def _is_valid_image(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] != 3:
        return False
    if arr.shape[0] < 100 or arr.shape[1] < 100:
        return False
    if float(np.std(arr)) < 8.0:
        return False
    return True


def _fetch_pollinations_image(prompt, seed_val, cw, ch):
    short_prompt = urllib.parse.quote(prompt[:420])
    for model_tag in ["flux", "turbo"]:
        url = (
            f"https://image.pollinations.ai/prompt/{short_prompt}"
            f"?width=768&height=1344&seed={seed_val}&model={model_tag}&nologo=true"
        )
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=45) as resp:
                    raw = resp.read()
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                if _is_valid_image(img):
                    return img.resize((cw, ch), Image.Resampling.LANCZOS)
            except Exception:
                continue
    raise RuntimeError("Pollinations attempts failed")


def build_base_shot(shot_idx, caption):
    seed = shot_idx * 7919 + sum(ord(c) for c in caption)
    rng = random.Random(seed)
    top_c, bot_c, acc_c, fg_c = THEMES[(shot_idx // 4) % len(THEMES)]

    cw = int(FRAME_W * 1.3)
    ch = int(FRAME_H * 1.3)
    yg = np.linspace(0.0, 1.0, ch)[:, None]
    t_arr = np.array(top_c, dtype=np.float32)
    b_arr = np.array(bot_c, dtype=np.float32)
    bg = np.clip(t_arr * (1.0 - yg[..., None]) + b_arr * yg[..., None], 0, 255).astype(np.uint8)

    img = Image.fromarray(bg, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    style = shot_idx % 5

    ox = int(cw * rng.uniform(0.22, 0.78))
    oy = int(ch * rng.uniform(0.18, 0.44))
    orad = rng.randint(150, 340) if style in (0, 2, 4) else rng.randint(75, 165)

    for k in range(5, 0, -1):
        r = int(orad * (1.0 + k * 0.28))
        draw.ellipse([ox - r, oy - r, ox + r, oy + r], fill=(*acc_c, int(30 / k)))

    draw.ellipse([ox - orad, oy - orad, ox + orad, oy + orad], fill=(*acc_c, 160))

    for _ in range(10 if style in (1, 3) else 5):
        ang = rng.uniform(-1.15, 1.15) - math.pi / 2.0
        x2 = ox + int(math.cos(ang) * 1800)
        y2 = oy + int(math.sin(ang) * 1800)
        draw.line([(ox, oy), (x2, y2)], fill=(*acc_c, rng.randint(25, 75)), width=rng.randint(18, 70))

    mid_c = tuple(max(0, int(v * 0.45)) for v in bot_c)
    hy = int(ch * rng.uniform(0.54, 0.72))
    hills = [(int((cw / 8) * s), hy + rng.randint(-150, 120)) for s in range(1, 9)]
    draw.polygon([(0, ch), (0, hy)] + hills + [(cw, ch)], fill=(*mid_c, 240))

    fy = int(ch * 0.78)
    if style in (0, 2):
        hx = int(cw * rng.uniform(0.36, 0.64))
        hhy = fy - rng.randint(40, 130)
        draw.polygon([(hx, hhy - 145), (hx - 80, hhy + 135), (hx + 90, hhy + 135)], fill=(*fg_c, 255))
        draw.ellipse([hx - 30, hhy - 200, hx + 30, hhy - 140], fill=(*fg_c, 255))
        draw.arc([hx - 32, hhy - 202, hx + 32, hhy - 138], 200, 340, fill=(*acc_c, 230), width=5)
    elif style in (1, 4):
        pw = rng.randint(110, 195)
        draw.rectangle([0, 0, pw, ch], fill=(*fg_c, 250))
        draw.rectangle([cw - pw, 0, cw, ch], fill=(*fg_c, 250))
    else:
        for k in range(3):
            y1 = int(ch * 0.65) + k * 48
            y2 = int(ch * 0.34) + k * 48
            draw.line([(0, y1), (cw, y2)], fill=(*acc_c, 190 - k * 45), width=18 - k * 4)

    draw.rectangle([0, fy, cw, ch], fill=(*fg_c, 255))

    for _ in range(55):
        px = rng.randint(0, cw)
        py = rng.randint(0, ch)
        pr = rng.randint(3, 10)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*acc_c, rng.randint(95, 225)))

    return img.filter(ImageFilter.GaussianBlur(0.7))


def generate_scene_images(client, topic, sentences):
    prompts = generate_scene_prompts(client, topic, sentences)
    cw = int(FRAME_W * 1.3)
    ch = int(FRAME_H * 1.3)
    scene_bases = []

    for idx, prompt in enumerate(prompts):
        img = None
        try:
            img = _fetch_pollinations_image(prompt, seed_val=idx * 104729 + len(topic), cw=cw, ch=ch)
            print(f"Scene {idx + 1}: AI image generated via Pollinations")
        except Exception as e:
            print(f"Scene {idx + 1} Pollinations fallback:", e)

        if img is None and client is not None:
            for model_name in ["imagen-4.0-generate-001", "imagen-3.0-generate-002"]:
                try:
                    res = client.models.generate_images(
                        model=model_name,
                        prompt=prompt,
                        config={"number_of_images": 1, "aspect_ratio": "9:16"},
                    )
                    if res.generated_images:
                        raw_bytes = res.generated_images[0].image.image_bytes
                        cand = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                        if _is_valid_image(cand):
                            img = cand.resize((cw, ch), Image.Resampling.LANCZOS)
                            print(f"Scene {idx + 1}: AI image generated via {model_name}")
                            break
                except Exception as e:
                    print(f"Scene {idx + 1} ({model_name}) fallback:", e)

        if img is None:
            print(f"Scene {idx + 1}: Using safe base shot fallback")
            img = build_base_shot(idx, prompt)
        scene_bases.append(img)

    return scene_bases


async def save_tts(text, out_file, voice_name):
    comm = edge_tts.Communicate(text, voice_name, rate="+12%")
    await comm.save(out_file)


def make_voice(text, out_file="voice.mp3"):
    for v_name in VOICES:
        try:
            asyncio.run(save_tts(text, out_file, v_name))
            if os.path.exists(out_file) and os.path.getsize(out_file) > 1000:
                print("TTS voice used:", v_name)
                return out_file
        except Exception as e:
            print(f"TTS voice ({v_name}) fallback:", e)
    return out_file


def make_bgm_track(out_file="bgm.wav", duration=TARGET_DURATION, sr=22050):
    t = np.linspace(0.0, duration, int(sr * duration), endpoint=False)
    fade = np.minimum(1.0, np.minimum(t / 1.5, (duration - t) / 1.5))
    pad = 0.045 * np.sin(2.0 * np.pi * 110.0 * t) + 0.025 * np.sin(2.0 * np.pi * 164.81 * t)
    swell = 0.5 + 0.5 * np.sin(2.0 * np.pi * 0.5 * t - np.pi / 2.0)
    pulse = 0.028 * swell * np.sin(2.0 * np.pi * 220.0 * t)
    mix = np.clip((pad + pulse) * fade, -0.95, 0.95)
    pcm = (mix * 32767.0).astype("<i2")
    with wave.open(out_file, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_file


def get_font(size):
    for p in [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def add_caption(frame_arr, caption):
    if not caption:
        return frame_arr
    img = Image.fromarray(frame_arr)
    draw = ImageDraw.Draw(img, "RGBA")
    font = get_font(54)

    lines = []
    buf = ""
    for w in caption.split():
        cand = (buf + " " + w).strip()
        if len(cand) <= 24:
            buf = cand
        else:
            if buf:
                lines.append(buf)
            buf = w
    if buf:
        lines.append(buf)
    lines = lines[:2]

    ys = int(FRAME_H * 0.74)
    bot_y = ys + 74 * len(lines) + 38
    draw.rounded_rectangle(
        [65, ys, FRAME_W - 65, bot_y],
        radius=24,
        fill=(8, 8, 16, 180),
        outline=(255, 190, 80, 220),
        width=3,
    )

    for idx, line in enumerate(lines):
        bb = draw.textbbox((0, 0), line, font=font)
        tx = (FRAME_W - (bb[2] - bb[0])) // 2
        ty = ys + 16 + idx * 72
        draw.text((tx + 3, ty + 3), line, font=font, fill=(0, 0, 0, 235))
        draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 255))

    return np.array(img)


def make_shot_clip(shot_idx, caption, base_img=None):
    base = base_img if base_img is not None else build_base_shot(shot_idx, caption)
    bw, bh = base.size
    z0, z1, px0, px1, py0, py1 = MOTIONS[shot_idx % len(MOTIONS)]

    def render_t(t):
        p = min(1.0, max(0.0, t / SHOT_DURATION))
        ease = 1.0 - (1.0 - p) ** 2
        z = z0 + (z1 - z0) * ease
        cx = int(bw * (px0 + (px1 - px0) * ease))
        cy = int(bh * (py0 + (py1 - py0) * ease))

        cw = min(bw, int(FRAME_W / z))
        ch = min(bh, int(FRAME_H / z))
        x1 = max(0, min(bw - cw, cx - cw // 2))
        y1 = max(0, min(bh - ch, cy - ch // 2))

        cropped = base.crop((x1, y1, x1 + cw, y1 + ch)).resize(
            (FRAME_W, FRAME_H),
            Image.Resampling.BILINEAR,
        )
        arr = np.array(cropped)
        if shot_idx % 4 == 0 and t < 0.06:
            arr = np.clip(arr.astype(np.int16) + 55, 0, 255).astype(np.uint8)
        return add_caption(arr, caption)

    return VideoClip(render_t, duration=SHOT_DURATION).set_fps(FPS)


def make_video(story, audio_path, out_path="video_1.mp4", client=None, topic="", bgm_path=None):
    sents = [s.strip() for s in re.split(r"[।.!?]+", story) if s.strip()] or [story]
    scene_bases = generate_scene_images(client, topic or FALLBACK_TOPICS[0], sents)

    clips = []
    for i in range(TOTAL_SHOTS):
        idx = min(len(sents) - 1, int((i / TOTAL_SHOTS) * len(sents)))
        base_img = scene_bases[i % len(scene_bases)] if scene_bases else None
        clips.append(make_shot_clip(i, sents[idx], base_img=base_img))

    vid = concatenate_videoclips(clips, method="compose")
    tracks = []
    voice_clip = None
    bgm_clip = None

    if audio_path and os.path.exists(audio_path):
        voice_clip = AudioFileClip(audio_path)
        if voice_clip.duration > TARGET_DURATION:
            voice_clip = voice_clip.subclip(0, TARGET_DURATION)
        tracks.append(voice_clip.volumex(1.15))

    if bgm_path and os.path.exists(bgm_path):
        bgm_clip = AudioFileClip(bgm_path)
        if bgm_clip.duration > TARGET_DURATION:
            bgm_clip = bgm_clip.subclip(0, TARGET_DURATION)
        tracks.append(bgm_clip.volumex(0.32))

    if tracks:
        vid = vid.set_audio(CompositeAudioClip(tracks))

    vid.write_videofile(
        out_path,
        fps=FPS,
        codec="libx264",
        audio_codec="aac",
        preset="ultrafast",
        threads=4,
        logger=None,
    )
    if voice_clip is not None:
        voice_clip.close()
    if bgm_clip is not None:
        bgm_clip.close()
    vid.close()
    for c in clips:
        c.close()
    return out_path


def push_to_youtube(video_path, title, description):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"].strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"].strip(),
        client_secret=os.environ["YT_CLIENT_SECRET"].strip(),
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:95],
            "description": description + "\n\n#shorts #hindistory",
            "tags": ["shorts", "hindi story", "mystery"],
            "categoryId": "24",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("Uploaded Video ID:", resp.get("id"))


def main():
    client = _get_genai_client()
    title, story, topic = get_story(client)
    print("Title:", title)
    audio_path = make_voice(story, "voice.mp3")
    bgm_path = make_bgm_track("bgm.wav", duration=TARGET_DURATION)
    video_path = make_video(
        story,
        audio_path,
        "video_1.mp4",
        client=client,
        topic=topic,
        bgm_path=bgm_path,
    )
    push_to_youtube(video_path, title, story)


if __name__ == "__main__":
    main()
    
