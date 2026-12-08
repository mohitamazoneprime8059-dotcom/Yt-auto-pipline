import asyncio, base64, io, json, math, os, pickle, random, re, subprocess, sys, time, urllib.parse, urllib.request, wave

print("DAILY_LOOP DYNAMIC STORY-TO-IMAGE PIPELINE STARTING", flush=True)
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

TARGET_DURATION = float(os.environ.get("TARGET_DURATION", "48.0"))
SCENE_COUNT = int(os.environ.get("SCENE_COUNT", "8"))
TOTAL_SHOTS = int(os.environ.get("TOTAL_SHOTS", "8"))
FPS = 24
FRAME_W, FRAME_H = 1080, 1920
SHOT_DURATION = TARGET_DURATION / max(TOTAL_SHOTS, 1)

TEXT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-flash-lite",
]

VOICES = [
    ("edge", "hi-IN-MadhurNeural", "+2%"),
    ("gtts", "hi", False),
    ("edge", "en-IN-PrabhatNeural", "+2%"),
    ("edge", "en-US-GuyNeural", "+2%"),
]

MOTIONS = [
    (1.02, 1.13, 0.50, 0.46, 0.50, 0.42),
    (1.14, 1.03, 0.53, 0.44, 0.47, 0.48),
    (1.03, 1.14, 0.45, 0.47, 0.55, 0.44),
    (1.13, 1.02, 0.50, 0.51, 0.50, 0.43),
    (1.02, 1.12, 0.54, 0.43, 0.46, 0.48),
    (1.12, 1.03, 0.46, 0.48, 0.54, 0.44),
    (1.03, 1.15, 0.50, 0.48, 0.50, 0.41),
    (1.14, 1.02, 0.52, 0.45, 0.48, 0.47),
]

TOPIC_POOL = [
    "हनुमान मंदिर में किए जाने वाले 4 गुप्त दान और उनकी मान्यता",
    "महाभारत के युद्ध के बाद अश्वत्थामा का रहस्य",
    "समुद्र मंथन से निकले 5 अद्भुत रत्नों की कथा",
    "केदारनाथ मंदिर के निर्माण और संरक्षण का रहस्य",
    "भगवान शिव के नीलकंठ बनने की पौराणिक कथा",
    "प्राचीन भारत के 4 अद्भुत वैज्ञानिक और स्थापत्य चमत्कार",
    "शनि देव को प्रसन्न करने के 4 सरल और शांत उपाय",
    "कर्ण के कवच और कुंडल दान की अनसुनी कहानी",
    "रावण की लंका के 4 गुप्त रहस्य",
    "काशी विश्वनाथ और गंगा अवतरण की पावन कथा",
    "द्वारका नगरी के समुद्र में समाने का रहस्य",
    "मंगल ग्रह पर जीवन और प्राचीन नदियों के सबूत",
    "ब्लैक होल के भीतर समय कैसे धीमा हो जाता है",
    "अंतरिक्ष में तैरते हुए रहस्यमयी दुष्ट ग्रह (Rogue Planets)",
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
    if not k:
        raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY missing in GitHub Secrets!")
    return genai.Client(api_key=k)


def _generate_text(client, contents, json_mode=False):
    last_err = None
    cfg = {"response_mime_type": "application/json"} if json_mode else None
    for m in TEXT_MODELS:
        try:
            if cfg:
                return client.models.generate_content(model=m, contents=contents, config=cfg)
            return client.models.generate_content(model=m, contents=contents)
        except Exception as e:
            last_err = e
            print(f"Model {m} skip: {e}", flush=True)
    raise RuntimeError(f"All text models failed: {last_err}")


def _clean_line(txt):
    s = re.sub(r"[*#\[\]()\"“”]", "", txt or "").strip()
    s = re.sub(r"^[0-9.\-*#\s]+", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip()
    if s and s[-1] not in ".!?।":
        s += "।"
    return s


def _parse_json_block(raw_text):
    txt = (raw_text or "").strip()
    m = re.search(r"\{[\s\S]*\}", txt)
    if not m:
        raise ValueError("No JSON object found in Gemini output")
    return json.loads(m.group(0))


def generate_fresh_story_and_prompts(client):
    """Generates a brand-new Hindi story + 8 scene-by-scene English image prompts strictly matched to each narration beat."""
    print("STEP 1: Generating Fresh Story & Exact Scene-by-Scene Image Prompts", flush=True)

    user_topic = os.environ.get("VIDEO_TOPIC", "").strip()
    if user_topic:
        chosen_topic = user_topic
    else:
        seed_hint = random.choice(TOPIC_POOL)
        try:
            t_resp = _generate_text(
                client,
                contents=(
                    f"प्रेरणा विषय: '{seed_hint}'. "
                    "इसी शैली में भारतीय पौराणिक प्रसंग, भक्ति ज्ञान, इतिहास या अद्भुत विज्ञान पर एक नया, रोचक YouTube Shorts विषय सरल हिंदी में लिखें। "
                    "सिर्फ एक पंक्ति में विषय लिखें, कोई नंबर या कोट्स नहीं।"
                ),
            )
            cand = re.sub(r"^[0-9.\-*#\"'“”\s]+|[0-9.\-*#\"'“”\s]+$", "", (t_resp.text or "").splitlines()[0]).strip()
            chosen_topic = cand if len(cand) > 6 else seed_hint
        except Exception as e:
            print("Topic pick fallback to pool:", e, flush=True)
            chosen_topic = seed_hint

    prompt_req = f"""
You are a master Hindi YouTube Shorts director.
Topic: "{chosen_topic}"

Create a complete 48-second vertical YouTube Short plan in strict JSON format with:
1. "title": Catchy Hindi YouTube Shorts title with #shorts (under 85 chars).
2. "beats": An array of EXACTLY {SCENE_COUNT} objects. Each object represents one 6-second shot in chronological order (Beat 1 = strong 3-second hook "रुकिए, क्या आप जानते हैं...", Beats 2 to {SCENE_COUNT-1} = clear story/points, Beat {SCENE_COUNT} = memorable takeaway + CTA).
Each beat object MUST have:
- "narration_hi": 1 to 2 crisp, natural Hindi sentences (~14-18 words) to be spoken in this 6-second shot.
- "image_prompt_en": A highly detailed, concrete English visual prompt (35-55 words) depicting the EXACT scene, characters, objects, and setting described in "narration_hi" (NOT generic space/galaxy images unless the topic itself is space!). Include:
  * Specific camera angle & framing (e.g. "low-angle wide shot", "macro close-up", "over-the-shoulder perspective", "cinematic medium shot").
  * Rich lighting & style ("photorealistic 3D cinematic illustration, warm golden-amber highlights, volumetric light rays, deep shadows, 9:16 vertical framing").
  * Explicit negative guard at the end: "no text, no watermark, no borders".

Return ONLY valid JSON. No markdown fences, no commentary.
""".strip()

    resp = _generate_text(client, contents=prompt_req, json_mode=True)
    data = _parse_json_block(resp.text)
    raw_beats = data.get("beats") or []
    if len(raw_beats) < SCENE_COUNT:
        raise RuntimeError(f"Expected {SCENE_COUNT} beats from Gemini, got {len(raw_beats)}")

    narration_lines = []
    image_prompts = []
    for i in range(SCENE_COUNT):
        b = raw_beats[i]
        hi = _clean_line(b.get("narration_hi", ""))
        en = re.sub(r"\s+", " ", (b.get("image_prompt_en") or "")).strip()
        if not hi or len(en) < 15:
            raise RuntimeError(f"Beat {i+1} incomplete in Gemini JSON")
        if "no text" not in en.lower():
            en += ", vertical 9:16, cinematic lighting, high detail, no text, no watermark"
        narration_lines.append(hi)
        image_prompts.append(en)

    title = (data.get("title") or f"{chosen_topic[:55]} #shorts").strip()
    full_script = " ".join(narration_lines)

    print(f"Chosen Topic: {chosen_topic}", flush=True)
    for idx, (h, p) in enumerate(zip(narration_lines, image_prompts), 1):
        print(f"  Beat {idx} HI: {h}", flush=True)
        print(f"  Beat {idx} PROMPT: {p}", flush=True)

    return title, chosen_topic, full_script, image_prompts


def _valid_pil(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    return arr.ndim == 3 and arr.shape[2] == 3 and arr.shape[0] >= 256 and arr.shape[1] >= 256 and float(np.std(arr)) >= 14.0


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
    cropped = ImageEnhance.Color(cropped).enhance(1.13)
    cropped = ImageEnhance.Sharpness(cropped).enhance(1.08)
    arr = np.asarray(cropped, dtype=np.float32)
    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    vx = (xx - cw * 0.5) / (cw * 0.5)
    vy = (yy - ch * 0.5) / (ch * 0.5)
    vig = np.clip(1.0 - 0.20 * (vx ** 2 + vy ** 2), 0.75, 1.0)[..., None]
    return np.clip(arr * vig, 0, 255).astype(np.uint8)


def _fetch_url_image(url, timeout=55, headers=None):
    req = urllib.request.Request(
        url,
        headers=headers or {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        if len(data) < 4000:
            raise ValueError("Image payload too small")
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
            with urllib.request.urlopen(req, timeout=60) as resp:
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
    encoded = urllib.parse.quote(prompt[:480])
    for model_name in ["flux", "turbo"]:
        for attempt in range(2):
            url = (
                f"https://image.pollinations.ai/prompt/{encoded}"
                f"?width=768&height=1344&seed={seed + attempt * 17}&nologo=true&enhance=true&model={model_name}"
            )
            try:
                im = _fetch_url_image(url, timeout=60)
                if _valid_pil(im):
                    return _fit_vertical_canvas(im, cw, ch)
            except Exception as e:
                print(f"Pollinations ({model_name}, try {attempt+1}) skip: {e}", flush=True)
                time.sleep(2.0)
    return None


def _make_prompt_scene_fallback(idx, prompt_txt, cw, ch):
    """Creates a clean warm cinematic depth frame derived from the prompt seed when external image APIs return 402/404."""
    rng = random.Random(idx * 8191 + sum(ord(c) for c in prompt_txt))
    palettes = [
        ((18, 12, 8), (92, 48, 18), (255, 186, 78)),
        ((24, 10, 14), (112, 36, 28), (255, 158, 72)),
        ((12, 16, 28), (44, 72, 118), (255, 204, 112)),
        ((20, 14, 10), (88, 56, 24), (255, 174, 66)),
    ]
    c_dark, c_mid, c_warm = palettes[idx % len(palettes)]
    y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
    nx = (x - cw * 0.5) / (cw * 0.5)
    ny = (y - ch * (0.38 + 0.04 * (idx % 3))) / (cw * 0.5)
    dist = np.sqrt(nx ** 2 + ny ** 2)
    rays = (0.5 + 0.5 * np.cos(np.arctan2(ny, nx) * (12 + idx * 2))) * np.exp(-dist * 1.35)
    glow = np.exp(-(dist / 0.62) ** 2)
    base = np.array(c_dark, dtype=np.float32) * (1.0 - 0.65 * glow[..., None]) + np.array(c_mid, dtype=np.float32) * (0.65 * glow[..., None])
    lit = base + np.array(c_warm, dtype=np.float32) * (0.36 * glow[..., None] + 0.16 * rays[..., None])
    img = Image.fromarray(np.clip(lit, 0, 255).astype(np.uint8), "RGB")
    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer, "RGBA")
    for _ in range(90):
        px = rng.randint(0, cw - 1)
        py = rng.randint(0, ch - 1)
        pr = rng.choice([1, 2, 2, 3])
        ld.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 224, 150, rng.randint(60, 180)))
    img = Image.alpha_composite(img.convert("RGBA"), layer.filter(ImageFilter.GaussianBlur(0.8))).convert("RGB")
    return _fit_vertical_canvas(img, cw, ch)


def generate_prompt_images(client, prompts):
    """Generates one custom AI image per prompt; uses prompt-seeded cinematic fallback if APIs fail."""
    print(f"STEP 2: Generating {len(prompts)} Custom Prompt-Matched AI Images (HF -> Gemini -> Pollinations -> Prompt Scene)", flush=True)
    cw, ch = int(FRAME_W * 1.22), int(FRAME_H * 1.22)
    out = []
    base_seed = int(time.time()) % 100000
    for i, prompt in enumerate(prompts):
        arr = _try_hf_image(prompt, cw, ch)
        source = "HuggingFace"
        if arr is None:
            arr = _try_gemini_image(client, prompt, cw, ch)
            source = "Gemini"
        if arr is None:
            arr = _try_pollinations_image(prompt, cw, ch, seed=base_seed + i * 97)
            source = "Pollinations"
        if arr is None:
            arr = _make_prompt_scene_fallback(i, prompt, cw, ch)
            source = "Prompt-Cinematic-Fallback"
        print(f"Scene {i+1}/{len(prompts)}: {source} OK", flush=True)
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
    print("STEP 4: Audible Warm Devotional/Cinematic Background Music", flush=True)
    sr = 24000
    t = np.linspace(0, TARGET_DURATION, int(TARGET_DURATION * sr), endpoint=False)

    pad = (
        0.22 * np.sin(2 * math.pi * 130.81 * t + 0.15 * np.sin(2 * math.pi * 0.4 * t))
        + 0.16 * np.sin(2 * math.pi * 196.00 * t)
        + 0.12 * np.sin(2 * math.pi * 261.63 * t)
        + 0.08 * np.sin(2 * math.pi * 329.63 * t)
    ) * (0.78 + 0.22 * np.sin(2 * math.pi * 0.25 * t))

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
    print(f"STEP 5: Rendering 9:16 1080x1920 Video ({len(scenes)} unique shots)", flush=True)
    clips = [_shot_clip(scenes[i], i) for i in range(len(scenes))]
    vid = concatenate_videoclips(clips, method="chain").set_duration(TARGET_DURATION)
    vc = _fit_aud(vo_path, TARGET_DURATION).volumex(1.20)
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
            "description": f"{topic} — अनसुने प्रसंग और रोचक तथ्य।\n\n#shorts #facts #viral",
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
    title, topic, script, prompts = guard("StoryAndPrompts", lambda: generate_fresh_story_and_prompts(client))
    scenes = guard("PromptImages", lambda: generate_prompt_images(client, prompts), tries=2)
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
        "prompts": prompts,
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
