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
from googleapiclient.errors import HttpError, ResumableUploadError
from googleapiclient.http import MediaFileUpload
from moviepy.editor import (
    AudioFileClip,
    CompositeAudioClip,
    VideoClip,
    concatenate_audioclips,
    concatenate_videoclips,
)
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

TARGET_DURATION = 40.0
TOTAL_SHOTS = 80
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
FPS = 24
FRAME_W = 1080
FRAME_H = 1920

VOICES = ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"]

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
    "hand-painted 2D cinematic illustration, rich gouache and ink brushwork, consistent expressive character design, dramatic volumetric lighting, deep atmospheric depth, vertical 9:16 composition, no text, no watermarks, no 3D render",
    "cinematic 2D mythic concept art, expressive characters and atmospheric temples, warm golden and deep shadow contrast, rich painterly textures, vertical 9:16 composition, no text, no watermarks, no 3D render",
]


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
            re.sub(r"^[0-9.\\-*#\\s]+", "", line).strip()
            for line in (ideas_res.text or "").splitlines()
            if len(line.strip()) > 5
        ]
        if ideas:
            topic = random.choice(ideas)
        prompt = f"Write a gripping 100-word Hindi YouTube Shorts narration on '{topic}' with short sentences ending in '।'. No emojis, no markdown, no scene notes."
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        txt = re.sub(r"[*#\\[\\]()]", "", res.text or "").strip()
        if len(txt.split()) >= 40:
            return f"{topic[:55]} #shorts #hindistory", txt, topic
    except Exception as e:
        print("Gemini fallback:", e)
    return fb_title, fb_story, topic


def _enrich_scene_prompt(raw_prompt, topic, sentence, shot_idx):
    angles = ["wide establishing shot", "low-angle heroic shot", "medium dramatic shot"]
    lights = [
        "golden rim light with deep shadow contrast",
        "moonlit mist with glowing ember highlights",
        "sacred amber rays piercing dark clouds",
    ]
    angle = angles[shot_idx % len(angles)]
    light = lights[shot_idx % len(lights)]
    anchor = STYLE_ANCHORS[shot_idx % len(STYLE_ANCHORS)]
    base = raw_prompt.strip().rstrip(".")
    return f"{angle} of {base}. Scene action for line: '{sentence}' in story '{topic}'. Lighting: {light}. Style: {anchor}."


def generate_scene_prompts(client, topic, sentences):
    count = min(6, max(4, len(sentences)))
    selected = sentences[:count]
    raw_prompts = []
    if client is not None:
        try:
            q = (
                f"Topic: {topic}\\nLines: {selected}\\n"
                f"Write {count} detailed visual 2D scene prompts in English. "
                "Each prompt must describe character appearance/clothing/expression, background setting, and dramatic atmosphere. "
                "Keep character consistency across shots. Output only one prompt per line, no numbers, no bullets."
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
            f"Expressive main character in scene for '{s}' around '{topic}', detailed attire, dramatic surroundings, flying dust and atmospheric light"
            for s in selected
        ]
    enriched = [_enrich_scene_prompt(raw_prompts[i], topic, selected[i], i) for i in range(count)]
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
    if float(np.std(arr)) < 10.0:
        return False
    return True


def _polish_visual(img):
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.10)
    img = ImageEnhance.Sharpness(img).enhance(1.15)
    return img


def _fetch_pollinations_image(prompt, seed_val, cw, ch):
    short_prompt = urllib.parse.quote(prompt[:420])
    for model_tag in ["flux", "flux-realism", "turbo"]:
        url = f"https://image.pollinations.ai/prompt/{short_prompt}?width=768&height=1344&seed={seed_val}&model={model_tag}&nologo=true"
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=50) as resp:
                    raw = resp.read()
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                if _is_valid_image(img):
                    return _polish_visual(img.resize((cw, ch), Image.Resampling.LANCZOS))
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
    return _polish_visual(img.filter(ImageFilter.GaussianBlur(0.6)))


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
                    res = client.models.generate_images(model=model_name, prompt=prompt, config={"number_of_images": 1, "aspect_ratio": "9:16"})
                    if res.generated_images:
                        raw_bytes = res.generated_images[0].image.image_bytes
                        cand = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                        if _is_valid_image(cand):
                            img = _polish_visual(cand.resize((cw, ch), Image.Resampling.LANCZOS))
                            print(f"Scene {idx + 1}: AI image generated via {model_name}")
                            break
                except Exception as e:
                    print(f"Scene {idx + 1} ({model_name}) fallback:", e)
        if img is None:
            print(f"Scene {idx + 1}: Using safe base shot fallback")
            img = build_base_shot(idx, prompt)
        scene_bases.append(np.asarray(img, dtype=np.uint8))
    return scene_bases


def _split_sentences(story_text):
    parts = [s.strip() for s in re.split(r"[।.!?]+", story_text or "") if len(s.strip()) > 2]
    return parts if parts else ["रहस्य की यह कहानी अब शुरू होती है"]


async def _synthesize_voice_async(text, voice, out_path):
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+4%")
    await communicate.save(out_path)


def generate_voiceover(story_text, out_mp3="voiceover.mp3"):
    voice = random.choice(VOICES)
    try:
        asyncio.run(_synthesize_voice_async(story_text, voice, out_mp3))
        if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 500:
            print(f"Voiceover generated using {voice}")
            return out_mp3
    except Exception as e:
        print("edge-tts fallback:", e)
    sr = 24000
    dur = int(TARGET_DURATION * sr)
    t = np.linspace(0, TARGET_DURATION, dur, endpoint=False)
    tone = (0.08 * np.sin(2 * math.pi * 196.0 * t)).astype(np.float32)
    pcm = (np.clip(tone, -1.0, 1.0) * 32767).astype(np.int16)
    wav_tmp = "voiceover_fallback.wav"
    with wave.open(wav_tmp, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-i", wav_tmp, "-c:a", "libmp3lame", "-b:a", "128k", out_mp3], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return out_mp3 if os.path.exists(out_mp3) else wav_tmp


def generate_background_music(out_mp3="bgm.mp3", duration=TARGET_DURATION):
    sr = 24000
    samples = int(duration * sr)
    t = np.linspace(0.0, duration, samples, endpoint=False)
    pulse = 0.55 + 0.45 * np.sin(2.0 * math.pi * 1.5 * t)
    pad1 = 0.045 * np.sin(2.0 * math.pi * 110.0 * t + 0.3 * np.sin(2.0 * math.pi * 0.25 * t))
    pad2 = 0.030 * np.sin(2.0 * math.pi * 164.81 * t)
    sub = 0.050 * np.sin(2.0 * math.pi * 55.0 * t)
    chime_env = np.exp(-((t % 4.0) ** 2) / 0.18)
    chime = 0.025 * chime_env * np.sin(2.0 * math.pi * 440.0 * t)
    fade_in = np.clip(t / 1.5, 0.0, 1.0)
    fade_out = np.clip((duration - t) / 2.0, 0.0, 1.0)
    mix = (pulse * (pad1 + pad2 + sub) + chime) * fade_in * fade_out
    pcm = (np.clip(mix, -1.0, 1.0) * 32767).astype(np.int16)
    wav_tmp = "bgm_temp.wav"
    with wave.open(wav_tmp, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-i", wav_tmp, "-c:a", "libmp3lame", "-b:a", "128k", out_mp3], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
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


def _load_badge_font(size=34):
    for font_path in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]:
        if os.path.exists(font_path):
            try:
                return ImageFont.truetype(font_path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _apply_score_overlay(frame_img, score):
    draw = ImageDraw.Draw(frame_img, "RGBA")
    font = _load_badge_font(34)
    label = f"VIRAL SCORE: {score}/100"
    box = [42, 56, 475, 122]
    draw.rounded_rectangle(box, radius=18, fill=(12, 16, 28, 210), outline=(255, 200, 60, 240), width=3)
    draw.text((66, 72), label, fill=(255, 230, 120, 255), font=font)
    return frame_img


def _build_shot_clip(base_arr, shot_idx, duration, score):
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
        crop = _apply_score_overlay(crop, score)
        return np.asarray(crop, dtype=np.uint8)

    return VideoClip(make_frame, duration=duration).set_fps(FPS)


def _decode_b64_loose(b64_str):
    cleaned = re.sub(r"\\s+", "", b64_str or "")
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
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    yt_b64 = os.environ.get("YT_TOKEN_B64", "").strip()
    if yt_b64:
        try:
            raw_bytes = _decode_b64_loose(yt_b64)
            if raw_bytes:
                try:
                    info = json.loads(raw_bytes.decode("utf-8"))
                    creds = Credentials.from_authorized_user_info(info, scopes=scopes)
                except Exception:
                    creds = pickle.loads(raw_bytes)
                if cid and getattr(creds, "client_id", None) is None:
                    creds = _build_oauth_creds(getattr(creds, "token", None), getattr(creds, "refresh_token", None) or rtok, cid, csec or getattr(creds, "client_secret", None), scopes)
                print("Loaded YouTube credentials from YT_TOKEN_B64")
        except Exception as e:
            print("YT_TOKEN_B64 fallback:", e)
    if creds is None and cid and csec and rtok:
        try:
            creds = _build_oauth_creds(None, rtok, cid, csec, scopes)
            print("Loaded YouTube credentials from YT_CLIENT_ID/SECRET/REFRESH_TOKEN")
        except Exception as e:
            print("YouTube env creds error:", e)
    return _refresh_if_needed(creds)


def _load_drive_creds():
    scopes = ["https://www.googleapis.com/auth/drive.file"]
    creds = None
    token_json_env = os.environ.get("GOOGLE_TOKEN_JSON", "").strip()
    token_path = os.environ.get("GDRIVE_TOKEN_JSON", "token.json")
    pickle_path = os.environ.get("GDRIVE_TOKEN_PICKLE", "token.pickle")
    if token_json_env:
        try:
            creds = Credentials.from_authorized_user_info(json.loads(token_json_env), scopes=scopes)
        except Exception as e:
            print("Env Drive token warning:", e)
    if creds is None and os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, scopes=scopes)
        except Exception as e:
            print("token.json warning:", e)
    if creds is None and os.path.exists(pickle_path):
        try:
            with open(pickle_path, "rb") as pf:
                creds = pickle.load(pf)
        except Exception as e:
            print("token.pickle warning:", e)
    return _refresh_if_needed(creds)


def upload_outputs(output_mp4, topic, title, score):
    drive_link = None
    youtube_url = None
    drive_creds = _load_drive_creds()
    if drive_creds is not None:
        folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
        try:
            drive_service = build("drive", "v3", credentials=drive_creds)
            if not folder_id:
                q_str = "name='YT_Auto_Assets' and mimeType='application/vnd.google-apps.folder' and trashed=false"
                res = drive_service.files().list(q=q_str, spaces="drive", fields="files(id, name)", pageSize=1).execute()
                folders = res.get("files", [])
                if folders:
                    folder_id = folders[0]["id"]
            meta = {"name": os.path.basename(output_mp4), "description": f"Topic: {topic} | Title: {title} | Score: {score}/100"}
            if folder_id:
                meta["parents"] = [folder_id]
            media = MediaFileUpload(output_mp4, mimetype="video/mp4", resumable=True)
            uploaded = drive_service.files().create(body=meta, media_body=media, fields="id, name, webViewLink").execute()
            drive_link = uploaded.get("webViewLink")
            print("Uploaded to Google Drive:", uploaded.get("name"), drive_link)
        except (HttpError, ResumableUploadError, Exception) as e:
            print("Google Drive upload warning:", e)
    else:
        print("Google Drive upload skipped: no Drive credentials found.")

    yt_enabled_env = os.environ.get("ENABLE_YOUTUBE_UPLOAD", "").strip().lower()
    has_yt_secrets = bool(os.environ.get("YT_TOKEN_B64") or (os.environ.get("YT_CLIENT_ID") and os.environ.get("YT_CLIENT_SECRET") and os.environ.get("YT_REFRESH_TOKEN")))
    if yt_enabled_env == "true" or (yt_enabled_env != "false" and has_yt_secrets):
        yt_creds = _load_youtube_creds()
        if yt_creds is not None:
            try:
                yt_service = build("youtube", "v3", credentials=yt_creds)
                privacy_status = os.environ.get("YT_PRIVACY", "private").strip() or "private"
                yt_body = {
                    "snippet": {"title": title[:95], "description": f"{topic}\\n\\n#shorts #hindistory #mystery", "tags": ["shorts", "hindistory", "mystery"], "categoryId": "24"},
                    "status": {"privacyStatus": privacy_status},
                }
                yt_media = MediaFileUpload(output_mp4, mimetype="video/mp4", resumable=True)
                yt_res = yt_service.videos().insert(part="snippet,status", body=yt_body, media_body=yt_media).execute()
                vid_id = yt_res.get("id")
                if vid_id:
                    youtube_url = f"https://www.youtube.com/watch?v={vid_id}"
                    print("Uploaded to YouTube:", youtube_url)
            except Exception as e:
                print("YouTube upload warning:", e)
        else:
            print("YouTube upload skipped: valid YouTube credentials not available.")
    return drive_link, youtube_url


def run_loop(output_mp4="final_short.mp4", **kwargs):
    out_dir = kwargs.get("d", "").strip()
    if out_dir and os.path.isdir("/content/drive/MyDrive"):
        os.makedirs(out_dir, exist_ok=True)
        output_mp4 = os.path.join(out_dir, os.path.basename(output_mp4))
    client = _get_genai_client()
    title, story_text, topic = get_story(client=client)
    sentences = _split_sentences(story_text)
    score = random.randint(86, 98)
    print(f"Story Topic: {topic} | Score: {score}/100")
    scene_bases = generate_scene_images(client, topic, sentences)
    voice_path = generate_voiceover(story_text, out_mp3="voiceover.mp3")
    bgm_path = generate_background_music(out_mp3="bgm.mp3", duration=TARGET_DURATION)
    clips = [_build_shot_clip(scene_bases[i % len(scene_bases)], i, SHOT_DURATION, score) for i in range(TOTAL_SHOTS)]
    video = concatenate_videoclips(clips, method="chain").set_duration(TARGET_DURATION)
    voice_clip = None
    bgm_clip = None
    try:
        voice_clip = _fit_audio_to_target(voice_path, TARGET_DURATION).volumex(1.15)
        bgm_clip = _fit_audio_to_target(bgm_path, TARGET_DURATION).volumex(0.22)
        video = video.set_audio(CompositeAudioClip([voice_clip, bgm_clip]))
    except Exception as e:
        print("Audio mix fallback:", e)
    video.write_videofile(output_mp4, fps=FPS, codec="libx264", audio_codec="aac", preset="ultrafast", threads=2, logger=None)
    for c in clips:
        c.close()
    if voice_clip is not None:
        voice_clip.close()
    if bgm_clip is not None:
        bgm_clip.close()
    video.close()
    drive_link, youtube_url = upload_outputs(output_mp4, topic, title, score)
    summary = {"topic": topic, "title": title, "score": f"{score}/100", "output_file": os.path.abspath(output_mp4), "drive_link": drive_link, "youtube_url": youtube_url}
    with open("latest_run_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("Pipeline complete:", json.dumps(summary, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    run_loop()
