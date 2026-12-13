import asyncio
import base64
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import wave

print("DAILY_LOOP PIPELINE STARTING", flush=True)

for pkg in [
    "numpy",
    "Pillow",
    "moviepy==1.0.3",
    "edge-tts",
    "gTTS",
    "google-genai",
    "google-api-python-client",
    "google-auth",
]:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=False)

import edge_tts
import numpy as np
from google import genai
from google.auth.exceptions import RefreshError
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
from PIL import Image, ImageEnhance

TARGET_DURATION = float(os.environ.get("TARGET_DURATION", "48.0"))
SCENE_COUNT = int(os.environ.get("SCENE_COUNT", "8"))
FPS = 24
FRAME_W, FRAME_H = 1080, 1920
SHOT_DURATION = TARGET_DURATION / max(SCENE_COUNT, 1)

TEXT_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
]

VOICES = [
    ("edge", "hi-IN-MadhurNeural", "+2%"),
    ("gtts", "hi", False),
    ("edge", "en-IN-PrabhatNeural", "+2%"),
]

MOTIONS = [
    (1.02, 1.12, 0.50, 0.46, 0.50, 0.43),
    (1.12, 1.02, 0.52, 0.45, 0.48, 0.48),
    (1.02, 1.13, 0.46, 0.47, 0.54, 0.44),
    (1.13, 1.02, 0.50, 0.50, 0.50, 0.44),
]

TOPIC_POOL = [
    "हनुमान मंदिर में किए जाने वाले 4 गुप्त दान और उनकी मान्यता",
    "महाभारत के युद्ध के बाद अश्वत्थामा का रहस्य",
    "समुद्र मंथन से निकले 5 अद्भुत रत्नों की कथा",
    "केदारनाथ मंदिर के निर्माण और संरक्षण का रहस्य",
    "भगवान शिव के नीलकंठ बनने की पौराणिक कथा",
    "प्राचीन भारत के 4 अद्भुत वैज्ञानिक और स्थापत्य चमत्कार",
    "कर्ण के कवच और कुंडल दान की अनसुनी कहानी",
    "काशी विश्वनाथ और गंगा अवतरण की पावन कथा",
]


def get_client():
    k = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not k:
        raise RuntimeError("GEMINI_API_KEY missing in environment/secrets")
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
            print(f"[TEXT] {m} skipped: {e}", flush=True)
    raise RuntimeError(f"All text models failed: {last_err}")


def _clean_line(txt):
    if isinstance(txt, list):
        txt = " ".join(str(x) for x in txt)
    s = re.sub(r"[*#\[\]()\"“”]", "", str(txt or "")).strip()
    s = re.sub(r"^[0-9.\-*#\s]+", "", s).strip()
    s = re.sub(r"\s+", " ", s).strip()
    if s and s[-1] not in ".!?।":
        s += "।"
    return s


def _to_clean_str(val, fallback=""):
    if isinstance(val, list):
        val = " ".join(str(x) for x in val if x is not None)
    elif val is not None and not isinstance(val, str):
        val = str(val)
    s = re.sub(r"\s+", " ", (val or "")).strip()
    return s if s else fallback


def _parse_json_block(raw_text):
    txt = (raw_text or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE).strip()
    decoder = json.JSONDecoder()
    idx = txt.find("{")
    while idx != -1:
        try:
            obj, _ = decoder.raw_decode(txt[idx:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        idx = txt.find("{", idx + 1)
    raise ValueError("Could not parse valid JSON object from Gemini output")


def generate_story_and_prompts(client):
    topic = (os.environ.get("VIDEO_TOPIC") or "").strip() or random.choice(TOPIC_POOL)
    req = f"""
You are a Hindi YouTube Shorts director.
Topic: "{topic}"

Return ONE single valid JSON object with:
1. "title": Catchy Hindi title with #shorts (under 80 chars).
2. "beats": Array of EXACTLY {SCENE_COUNT} objects for a 48-second 9:16 short.
Each beat must have:
- "narration_hi": 1-2 natural Hindi sentences (~14-18 words).
- "image_prompt_en": Concrete English visual prompt (35-50 words) matching the exact beat, with camera shot, warm cinematic lighting, traditional/appropriate attire and setting, vertical 9:16, no text, no watermark, no nudity, no abstract patterns.
- "search_tag": 2-4 simple English keywords as a single string (e.g. "hindu temple india").

Output ONLY one JSON object and nothing else.
""".strip()

    resp = _generate_text(client, contents=req, json_mode=True)
    data = _parse_json_block(resp.text)
    beats = data.get("beats") or []
    if len(beats) < SCENE_COUNT:
        raise RuntimeError(f"Expected {SCENE_COUNT} beats, got {len(beats)}")

    lines, prompts, tags = [], [], []
    for i in range(SCENE_COUNT):
        b = beats[i] if isinstance(beats[i], dict) else {}
        hi = _clean_line(b.get("narration_hi", ""))
        en = _to_clean_str(b.get("image_prompt_en"), "")
        raw_tag = _to_clean_str(b.get("search_tag"), "india temple golden light")
        tag = re.sub(r"[^a-zA-Z0-9 ]+", " ", raw_tag).strip()
        tag = re.sub(r"\s+", " ", tag)[:60] or "india temple golden light"
        if not hi or len(en) < 15:
            raise RuntimeError(f"Beat {i+1} missing fields")
        if "no text" not in en.lower():
            en += ", vertical 9:16, cinematic lighting, no text, no watermark"
        lines.append(hi)
        prompts.append(en)
        tags.append(tag)

    raw_title = _to_clean_str(data.get("title"), f"{topic[:55]} #shorts")
    title = raw_title[:95]
    return title, topic, " ".join(lines), prompts, tags


def _valid_pil(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    return arr.ndim == 3 and arr.shape[2] == 3 and arr.shape[0] >= 256 and arr.shape[1] >= 256 and float(np.std(arr)) >= 14.0


def _fit_canvas(im, cw, ch):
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
    return np.asarray(cropped, dtype=np.uint8)


def _download_image(url, timeout=30):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        if len(data) < 6000:
            return None
        return Image.open(io.BytesIO(data)).convert("RGB")


def _try_hf_image(prompt, cw, ch):
    hf_key = (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or "").strip()
    if not hf_key:
        return None
    url = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"
    payload = json.dumps({"inputs": prompt, "parameters": {"width": 768, "height": 1344}}).encode("utf-8")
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
                return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] HF skip: {e}", flush=True)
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
                    return _fit_canvas(im, cw, ch)
        except Exception as e:
            print(f"[IMG] {m} skip: {e}", flush=True)
    for gm in ["gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"]:
        try:
            res = client.models.generate_content(model=gm, contents=prompt, config={"response_modalities": ["IMAGE"]})
            for cand in getattr(res, "candidates", None) or []:
                for part in getattr(getattr(cand, "content", None), "parts", None) or []:
                    inline = getattr(part, "inline_data", None)
                    data = getattr(inline, "data", None)
                    if data:
                        raw = base64.b64decode(data) if isinstance(data, str) else bytes(data)
                        im = Image.open(io.BytesIO(raw)).convert("RGB")
                        if _valid_pil(im):
                            return _fit_canvas(im, cw, ch)
        except Exception as e:
            print(f"[IMG] {gm} skip: {e}", flush=True)
    return None


def _try_pexels_image(tag, cw, ch, page=1):
    api_key = (os.environ.get("PEXELS_API_KEY") or "").strip()
    if not api_key:
        return None
    try:
        q = urllib.parse.quote(tag)
        url = f"https://api.pexels.com/v1/search?query={q}&per_page=5&page={page}&orientation=portrait"
        req = urllib.request.Request(url, headers={"Authorization": api_key, "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        photos = data.get("photos") or []
        for ph in photos:
            src = ph.get("src") or {}
            img_url = src.get("large2x") or src.get("portrait") or src.get("large")
            if img_url:
                im = _download_image(img_url, timeout=25)
                if _valid_pil(im):
                    return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] Pexels skip: {e}", flush=True)
    return None


def _try_pixabay_image(tag, cw, ch, page=1):
    api_key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if not api_key:
        return None
    try:
        q = urllib.parse.quote(tag)
        url = f"https://pixabay.com/api/?key={api_key}&q={q}&image_type=photo&per_page=5&page={page}&safesearch=true"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        hits = data.get("hits") or []
        for h in hits:
            img_url = h.get("largeImageURL") or h.get("webformatURL")
            if img_url:
                im = _download_image(img_url, timeout=25)
                if _valid_pil(im):
                    return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] Pixabay skip: {e}", flush=True)
    return None


def _try_openverse_image(tag, cw, ch, page=1):
    try:
        q = urllib.parse.quote(tag)
        url = f"https://api.openverse.org/v1/images/?q={q}&page={page}&page_size=5"
        req = urllib.request.Request(url, headers={"User-Agent": "DailyLoopShorts/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        results = data.get("results") or []
        for r in results:
            img_url = r.get("url") or r.get("thumbnail")
            if img_url:
                im = _download_image(img_url, timeout=25)
                if _valid_pil(im):
                    return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] Openverse skip: {e}", flush=True)
    return None


def _try_loremflickr_image(tag, cw, ch, lock):
    words = [w for w in re.findall(r"[a-zA-Z]+", tag.lower()) if len(w) > 2][:3] or ["india", "temple"]
    kw = urllib.parse.quote(",".join(words))
    url = f"https://loremflickr.com/{cw}/{ch}/{kw}?lock={lock}"
    try:
        im = _download_image(url, timeout=25)
        if _valid_pil(im):
            return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] LoremFlickr skip: {e}", flush=True)
    return None


def _try_wikimedia_image(query, cw, ch):
    try:
        q = urllib.parse.quote(query)
        api_url = f"https://commons.wikimedia.org/w/api.php?action=query&list=search&srnamespace=6&srlimit=6&format=json&srsearch={q}"
        req = urllib.request.Request(api_url, headers={"User-Agent": "DailyLoopVideoBot/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        items = (data.get("query") or {}).get("search") or []
        for it in items:
            title = it.get("title") or ""
            if not title:
                continue
            info_url = (
                "https://commons.wikimedia.org/w/api.php?action=query&titles="
                + urllib.parse.quote(title)
                + "&prop=imageinfo&iiprop=url&iiurlwidth=1080&format=json"
            )
            ireq = urllib.request.Request(info_url, headers={"User-Agent": "DailyLoopVideoBot/1.0"})
            with urllib.request.urlopen(ireq, timeout=20) as iresp:
                idata = json.loads(iresp.read().decode("utf-8", errors="ignore"))
            pages = (idata.get("query") or {}).get("pages") or {}
            for _, pdata in pages.items():
                for info in pdata.get("imageinfo") or []:
                    img_url = info.get("thumburl") or info.get("url")
                    if img_url and not img_url.lower().endswith(".svg"):
                        im = _download_image(img_url, timeout=30)
                        if _valid_pil(im):
                            return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] Wikimedia skip: {e}", flush=True)
    return None


def _try_pollinations_image(prompt, cw, ch, seed):
    short_p = re.sub(r"[^a-zA-Z0-9 ,.-]", " ", prompt)
    short_p = re.sub(r"\s+", " ", short_p).strip()[:200] or "Indian temple sacred river golden light"
    encoded = urllib.parse.quote(short_p)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&seed={seed}&nologo=true&model=flux"
    try:
        im = _download_image(url, timeout=45)
        if _valid_pil(im):
            return _fit_canvas(im, cw, ch)
    except Exception as e:
        print(f"[IMG] Pollinations skip: {e}", flush=True)
    return None


def generate_scene_images(client, prompts, tags, topic):
    cw, ch = int(FRAME_W * 1.18), int(FRAME_H * 1.18)
    frames = []
    sources = []
    seed = int(time.time()) % 100000
    fallback_tags = [
        "hindu temple india architecture",
        "ganga river varanasi india",
        "indian heritage monument sunset",
        "ancient temple sculpture india",
    ]
    for i, (p, t) in enumerate(zip(prompts, tags)):
        q_tag = t or fallback_tags[i % len(fallback_tags)]
        candidates = [
            ("HF", lambda: _try_hf_image(p, cw, ch)),
            ("Gemini", lambda: _try_gemini_image(client, p, cw, ch)),
            ("Pexels", lambda: _try_pexels_image(q_tag, cw, ch, page=(i % 3) + 1)),
            ("Pixabay", lambda: _try_pixabay_image(q_tag, cw, ch, page=(i % 3) + 1)),
            ("Openverse", lambda: _try_openverse_image(q_tag, cw, ch, page=(i % 3) + 1)),
            ("Wikimedia", lambda: _try_wikimedia_image(q_tag, cw, ch)),
            ("LoremFlickr", lambda: _try_loremflickr_image(q_tag, cw, ch, lock=seed + i * 13)),
            ("Pollinations", lambda: _try_pollinations_image(p, cw, ch, seed=seed + i * 31)),
        ]
        arr = None
        src = "CleanDarkFrame"
        for name, fn in candidates:
            arr = fn()
            if arr is not None:
                src = name
                break
        if arr is None:
            bg = [(18, 22, 34), (28, 20, 16), (16, 28, 26), (24, 18, 32)][i % 4]
            arr = np.full((ch, cw, 3), bg, dtype=np.uint8)
        print(f"[SCENE {i+1}/{len(prompts)}] source={src}", flush=True)
        frames.append(arr)
        sources.append(src)
    return frames, sources


async def _tts_save(text, voice, rate, path):
    await edge_tts.Communicate(text=text, voice=voice, rate=rate).save(path)


def get_voice(text, out_mp3="voiceover.mp3"):
    for kind, p1, p2 in VOICES:
        try:
            if kind == "edge":
                asyncio.run(_tts_save(text, p1, p2, out_mp3))
            else:
                from gtts import gTTS
                gTTS(text=text, lang=p1, slow=bool(p2)).save(out_mp3)
            if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 1000:
                return out_mp3
        except Exception as e:
            print(f"[TTS] {p1} failed: {e}", flush=True)
    raise RuntimeError("TTS failed")


def get_bgm(out_mp3="bgm.mp3"):
    sr = 24000
    t = np.linspace(0, TARGET_DURATION, int(TARGET_DURATION * sr), endpoint=False)
    pad = 0.14 * np.sin(2 * math.pi * 130.81 * t) + 0.08 * np.sin(2 * math.pi * 196.00 * t)
    env = np.clip(t / 1.5, 0, 1) * np.clip((TARGET_DURATION - t) / 2.0, 0, 1)
    mix = np.clip(pad * env, -1, 1)
    with wave.open("bgm.wav", "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((mix * 32767).astype(np.int16).tobytes())
    subprocess.run(
        ["ffmpeg", "-y", "-i", "bgm.wav", "-c:a", "libmp3lame", "-b:a", "128k", out_mp3],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return out_mp3


def _fit_aud(path, dur):
    c = AudioFileClip(path)
    if c.duration >= dur:
        return c.subclip(0, dur)
    return concatenate_audioclips([c] * int(math.ceil(dur / max(c.duration, 0.5)))).subclip(0, dur)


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
    clips = [_shot_clip(scenes[i], i) for i in range(len(scenes))]
    vc = _fit_aud(vo_path, TARGET_DURATION).volumex(1.15)
    bc = _fit_aud(bgm_path, TARGET_DURATION).volumex(0.25)
    vid = concatenate_videoclips(clips, method="chain").set_duration(TARGET_DURATION)
    comp_audio = CompositeAudioClip([vc, bc])
    try:
        vid = vid.set_audio(comp_audio)
        vid.write_videofile(
            out_mp4,
            fps=FPS,
            codec="libx264",
            audio_codec="aac",
            preset="ultrafast",
            threads=2,
            logger=None,
        )
    finally:
        for c in clips:
            c.close()
        try:
            vc.close()
            bc.close()
            comp_audio.close()
            vid.close()
        except Exception:
            pass
    return out_mp4


def upload_to_youtube(video_path, title, topic):
    client_id = (os.environ.get("YT_CLIENT_ID") or os.environ.get("YOUTUBE_CLIENT_ID") or "").strip()
    client_secret = (os.environ.get("YT_CLIENT_SECRET") or os.environ.get("YOUTUBE_CLIENT_SECRET") or "").strip()
    refresh_token = (os.environ.get("YT_REFRESH_TOKEN") or os.environ.get("YOUTUBE_REFRESH_TOKEN") or "").strip()
    privacy = (os.environ.get("YT_PRIVACY") or "public").strip().lower()
    if privacy not in {"public", "unlisted", "private"}:
        privacy = "public"

    missing = [
        name
        for name, val in [
            ("YT_CLIENT_ID", client_id),
            ("YT_CLIENT_SECRET", client_secret),
            ("YT_REFRESH_TOKEN", refresh_token),
        ]
        if not val
    ]
    if missing:
        raise RuntimeError(f"Missing YouTube secrets in environment: {', '.join(missing)}")

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )

    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    description = (
        f"{title}\n\n"
        f"Topic: {topic}\n"
        "Daily Hindi Shorts story & heritage facts.\n\n"
        "#shorts #hindi #facts #story #indianheritage"
    )[:4900]

    body = {
        "snippet": {
            "title": title[:95],
            "description": description,
            "tags": ["shorts", "hindi", "facts", "story", "india"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(part=",".join(body.keys()), body=body, media_body=media)

    try:
        response = None
        while response is None:
            _, response = request.next_chunk()
    except RefreshError as e:
        raise RuntimeError(
            "YouTube OAuth RefreshError (invalid_grant): verify YT_CLIENT_ID, YT_CLIENT_SECRET, "
            "and YT_REFRESH_TOKEN belong to the same GCP project and OAuth Playground session."
        ) from e

    video_id = response.get("id", "")
    print(f"[YT] Uploaded successfully! video_id={video_id}", flush=True)
    return video_id


def write_summary(topic, title, sources, video_id):
    summary = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "topic": topic,
        "title": title,
        "scene_sources": sources,
        "video_path": "final_short.mp4",
        "youtube_video_id": video_id,
        "youtube_url": f"https://youtube.com/shorts/{video_id}" if video_id else "",
    }
    with open("latest_run_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)


def main():
    client = get_client()
    title, topic, narration, prompts, tags = generate_story_and_prompts(client)
    print(f"[STORY] topic={topic!r} title={title!r}", flush=True)
    scenes, sources = generate_scene_images(client, prompts, tags, topic)
    vo_path = get_voice(narration, "voiceover.mp3")
    bgm_path = get_bgm("bgm.mp3")
    out_mp4 = render_video(scenes, vo_path, bgm_path, "final_short.mp4")
    video_id = upload_to_youtube(out_mp4, title, topic)
    write_summary(topic, title, sources, video_id)
    print("DAILY_LOOP PIPELINE COMPLETED", flush=True)


if __name__ == "__main__":
    main()
