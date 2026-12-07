import asyncio, base64, io, json, math, os, pickle, random, re, subprocess, sys, time, urllib.parse, urllib.request, wave

print("DAILY_LOOP V4 STARTING", flush=True)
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
THEMES = [[(22, 10, 46), (86, 28, 118), (255, 178, 72)], [(10, 22, 48), (26, 82, 142), (95, 225, 255)], [(46, 12, 18), (132, 30, 42), (255, 125, 82)], [(12, 34, 28), (28, 102, 78), (125, 255, 190)]]
MOTIONS = [(1.04, 1.18, 0.50, 0.48, 0.50, 0.45), (1.18, 1.04, 0.52, 0.47, 0.48, 0.50), (1.05, 1.20, 0.48, 0.50, 0.52, 0.46)]
FB_STORIES = [
    ("प्राचीन मंदिर का बंद दरवाज़े का रहस्य #shorts", "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है। सदियों पहले ऋषियों ने वहां असीम ऊर्जा छिपाई थी। जो भी पास गया वहां तेज़ हवाएं चलने लगीं। समय पूरा होने पर यह द्वार खुद खुलेगा।"),
    ("रात 12 बजे बजने वाली रहस्यमयी घंटी #shorts", "एक पुराने खंडहर के पास हर रात ठीक बारह बजे घंटी सुनाई देती है। आसपास कोई मंदिर या इंसान नहीं है फिर भी गूंज आती है। गांव वाले इसे अनदेखे समय का संकेत कहते हैं। आज भी इसका राज़ कोई नहीं जान पाया।"),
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


def get_story(client):
    print("STEP 1: Story", flush=True)
    t_fb, s_fb = random.choice(FB_STORIES)
    topic = "प्राचीन रहस्य और पौराणिक कथा"
    if client:
        try:
            r = client.models.generate_content(model="gemini-2.5-flash", contents="Give 3 short Hindi mystery/mythology Shorts topics, one per line.")
            ideas = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (r.text or "").splitlines() if len(x.strip()) > 4]
            if ideas:
                topic = random.choice(ideas)
            n = client.models.generate_content(model="gemini-2.5-flash", contents=f"Write a gripping 60-word Hindi 25s Shorts narration on '{topic}' ending sentences with '।'. No emojis or markdown.")
            txt = re.sub(r"[*#\[\]()]", "", n.text or "").strip()
            if len(txt.split()) >= 20:
                return f"{topic[:55]} #shorts", txt, topic
        except Exception as e:
            print("Story fallback:", e, flush=True)
    return t_fb, s_fb, topic


def make_2d_scene(idx, seed_str):
    rng = random.Random(idx * 7919 + sum(ord(c) for c in seed_str))
    c1, c2, acc = THEMES[idx % len(THEMES)]
    cw, ch = int(FRAME_W * 1.25), int(FRAME_H * 1.25)
    y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
    yg = y / max(ch - 1, 1)
    glow = np.exp(-(((x - cw * 0.5) ** 2 + (y - ch * 0.32) ** 2) / (cw * 0.45) ** 2))[..., None]
    sky = np.array(c1, np.float32) * (1 - yg[..., None]) + np.array(c2, np.float32) * yg[..., None]
    sky = sky * (1 - 0.35 * glow) + np.array(acc, np.float32) * (0.4 * glow)
    img = Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8), "RGB")
    drw = ImageDraw.Draw(img, "RGBA")
    pts = [(0, ch), (0, int(ch * 0.65))] + [(int(cw * k / 7), int(ch * rng.uniform(0.56, 0.72))) for k in range(1, 7)] + [(cw, ch)]
    drw.polygon(pts, fill=(18, 12, 28, 225))
    for _ in range(70):
        px, py, pr = rng.randint(0, cw), rng.randint(int(ch * 0.1), int(ch * 0.9)), rng.randint(2, 6)
        drw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(*acc, 180))
    return np.asarray(ImageEnhance.Sharpness(ImageEnhance.Color(img).enhance(1.15)).enhance(1.15).filter(ImageFilter.GaussianBlur(0.4)), np.uint8)


def get_scenes(client, topic, lines):
    print("STEP 2: 4 Scenes", flush=True)
    prompts = [f"2D cinematic mythic illustration for '{lines[i % len(lines)]}' about '{topic}', dramatic lighting, vertical 9:16, no text" for i in range(SCENE_COUNT)]
    if client:
        try:
            r = client.models.generate_content(model="gemini-2.5-flash", contents=f"Write 4 short English 2D scene prompts for '{topic}' and lines {lines[:4]}. One per line.")
            got = [re.sub(r"^[0-9.\-*#\s]+", "", x).strip() for x in (r.text or "").splitlines() if len(x.strip()) > 12]
            if len(got) >= SCENE_COUNT:
                prompts = got[:SCENE_COUNT]
        except Exception as e:
            print("Prompt fallback:", e, flush=True)
    cw, ch = int(FRAME_W * 1.25), int(FRAME_H * 1.25)
    out = []
    for i, pr in enumerate(prompts):
        arr = None
        url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(pr[:280])}?width=768&height=1344&seed={i*997+len(topic)}&model=flux&nologo=true"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                im = Image.open(io.BytesIO(resp.read())).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
                if float(np.std(np.asarray(im, np.float32))) >= 15.0:
                    arr = np.asarray(ImageEnhance.Contrast(im).enhance(1.15), np.uint8)
                    print(f"Scene {i+1}: Pollinations OK", flush=True)
        except Exception as e:
            print(f"Scene {i+1} web skip: {e}", flush=True)
        if arr is None:
            arr = make_2d_scene(i, pr)
            print(f"Scene {i+1}: 2D fallback OK", flush=True)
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
    clips = [_shot_clip(scenes[i % len(scenes)], i) for i in range(TOTAL_SHOTS)]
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
    lines = [s.strip() for s in re.split(r"[।.!?]+", story) if len(s.strip()) > 2] or [story]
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
    summary = {"topic": topic, "title": title, "duration": TARGET_DURATION, "shots": TOTAL_SHOTS, "scenes": SCENE_COUNT, "file": os.path.abspath(output_mp4), "youtube_url": yt_url}
    with open("latest_run_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print("Pipeline complete:", json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


if __name__ == "__main__":
    run_loop()
    
