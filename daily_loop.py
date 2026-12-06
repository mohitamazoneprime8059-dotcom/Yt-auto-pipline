import asyncio
import math
import os
import random
import re
import subprocess
import sys

import edge_tts
import numpy as np
from google import genai
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ==================== SETTINGS ====================
TARGET_DURATION = 40.0
TOTAL_SHOTS = 80
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS  # Exact 0.50 sec per shot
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


# ==================== 1. STORY GENERATION ====================
def generate_story() -> tuple[str, str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    topics = [
        "कलयुग का अंतिम युद्ध और भगवान कल्कि का आगमन",
        "एक भूतिया हवेली का रहस्य जहाँ रात 12 बजे घंटी बजती है",
        "अश्वत्थामा का शाप और आज भी जीवित होने का सच",
        "समुद्र मंथन से निकला सबसे खतरनाक रहस्य",
        "एक रहस्यमयी मंदिर जिसके दरवाज़े के पीछे समय रुक जाता है",
    ]
    topic = random.choice(topics)

    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            prompt = (
                f"Write a gripping, fast-paced Hindi YouTube Shorts narration script on: '{topic}'. "
                "Length must be around 95 to 110 Hindi words so it takes ~38-40 seconds to speak. "
                "Start with a shocking 1-line hook. Use short punchy sentences separated by '।' (purna viram). "
                "Do NOT include scene directions, emojis, asterisks, or titles—only pure spoken Hindi narration."
            )
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            text = re.sub(r"[*#\[\]()]", "", resp.text or "").strip()
            if len(text.split()) >= 40:
                title = f"{topic[:60]} #shorts #hindistories #facts"
                return title, text
        except Exception as e:
            print("Gemini fallback triggered:", e)

    fallback_story = (
        "क्या आप जानते हैं कि भारत के एक प्राचीन मंदिर के नीचे आज भी एक ऐसा दरवाज़ा बंद है जिसे कोई नहीं खोल पाया। "
        "कहा जाता है कि सदियों पहले ऋषियों ने वहां असीम ऊर्जा को कैद किया था। "
        "जब भी किसी ने उस द्वार के पास जाने की कोशिश की तो अचानक तेज़ हवाएं चलने लगीं और मशालें बुझ गईं। "
        "वैज्ञानिकों के आधुनिक उपकरण भी उस दीवार के पार कुछ भी स्कैन करने में नाकाम रहे। "
        "मान्यता है कि जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा और दुनिया का सबसे बड़ा रहस्य सामने आएगा।"
    )
    return "इस रहस्यमयी दरवाज़े के पीछे क्या छिपा है? #shorts #mystery", fallback_story


# ==================== 2. VOICEOVER (EDGE-TTS) ====================
async def _tts_async(text: str, out_mp3: str):
    communicate = edge_tts.Communicate(text, VOICE, rate="+12%")
    await communicate.save(out_mp3)


def generate_voiceover(text: str, out_mp3: str = "voice.mp3") -> str:
    asyncio.run(_tts_async(text, out_mp3))
    return out_mp3


# ==================== 3. 80-SHOT 2D DYNAMIC ENGINE ====================
def _load_font(size: int):
    for path in [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _draw_2d_shot(shot_idx: int, caption: str) -> Image.Image:
    rng = random.Random(shot_idx * 7919 + sum(ord(c) for c in caption))
    top_col, bot_col, accent_col, fg_col = THEMES[(shot_idx // 4) % len(THEMES)]

    cw, ch = int(W * 1.3), int(H * 1.3)
    y_grad = np.linspace(0, 1, ch)[:, None]
    c_top = np.array(top_col, dtype=np.float32)
    c_bot = np.array(bot_col, dtype=np.float32)
    bg_arr = np.clip(c_top * (1 - y_grad[..., None]) + c_bot * y_grad[..., None], 0, 255).astype(np.uint8)

    img = Image.fromarray(bg_arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    shot_type = shot_idx % 5

    # Sun / Moon / Portal
    orb_x = int(cw * rng.uniform(0.22, 0.78))
    orb_y = int(ch * rng.uniform(0.18, 0.44))
    orb_r = rng.randint(150, 340) if shot_type in (0, 2, 4) else rng.randint(75, 165)
    for step in range(5, 0, -1):
        r = int(orb_r * (1 + step * 0.28))
        draw.ellipse([orb_x - r, orb_y - r, orb_x + r, orb_y + r], fill=(*accent_col, int(30 / step)))
    draw.ellipse([orb_x - orb_r, orb_y - orb_r, orb_x + orb_r, orb_y + orb_r], fill=(*accent_col, 160))

    # Volumetric Light Rays
    for _ in range(10 if shot_type in (1, 3) else 5):
        ang = rng.uniform(-1.15, 1.15) - math.pi / 2
        length = rng.randint(1000, 2100)
        x2 = orb_x + int(math.cos(ang) * length)
        y2 = orb_y + int(math.sin(ang) * length)
        draw.line([(orb_x, orb_y), (x2, y2)], fill=(*accent_col, rng.randint(25, 75)), width=rng.randint(18, 75))

    # Parallax Hills / Temple Horizon
    mid_col = tuple(max(0, int(v * 0.45)) for v in bot_col)
    horizon_y = int(ch * rng.uniform(0.54, 0.72))
    poly_mid = [(0, ch), (0, horizon_y)]
    for s in range(1, 9):
        poly_mid.append((int((cw / 8) * s), horizon_y + rng.randint(-150, 120)))
    poly_mid.append((cw, ch))
    draw.polygon(poly_mid, fill=(*mid_col, 240))

    # Foreground 2D Character / Pillars / Action Slash
    fg_y = int(ch * 0.78)
    if shot_type in (0, 2):
        hx = int(cw * rng.uniform(0.36, 0.64))
        hy = fg_y - rng.randint(40, 130)
        draw.polygon([(hx, hy - 145), (hx - 80, hy + 135), (hx + 90, hy + 135)], fill=(*fg_col, 255))
        draw.ellipse([hx - 30, hy - 200, hx + 30, hy - 140], fill=(*fg_col, 255))
        draw.arc([hx - 32, hy - 202, hx + 32, hy - 138], start=200, end=340, fill=(*accent_col, 230), width=5)
    elif shot_type in (1, 4):
        pw = rng.randint(110, 195)
        draw.rectangle([0, 0, pw, ch], fill=(*fg_col, 250))
        draw.rectangle([cw - pw, 0, cw, ch], fill=(*fg_col, 250))
        draw.rectangle([pw, 0, pw + 8, ch], fill=(*accent_col, 150))
        draw.rectangle([cw - pw - 8, 0, cw - pw, ch], fill=(*accent_col, 150))
    else:
        for k in range(3):
            y_off = k * 48
            draw.line(
                [(0, int(ch * 0.65) + y_off), (cw, int(ch * 0.34) + y_off)],
                fill=(*accent_col, 190 - k * 45),
                width=18 - k * 4,
            )

    draw.rectangle([0, fg_y, cw, ch], fill=(*fg_col, 255))

    # Embers / Sparks
    for _ in range(60):
        px = rng.randint(0, cw)
        py = rng.randint(0, ch)
        pr = rng.randint(3, 10)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*accent_col, rng.randint(95, 225)))

    return img.filter(ImageFilter.GaussianBlur(radius=0.7))


def _overlay_caption(frame_arr: np.ndarray, caption: str) -> np.ndarray:
    if not caption:
        return frame_arr
    img = Image.fromarray(frame_arr)
    draw = ImageDraw.Draw(img, "RGBA")
    font = _load_font(54)

    words = caption.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if len(test) <= 24:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    box_h = 74 * len(lines) + 38
    y_start = int(H * 0.74)
    draw.rounded_rectangle(
        [65, y_start, W - 65, y_start + box_h],
        radius=24,
        fill=(8, 8, 16, 180),
        outline=(255, 190, 80, 220),
        width=3,
    )

    for idx, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        tx = (W - tw) // 2
        ty = y_start + 16 + idx * 72
        draw.text((tx + 3, ty + 3), line, font=font, fill=(0, 0, 0, 235))
        draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 255))

    return np.array(img)


def _build_microshot_clip(shot_idx: int, caption: str) -> ImageClip:
    base_img = _draw_2d_shot(shot_idx
        
