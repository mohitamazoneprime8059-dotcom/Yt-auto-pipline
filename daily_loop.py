import asyncio, base64, io, json, math, os, pickle, random, re, subprocess, sys, time, urllib.parse, urllib.request, wave

print("DAILY_LOOP CINEMATIC SHORTS PIPELINE STARTING", flush=True)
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

# 8 unique scenes = 8 slow, hypnotic shots (~6s each = 48s) -> ZERO image repetition!
TARGET_DURATION = float(os.environ.get("TARGET_DURATION", "48.0"))
SCENE_COUNT = int(os.environ.get("SCENE_COUNT", "8"))
TOTAL_SHOTS = int(os.environ.get("TOTAL_SHOTS", "8"))
FPS = 24
FRAME_W, FRAME_H = 1080, 1920
SHOT_DURATION = TARGET_DURATION / max(TOTAL_SHOTS, 1)

VOICES = [
    ("edge", "hi-IN-MadhurNeural", "+2%"),
    ("gtts", "hi", False),
    ("edge", "en-IN-PrabhatNeural", "+2%"),
    ("edge", "en-US-GuyNeural", "+2%"),
]

# Slow, hypnotic, smooth camera angles (zoom-in, pull-back, diagonal drift, vertical rise, tilt-pan)
MOTIONS = [
    (1.02, 1.13, 0.50, 0.46, 0.50, 0.42),  # Slow hypnotic push-in upward
    (1.14, 1.03, 0.53, 0.44, 0.47, 0.48),  # Slow pull-back with gentle left drift
    (1.03, 1.14, 0.45, 0.47, 0.55, 0.44),  # Smooth cinematic pan right + zoom
    (1.13, 1.02, 0.50, 0.51, 0.50, 0.43),  # Slow vertical reveal & pull-out
    (1.02, 1.12, 0.54, 0.43, 0.46, 0.48),  # Diagonal glide down-left
    (1.12, 1.03, 0.46, 0.48, 0.54, 0.44),  # Diagonal glide up-right
    (1.03, 1.15, 0.50, 0.48, 0.50, 0.41),  # Deep center push-in
    (1.14, 1.02, 0.52, 0.45, 0.48, 0.47),  # Calm wide reveal
]

FB_PACKS = [
    (
        "हनुमान मंदिर के 4 गुप्त दान 🙏 | मंगलवार शनिवार के उपाय #shorts",
        "हनुमान मंदिर में गुप्त दान",
        "रुकिए, क्या आप जानते हैं कि हनुमान मंदिर में बिना किसी को बताए ये चार चीज़ें दान करना बेहद शुभ माना जाता है? "
        "कलयुग में हनुमान जी सबसे जल्दी प्रसन्न होने वाले देवता माने जाते हैं, और गुप्त दान का अर्थ है बिना दिखावे के पूरी श्रद्धा से की गई सेवा। "
        "पहला, हनुमान जी के सामने सरसों के तेल का दीपक चुपचाप जलाकर आ जाइए। "
        "दूसरा, वहां पर एक माचिस की डिब्बी छोड़ आइए ताकि आपके बाद आने वाला भक्त भी दीपक जला सके। "
        "तीसरा, मंगलवार या शनिवार को हनुमान जी के लिए थोड़ा सा सिंदूर अर्पित कीजिए, जिससे रुके हुए काम बनने लगते हैं। "
        "चौथा, गुड़ और भुना चना अर्पित कीजिए, जिससे मन का तनाव और बाधाएं दूर होती हैं। "
        "ध्यान रहे कि गुप्त दान बिना किसी को बताए करना है। "
        "ऐसे ही प्रसंगों के लिए चैनल को सब्सक्राइब करें और कमेंट में जय श्री राम लिखें!",
    ),
    (
        "अंतरिक्ष के 4 हैरान करने वाले रहस्य जो कम लोग जानते हैं #shorts",
        "अंतरिक्ष के रहस्य",
        "रुकिए, क्या आप जानते हैं कि गहरे अंतरिक्ष में ऐसी रहस्यमयी जगहें हैं जहाँ समय और गुरुत्वाकर्षण बिल्कुल अलग तरह से काम करते हैं? "
        "ब्रह्मांड जितना शांत दिखता है, उसके भीतर उतने ही अद्भुत चमत्कार छिपे हुए हैं। "
        "पहला, शुक्र ग्रह पर एक दिन उसके पूरे साल से भी ज्यादा लंबा होता है। "
        "दूसरा, न्यूट्रॉन तारे इतने घने होते हैं कि वे एक सेकंड में सैकड़ों बार घूम सकते हैं। "
        "तीसरा, शनि के सबसे बड़े चांद टाइटन पर पानी नहीं बल्कि मीथेन की झीलें और नदियां बहती हैं। "
        "चौथा, हमारे शरीर का हर एक तत्व करोड़ों साल पहले चमके प्राचीन तारों के भीतर बना है। "
        "यह ब्रह्मांड हर पल हमें चौंकाता है। "
        "ऐसे ही रोचक तथ्यों के लिए वीडियो को सेव करें और चैनल को सब्सक्राइब करें!",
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
    parts = [s.strip() for s in re.split(r"[.!?।]+", cleaned) if len(s.strip()) > 3]
    deduped, seen = [], set()
    for p in parts:
        norm = re.sub(r"\s+", " ", p).strip()
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            deduped.append(norm if norm[-1] in ".!?।" else norm + "।")
    deduped = deduped[:9] if len(deduped) > 9 else deduped
    return " ".join(deduped) if deduped else FB_PACKS[0][2]


def get_story(client):
    print("STEP 1: Story & Hook Generation", flush=True)
    title_fb, topic_fb, script_fb = random.choice(FB_PACKS)
    topic = os.environ.get("VIDEO_TOPIC", "").strip() or topic_fb
    if client:
        try:
            if not os.environ.get("VIDEO_TOPIC"):
                r = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents="यूट्यूब शॉर्ट्स के लिए एक दमदार विषय सरल हिंदी में दें (अंतरिक्ष, विज्ञान या भारतीय धार्मिक/पौराणिक प्रसंग पर)। सिर्फ विषय लिखें।",
                )
                cand = re.sub(r"^[0-9.\-*#\s]+", "", (r.text or "").splitlines()[0] if (r.text or "").splitlines() else "").strip()
                if len(cand) > 4:
                    topic = cand
            n = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    f"'{topic}' विषय पर 48-55 सेकंड की सहज और प्रभावशाली हिंदी यूट्यूब शॉर्ट्स स्क्रिप्ट लिखें (~115-130 शब्द)। "
                    "शुरुआत 'रुकिए, क्या आप जानते हैं...' जैसे तेज़ 3-सेकंड हुक से करें। "
                    "8 अलग-अलग विज़ुअल बीट्स के लायक स्पष्ट वाक्य रखें और अंत में छोटा CTA दें। "
                    "कोई इमोजी या मार्कडाउन न लिखें।"
                ),
            )
            txt = _clean_script(n.text or "")
            if len(txt.split()) >= 35:
                return f"{topic[:55]} | रोचक प्रसंग #shorts", topic, txt
        except Exception as e:
            print("Story fallback:", e, flush=True)
    return title_fb, topic, _clean_script(script_fb)


def _build_scene_prompts(client, topic, lines):
    beats = [lines[i % len(lines)] for i in range(SCENE_COUNT)]
    camera_angles = [
        "low-angle wide hero shot looking slightly upward",
        "intimate macro close-up with shallow depth of field",
        "over-the-shoulder temple/cosmic perspective shot",
        "three-quarter medium cinematic composition",
        "dramatic side-lit close-up with volumetric rays",
        "high-angle atmospheric establishing view",
        "eye-level centered symmetrical sacred composition",
        "wide-angle glowing horizon finale shot",
    ]
    fallback = [
        (
            f"Vertical 9:16 cinematic storytelling scene {i+1} of {SCENE_COUNT} for '{topic}' ({beats[i]}). "
            f"Camera angle: {camera_angles[i % len(camera_angles)]}. "
            "Rich golden-amber highlights, volumetric light beams, realistic 3D/cinematic textures, deep shadows, "
            "no text, no subtitles, no watermark"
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
                f"Topic: {topic}\nNarration beats:\n{joined}\n"
                f"Write exactly {SCENE_COUNT} COMPLETELY DIFFERENT, vivid English visual prompts (one per line) for vertical 9:16 YouTube Shorts scenes matching each beat. "
                "Vary the camera angle and framing in every single line (wide shot, macro close-up, low angle, side angle, over-the-shoulder, etc.) so no two scenes look alike. "
                "Use rich golden-amber and deep cinematic lighting, photorealistic/3D look, and NO text or watermarks. No numbers or bullets."
            ),
        )
        parsed = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (resp.text or "").splitlines() if len(x.strip()) > 12]
        if len(parsed) >= SCENE_COUNT:
            return [
                f"{parsed[i]}, {camera_angles[i % len(camera_angles)]}, vertical 9:16, cinematic lighting, high detail, no text, no watermark"
                for i in range(SCENE_COUNT)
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
    cropped = ImageEnhance.Contrast(cropped).enhance(1.13)
    cropped = ImageEnhance.Color(cropped).enhance(1.14)
    arr = np.asarray(cropped, dtype=np.float32)
    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    vx = (xx - cw * 0.5) / (cw * 0.5)
    vy = (yy - ch * 0.5) / (ch * 0.5)
    vig = np.clip(1.0 - 0.22 * (vx ** 2 + vy ** 2), 0.72, 1.0)[..., None]
    return np.clip(arr * vig, 0, 255).astype(np.uint8)


def _fetch_url_image(url, timeout=45, headers=None):
    req = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "Mozilla/5.0 (compatible; ShortsPipeline/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        if len(data) < 2000:
            raise ValueError("Empty or tiny image response")
        return Image.open(io.BytesIO(data)).convert("RGB")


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
            with urllib.request.urlopen(req, timeout=55) as resp:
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


def _try_pollinations_image(prompt, cw, ch, seed):
    encoded = urllib.parse.quote(prompt[:450])
    for model_name in ["flux", "turbo"]:
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&seed={seed}&nologo=true&model={model_name}"
        try:
            im = _fetch_url_image(url, timeout=50)
            if _valid_pil(im):
                return _fit_vertical_canvas(im, cw, ch)
        except Exception as e:
            print(f"Pollinations ({model_name}) skip: {e}", flush=True)
    return None


def _try_nasa_image(query_txt, cw, ch, used_hrefs):
    queries = [f"{query_txt}", "space nebula galaxy", "planets cosmos astronomy", "deep space stars"]
    for q_raw in queries:
        q = urllib.parse.quote(q_raw.strip()[:80])
        api_url = f"https://images-api.nasa.gov/search?q={q}&media_type=image"
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "ShortsPipeline/1.0"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            items = (data.get("collection") or {}).get("items") or []
            random.shuffle(items)
            for it in items[:16]:
                links = it.get("links") or []
                href = next((lk.get("href") for lk in links if lk.get("href") and lk.get("href") not in used_hrefs), None)
                if href:
                    im = _fetch_url_image(href, timeout=30)
                    if _valid_pil(im):
                        used_hrefs.add(href)
                        return _fit_vertical_canvas(im, cw, ch)
        except Exception as e:
            print(f"NASA skip ({q_raw}): {e}", flush=True)
    return None


def get_scenes(client, topic, lines):
    print(f"STEP 2: Generating {SCENE_COUNT} UNIQUE AI scenes (1 image per shot, zero repeats)", flush=True)
    cw, ch = int(FRAME_W * 1.24), int(FRAME_H * 1.24)
    prompts = _build_scene_prompts(client, topic, lines)
    used_nasa = set()
    out = []
    for i in range(SCENE_COUNT):
        arr = _try_hf_image(prompts[i], cw, ch)
        source = "HuggingFace"
        if arr is None:
            arr = _try_gemini_image(client, prompts[i], cw, ch)
            source = "Gemini"
        if arr is None:
            arr = _try_pollinations_image(prompts[i], cw, ch, seed=3030 + i * 73)
            source = "Pollinations"
        if arr is None:
            arr = _try_nasa_image(topic, cw, ch, used_nasa)
            source = "NASA"
        if arr is None:
            raise RuntimeError(f"Scene {i+1} image generation failed across all providers")
        print(f"Scene {i+1}/{SCENE_COUNT}: {source} OK", flush=True)
        out.append(arr)
    return out


async def _tts_save(text, voice, rate, path):
    await edge_tts.Communicate(text=text, voice=voice, rate=rate).save(path)


def get_voice(text, out_mp3="voiceover.mp3"):
    print("STEP 3: Hindi Voiceover", flush=True)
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
    raise RuntimeError("TTS voice generation failed")


def get_bgm(out_mp3="bgm.mp3"):
    print("STEP 4: Rich Audible Devotional/Cinematic Background Music", flush=True)
    sr = 24000
    t = np.linspace(0, TARGET_DURATION, int(TARGET_DURATION * sr), endpoint=False)

    # Warm Sa-Pa-Sa tanpura/pad chord (C3=130.81Hz, G3=196.00Hz, C4=261.63Hz, E4=329.63Hz)
    pad = (
        0.22 * np.sin(2 * math.pi * 130.81 * t + 0.15 * np.sin(2 * math.pi * 0.4 * t))
        + 0.16 * np.sin(2 * math.pi * 196.00 * t)
        + 0.12 * np.sin(2 * math.pi * 261.63 * t)
        + 0.08 * np.sin(2 * math.pi * 329.63 * t)
    ) * (0.78 + 0.22 * np.sin(2 * math.pi * 0.25 * t))

    # Gentle temple/cosmic bell-chime arpeggio notes every 2.0 seconds so BGM feels alive & musical
    notes = [523.25, 659.25, 587.33, 493.88, 523.25, 392.00, 440.00, 493.88]
    step_dur = 2.0
    step_idx = np.floor(t / step_dur).astype(int)
    local_t = t - step_idx * step_dur
    freqs = np.array([notes[i % len(notes)] for i in step_idx], dtype=np.float32)
    bell_env = np.clip(local_t / 0.06, 0.0, 1.0) * np.exp(-local_t * 2.2)
    chimes = 0.18 * bell_env * (
        np.sin(2 * math.pi * freqs * local_t)
        + 0.35 * np.sin(2 * math.pi * (freqs * 2.0) * local_t)
    )

    # Soft rhythmic pulse heartbeat
    pulse = 0.07 * (np.clip(np.sin(2 * math.pi * 1.0 * t), 0.0, 1.0) ** 3) * np.sin(2 * math.pi * 65.41 * t)

    env = np.clip(t / 1.5, 0, 1) * np.clip((TARGET_DURATION - t) / 2.0, 0, 1)
    mix = np.tanh((pad + chimes + pulse) * env * 1.35) * 0.85

    with wave.open("bgm.wav", "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run(
        ["ffmpeg", "-y", "-i", "bgm.wav", "-c:a", "libmp3lame", "-b:a", "192k", out_mp3],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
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
        raw_p = min(1.0, max(0.0, t / max(SHOT_DURATION, 1e-5)))
        # Cosine ease-in-out for slow, hypnotic, buttery-smooth camera movement
        p = 0.5 - 0.5 * math.cos(math.pi * raw_p)
        z = z0 + (z1 - z0) * p
        cw, ch = min(sw, max(64, int(FRAME_W / z))), min(sh, max(64, int(FRAME_H / z)))
        x0 = max(0, min(sw - cw, int((px0 + (px1 - px0) * p) * sw - cw / 2)))
        y0 = max(0, min(sh - ch, int((py0 + (py1 - py0) * p) * sh - ch / 2)))
        return np.asarray(
            Image.fromarray(arr[y0 : y0 + ch, x0 : x0 + cw]).resize((FRAME_W, FRAME_H), Image.Resampling.BILINEAR),
            np.uint8,
        )

    return VideoClip(frame, duration=SHOT_DURATION).set_fps(FPS)


def render_video(scenes, vo_path, bgm_path, out_mp4="final_short.mp4"):
    print(f"STEP 5: Rendering 9:16 1080x1920 Video ({len(scenes)} unique slow-motion shots)", flush=True)
    # 1-to-1 mapping: each shot uses its own unique image (no repeated scenes!)
    clips = [_shot_clip(scenes[i], i) for i in range(len(scenes))]
    vid = concatenate_videoclips(clips, method="chain").set_duration(TARGET_DURATION)
    vc = _fit_aud(vo_path, TARGET_DURATION).volumex(1.20)
    # Clearly audible warm background music bed balanced beneath Hindi narration
    bc = _fit_aud(bgm_path, TARGET_DURATION).volumex(0.32)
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
            "description": f"{topic} — रोचक जानकारी और कथाएं।\n\n#shorts #facts #viral",
            "tags": ["shorts", "facts", "hindi", "viral"],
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
    print(f"Topic: {topic} | {TARGET_DURATION}s | {SCENE_COUNT} unique slow-motion shots", flush=True)
    scenes = guard("Scenes", lambda: get_scenes(client, topic, lines), tries=2)
    vo = guard("Voice", lambda: get_voice(script))
    bgm = guard("BGM", lambda: get_bgm())
    guard("Render", lambda: render_video(scenes, vo, bgm, output_mp4))
    try:
        yt_url = guard("YouTube", lambda: upload_yt(output_mp4, topic, title), tries=2)
    except Exception as e:
        print("YouTube upload skipped after retry:", e, flush=True)
        yt_url = None
    summary = {
        "topic": topic,
        "title": title,
        "script": script,
        "duration": TARGET_DURATION,
        "shots": len(scenes),
        "scenes": len(scenes),
        "file": os.path.abspath(output_mp4),
        "youtube_url": yt_url,
    }
    with open("latest_run_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("Pipeline complete:", json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


if __name__ == "__main__":
    run_loop()
