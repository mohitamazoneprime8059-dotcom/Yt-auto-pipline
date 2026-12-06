import subprocess
import sys

PACKAGES = [
    "numpy",
    "Pillow",
    "moviepy==1.0.3",
    "edge-tts",
    "google-genai",
    "google-api-python-client",
    "google-auth",
    "google-auth-oauthlib",
]


def install_deps():
    for pkg in PACKAGES:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", pkg],
            check=False,
        )


install_deps()

import asyncio
import math
import os
import random
import re
import edge_tts
import numpy as np
from google import genai
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TARGET_DURATION = 40.0
TOTAL_SHOTS = 80
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
FPS = 24
FRAME_W = 1080
FRAME_H = 1920
VOICE = "hi-IN-MadhurNeural"

THEMES = [
    [(18, 8, 36), (72, 24, 96), (255, 165, 60), (10, 5, 20)],
    [(8, 18, 38), (22, 68, 118), (80, 220, 255), (5, 10, 22)],
    [(38, 10, 14), (115, 25, 35), (255, 110, 75), (14, 4, 6)],
    [(10, 28, 22), (24, 88, 68), (110, 255, 180), (4, 14, 10)],
    [(32, 20, 8), (105, 62, 18), (255, 215, 110), (14, 8, 3)],
]

TOPICS = [
    "कलयुग का अंतिम युद्ध और भगवान कल्कि",
    "रात 12 बजे बजने वाली रहस्यमयी घंटी",
    "अश्वत्थामा का शाप और अनसुलझा सच",
    "समुद्र मंथन का सबसे खतरनाक रहस्य",
    "समय को रोक देने वाला प्राचीन मंदिर",
]

FALLBACK_TITLE = "प्राचीन मंदिर के बंद दरवाज़े का रहस्य #shorts #mystery"
FALLBACK_STORY = (
    "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है जिसे कोई नहीं खोल पाया। "
    "सदियों पहले ऋषियों ने वहां असीम ऊर्जा को छिपाया था। "
    "जो भी उस द्वार के पास गया वहां अचानक तेज़ हवाएं चलने लगीं। "
    "आधुनिक तकनीक भी उस दीवार के पार कुछ नहीं देख सकी। "
    "जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।"
)

MOTIONS = [
    (1.02, 1.25, 0.50, 0.50, 0.50, 0.46),
    (1.25, 1.03, 0.52, 0.48, 0.48, 0.52),
    (1.15, 1.19, 0.42, 0.58, 0.50, 0.50),
    (1.15, 1.19, 0.58, 0.42, 0.53, 0.47),
]


def generate_story():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    topic = random.choice(TOPICS)
    if api_key:
        try:
            prompt = (
                f"Write a gripping 100-word Hindi YouTube Shorts narration on '{topic}' "
                "with short sentences ending in '।'. No emojis, no markdown, no scene notes."
            )
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )
            cleaned = re.sub(r"[*#\[\]()]", "", resp.text or "").strip()
            if len(cleaned.split()) >= 40:
                return f"{topic[:55]} #shorts #hindistory", cleaned
        except Exception as err:
            print("Gemini fallback:", err)
    return FALLBACK_TITLE, FALLBACK_STORY


async def _tts_save(text, out_path):
    comm = edge_tts.Communicate(text, VOICE, rate="+12%")
    await comm.save(out_path)


def generate_voiceover(text, out_path="voice.mp3"):
    asyncio.run(_tts_save(text, out_path))
    return out_path


def _get_font(size):
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for font_path in candidates:
        if os.path.exists(font_path):
            return ImageFont.truetype(font_path, size)
    return ImageFont.load_default()


def _shot_seed(shot_idx, caption):
    total_ord = sum(ord(ch) for ch in caption)
    return shot_idx * 7919 + total_ord


def _make_bg_array(top_rgb, bot_rgb, cw, ch):
    y_vals = np.linspace(0.0, 1.0, ch)[:, None]
    top_arr = np.array(top_rgb, dtype=np.float32)
    bot_arr = np.array(bot_rgb, dtype=np.float32)
    out = top_arr * (1.0 - y_vals[..., None]) + bot_arr * y_vals[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def _draw_2d_shot(shot_idx, caption):
    seed_val = _shot_seed(shot_idx, caption)
    rng = random.Random(seed_val)
    top_rgb, bot_rgb, acc_rgb, fg_rgb = THEMES[(shot_idx // 4) % len(THEMES)]

    cw = int(FRAME_W * 1.3)
    ch = int(FRAME_H * 1.3)
    bg_arr = _make_bg_array(top_rgb, bot_rgb, cw, ch)

    img = Image.fromarray(bg_arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    style_idx = shot_idx % 5

    orb_x = int(cw * rng.uniform(0.22, 0.78))
    orb_y = int(ch * rng.uniform(0.18, 0.44))
    if style_idx in (0, 2, 4):
        orb_r = rng.randint(150, 340)
    else:
        orb_r = rng.randint(75, 165)

    for step in range(5, 0, -1):
        rad = int(orb_r * (1.0 + step * 0.28))
        alpha = int(30 / step)
        draw.ellipse(
            [orb_x - rad, orb_y - rad, orb_x + rad, orb_y + rad],
            fill=(*acc_rgb, alpha),
        )

    draw.ellipse(
        [orb_x - orb_r, orb
    
