import asyncio
import base64
import io
import json
import math
import os
import pickle
import random
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import wave

print("DAILY_LOOP_V2 BOOTING")

for pkg in [
    "numpy",
    "Pillow",
    "moviepy==1.0.3",
    "edge-tts",
    "gTTS",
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
from googleapiclient.errors import HttpError, ResumableUploadError
from googleapiclient.http import MediaFileUpload
from moviepy.editor import (
    AudioFileClip,
    CompositeAudioClip,
    VideoClip,
    concatenate_audioclips,
    concatenate_videoclips,
)
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

TARGET_DURATION = 25.0
TOTAL_SHOTS = 6
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
SCENE_COUNT = 4
FPS = 24
FRAME_W = 1080
FRAME_H = 1920

VOICE_CHAIN = [
    ("edge", "hi-IN-MadhurNeural", "+3%"),
    ("edge", "hi-IN-SwaraNeural", "+3%"),
    ("edge", "hi-IN-MadhurNeural", "+0%"),
    ("edge", "hi-IN-SwaraNeural", "+0%"),
    ("edge", "en-IN-PrabhatNeural", "+2%"),
    ("edge", "en-IN-NeerjaNeural", "+2%"),
    ("gtts", "hi", False),
    ("gtts", "hi", True),
    ("gtts", "en", False),
    ("ffmpeg_narration", "hi", False),
]

THEMES = [
    [(22, 10, 46), (86, 28, 118), (255, 178, 72), (18, 8, 34)],
    [(10, 22, 48), (26, 82, 142), (95, 225, 255), (8, 16, 36)],
    [(46, 12, 18), (132, 30, 42), (255, 125, 82), (22, 8, 12)],
    [(12, 34, 28), (28, 102, 78), (125, 255, 190), (8, 22, 18)],
    [(40, 24, 10), (124, 72, 22), (255, 218, 118), (22, 14, 6)],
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
        "जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।",
    ),
    (
        "रात 12 बजे बजने वाली रहस्यमयी घंटी #shorts #mystery",
        "एक पुराने खंडहर के पास हर रात ठीक बारह बजे एक घंटी की आवाज़ सुनाई देती है। "
        "आसपास कोई मंदिर या इंसान मौजूद नहीं है फिर भी वह गूंज साफ आती है। "
        "गांव के बुजुर्ग कहते हैं यह किसी अनदेखे समय का संकेत है। "
        "आज भी इस आवाज़ का असली कारण कोई नहीं जान पाया।",
    ),
]

MOTIONS = [
    (1.04, 1.18, 0.50, 0.48, 0.50, 0.45),
    (1.18, 1.04, 0.52, 0.47, 0.48, 0.50),
    (1.05, 1.20, 0.48, 0.50, 0.52, 0.46),
]

STYLE_ANCHORS = [
    "ultra detailed hand-painted 2D cinematic illustration, rich gouache and ink brushwork, consistent expressive character design, dramatic volumetric lighting, deep atmospheric depth, vertical 9:16 composition, no text, no watermarks, no 3D render",
    "high detail cinematic 2D mythic concept art, expressive characters and atmospheric ancient architecture, warm golden and deep shadow contrast, rich painterly textures, vertical 9:16 composition, no text, no watermarks, no 3D render",
]


def _guard_retry(step_name, fn, retries=3, delay_sec=2.0):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            print(f"[GUARD] {step_name} -> attempt {attempt}/{retries}")
            res = fn()
            if res is not None:
                return res
            raise RuntimeError(f"{step_name} returned empty result")
        except Exception as e:
            last_err = e
            print(f"[GUARD-RETRY] {step_name} failed on attempt {attempt}: {e}")
            if attempt < retries:
                time.sleep(delay_sec * attempt)
    raise RuntimeError(f"[GUARD-STOP] {step_name} failed after {retries} attempts: {last_err}")


def _get_genai_client():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    try:
        return genai.Client(api_key=key)
    except Exception as e:
        print("GenAI client init fallback:", e)
        return None


def get_story(client=None):
    print("STEP 1: Generating story")
    if client is None:
        client = _get_genai_client()
    fb_title, fb_story = random.choice(FALLBACK_STORIES)
    topic = random.choice(FALLBACK_TOPICS)
    if client is None:
        return fb_title, fb_story, topic
    try:
        ideas_res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents="Give 5 gripping Hindi YouTube Shorts story topics on mystery or mythology. Only plain topic titles, one per line, no numbers, no bullets.",
        )
        ideas = [
            re.sub(r"^[0-9.\-*#\\s]+", "", line).strip()
            for line in (ideas_res.text or "").splitlines()
            if len(line.strip()) > 5
        ]
        if ideas:
            topic = random.choice(ideas)
        prompt = f"Write a gripping 65-word Hindi 25-second YouTube Shorts narration on '{topic}' with short sentences ending in '।'. No emojis, no markdown, no scene notes."
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        txt = re.sub(r"[*#\\[\\]()]", "", res.text or "").strip()
        if len(txt.split()) >= 25:
            return f"{topic[:55]} #shorts #hindistory", txt, topic
    except Exception as e:
        print("Gemini fallback:", e)
    return fb_title, fb_story, topic


def _enrich_scene_prompt(raw_prompt, topic, sentence, shot_idx):
    angles = ["wide establishing shot", "low-angle heroic shot", "medium dramatic shot", "close atmospheric shot"]
    lights = [
        "golden rim light with deep shadow contrast",
        "moonlit mist with glowing ember highlights",
        "sacred amber rays piercing dark clouds",
        "warm lantern glow in deep shadows",
    ]
    angle = angles[shot_idx % len(angles)]
    light = lights[shot_idx % len(lights)]
    anchor = STYLE_ANCHORS[shot_idx % len(STYLE_ANCHORS)]
    base = raw_prompt.strip().rstrip(".")
    return f"{angle} of {base}. Scene action for line: '{sentence}' in story '{topic}'. Lighting: {light}. Style: {anchor}."


def generate_scene_prompts(client, topic, sentences):
    count = SCENE_COUNT
    part_lines = []
    for i in range(count):
        if i < len(sentences):
            part_lines.append(sentences[i])
        else:
            part_lines.append(sentences[-1] if sentences else topic)

    raw_prompts = []
    if client is not None:
        try:
            q = (
                f"Topic: {topic}\nScene Lines: {part_lines}\n"
                f"Write {count} detailed visual 2D scene prompts in English for a 25-second video. "
                "Each prompt must describe character appearance/clothing/expression, background setting, and dramatic atmosphere. "
                "Keep character consistency across all 4 scenes. Output only one prompt per line, no numbers, no bullets."
            )
            res = client.models.generate_content(model="gemini-2.5-flash", contents=q)
            raw_prompts = [
                re.sub(r"^[0-9.\\-*#\\s]+", "", line).strip()
                for line in (res.text or "").splitlines()
                if len(line.strip()) > 15
            ]
        except Exception as e:
            print("Scene prompt fallback:", e)

    if len(raw_prompts) < count:
        raw_prompts = [
            f"Expressive main character in scene for '{part_lines[i]}' around '{topic}', detailed attire, dramatic surroundings, flying dust and atmospheric light"
            for i in range(count)
        ]

    enriched = [_enrich_scene_prompt(raw_prompts[i], topic, part_lines[i], i) for i in range(count)]
    for idx, ep in enumerate(enriched):
        print(f"Scene {idx + 1} Prompt: {ep}")
    return enriched


def _is_valid_image(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] != 3:
        return False
    if arr.shape[0] < 120 or arr.shape[1] < 120:
        return False
    if float(np.std(arr)) < 16.0:
        return False
    if float(np.mean(arr)) < 12.0:
        return False
    return True


def _polish_visual(img):
    img = ImageEnhance.Contrast(img).enhance(1.15)
    img = ImageEnhance.Color(img).enhance(1.14)
    img = ImageEnhance.Sharpness(img).enhance(1.18)
    return img


def _download_rgb_image(url, timeout=30):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    if _is_valid_image(img):
        return img
    raise RuntimeError("Invalid image payload")


def build_rich_painterly_scene(shot_idx, caption):
    seed = shot_idx * 7919 + sum(ord(c) for c in caption)
    rng = random.Random(seed)
    top_c, bot_c, acc_c, fg_c = THEMES[(shot_idx // 2) % len(THEMES)]

    cw = int(FRAME_W * 1.3)
    ch = int(FRAME_H * 1.3)

    y_idx, x_idx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    yg = y_idx / max(ch - 1, 1)
    ox_f = cw * rng.uniform(0.28, 0.72)
    oy_f = ch * rng.uniform(0.20, 0.42)
    dist = np.sqrt((x_idx - ox_f) ** 2 + (y_idx - oy_f) ** 2)
    glow_f = np.exp(-(dist / (cw * 0.42)) ** 2)[..., None]

    t_arr = np.array(top_c, dtype=np.float32)[None, None, :]
    b_arr = np.array(bot_c, dtype=np.float32)[None, None, :]
    a_arr = np.array(acc_c, dtype=np.float32)[None, None, :]

    sky = t_arr * (1.0 - yg[..., None]) + b_arr * yg[..., None]
    sky = sky * (1.0 - 0.35 * glow_f) + a_arr * (0.45 * glow_f)
    arr = np.clip(sky, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")

    mist_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    mdraw = ImageDraw.Draw(mist_layer, "RGBA")
    for _ in range(18):
        cx_m = rng.randint(0, cw)
        cy_m = rng.randint(int(ch * 0.12), int(ch * 0.72))
        rx_m = rng.randint(160, 420)
        ry_m = rng.randint(55, 140)
        col_m = acc_c if rng.random() < 0.35 else bot_c
        mdraw.ellipse([cx_m - rx_m, cy_m - ry_m, cx_m + rx_m, cy_m + ry_m], fill=(*col_m, rng.randint(16, 36)))
    mist_layer = mist_layer.filter(ImageFilter.GaussianBlur(28))
    img = Image.alpha_composite(img.convert("RGBA"), mist_layer).convert("RGB")

    scene_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scene_layer, "RGBA")

    far_c = tuple(min(255, int(v * 0.65 + 18)) for v in bot_c)
    hy1 = int(ch * rng.uniform(0.50, 0.62))
    pts1 = [(0, ch), (0, hy1)]
    for s in range(1, 10):
        pts1.append((int((cw / 9) * s), hy1 + rng.randint(-120, 95)))
    pts1.append((cw, ch))
    sdraw.polygon(pts1, fill=(*far_c, 195))

    near_c = tuple(max(12, int(v * 0.42)) for v in fg_c)
    hy2 = int(ch * rng.uniform(0.64, 0.76))
    pts2 = [(0, ch), (0, hy2)]
    for s in range(1, 9):
        pts2.append((int((cw / 8) * s), hy2 + rng.randint(-110, 90)))
    pts2.append((cw, ch))
    sdraw.polygon(pts2, fill=(*near_c, 235))

    fx = int(cw * rng.uniform(0.36, 0.64))
    fy = int(ch * rng.uniform(0.56, 0.70))
    for g in range(6, 0, -1):
        rad = 45 + g * 34
        sdraw.ellipse([fx - rad, fy - rad, fx + rad, fy + rad], fill=(*acc_c, int(28 / g)))
    sdraw.polygon([(fx, fy - 130), (fx - 95, fy + 150), (fx + 95, fy + 150)], fill=(*near_c, 245))
    sdraw.ellipse([fx - 34, fy - 195, fx + 34, fy - 127], fill=(*near_c, 250))

    for _ in range(95):
        px = rng.randint(0, cw)
        py = rng.randint(int(ch * 0.10), int(ch * 0.92))
        pr = rng.randint(2, 7)
        sdraw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*acc_c, rng.randint(80, 220)))

    img = Image.alpha_composite(img.convert("RGBA"), scene_layer).convert("RGB")
    return _polish_visual(img.filter(ImageFilter.GaussianBlur(0.5)))


def _generate_single_scene(client, topic, idx, prompt):
    cw = int(FRAME_W * 1.3)
    ch = int(FRAME_H * 1.3)
    img = None
    short_q = urllib.parse.quote(prompt[:340])
    seed_val = idx * 104729 + len(topic)

    candidates = [
        ("Pollinations-flux", f"https://image.pollinations.ai/prompt/{short_q}?width=768&height=1344&seed={seed_val}&model=flux&nologo=true"),
        ("Pollinations-flux-realism", f"https://image.pollinations.ai/prompt/{short_q}?width=768&height=1344&seed={seed_val+1}&model=flux-realism&nologo=true"),
        ("Pollinations-turbo", f"https://image.pollinations.ai/prompt/{short_q}?width=768&height=1344&seed={seed_val+2}&model=turbo&nologo=true"),
        ("Pollinations-any-dark", f"https://image.pollinations.ai/prompt/{urllib.parse.quote('cinematic 2D mythic art ' + topic[:80])}?width=768&height=1344&seed={seed_val+3}&nologo=true"),
        ("Pollinations-mystery-alt", f"https://image.pollinations.ai/prompt/{urllib.parse.quote('ancient mysterious temple glowing portal 2D painting')}&width=768&height=1344&seed={seed_val+4}&nologo=true"),
    ]

    for label, url in candidates:
        try:
            cand = _download_rgb_image(url, timeout=30)
            img = _polish_visual(cand.resize((cw, ch), Image.Resampling.LANCZOS))
            print(f"Scene {idx + 1}: Image generated via {label}")
            break
        except Exception as e:
            print(f"Scene {idx + 1} ({label}) skip:", e)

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
                        img = _polish_visual(cand.resize((cw, ch), Image.Resampling.LANCZOS))
                        print(f"Scene {idx + 1}: Image generated via {model_name}")
                        break
            except Exception as e:
                print(f"Scene {idx + 1} ({model_name}) skip:", e)

    if img is None:
        print(f"Scene {idx + 1}: Using rich painterly 2D scene fallback")
        img = build_rich_painterly_scene(idx, prompt)

    arr = np.asarray(img, dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[0] < 100 or arr.shape[1] < 100:
        raise RuntimeError(f"Scene {idx + 1} invalid array")
    return arr


def generate_scene_images(client, topic, sentences):
    print("STEP 2: Generating 4 scene images with guardrail retries")
    prompts = generate_scene_prompts(client, topic, sentences)
    scene_bases = []
    for idx, prompt in enumerate(prompts):
        arr = _guard_retry(f"Scene-{idx + 1}", lambda c=client, tp=topic, i=idx, pr=prompt: _generate_single_scene(c, tp, i, pr), retries=2, delay_sec=1.5)
        scene_bases.append(arr)
    return scene_bases


def _split_sentences(story_text):
    parts = [s.strip() for s in re.split(r"[।.!?]+", story_text or "") if len(s.strip()) > 2]
    return parts if parts else ["रहस्य की यह कहानी अब शुरू होती है"]


async def _synthesize_voice_async(text, voice, rate, out_path):
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(out_path)


def generate_voiceover(story_text, out_mp3="voiceover.mp3"):
    print("STEP 3: Generating voiceover")
    for provider, param1, param2 in VOICE_CHAIN:
        if provider == "edge":
            try:
                asyncio.run(_synthesize_voice_async(story_text, param1, param2, out_mp3))
                if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                    print(f"Voiceover generated using edge-tts ({param1}, {param2})")
                    return out_mp3
            except Exception as e:
                print(f"Voice fallback ({param1}):", e)
        elif provider == "gtts":
            try:
                from gtts import gTTS
                tts = gTTS(text=story_text, lang=param1, slow=bool(param2))
                tts.save(out_mp3)
                if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                    print(f"Voiceover generated using gTTS ({param1}, slow={param2})")
                    return out_mp3
            except Exception as e:
                print(f"gTTS ({param1}) fallback:", e)

    sr = 24000
    dur = int(TARGET_DURATION * sr)
    t = np.linspace(0, TARGET_DURATION, dur, endpoint=False)
    syllable_gate = np.clip(0.5 + 0.5 * np.sin(2.0 * math.pi * 3.2 * t), 0.0, 1.0) ** 2
    f0 = 135.0 + 18.0 * np.sin(2.0 * math.pi * 1.1 * t)
    phase = 2.0 * math.pi * np.cumsum(f0) / sr
    vocal = (0.04 * syllable_gate * (np.sin(phase) + 0.5 * np.sin(2.0 * phase))).astype(np.float32)
    pcm = (np.clip(vocal, -1.0, 1.0) * 32767).astype(np.int16)
    wav_tmp = "voiceover_fallback.wav"
    with wave.open(wav_tmp, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    subprocess.run(
        ["ffmpeg", "-y", "-i", wav_tmp, "-af", "lowpass=f=1200", "-c:a", "libmp3lame", "-b:a", "128k", out_mp3],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    print("Voiceover generated using narration cadence fallback")
    return out_mp3 if os.path.exists(out_mp3) else wav_tmp


def generate_background_music(out_mp3="bgm.mp3", duration=TARGET_DURATION):
    print("STEP 4: Generating background music")
    sr = 24000
    samples = int(duration * sr)
    t = np.linspace(0.0, duration, samples, endpoint=False)
    breath = 0.65 + 0.35 * np.sin(2.0 * math.pi * 0.45 * t)
    warm_root = 0.055 * np.sin(2.0 * math.pi * 110.0 * t + 0.25 * np.sin(2.0 * math.pi * 0.2 * t))
    fifth = 0.038 * np.sin(2.0 * math.pi * 164.81 * t)
    octave_soft = 0.024 * np.sin(2.0 * math.pi * 220.0 * t + 0.15 * np.sin(2.0 * math.pi * 0.35 * t))
    sub_bass = 0.055 * np.sin(2.0 * math.pi * 55.0 * t)
    bell_env = np.exp(-((t % 5.0) ** 2) / 0.22)
    bell = 0.022 * bell_env * np.sin(2.0 * math.pi * 329.63 * t)
    fade_in = np.clip(t / 1.5, 0.0, 1.0)
    fade_out = np.clip((duration - t) / 2.0, 0.0, 1.0)
    mix = (breath * (warm_root + fifth + octave_soft) + sub_bass + bell) * fade_in * fade_out
    pcm = (np.clip(mix, -1.0, 1.0) * 32767).astype(np.int16)
    wav_tmp = "bgm_temp.wav"
    with wave.open(wav_tmp, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    subprocess.run(
        ["ffmpeg", "-y", "-i", wav_tmp, "-af", "lowpass=f=2400", "-c:a", "libmp3lame", "-b:a", "192k", out_mp3],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 500:
        print("Background music generated:", out_mp3)
        return out_mp3
    return wav_tmp


def _fit_audio_to_target(audio_path, target_dur):
    raw = AudioFileClip(audio_path)
    if raw.duration >= target_dur:
        return raw.subclip(0, target_dur)
    loops = int(math.ceil(target_dur / max(raw.duration, 0.5)))
    return concatenate_audioclips([raw] * loops).subclip(0, target_dur)


def _build_shot_clip(base_arr, shot_idx, duration):
    z0, z1, px0, py0, px1, py1 = MOTIONS[shot_idx % len(MOTIONS)]
    sh, sw, _ = base_arr.shape

    def make_frame(t):
        p = min(1.0, max(0.0, t / max(duration, 1e-5)))
        z = z0 + (z1 - z0) * p
        cx = px0 + (px1 - px0) * p
        cy = py0 + (py1 - py0) * p
        cw = min(sw, max(64, int(FRAME_W / z)))
        ch = min(sh, max(64, int(FRAME_H / z)))
        x0 = max(0, min(sw - cw, int(cx * sw - cw / 2)))
        y0 = max(0, min(sh - ch, int(cy * sh - ch / 2)))
        crop = Image.fromarray(base_arr[y0 : y0 + ch, x0 : x0 + cw]).resize((FRAME_W, FRAME_H), Image.Resampling.BILINEAR)
        return np.asarray(crop, dtype=np.uint8)

    return VideoClip(make_frame, duration=duration).set_fps(FPS)


def _decode_b64_loose(b64_str):
    cleaned = re.sub(r"\s+", "", b64_str or "")
    if not cleaned:
        return None
    pad_needed = (-len(cleaned)) % 4
    return base64.b64decode(cleaned + ("=" * pad_needed))


def _refresh_if_needed(creds):
    if creds and (getattr(creds, "expired", False) or not getattr(creds, "token", None)) and getattr(creds, "refresh_token", None):
        try:
            creds.refresh(Request())
        except Exception as e:
            print("Token refresh warning:", e)
    return creds if (creds and getattr(creds, "valid", False)) else None


def _build_oauth_creds(token_val, refresh_val, client_id_val, client_secret_val, scopes):
    token_endpoint = "https://" + "oauth2.googleapis.com/token"
    return Credentials(token=token_val, refresh_token=refresh_val, token_uri=token_endpoint, client_id=client_id_val, client_secret=client_secret_val, scopes=scopes)


def _load_youtube_creds():
    scopes = ["https://www.googleapis.com/auth/youtube.upload"]
    creds = None
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN
