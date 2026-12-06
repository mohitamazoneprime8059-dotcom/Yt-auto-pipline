import subprocess, sys

for _pkg in [
    "numpy",
    "Pillow",
    "moviepy==1.0.3",
    "edge-tts",
    "google-genai",
    "google-api-python-client",
    "google-auth",
    "google-auth-oauthlib",
]:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", _pkg], check=False)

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
W, H = 1080, 1920
VOICE = "hi-IN-MadhurNeural"

THEMES = [
    [(18, 8, 36), (72, 24, 96), (255, 165, 60), (10, 5, 20)],
    [(8, 18, 38), (22, 68, 118), (80, 220, 255), (5, 10, 22)],
    [(38, 10, 14), (115, 25, 35), (255, 110, 75), (14, 4, 6)],
    [(10, 28, 22), (24, 88, 68), (110, 255, 180), (4, 14, 10)],
    [(32, 20, 8), (105, 62, 18), (255, 215, 110), (14, 8, 3)],
]


def generate_story():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    topics = [
        "कलयुग का अंतिम युद्ध और भगवान कल्कि",
        "रात 12 बजे बजने वाली रहस्यमयी घंटी",
        "अश्वत्थामा का शाप और अनसुलझा सच",
        "समुद्र मंथन का सबसे खतरनाक रहस्य",
        "समय को रोक देने वाला प्राचीन मंदिर",
    ]
    topic = random.choice(topics)
    if key:
        try:
            prompt = (
                f"Write a gripping 100-word Hindi YouTube Shorts narration on '{topic}' "
                "with short sentences ending in '।'. No emojis, no markdown, no scene notes."
            )
            res = genai.Client(api_key=key).models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
            )
            txt = re.sub(r"[*#\[\]()]", "", res.text or "").strip()
            if len(txt.split()) >= 40:
                return f"{topic[:55]} #shorts #hindistory", txt
        except Exception as e:
            print("Gemini fallback:", e)
    return (
        "प्राचीन मंदिर के बंद दरवाज़े का रहस्य #shorts #mystery",
        "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है जिसे कोई नहीं खोल पाया। सदियों पहले ऋषियों ने वहां असीम ऊर्जा को छिपाया था। जो भी उस द्वार के पास गया वहां अचानक तेज़ हवाएं चलने लगीं। आधुनिक तकनीक भी उस दीवार के पार कुछ नहीं देख सकी। जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।",
    )


async def _tts(text, out):
    await edge_tts.Communicate(text, VOICE, rate="+12%").save(out)


def generate_voiceover(text, out="voice.mp3"):
    asyncio.run(_tts(text, out))
    return out


def _font(size):
    for p in [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _draw_2d_shot(shot_idx, caption):
    rng = random.
    
