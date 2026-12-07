import asyncio, base64, io, json, math, os, pickle, random, re, subprocess, sys, time, urllib.request, wave

print("DAILY_LOOP V7 STARTING", flush=True)
for pkg in ["numpy", "Pillow", "moviepy==1.0.3", "edge-tts", "gTTS", "google-genai", "google-api-python-client", "google-auth", "google-auth-oauthlib"]:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=False)

import edge_tts, numpy as np
from google import genai
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, CompositeAudioClip, VideoClip, concatenate_audioclips, concatenate_videoclips
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

TARGET_DURATION, TOTAL_SHOTS, SCENE_COUNT, FPS, FRAME_W, FRAME_H = 25.0, 6, 4, 24, 1080, 1920
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
VOICES = [("edge", "hi-IN-MadhurNeural", "+3%"), ("edge", "hi-IN-SwaraNeural", "+3%"), ("edge", "en-IN-PrabhatNeural", "+2%"), ("gtts", "hi", False), ("gtts", "en", False)]
THEMES = [
    [(18, 10, 44), (96, 32, 128), (255, 186, 72)],
    [(8, 22, 50), (24, 90, 148), (95, 228, 255)],
    [(46, 11, 18), (144, 34, 46), (255, 134, 82)],
    [(10, 34, 28), (28, 104, 80), (132, 255, 192)],
]
MOTIONS = [
    (1.03, 1.20, 0.50, 0.48, 0.50, 0.43),
    (1.20, 1.04, 0.52, 0.46, 0.48, 0.50),
    (1.04, 1.22, 0.47, 0.50, 0.53, 0.45),
    (1.18, 1.05, 0.50, 0.52, 0.50, 0.46),
]
FB_STORIES = [
    (
        "प्राचीन मंदिर का बंद दरवाज़े का रहस्य #shorts",
        "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है। सदियों पहले ऋषियों ने वहां असीम ऊर्जा छिपाई थी। जो भी पास गया वहां तेज़ हवाएं चलने लगीं। जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।",
    ),
    (
        "रात 12 बजे बजने वाली रहस्यमयी घंटी #shorts",
        "एक पुराने खंडहर के पास हर रात ठीक बारह बजे घंटी सुनाई देती है। आसपास कोई मंदिर या इंसान नहीं है फिर भी गूंज आती है। गांव वाले इसे अनदेखे समय का संकेत कहते हैं। आज भी इसका राज़ कोई नहीं जान पाया।",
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
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    return genai.Client(api_key=k) if k else None


def _clean_story_text(txt):
    cleaned = re.sub(r"[*#\[\]()\"“”]", "", txt or "").strip()
    raw_parts = [s.strip() for s in re.split(r"[।.!?]+", cleaned) if len(s.strip()) > 3]
    deduped, seen = [], set()
    for p in raw_parts:
        norm = re.sub(r"\s+", " ", p).strip()
        if norm and norm not in seen:
            seen.add(norm)
            deduped.append(norm)
    deduped = deduped[:4] if len(deduped) > 4 else deduped
    return ("। ".join(deduped) + "।") if deduped else "रहस्य की यह कहानी अब शुरू होती है।"


def get_story(client):
    print("STEP 1: Story", flush=True)
    t_fb, s_fb = random.choice(FB_STORIES)
    topic = "प्राचीन मंदिर का बंद दरवाज़े का रहस्य"
    if client:
        try:
            r = client.models.generate_content(model="gemini-2.5-flash", contents="Give 3 short Hindi mystery or mythology Shorts topics, one per line, no numbers.")
            ideas = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (r.text or "").splitlines() if len(x.strip()) > 4]
            if ideas:
                topic = random.choice(ideas)
            n = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=f"Write a gripping 4-sentence Hindi 25s YouTube Shorts story on '{topic}' (~55 words total). Each sentence must be distinct, end with '।', and never repeat any line. No emojis or markdown.",
            )
            txt = _clean_story_text(n.text or "")
            if len(txt.split()) >= 20:
                return f"{topic[:55]} #shorts #mystery", txt, topic
        except Exception as e:
            print("Story fallback:", e, flush=True)
    return t_fb, _clean_story_text(s_fb), topic


def _valid_pil(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    return arr.ndim == 3 and arr.shape[2] == 3 and arr.shape[0] >= 120 and arr.shape[1] >= 120 and float(np.std(arr)) >= 14.0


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
            with urllib.request.urlopen(req, timeout=30) as resp:
                im = Image.open(io.BytesIO(resp.read())).convert("RGB")
                if _valid_pil(im):
                    return np.asarray(ImageEnhance.Contrast(im.resize((cw, ch), Image.Resampling.LANCZOS)).enhance(1.14), np.uint8)
        except Exception as e:
            print(f"HF skip ({url.split('/')[-1]}): {e}", flush=True)
    return None


def _try_gemini_image(client, prompt, cw, ch):
    if client is None:
        return None
    for m in ["imagen-4.0-generate-001", "imagen-3.0-generate-002"]:
        try:
            res = client.models.generate_images(model=m, prompt=prompt, config={"number_of_images": 1, "aspect_ratio": "9:16"})
            if res.generated_images:
                im = Image.open(io.BytesIO(res.generated_images[0].image.image_bytes)).convert("RGB")
                if _valid_pil(im):
                    return np.asarray(ImageEnhance.Contrast(im.resize((cw, ch), Image.Resampling.LANCZOS)).enhance(1.14), np.uint8)
        except Exception as e:
            print(f"Gemini image skip ({m}): {e}", flush=True)
    return None


def make_2d_scene(idx, seed_str):
    rng = random.Random(idx * 7919 + sum(ord(c) for c in seed_str))
    c1, c2, acc = THEMES[idx % len(THEMES)]
    cw, ch = int(FRAME_W * 1.25), int(FRAME_H * 1.25)

    y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
    yg = y / max(ch - 1, 1)
    gx, gy = cw * [0.50, 0.35, 0.65, 0.50][idx % 4], ch * [0.34, 0.28, 0.38, 0.25][idx % 4]
    dist = np.sqrt((x - gx) ** 2 + (y - gy) ** 2)
    glow = np.exp(-(dist / (cw * 0.44)) ** 2)[..., None]
    rays = ((0.5 + 0.5 * np.cos(np.arctan2(y - gy, x - gx) * (12 + idx * 2))) * np.exp(-dist / (cw * 0.78)))[..., None]

    sky = np.array(c1, np.float32) * (1 - yg[..., None]) + np.array(c2, np.float32) * yg[..., None]
    sky = sky * (1 - 0.38 * glow) + np.array(acc, np.float32) * (0.45 * glow + 0.18 * rays)
    img = Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8), "RGB")

    mist = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    md = ImageDraw.Draw(mist, "RGBA")
    for _ in range(24):
        mx, my = rng.randint(0, cw), rng.randint(int(ch * 0.12), int(ch * 0.76))
        rx, ry = rng.randint(180, 460), rng.randint(48, 125)
        mc = acc if rng.random() < 0.32 else c2
        md.ellipse([mx - rx, my - ry, mx + rx, my + ry], fill=(*mc, rng.randint(20, 44)))
    img = Image.alpha_composite(img.convert("RGBA"), mist.filter(ImageFilter.GaussianBlur(24))).convert("RGB")

    fg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg, "RGBA")
    wall_dark = (14, 10, 24, 240)
    pillar_dark = (22, 15, 36, 248)

    if idx % 4 == 0:
        for px in [int(cw * 0.11), int(cw * 0.81)]:
            pw = int(cw * 0.08)
            fd.rectangle([px, int(ch * 0.22), px + pw, ch], fill=pillar_dark)
            fd.rectangle([px - 18, int(ch * 0.20), px + pw + 18, int(ch * 0.24)], fill=wall_dark)
            for by in range(int(ch * 0.28), int(ch * 0.86), int(ch * 0.085)):
                fd.rectangle([px - 6, by, px + pw + 6, by + 10], fill=(*acc, 85))
        acx, atop, abot, aw = int(cw * 0.50), int(ch * 0.42), int(ch * 0.82), int(cw * 0.22)
        for g in range(6, 0, -1):
            pad = g * 24
            fd.rounded_rectangle([acx - aw - pad, atop - pad, acx + aw + pad, abot], radius=aw + pad, fill=(*acc, int(28 / g)))
        fd.rounded_rectangle([acx - aw, atop, acx + aw, abot], radius=aw, fill=wall_dark)
        fd.rounded_rectangle([acx - int(aw * 0.70), atop + 38, acx + int(aw * 0.70), abot], radius=int(aw * 0.70), fill=(*acc, 68))
        fd.ellipse([acx - 110, int(ch * 0.54), acx + 110, int(ch * 0.68)], outline=(*acc, 180), width=5)
    elif idx % 4 == 1:
        for step in range(7):
            sy0 = int(ch * (0.56 + step * 0.042))
            sx0 = int(cw * (0.28 - step * 0.025))
            sx1 = int(cw * (0.72 + step * 0.025))
            fd.rectangle([sx0, sy0, sx1, sy0 + 48], fill=(20 + step * 2, 14 + step, 32 + step * 2, 240))
        fd.polygon([(0, ch), (0, int(ch * 0.78)), (cw, int(ch * 0.74)), (cw, ch)], fill=wall_dark)
        px, py = int(cw * 0.48), int(ch * 0.74)
        fd.ellipse([px - 26, py - 175, px + 26, py - 123], fill=pillar_dark)
        fd.polygon([(px - 52, py - 120), (px + 52, py - 120), (px + 70, py + 12), (px - 70, py + 12)], fill=pillar_dark)
        fd.line([(px + 54, py - 95), (px + 95, py - 185)], fill=(*acc, 225), width=8)
        for g in range(5, 0, -1):
            fd.ellipse([px + 95 - g * 18, py - 195 - g * 18, px + 95 + g * 18, py - 195 + g * 18], fill=(*acc, int(55 / g)))
    elif idx % 4 == 2:
        vcx, vcy = int(cw * 0.50), int(ch * 0.50)
        for r_idx in range(1, 7):
            rad = r_idx * 72
            fd.ellipse([vcx - rad, vcy - int(rad * 1.15), vcx + rad, vcy + int(rad * 1.15)], outline=(*acc, max(35, 190 - r_idx * 24)), width=4)
        for _ in range(18):
            ang = rng.uniform(0, 2 * math.pi)
            dist_r = rng.randint(90, 420)
            bx, by = int(vcx + math.cos(ang) * dist_r), int(vcy + math.sin(ang) * dist_r * 1.1)
            sz = rng.randint(12, 34)
            fd.polygon([(bx, by - sz), (bx + sz, by), (bx, by + sz), (bx - sz, by)], fill=(*acc, rng.randint(90, 210)))
        fd.polygon([(0, ch), (0, int(ch * 0.80)), (cw, int(ch * 0.76)), (cw, ch)], fill=wall_dark)
    else:
        fd.polygon([(0, ch), (0, int(ch * 0.62)), (int(cw * 0.25), int(ch * 0.48)), (int(cw * 0.50), int(ch * 0.64)), (int(cw * 0.75), int(ch * 0.46)), (cw, int(ch * 0.60)), (cw, ch)], fill=pillar_dark)
        bx = int(cw * 0.50)
        fd.rectangle([bx - 14, int(ch * 0.10), bx + 14, int(ch * 0.78)], fill=(*acc, 95))
        fd.polygon([(0, ch), (0, int(ch * 0.76)), (cw, int(ch * 0.78)), (cw, ch)], fill=wall_dark)

    for _ in range(95):
        ex, ey, er = rng.randint(0, cw), rng.randint(int(ch * 0.12), int(ch * 0.94)), rng.randint(2, 6)
        fd.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(*acc, rng.randint(100, 235)))

    res = Image.alpha_composite(img.convert("RGBA"), fg).convert("RGB")
    return np.asarray(ImageEnhance.Sharpness(ImageEnhance.Color(res).enhance(1.20)).enhance(1.18).filter(ImageFilter.GaussianBlur(0.35)), np.uint8)


def get_scenes(client, topic, lines):
    print("STEP 2: Generating 4 scenes (HF -> Gemini -> Local 2D fallback)", flush=True)
    cw, ch = int(FRAME_W * 1.25), int(FRAME_H * 1.25)
    out = []
    for i in range(SCENE_COUNT):
        line_txt = lines[i % len(lines)]
        prompt = f"Cinematic vertical 9:16 mythic mystery art for '{topic}', scene '{line_txt}', rich golden and deep shadow lighting, no text, no watermark"
        arr = _try_hf_image(prompt, cw, ch)
        if arr is not None:
            print(f"Scene {i+1}: HuggingFace OK", flush=True)
        else:
            arr = _try_gemini_image(client, prompt, cw, ch)
            if arr is not None:
                print(f"Scene {i+1}: Gemini OK", flush=True)
        if arr is None:
            arr = make_2d_scene(i, f"{topic}-{line_txt}-s{i}")
            print(f"Scene {i+1}: Local 2D fallback OK", flush=True)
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
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-y", "-i", "vo.wav", "-c:a", "libmp3lame", out_mp3], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return out_mp3


def get_bgm(out_mp3="bgm.mp3"):
    print("STEP 4: BGM", flush=True)
    sr = 24000
    t = np.linspace(0, TARGET_DURATION, int(TARGET_DURATION * sr), endpoint=False)
    mix = (0.05 * np.sin(2 * math.pi * 110 * t) + 0.03 * np.sin(2 * math.pi * 164.81 * t) + 0.04 * np.sin(2 * math.pi * 55 * t)) * np.clip(t / 1.5, 0, 1) * np.clip((TARGET_DURATION - t) / 2.0, 0, 1)
    with wave.open("bgm.wav", "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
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
        return np.asarray(Image.fromarray(arr[y0:y0+ch, x0:x0+cw]).resize((FRAME_W, FRAME_H), Image.Resampling.BILINEAR), np.uint8)
    return VideoClip(frame, duration=SHOT_DURATION).set_fps(FPS)


def render_video(scenes, vo_path, bgm_path, out_mp4="final_short.mp4"):
    print("STEP 5: Rendering", flush=True)
    shot_order = [0, 1, 2, 3, 1, 3]
    clips = [_shot_clip(scenes[shot_order[i] % len(scenes)], i) for i in range(TOTAL_SHOTS)]
    vid = concatenate_videoclips(clips, method="chain").set_duration(TARGET_DURATION)
    vc = _fit_aud(vo_path, TARGET_DURATION).volumex(1.25)
    bc = _fit_aud(bgm_path, TARGET_DURATION).volumex(0.20)
    try:
        vid = vid.set_audio(CompositeAudioClip([vc, bc]))
        vid.write_videofile(out_mp4, fps=FPS, codec="libx264", audio_codec="aac", preset="ultrafast", threads=2, logger=None)
    finally:
        for c in clips: c.close()
        vc.close(); bc.close(); vid.close()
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
    print("STEP 6: Upload", flush=True)
    if os.environ.get("ENABLE_YOUTUBE_UPLOAD", "").strip().lower() == "false":
        print("YT upload disabled", flush=True)
        return None
    creds = _yt_creds()
    if not creds:
        print("YT creds invalid/missing -> video saved locally as", os.path.abspath(out_mp4), flush=True)
        return None
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": title[:95], "description": f"{topic}\n\n#shorts #hindistory", "tags": ["shorts", "hindistory"], "categoryId": "24"}, "status": {"privacyStatus": os.environ.get("YT_PRIVACY", "private").strip() or "private"}}
    res = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(out_mp4, mimetype="video/mp4", resumable=True)).execute()
    url = f"https://www.youtube.com/watch?v={res['id']}" if res.get("id") else None
    print("YT URL:", url, flush=True)
    return url


def run_loop(output_mp4="final_short.mp4", **kwargs):
    client = get_client()
    title, story, topic = guard("Story", lambda: get_story(client))
    lines = [s.strip() for s in re.split(r"[।.!?]+", story) if len(s.strip()) > 3] or [story]
    print(f"Topic: {topic} | {TARGET_DURATION}s | {TOTAL_SHOTS} shots | {SCENE_COUNT} scenes", flush=True)
    scenes = get_scenes(client, topic, lines)
    vo = guard("Voice", lambda: get_voice(story))
    bgm = guard("BGM", lambda: get_bgm())
    guard("Render", lambda: render_video(scenes, vo, bgm, output_mp4))
    try:
        yt_url = guard("YouTube", lambda: upload_yt(output_mp4, topic, title), tries=2)
    except Exception as e:
        print("YouTube upload skipped after retry:", e, flush=True)
        yt_url = None
    summary = {"
