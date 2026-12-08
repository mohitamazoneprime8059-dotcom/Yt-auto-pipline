import asyncio, base64, io, json, math, os, pickle, random, re, subprocess, sys, time, urllib.parse, urllib.request, wave

print("DAILY_LOOP FACT-GALAXY 3D PIPELINE STARTING", flush=True)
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
    ("edge", "hi-IN-MadhurNeural", "+3%"),
    ("gtts", "hi", False),
    ("edge", "en-US-GuyNeural", "+2%"),
    ("edge", "en-IN-PrabhatNeural", "+2%"),
    ("edge", "en-US-AriaNeural", "+2%"),
    ("gtts", "en", False),
]

MOTIONS = [
    (1.02, 1.18, 0.50, 0.48, 0.50, 0.44),
    (1.18, 1.03, 0.52, 0.46, 0.48, 0.50),
    (1.03, 1.20, 0.47, 0.50, 0.53, 0.45),
    (1.16, 1.02, 0.50, 0.52, 0.50, 0.47),
]

FB_PACKS = [
    (
        "अंतरिक्ष के 5 हैरान करने वाले तथ्य #shorts #facts",
        "अंतरिक्ष",
        "क्या आप जानते हैं कि शुक्र ग्रह पर एक दिन उसके पूरे साल से भी लंबा होता है? "
        "न्यूट्रॉन तारे एक सेकंड में सैकड़ों बार घूम सकते हैं। "
        "शनि के चांद टाइटन पर मीथेन की झीलें और नदियां हैं। "
        "गहरे अंतरिक्ष में हर आकाशगंगा के बीच खामोशी छाई रहती है। "
        "ऐसे ही कमाल के विज्ञान तथ्यों के लिए फैक्ट गैलेक्सी को फॉलो करें!",
    ),
    (
        "ब्रह्मांड और विज्ञान के अजब-गजब तथ्य #shorts #space",
        "विज्ञान और अंतरिक्ष",
        "न्यूट्रॉन तारे के एक चम्मच पदार्थ का वजन धरती पर अरबों टन हो सकता है। "
        "सूरज की रोशनी को धरती तक पहुंचने में लगभग आठ मिनट लगते हैं। "
        "बृहस्पति इतना विशाल है कि बाकी सभी ग्रह इसके अंदर समा सकते हैं। "
        "हमारे शरीर का हर तत्व प्राचीन तारों के भीतर बना है। "
        "रोज़ नई खोजों के लिए फैक्ट गैलेक्सी को सब्सक्राइब करें!",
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
            deduped.append(norm if norm[-1] in ".!?।" else norm + "।")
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
                contents="विज्ञान, अंतरिक्ष, ब्रह्मांड या तकनीक पर यूट्यूब शॉर्ट्स के 3 छोटे और सटीक विषय सरल हिंदी में दें। हर लाइन में एक विषय, बिना नंबर के।",
            )
            ideas = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (r.text or "").splitlines() if len(x.strip()) > 4]
            if ideas and not os.environ.get("VIDEO_TOPIC"):
                topic = random.choice(ideas)
            n = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    f"'{topic}' विषय पर 30 सेकंड की यूट्यूब शॉर्ट्स स्क्रिप्ट सरल हिंदी में लिखें (लगभग 70 शब्द)। "
                    "शुरुआत 2 सेकंड के दमदार हुक से करें, 3 रोचक तथ्य शामिल करें, और अंत में फैक्ट गैलेक्सी के लिए एक यादगार पंक्ति व छोटा कॉल-टू-एक्शन दें। "
                    "वाक्य छोटे और स्पष्ट रखें। कोई इमोजी या मार्कडाउन न लिखें।"
                ),
            )
            txt = _clean_script(n.text or "")
            if len(txt.split()) >= 20:
                return f"{topic[:50]} | फैक्ट गैलेक्सी #shorts #facts", topic, txt
        except Exception as e:
            print("Story fallback:", e, flush=True)
    return title_fb, topic, _clean_script(script_fb)


def _build_scene_prompts(client, topic, lines):
    beats = [lines[i % len(lines)] for i in range(SCENE_COUNT)]
    fallback = [
        (
            f"Ultra-HD 3D render, realistic volumetric cosmic visualization of {topic}, {beats[i]}, "
            "cinematic Unreal Engine 5 style 3D planet and nebula depth, dramatic rim lighting, deep space shadows, 8k photorealistic, vertical 9:16, no text, no watermark"
        )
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
                "Write exactly 4 concise, vivid English 3D visual prompts (one per line) for vertical 9:16 scenes matching each beat. "
                "Specify photorealistic 3D render, volumetric lighting, deep cosmic depth, realistic planets/stars/astronomy, and no text or watermarks. No numbers or bullets."
            ),
        )
        parsed = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (resp.text or "").splitlines() if len(x.strip()) > 12]
        if len(parsed) >= SCENE_COUNT:
            return [
                f"{p}, ultra-HD 3D render, volumetric lighting, photorealistic cosmic depth, vertical 9:16, no text"
                for p in parsed[:SCENE_COUNT]
            ]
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
    cropped = ImageEnhance.Contrast(cropped).enhance(1.14)
    cropped = ImageEnhance.Color(cropped).enhance(1.15)
    cropped = ImageEnhance.Sharpness(cropped).enhance(1.12)
    return np.asarray(cropped, np.uint8)


def _fetch_url_image(url, timeout=30, headers=None):
    req = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "FactGalaxyBot/1.0 (educational shorts pipeline)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return Image.open(io.BytesIO(resp.read())).convert("RGB")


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
            with urllib.request.urlopen(req, timeout=50) as resp:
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


def _try_pollinations_3d(prompt, cw, ch, seed):
    encoded = urllib.parse.quote(prompt[:420])
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&seed={seed}&nologo=true&model=flux"
    try:
        im = _fetch_url_image(url, timeout=45)
        if _valid_pil(im):
            return _fit_vertical_canvas(im, cw, ch)
    except Exception as e:
        print(f"Pollinations 3D skip: {e}", flush=True)
    return None


def _try_nasa_image(query_txt, cw, ch, used_hrefs):
    queries = [f"{query_txt} nebula galaxy", "deep space nebula Hubble", "planets solar system NASA", "supernova black hole space"]
    for q_raw in queries:
        q = urllib.parse.quote(q_raw.strip()[:80])
        api_url = f"https://images-api.nasa.gov/search?q={q}&media_type=image"
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "FactGalaxyBot/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            items = (data.get("collection") or {}).get("items") or []
            random.shuffle(items)
            for it in items[:12]:
                links = it.get("links") or []
                href = next((lk.get("href") for lk in links if lk.get("href") and lk.get("href") not in used_hrefs), None)
                if href:
                    im = _fetch_url_image(href, timeout=25)
                    if _valid_pil(im):
                        used_hrefs.add(href)
                        return _fit_vertical_canvas(im, cw, ch)
        except Exception as e:
            print(f"NASA skip ({q_raw}): {e}", flush=True)
    return None


def make_3d_scene(idx, seed_str):
    """Volumetric 3D ray-shaded planet/star/nebula fallback (replaces flat 2D shapes)."""
    rng = random.Random(idx * 7919 + sum(ord(c) for c in seed_str))
    cw, ch = int(FRAME_W * 1.3), int(FRAME_H * 1.3)

    palettes = [
        ((6, 10, 26), (24, 52, 110), (255, 178, 72), (110, 185, 255)),
        ((10, 6, 28), (58, 22, 96), (92, 228, 255), (210, 120, 255)),
        ((20, 8, 16), (96, 24, 42), (255, 138, 68), (255, 215, 130)),
        ((5, 20, 26), (16, 72, 84), (115, 255, 196), (70, 195, 255)),
    ]
    bg_dark, bg_mid, key_col, rim_col = palettes[idx % len(palettes)]

    y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
    nx = (x - cw * 0.5) / (cw * 0.5)
    ny = (y - ch * 0.45) / (cw * 0.5)

    # Multi-layered 3D nebula depth field
    swirl = np.sin(nx * 2.6 + idx) * np.cos(ny * 2.2 - idx * 0.7) + 0.5 * np.sin((nx + ny) * 4.5)
    nebula_mask = np.clip(0.45 + 0.35 * swirl - 0.25 * (nx ** 2 + ny ** 2), 0.0, 1.0)[..., None]

    bg0 = np.array(bg_dark, dtype=np.float32)
    bg1 = np.array(bg_mid, dtype=np.float32)
    key_f = np.array(key_col, dtype=np.float32)
    rim_f = np.array(rim_col, dtype=np.float32)

    canvas = bg0 * (1.0 - nebula_mask) + bg1 * nebula_mask
    # Distant cosmic core glow
    lx, ly = [-0.45, 0.45, -0.35, 0.40][idx % 4], [-0.42, -0.38, 0.35, -0.45][idx % 4]
    light_dist = np.sqrt((nx - lx) ** 2 + (ny - ly) ** 2)
    canvas += key_f * (0.38 * np.exp(-(light_dist / 0.65) ** 2)[..., None])

    # 3D shaded sphere with Lambertian diffuse, specular highlight, and Fresnel atmospheric rim
    rad = 0.56
    r2 = nx ** 2 + ny ** 2
    sphere_mask = r2 <= rad ** 2
    nz = np.sqrt(np.maximum(0.0, rad ** 2 - r2))

    # Surface normal
    inv_r = 1.0 / rad
    snx, sny, snz = nx * inv_r, ny * inv_r, nz * inv_r

    # Procedural 3D planetary banding & terrain relief
    lat = sny * 5.5 + 0.35 * np.sin(snx * 7.0 + idx * 1.4) + 0.18 * np.cos((snx - snz) * 11.0)
    bands = 0.5 + 0.5 * np.sin(lat * math.pi)
    micro = 0.5 + 0.5 * np.cos(snx * 16.0 + sny * 14.0 + snz * 9.0)
    albedo = (
        bg1 * 0.45
        + key_f * (0.42 * bands[..., None] + 0.12 * micro[..., None])
        + rim_f * (0.28 * (1.0 - bands[..., None]))
    )

    # Key light vector
    ldir = np.array([lx, ly, 0.72], dtype=np.float32)
    ldir /= np.linalg.norm(ldir)
    ndotl = np.clip(snx * ldir[0] + sny * ldir[1] + snz * ldir[2], 0.0, 1.0)

    # Specular reflection + Fresnel rim glow
    half_v = ldir + np.array([0.0, 0.0, 1.0], dtype=np.float32)
    half_v /= np.linalg.norm(half_v)
    spec = np.clip(snx * half_v[0] + sny * half_v[1] + snz * half_v[2], 0.0, 1.0) ** 22
    fresnel = np.clip(1.0 - snz, 0.0, 1.0) ** 3.2

    shaded_sphere = (
        albedo * (0.08 + 1.05 * ndotl[..., None])
        + key_f * (0.32 * spec[..., None])
        + rim_f * (0.65 * fresnel[..., None] * (0.35 + 0.65 * ndotl[..., None]))
    )

    # Atmospheric outer halo around the 3D planet
    halo = np.exp(-((np.sqrt(r2) - rad) / 0.085) ** 2) * (~sphere_mask)
    canvas += rim_f * (0.42 * halo[..., None])
    canvas = np.where(sphere_mask[..., None], shaded_sphere, canvas)

    # Tilted 3D planetary ring with depth occlusion
    tilt = [0.34, -0.30, 0.28, -0.36][idx % 4]
    rx = nx * math.cos(tilt) - ny * math.sin(tilt)
    ry = (nx * math.sin(tilt) + ny * math.cos(tilt)) * 3.4
    ring_r = np.sqrt(rx ** 2 + ry ** 2)
    in_ring = (ring_r >= rad * 1.24) & (ring_r <= rad * 2.05)
    ring_tex = 0.55 + 0.45 * np.sin(ring_r * 48.0)
    front_half = ry > 0
    ring_visible = in_ring & (front_half | (~sphere_mask))
    ring_col = (key_f * 0.65 + rim_f * 0.45) * ring_tex[..., None]
    canvas = np.where(ring_visible[..., None], canvas * 0.35 + ring_col * 0.72, canvas)

    img = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), "RGB")
    star_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sd = ImageDraw.Draw(star_layer, "RGBA")
    for _ in range(260):
        sx, sy = rng.randint(0, cw - 1), rng.randint(0, ch - 1)
        sr = rng.choice([1, 1, 2, 2, 3])
        alpha = rng.randint(130, 255)
        sd.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 252, 242, alpha))
    img = Image.alpha_composite(img.convert("RGBA"), star_layer).convert("RGB")
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Sharpness(img).enhance(1.15)
    return np.asarray(img, np.uint8)


def get_scenes(client, topic, lines):
    print("STEP 2: Generating 4 3D scene images (HF 3D -> Gemini 3D -> Pollinations 3D -> NASA Space -> 3D Shaded Fallback)", flush=True)
    cw, ch = int(FRAME_W * 1.3), int(FRAME_H * 1.3)
    prompts = _build_scene_prompts(client, topic, lines)
    used_nasa = set()
    out = []
    for i in range(SCENE_COUNT):
        arr = _try_hf_image(prompts[i], cw, ch)
        if arr is not None:
            print(f"Scene {i+1}: HuggingFace 3D OK", flush=True)
        else:
            arr = _try_gemini_image(client, prompts[i], cw, ch)
            if arr is not None:
                print(f"Scene {i+1}: Gemini 3D OK", flush=True)
        if arr is None:
            arr = _try_pollinations_3d(prompts[i], cw, ch, seed=1001 + i * 37)
            if arr is not None:
                print(f"Scene {i+1}: Pollinations 3D OK", flush=True)
        if arr is None:
            arr = _try_nasa_image(topic, cw, ch, used_nasa)
            if arr is not None:
                print(f"Scene {i+1}: NASA High-Res Space Image OK", flush=True)
        if arr is None:
            arr = make_3d_scene(i, f"{topic}-{lines[i % len(lines)]}-3d-{i}")
            print(f"Scene {i+1}: 3D Ray-Shaded Planet Scene OK", flush=True)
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
            "description": f"{topic} — फैक्ट गैलेक्सी के प्रमाणित विज्ञान और अंतरिक्ष तथ्य।\n\n#shorts #facts #space #factgalaxy",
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
