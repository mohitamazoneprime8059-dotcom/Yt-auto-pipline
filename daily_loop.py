import asyncio, base64, io, json, math, os, pickle, random, re, subprocess, sys, time, urllib.parse, urllib.request, wave

print("DAILY_LOOP FACT-GALAXY PIPELINE STARTING", flush=True)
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
from googleapiclient.http import MediaFileUpload
from moviepy.editor import (
    AudioFileClip,
    CompositeAudioClip,
    VideoClip,
    concatenate_audioclips,
    concatenate_videoclips,
)
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

TARGET_DURATION = float(os.environ.get("TARGET_DURATION", "32.0"))
TOTAL_SHOTS = int(os.environ.get("TOTAL_SHOTS", "8"))
SCENE_COUNT = int(os.environ.get("SCENE_COUNT", "4"))
FPS = 24
FRAME_W, FRAME_H = 1080, 1920
SHOT_DURATION = TARGET_DURATION / max(TOTAL_SHOTS, 1)

VOICES = [
    ("edge", "en-US-GuyNeural", "+2%"),
    ("edge", "en-IN-PrabhatNeural", "+2%"),
    ("edge", "en-US-AriaNeural", "+2%"),
    ("gtts", "en", False),
    ("edge", "hi-IN-MadhurNeural", "+3%"),
    ("gtts", "hi", False),
]

THEMES = [
    [(8, 14, 38), (28, 56, 118), (255, 194, 88)],
    [(12, 10, 34), (76, 26, 108), (92, 224, 255)],
    [(28, 12, 18), (118, 28, 44), (255, 152, 84)],
    [(8, 28, 32), (18, 86, 94), (130, 255, 196)],
]

MOTIONS = [
    (1.02, 1.18, 0.50, 0.48, 0.50, 0.44),
    (1.18, 1.03, 0.52, 0.46, 0.48, 0.50),
    (1.03, 1.20, 0.47, 0.50, 0.53, 0.45),
    (1.16, 1.02, 0.50, 0.52, 0.50, 0.47),
]

FB_PACKS = [
    (
        "5 Amazing Facts About Space #shorts #facts",
        "Space",
        "Did you know a single day on Venus lasts longer than its entire year? "
        "Neutron stars can spin hundreds of times in just one second. "
        "Saturn's moon Titan has liquid methane lakes and rivers. "
        "And out in deep space, silence rules every galaxy. "
        "Follow Fact Galaxy for more mind-blowing science facts!",
    ),
    (
        "Mind-Blowing Universe & Science Facts #shorts #space",
        "Science & Space",
        "A spoonful of neutron star material would weigh billions of tons on Earth. "
        "Light from the Sun takes about eight minutes to reach us. "
        "Jupiter is so massive that all other planets could fit inside it. "
        "Every element in your body was forged inside ancient stars. "
        "Subscribe to Fact Galaxy for daily space discoveries!",
    ),
]


def guard(name, fn, tries=3):
    for i in range(1, tries + 1):
        try:
            print(f"[GUARD] {name} ({i}/{tries})", flush=True)
            out = fn()
            if out is not None:
                return out
        except Exception as e:
            print(f"[RETRY] {name}: {e}", flush=True)
            time.sleep(1.5 * i)
    raise RuntimeError(f"[STOP] {name} failed")


def get_client():
    k = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    return genai.Client(api_key=k) if k else None


def _clean_script(txt):
    cleaned = re.sub(r"[*#\[\]()\"“”]", "", txt or "").strip()
    parts = [s.strip() for s in re.split(r"[.!?।]+", cleaned) if len(s.strip()) > 4]
    deduped, seen = [], set()
    for p in parts:
        norm = re.sub(r"\s+", " ", p).strip()
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            deduped.append(norm if norm[-1] in ".!?" else norm + ".")
    deduped = deduped[:5] if len(deduped) > 5 else deduped
    return " ".join(deduped) if deduped else FB_PACKS[0][2]


def get_story(client):
    print("STEP 1: Fact Galaxy Research & Script", flush=True)
    title_fb, topic_fb, script_fb = random.choice(FB_PACKS)
    topic = os.environ.get("VIDEO_TOPIC", "").strip() or topic_fb
    if client:
        try:
            r = client.models.generate_content(
                model="gemini-2.5-flash",
                contents="Give 3 short, accurate, verified science, space, universe, or technology YouTube Shorts topics in simple English. One per line, no numbers.",
            )
            ideas = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (r.text or "").splitlines() if len(x.strip()) > 4]
            if ideas and not os.environ.get("VIDEO_TOPIC"):
                topic = random.choice(ideas)
            n = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    f"Write an original, accurate, 30-second YouTube Shorts script in simple English on '{topic}' (~70 words total). "
                    "Start with a strong 2-second curiosity hook, include 3 verified amazing facts, end with a memorable line and a short call to action for Fact Galaxy. "
                    "Keep sentences short and distinct. No emojis, no markdown."
                ),
            )
            txt = _clean_script(n.text or "")
            if len(txt.split()) >= 25:
                return f"{topic[:55]} | Fact Galaxy #shorts #facts", topic, txt
        except Exception as e:
            print("Story fallback:", e, flush=True)
    return title_fb, topic, _clean_script(script_fb)


def _build_scene_prompts(client, topic, lines):
    beats = [lines[i % len(lines)] for i in range(SCENE_COUNT)]
    fallback = [
        f"Ultra-detailed vertical 9:16 cinematic space and science photography of {topic}, {beats[i]}, dramatic cosmic lighting, deep shadows, crisp stars and nebulae, no text, no watermark"
        for i in range(SCENE_COUNT)
    ]
    if client is None:
        return fallback
    try:
        joined = "\n".join([f"{i+1}. {beats[i]}" for i in range(SCENE_COUNT)])
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                f"Channel: Fact Galaxy (Science, Space, Facts). Topic: {topic}\nStory beats:\n{joined}\n"
                "Write exactly 4 concise, vivid English visual prompts (one per line) for vertical 9:16 scenes matching each beat. "
                "Focus on realistic astronomy, physics, nature, or technology visuals. No numbers, no bullets, no text."
            ),
        )
        parsed = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (resp.text or "").splitlines() if len(x.strip()) > 12]
        if len(parsed) >= SCENE_COUNT:
            return parsed[:SCENE_COUNT]
    except Exception as e:
        print("Scene prompt fallback:", e, flush=True)
    return fallback


def _valid_pil(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    return arr.ndim == 3 and arr.shape[2] == 3 and arr.shape[0] >= 120 and arr.shape[1] >= 120 and float(np.std(arr)) >= 14.0


def _fit_vertical_canvas(im, cw, ch):
    im = im.convert("RGB")
    iw, ih = im.size
    scale = max(cw / max(iw, 1), ch / max(ih, 1))
    nw, nh = max(cw, int(round(iw * scale))), max(ch, int(round(ih * scale)))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - cw) // 2)
    top = max(0, (nh - ch) // 2)
    cropped = resized.crop((left, top, left + cw, top + ch))
    cropped = ImageEnhance.Contrast(cropped).enhance(1.12)
    cropped = ImageEnhance.Color(cropped).enhance(1.12)
    return np.asarray(cropped, np.uint8)


def _fetch_url_image(url, timeout=25, headers=None):
    req = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "FactGalaxyBot/1.0 (educational shorts pipeline)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return Image.open(io.BytesIO(resp.read())).convert("RGB")


def _try_nasa_image(query_txt, cw, ch):
    q = urllib.parse.quote(f"{query_txt} space".strip()[:80])
    api_url = f"https://images-api.nasa.gov/search?q={q}&media_type=image"
    try:
        req = urllib.request.Request(api_url, headers={"User-Agent": "FactGalaxyBot/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        items = (data.get("collection") or {}).get("items") or []
        random.shuffle(items)
        for it in items[:8]:
            links = it.get("links") or []
            href = next((lk.get("href") for lk in links if lk.get("href")), None)
            if href:
                im = _fetch_url_image(href, timeout=25)
                if _valid_pil(im):
                    return _fit_vertical_canvas(im, cw, ch)
    except Exception as e:
        print(f"NASA skip: {e}", flush=True)
    return None


def _try_hf_image(prompt, cw, ch):
    hf_key = (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or "").strip()
    if not hf_key:
        return None
    models = [
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
        "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-xl-base-1.0",
    ]
    payload = json.dumps({"inputs": prompt, "parameters": {"width": 768, "height": 1344}}).encode("utf-8")
    for url in models:
        try:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Authorization": f"Bearer {hf_key}", "Content-Type": "application/json", "Accept": "image/png"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                im = Image.open(io.BytesIO(resp.read())).convert("RGB")
                if _valid_pil(im):
                    return _fit_vertical_canvas(im, cw, ch)
        except Exception as e:
            print(f"HF skip ({url.split('/')[-1]}): {e}", flush=True)
    return None


def _extract_gemini_inline_image(resp):
    for cand in getattr(resp, "candidates", None) or []:
        content = getattr(cand, "content", None)
        for part in getattr(content, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None)
            if data:
                raw = base64.b64decode(data) if isinstance(data, str) else bytes(data)
                im = Image.open(io.BytesIO(raw)).convert("RGB")
                if _valid_pil(im):
                    return im
    return None


def _try_gemini_image(client, prompt, cw, ch):
    if client is None:
        return None
    for m in ["imagen-4.0-generate-001", "imagen-3.0-generate-002"]:
        try:
            res = client.models.generate_images(model=m, prompt=prompt, config={"number_of_images": 1, "aspect_ratio": "9:16"})
            if getattr(res, "generated_images", None):
                im = Image.open(io.BytesIO(res.generated_images[0].image.image_bytes)).convert("RGB")
                if _valid_pil(im):
                    return _fit_vertical_canvas(im, cw, ch)
        except Exception as e:
            print(f"Imagen skip ({m}): {e}", flush=True)
    for gm in ["gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"]:
        try:
            res = client.models.generate_content(model=gm, contents=prompt, config={"response_modalities": ["IMAGE"]})
            im = _extract_gemini_inline_image(res)
            if im is not None:
                return _fit_vertical_canvas(im, cw, ch)
        except Exception as e:
            print(f"Gemini native image skip ({gm}): {e}", flush=True)
    return None


def make_2d_scene(idx, seed_str):
    rng = random.Random(idx * 7919 + sum(ord(c) for c in seed_str))
    c1, c2, acc = THEMES[idx % len(THEMES)]
    cw, ch = int(FRAME_W * 1.3), int(FRAME_H * 1.3)

    y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
    yg = y / max(ch - 1, 1)
    gx, gy = cw * [0.50, 0.36, 0.64, 0.50][idx % 4], ch * [0.34, 0.30, 0.38, 0.28][idx % 4]
    dist = np.sqrt((x - gx) ** 2 + (y - gy) ** 2)
    core_glow = np.exp(-(dist / (cw * 0.25)) ** 2)[..., None]
    halo_glow = np.exp(-(dist / (cw * 0.55)) ** 2)[..., None]
    rays = ((0.5 + 0.5 * np.cos(np.arctan2(y - gy, x - gx) * (18 + idx * 2))) * np.exp(-dist / (cw * 0.85)))[..., None]

    c1_f = np.array(c1, dtype=np.float32)
    c2_f = np.array(c2, dtype=np.float32)
    acc_f = np.array(acc, dtype=np.float32)
    mid_c = c1_f * 0.45 + c2_f * 0.55

    sky = np.where(
        yg[..., None] < 0.55,
        c1_f * (1.0 - (yg[..., None] / 0.55)) + mid_c * (yg[..., None] / 0.55),
        mid_c * (1.0 - ((yg[..., None] - 0.55) / 0.45)) + c2_f * ((yg[..., None] - 0.55) / 0.45),
    )
    sky = sky * (1.0 - 0.40 * halo_glow) + acc_f * (0.50 * core_glow + 0.28 * halo_glow + 0.20 * rays)
    img = Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8), "RGB")

    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer, "RGBA")
    for _ in range(28):
        mx, my = rng.randint(0, cw), rng.randint(int(ch * 0.08), int(ch * 0.85))
        rx, ry = rng.randint(180, 460), rng.randint(40, 120)
        mc = acc if rng.random() < 0.35 else c2
        ld.ellipse([mx - rx, my - ry, mx + rx, my + ry], fill=(*mc, rng.randint(16, 42)))
    for _ in range(180):
        sx, sy = rng.randint(0, cw), rng.randint(0, ch)
        sr = rng.choice([1, 2, 2, 3])
        ld.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 250, 235, rng.randint(120, 245)))

    cx, cy = int(cw * 0.50), int(ch * 0.46)
    rim = tuple(min(255, int(v * 0.9 + 25)) for v in acc)
    if idx % 4 == 0:
        for r in range(6, 0, -1):
            rad = 150 + r * 24
            ld.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(*acc, int(36 / r)))
        ld.ellipse([cx - 155, cy - 155, cx + 155, cy + 155], fill=(26, 20, 48, 245), outline=(*rim, 210), width=5)
        ld.ellipse([cx - 265, cy - 55, cx + 265, cy + 55], outline=(*rim, 175), width=5)
    elif idx % 4 == 1:
        for ring in range(1, 6):
            rad = ring * 78
            ld.ellipse([cx - rad, cy - int(rad * 1.15), cx + rad, cy + int(rad * 1.15)], outline=(*acc, max(40, 210 - ring * 26)), width=4)
        ld.ellipse([cx - 32, cy - 32, cx + 32, cy + 32], fill=(*rim, 235))
    elif idx % 4 == 2:
        ld.polygon([(0, ch), (0, int(ch * 0.68)), (int(cw * 0.28), int(ch * 0.54)), (int(cw * 0.54), int(ch * 0.69)), (int(cw * 0.80), int(ch * 0.52)), (cw, int(ch * 0.66)), (cw, ch)], fill=(14, 10, 26, 248))
        for bx in [int(cw * 0.30), int(cw * 0.70)]:
            for g in range(4, 0, -1):
                ld.rectangle([bx - g * 10, int(ch * 0.14), bx + g * 10, int(ch * 0.72)], fill=(*acc, int(55 / g)))
    else:
        for ang_deg in [0, 60, 120]:
            ang = math.radians(ang_deg)
            rx, ry = 270, 95
            pts = []
            for k in range(36):
                th = 2 * math.pi * k / 36
                px = cx + (math.cos(th) * rx * math.cos(ang) - math.sin(th) * ry * math.sin(ang))
                py = cy + (math.cos(th) * rx * math.sin(ang) + math.sin(th) * ry * math.cos(ang))
                pts.append((px, py))
            ld.line(pts + [pts[0]], fill=(*rim, 185), width=4)
        ld.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], fill=(*acc, 245))

    img = Image.alpha_composite(img.convert("RGBA"), layer.filter(ImageFilter.GaussianBlur(1.2))).convert("RGB")
    img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    res = ImageEnhance.Contrast(img).enhance(1.15)
    res = ImageEnhance.Color(res).enhance(1.18)
    res = ImageEnhance.Sharpness(res).enhance(1.20)
    return np.asarray(res, np.uint8)


def get_scenes(client, topic, lines):
    print("STEP 2: Generating 4 scene images (HF -> Gemini -> NASA -> High-Detail Scene)", flush=True)
    cw, ch = int(FRAME_W * 1.3), int(FRAME_H * 1.3)
    prompts = _build_scene_prompts(client, topic, lines)
    out = []
    for i in range(SCENE_COUNT):
        arr = _try_hf_image(prompts[i], cw, ch)
        if arr is not None:
            print(f"Scene {i+1}: HuggingFace OK", flush=True)
        else:
            arr = _try_gemini_image(client, prompts[i], cw, ch)
            if arr is not None:
                print(f"Scene {i+1}: Gemini OK", flush=True)
        if arr is None:
            arr = _try_nasa_image(topic, cw, ch)
            if arr is not None:
                print(f"Scene {i+1}: NASA Open Image OK", flush=True)
        if arr is None:
            arr = make_2d_scene(i, f"{topic}-{lines[i % len(lines)]}-s{i}")
            print(f"Scene {i+1}: High-Detail Scene OK", flush=True)
        out.append(arr)
    return out


async def _tts_save(text, voice, rate, path):
    await edge_tts.Communicate(text=text, voice=voice, rate=rate).save(path)


def get_voice(text, out_mp3="voiceover.mp3"):
    print("STEP 3: Voiceover", flush=True)
    for kind, p1, p2 in VOICES:
        try:
            if kind == "edge":
                asyncio.run(_tts_save(text, p1, p2, out_mp3))
            else:
                from gtts import gTTS
                gTTS(text=text, lang=p1, slow=bool(p2)).save(out_mp3)
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                print(f"Voice OK ({kind}:{p1})", flush=True)
                return out_mp3
        except Exception as e:
            print(f"Voice retry ({p1}): {e}", flush=True)
    sr = 24000
    t = np.linspace(0, TARGET_DURATION, int(TARGET_DURATION * sr), endpoint=False)
    pcm = (np.clip(0.04 * (np.clip(0.5 + 0.5 * np.sin(2 * math.pi * 3.2 * t), 0, 1) ** 2) * np.sin(2 * math.pi * 140 * t), -1, 1) * 32767).astype(np.int16)
    with wave.open("vo.wav", "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-i", "vo.wav", "-c:a", "libmp3lame", out_mp3], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return out_mp3


def get_bgm(out_mp3="bgm.mp3"):
    print("STEP 4: Ambient BGM", flush=True)
    sr = 24000
    t = np.linspace(0, TARGET_DURATION, int(TARGET_DURATION * sr), endpoint=False)
    mix = (
        0.045 * np.sin(2 * math.pi * 110 * t)
        + 0.025 * np.sin(2 * math.pi * 164.81 * t)
        + 0.035 * np.sin(2 * math.pi * 55 * t)
    ) * np.clip(t / 1.5, 0, 1) * np.clip((TARGET_DURATION - t) / 2.0, 0, 1)
    with wave.open("bgm.wav", "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-y", "-i", "bgm.wav", "-c:a", "libmp3lame", "-b:a", "192k", out_mp3], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return out_mp3


def _fit_aud(path, dur):
    c = AudioFileClip(path)
    if c.duration >= dur:
        return c.subclip(0, dur)
    return concatenate_audioclips([c] * (int(math.ceil(dur / max(c.duration, 0.5))))).subclip(0, dur)


def _shot_clip(arr, idx):
    z0, z1, px0, py0, px1, py1 = MOTIONS[idx % len(MOTIONS)]
    sh, sw, _ = arr.shape

    def frame(t):
        p = min(1.0, max(0.0, t / max(SHOT_DURATION, 1e-5)))
        z = z0 + (z1 - z0) * p
        cw, ch = min(sw, max(64, int(FRAME_W / z))), min(sh, max(64, int(FRAME_H / z)))
        x0 = max(0, min(sw - cw, int((px0 + (px1 - px0) * p) * sw - cw / 2)))
        y0 = max(0, min(sh - ch, int((py0 + (py1 - py0) * p) * sh - ch / 2)))
        return np.asarray(Image.fromarray(arr[y0 : y0 + ch, x0 : x0 + cw]).resize((FRAME_W, FRAME_H), Image.Resampling.BILINEAR), np.uint8)

    return VideoClip(frame, duration=SHOT_DURATION).set_fps(FPS)


def render_video(scenes, vo_path, bgm_path, out_mp4="final_short.mp4"):
    print("STEP 5: Rendering 9:16 1080x1920 Video", flush=True)
    shot_order = [i % len(scenes) for i in range(TOTAL_SHOTS)]
    clips = [_shot_clip(scenes[shot_order[i]], i) for i in range(TOTAL_SHOTS)]
        vid = concatenate_videoclips(clips, method="chain").set_duration(TARGET_DURATION)
    vc = _fit_aud(vo_path, TARGET_DURATION).volumex(1.25)
    bc = _fit_aud(bgm_path, TARGET_DURATION).volumex(0.18)
    try:
        vid = vid.set_audio(CompositeAudioClip([vc, bc]))
        vid.write_videofile(out_mp4, fps=FPS, codec="libx264", audio_codec="aac", preset="ultrafast", threads=2, logger=None)
    finally:
        for c in clips:
            c.close()
        vc.close()
        bc.close()
        vid.close()
    if not os.path.exists(out_mp4) or os.path.getsize(out_mp4) < 5000:
        raise RuntimeError("Video output empty")
    return out_mp4



def _creds_from_b64(b64, cid, csec, rtok, scopes):
    cleaned = re.sub(r"\s+", "", b64 or "")
    if not cleaned:
        return None
    raw = base64.b64decode(cleaned + ("=" * ((-len(cleaned)) % 4)))
    try:
        info = json.loads(raw.decode("utf-8"))
        creds = Credentials.from_authorized_user_info(info, scopes=scopes)
    except Exception:
        try:
            creds = pickle.loads(raw)
        except Exception as e:
            print("YT_TOKEN_B64 decode/unpickle skip:", e, flush=True)
            return None
    if cid and getattr(creds, "client_id", None) is None:
        creds = Credentials(
            token=getattr(creds, "token", None),
            refresh_token=getattr(creds, "refresh_token", None) or rtok,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=cid,
            client_secret=csec or getattr(creds, "client_secret", None),
            scopes=scopes,
        )
    return creds


def _yt_creds():
    scopes = ["https://www.googleapis.com/auth/youtube.upload"]
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    b64 = os.environ.get("YT_TOKEN_B64", "").strip()
    creds = _creds_from_b64(b64, cid, csec, rtok, scopes) if b64 else None
    if (not creds or not getattr(creds, "refresh_token", None)) and cid and csec and rtok:
        creds = Credentials(token=None, refresh_token=rtok, token_uri="https://oauth2.googleapis.com/token", client_id=cid, client_secret=csec, scopes=scopes)
    if creds and (getattr(creds, "expired", False) or not getattr(creds, "token", None)) and getattr(creds, "refresh_token", None):
        try:
            creds.refresh(Request())
        except Exception as e:
            print("YT refresh error:", e, flush=True)
            return None
    return creds if (creds and getattr(creds, "valid", False)) else None


def upload_yt(out_mp4, topic, title):
    print("STEP 6: YouTube Upload", flush=True)
    if os.environ.get("ENABLE_YOUTUBE_UPLOAD", "").strip().lower() == "false":
        print("YT upload disabled", flush=True)
        return None
    creds = _yt_creds()
    if not creds:
        print("YT creds invalid/missing -> video saved locally as", os.path.abspath(out_mp4), flush=True)
        return None
    yt = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": title[:95],
            "description": f"{topic} — Fact Galaxy verified science & space facts.\n\n#shorts #facts #space #factgalaxy",
            "tags": ["shorts", "facts", "space", "science", "factgalaxy"],
            "categoryId": "27",
        },
        "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "private").strip() or "private"},
    }
    res = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(out_mp4, mimetype="video/mp4", resumable=True)).execute()
    url = f"https://www.youtube.com/watch?v={res['id']}" if res.get("id") else None
    print("YT URL:", url, flush=True)
    return url


def run_loop(output_mp4="final_short.mp4", **kwargs):
    client = get_client()
    title, topic, script = guard("Story", lambda: get_story(client))
    lines = [s.strip() for s in re.split(r"[.!?।]+", script) if len(s.strip()) > 3] or [script]
    print(f"Channel: Fact Galaxy | Topic: {topic} | {TARGET_DURATION}s | {TOTAL_SHOTS} shots | {SCENE_COUNT} scenes", flush=True)
    scenes = get_scenes(client, topic, lines)
    vo = guard("Voice", lambda: get_voice(script))
    bgm = guard("BGM", lambda: get_bgm())
    guard("Render", lambda: render_video(scenes, vo, bgm, output_mp4))
    try:
        yt_url = guard("YouTube", lambda: upload_yt(output_mp4, topic, title), tries=2)
    except Exception as e:
        print("YouTube upload skipped after retry:", e, flush=True)
        yt_url = None
    summary = {
        "channel": "Fact Galaxy",
        "topic": topic,
        "title": title,
        "script": script,
        "duration": TARGET_DURATION,
        "shots": TOTAL_SHOTS,
        "scenes": SCENE_COUNT,
        "file": os.path.abspath(output_mp4),
        "youtube_url": yt_url,
    }
    with open("latest_run_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("Pipeline complete:", json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


if __name__ == "__main__":
    run_loop()
    
