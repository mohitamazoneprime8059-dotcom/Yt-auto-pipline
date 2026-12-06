import asyncio, math, os, random, re, edge_tts, numpy as np
from google import genai
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TARGET_DURATION, TOTAL_SHOTS, FPS, W, H = 40.0, 80, 24, 1080, 1920
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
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
    topics = ["कलयुग का अंतिम युद्ध और भगवान कल्कि", "रात 12 बजे बजने वाली रहस्यमयी घंटी", "अश्वत्थामा का शाप और अनसुलझा सच", "समुद्र मंथन का सबसे खतरनाक रहस्य", "समय को रोक देने वाला प्राचीन मंदिर"]
    topic = random.choice(topics)
    if key:
        try:
            res = genai.Client(api_key=key).models.generate_content(model="gemini-2.5-flash", contents=f"Write a gripping 100-word Hindi YouTube Shorts narration on '{topic}' with short sentences ending in '।'. No emojis, no markdown, no scene notes.")
            txt = re.sub(r"[*#\[\]()]", "", res.text or "").strip()
            if len(txt.split()) >= 40:
                return f"{topic[:55]} #shorts #hindistory", txt
        except Exception as e:
            print("Gemini fallback:", e)
    return "प्राचीन मंदिर के बंद दरवाज़े का रहस्य #shorts #mystery", "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है जिसे कोई नहीं खोल पाया। सदियों पहले ऋषियों ने वहां असीम ऊर्जा को छिपाया था। जो भी उस द्वार के पास गया वहां अचानक तेज़ हवाएं चलने लगीं। आधुनिक तकनीक भी उस दीवार के पार कुछ नहीं देख सकी। जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।"

async def _tts(text, out):
    await edge_tts.Communicate(text, VOICE, rate="+12%").save(out)

def generate_voiceover(text, out="voice.mp3"):
    asyncio.run(_tts(text, out))
    return out

def _font(size):
    for p in ["/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def _draw_2d_shot(shot_idx, caption):
    rng = random.Random(shot_idx * 7919 + sum(ord(c) for c in caption))
    top_c, bot_c, acc_c, fg_c = THEMES[(shot_idx // 4) % len(THEMES)]
    cw, ch = int(W * 1.3), int(H * 1.3)
    yg = np.linspace(0, 1, ch)[:, None]
    arr = np.clip(np.array(top_c, np.float32) * (1 - yg[..., None]) + np.array(bot_c, np.float32) * yg[..., None], 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, "RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    st = shot_idx % 5
    ox, oy = int(cw * rng.uniform(0.22, 0.78)), int(ch * rng.uniform(0.18, 0.44))
    orad = rng.randint(150, 340) if st in (0, 2, 4) else rng.randint(75, 165)
    for k in range(5, 0, -1):
        r = int(orad * (1 + k * 0.28))
        draw.ellipse([ox - r, oy - r, ox + r, oy + r], fill=(*acc_c, int(30 / k)))
    draw.ellipse([ox - orad, oy - orad, ox + orad, oy + orad], fill=(*acc_c, 160))
    for _ in range(10 if st in (1, 3) else 5):
        ang = rng.uniform(-1.15, 1.15) - math.pi / 2
        draw.line([(ox, oy), (ox + int(math.cos(ang) * 1800), oy + int(math.sin(ang) * 1800))], fill=(*acc_c, rng.randint(25, 75)), width=rng.randint(18, 70))
    mid_c = tuple(max(0, int(v * 0.45)) for v in bot_c)
    hy = int(ch * rng.uniform(0.54, 0.72))
    poly = [(0, ch), (0, hy)] + [(int((cw / 8) * s), hy + rng.randint(-150, 120)) for s in range(1, 9)] + [(cw, ch)]
    draw.polygon(poly, fill=(*mid_c, 240))
    fy = int(ch * 0.78)
    if st in (0, 2):
        hx, hhy = int(cw * rng.uniform(0.36, 0.64)), fy - rng.randint(40, 130)
        draw.polygon([(hx, hhy - 145), (hx - 80, hhy + 135), (hx + 90, hhy + 135)], fill=(*fg_c, 255))
        draw.ellipse([hx - 30, hhy - 200, hx + 30, hhy - 140], fill=(*fg_c, 255))
        draw.arc([hx - 32, hhy - 202, hx + 32, hhy - 138], 200, 340, fill=(*acc_c, 230), width=5)
    elif st in (1, 4):
        pw = rng.randint(110, 195)
        draw.rectangle([0, 0, pw, ch], fill=(*fg_c, 250))
        draw.rectangle([cw - pw, 0, cw, ch], fill=(*fg_c, 250))
    else:
        for k in range(3):
            draw.line([(0, int(ch * 0.65) + k * 48), (cw, int(ch * 0.34) + k * 48)], fill=(*acc_c, 190 - k * 45), width=18 - k * 4)
    draw.rectangle([0, fy, cw, ch], fill=(*fg_c, 255))
    for _ in range(55):
        px, py, pr = rng.randint(0, cw), rng.randint(0, ch), rng.randint(3, 10)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*acc_c, rng.randint(95, 225)))
    return img.filter(ImageFilter.GaussianBlur(0.7))

def _overlay_caption(frame_arr, caption):
    if not caption:
        return frame_arr
    img = Image.fromarray(frame_arr)
    draw = ImageDraw.Draw(img, "RGBA")
    font = _font(54)
    words, lines, cur = caption.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if len(t) <= 24:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]
    ys = int(H * 0.74)
    draw.rounded_rectangle([65, ys, W - 65, ys + 74 * len(lines) + 38], radius=24, fill=(8, 8, 16, 180), outline=(255, 190, 80, 220), width=3)
    for idx, line in enumerate(lines):
        bb = draw.textbbox((0, 0), line, font=font)
        tx, ty = (W - (bb[2] - bb[0])) // 2, ys + 16 + idx * 72
        draw.text((tx + 3, ty + 3), line, font=font, fill=(0, 0, 0, 235))
        draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 255))
    return np.array(img)
    
