import asyncio
import base64
import json
import os
import pickle
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont


STORIES = [
    {
        "topic": "राहु और केतु की कथा",
        "title": "राहु और केतु दो नहीं, एक हैं! | ग्रहण की रहस्यमयी कथा",
        "description": (
            "समुद्र मंथन के दौरान स्वरभानु ने अमृत पिया और सुदर्शन चक्र से दो हिस्सों में बंट गया—"
            "सिर राहु और धड़ केतु बना। जानिए ग्रहण और इसके गूढ़ अर्थ की कहानी।\n\n"
            "#shorts #mythology #rahu #ketu #hindi"
        ),
        "tags": ["shorts", "mythology", "rahu ketu", "hindi story"],
        "scenes": [
            (
                "hook",
                "राहु और केतु दो नहीं है, एक हैं। एक दानव जिसने अमृत पिया और दो टुकड़ों में अमर हो गया।",
                "राहु और केतु — दो नहीं, एक ही कथा",
                (28, 16, 12),
                (235, 165, 65),
            ),
            (
                "manthan",
                "नाम था स्वरभानु। समुद्र मंथन में दानवों ने भी वासुकी को खींचा था, पर अमृत निकलते ही मोहिनी रूप में विष्णु केवल देवताओं को अमृत पिलाने लगे।",
                "समुद्र मंथन और अमृत की चाल",
                (22, 20, 38),
                (245, 190, 95),
            ),
            (
                "chakra",
                "स्वरभानु देवता का रूप धरकर सूर्य और चंद्र के बीच जा बैठा। पर सूर्य और चंद्र ने पहचान लिया, और उसी क्षण सुदर्शन चक्र चला—गर्दन कट गई, पर अमृत अंदर जा चुका था।",
                "सूर्य-चंद्र की पहचान और सुदर्शन चक्र",
                (45, 14, 18),
                (255, 120, 80),
            ),
            (
                "eclipse",
                "सिर अमर होकर राहु बना और धड़ केतु। तभी से राहु उन दोनों के पीछे है; सूरज और चांद को निगलता है, पर धड़ न होने से रोशनी फिर बाहर आ जाती है—यही ग्रहण है।",
                "क्यों लगता है सूर्य और चंद्र ग्रहण?",
                (15, 22, 42),
                (130, 195, 255),
            ),
            (
                "meaning",
                "राहु बिना देह का सिर है—एक भूख जो कभी नहीं भरती। केतु बिना सिर की देह है—वैराग्य। दोनों हम सबके भीतर हैं। ऐसी ही कहानियों के लिए चैनल को फॉलो करें।",
                "राहु की भूख और केतु का वैराग्य",
                (24, 24, 28),
                (240, 200, 110),
            ),
        ],
    },
    {
        "topic": "कर्ण और कवच कुंडल",
        "title": "दानवीर कर्ण ने क्यों दिया अपना कवच-कुंडल? | महाभारत की कथा",
        "description": (
            "इंद्र जानते थे कि कवच-कुंडल के साथ कर्ण अजेय है। फिर भी कर्ण ने अपने प्राणों से बढ़कर वचन निभाया।\n\n"
            "#shorts #mahabharat #karn #hindi"
        ),
        "tags": ["shorts", "mahabharat", "karn", "hindi story"],
        "scenes": [
            (
                "hook",
                "जिस कवच और कुंडल ने कर्ण को अजेय बनाया, उसी को उसने हंसते-हंसते दान कर दिया।",
                "अजेय कवच-कुंडल का रहस्य",
                (34, 18, 12),
                (245, 175, 70),
            ),
            (
                "gift",
                "सूर्यपुत्र कर्ण जन्म से ही दिव्य कवच और कुंडल के साथ जन्मे थे। जब तक ये शरीर पर थे, कोई योद्धा उन्हें हरा नहीं सकता था।",
                "जन्मजात दिव्य कवच",
                (20, 26, 40),
                (250, 205, 105),
            ),
            (
                "test",
                "युद्ध से पहले इंद्र ब्राह्मण के रूप में आए और दान मांग लिया। कर्ण जानते थे कि यह छल है, फिर भी याचक को खाली हाथ लौटाना उन्हें स्वीकार नहीं था।",
                "वचन और दान का धर्म",
                (42, 16, 20),
                (255, 140, 95),
            ),
            (
                "lesson",
                "कर्ण ने कवच-कुंडल काटकर दे दिए और बदले में अमोघ शक्ति ली। सच्चा पराक्रम केवल शस्त्र में नहीं, वचन निभाने में भी होता है।",
                "सच्चे पराक्रम की सीख",
                (18, 22, 34),
                (160, 215, 255),
            ),
        ],
    },
]


def fetch_trends(geo="IN", limit=1):
    try:
        xml_data = urllib.request.urlopen(
            f"https://trends.google.com/trending/rss?geo={geo}", timeout=10
        ).read()
        items = ET.fromstring(xml_data).findall(".//item")[:limit]
        out = []
        for it in items:
            t = (it.find("title").text or "Trend").strip()
            out.append({"topic": t})
        return out
    except Exception:
        return []


def load_credentials():
    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()

    creds = None

    if client_id and client_secret and refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )
    else:
        b64_token = os.environ.get("YT_TOKEN_B64", "").strip()
        if not b64_token:
            raise RuntimeError(
                "YouTube credentials nahi mile: YT_CLIENT_ID/YT_CLIENT_SECRET/YT_REFRESH_TOKEN ya YT_TOKEN_B64 set karein."
            )

        cleaned = re.sub(r"[^A-Za-z0-9+/=]", "", b64_token)
        cleaned = cleaned.rstrip("=")
        cleaned += "=" * (-len(cleaned) % 4)
        raw = base64.b64decode(cleaned)

        try:
            loaded = pickle.loads(raw)
            if isinstance(loaded, dict) and loaded.get("refresh_token"):
                creds = Credentials(
                    token=loaded.get("token"),
                    refresh_token=loaded.get("refresh_token"),
                    token_uri=loaded.get("token_uri", "https://oauth2.googleapis.com/token"),
                    client_id=loaded.get("client_id", client_id),
                    client_secret=loaded.get("client_secret", client_secret),
                    scopes=loaded.get("scopes", ["https://www.googleapis.com/auth/youtube.upload"]),
                )
            else:
                creds = loaded
        except Exception:
            try:
                obj = json.loads(raw.decode("utf-8"))
                creds = Credentials(
                    token=obj.get("token"),
                    refresh_token=obj.get("refresh_token"),
                    token_uri=obj.get("token_uri", "https://oauth2.googleapis.com/token"),
                    client_id=obj.get("client_id", client_id),
                    client_secret=obj.get("client_secret", client_secret),
                    scopes=obj.get("scopes", ["https://www.googleapis.com/auth/youtube.upload"]),
                )
            except Exception as exc:
                raise RuntimeError(f"YT_TOKEN_B64 decode/load fail: {exc}") from exc

    if creds and getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
        creds.refresh(Request())

    return creds


def ensure_hindi_font(cache_path="/tmp/NotoSansDevanagari-Bold.ttf"):
    if os.path.exists(cache_path) and os.path.getsize(cache_path) > 10000:
        return cache_path
    urls = [
        "https://github.com/google/fonts/raw/main/ofl/notosansdevanagari/NotoSansDevanagari%5Bwdth%2Cwght%5D.ttf",
        "https://github.com/google/fonts/raw/main/ofl/hind/Hind-Bold.ttf",
    ]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=15).read()
            if len(data) > 10000:
                with open(cache_path, "wb") as f:
                    f.write(data)
                return cache_path
        except Exception:
            continue
    return None


def pick_font(size, font_file=None):
    if font_file and os.path.exists(font_file):
        try:
            return ImageFont.truetype(font_file, size=size)
        except Exception:
            pass
    for p in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def wrap_text(draw, text, font, max_width):
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if bbox[2] - bbox[0] <= max_width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_scene_image(heading, narration, bg_rgb, accent_rgb, out_path, index, font_file=None):
    w, h = 1080, 1920
    img = Image.new("RGB", (w, h), bg_rgb)
    draw = ImageDraw.Draw(img)

    for y in range(h):
        ratio = y / h
        r = max(0, min(255, int(bg_rgb[0] * (1 - 0.35 * ratio))))
        g = max(0, min(255, int(bg_rgb[1] * (1 - 0.35 * ratio))))
        b = max(0, min(255, int(bg_rgb[2] * (1 - 0.35 * ratio))))
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    cx, cy = w // 2, 660
    for rad, alpha_mix in [(260, 0.14), (205, 0.25), (155, 0.4)]:
        ring_col = tuple(
            max(0, min(255, int(bg_rgb[i] * (1 - alpha_mix) + accent_rgb[i] * alpha_mix)))
            for i in range(3)
        )
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=ring_col, width=4)

    draw.rectangle([90, 220, w - 90, 230], fill=accent_rgb)

    title_font = pick_font(56, font_file)
    body_font = pick_font(44, font_file)
    badge_font = pick_font(32, font_file)

    badge_text = f"भाग {index + 1}"
    b_box = draw.textbbox((0, 0), badge_text, font=badge_font)
    bw = b_box[2] - b_box[0] + 44
    draw.rounded_rectangle(
        [(w - bw) // 2, 265, (w + bw) // 2, 325],
        radius=28,
        fill=accent_rgb,
    )
    draw.text(
        ((w - (b_box[2] - b_box[0])) // 2, 273),
        badge_text,
        font=badge_font,
        fill=(15, 15, 18),
    )

    heading_lines = wrap_text(draw, heading, title_font, w - 160)
    hy = 1020
    for line in heading_lines:
        box = draw.textbbox((0, 0), line, font=title_font)
        lw = box[2] - box[0]
        draw.text(((w - lw) // 2 + 2, hy + 2), line, font=title_font, fill=(0, 0, 0))
        draw.text(((w - lw) // 2, hy), line, font=title_font, fill=accent_rgb)
        hy += (box[3] - box[1]) + 16

    body_lines = wrap_text(draw, narration, body_font, w - 160)
    by = hy + 50
    for line in body_lines:
        box = draw.textbbox((0, 0), line, font=body_font)
        lw = box[2] - box[0]
        draw.text(((w - lw) // 2 + 2, by + 2), line, font=body_font, fill=(0, 0, 0))
        draw.text(((w - lw) // 2, by), line, font=body_font, fill=(245, 245, 245))
        by += (box[3] - box[1]) + 18

    img.save(out_path)


async def synth_voice(text, mp3_path, voice="hi-IN-MadhurNeural"):
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="-4%")
    await communicate.save(mp3_path)


def get_audio_duration(mp3_path):
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        mp3_path,
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return max(2.5, float(out))


def build_story_short(story, d="output"):
    os.makedirs(d, exist_ok=True)
    font_file = ensure_hindi_font()
    clip_paths = []

    for idx, (_kind, narration, heading, bg_rgb, accent_rgb) in enumerate(story["scenes"]):
        img_path = os.path.join(d, f"scene_{idx}.png")
        aud_path = os.path.join(d, f"scene_{idx}.mp3")
        clip_path = os.path.join(d, f"scene_{idx}.mp4")

        render_scene_image(heading, narration, bg_rgb, accent_rgb, img_path, idx, font_file)
        asyncio.run(synth_voice(narration, aud_path))
        dur = get_audio_duration(aud_path)
        frames = max(60, int(dur * 30))

        cmd = [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-i",
            img_path,
            "-i",
            aud_path,
            "-vf",
            f"zoompan=z='min(zoom+0.0008,1.08)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-t",
            f"{dur:.2f}",
            "-shortest",
            clip_path,
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        clip_paths.append(clip_path)

    concat_list = os.path.join(d, "clips.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in clip_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")

    final_vid = os.path.join(d, "trend_short_final.mp4")
    thumb_path = os.path.join(d, "thumbnail.png")

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            concat_list,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            final_vid,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )

    first_img = os.path.join(d, "scene_0.png")
    if os.path.exists(first_img):
        Image.open(first_img).save(thumb_path)

    return final_vid, thumb_path


def auto_upload_final(vid_path, thumb_path, story, privacy="private"):
    creds = load_credentials()
    yt = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": story["title"][:95],
            "description": story["description"],
            "tags": story["tags"],
        },
        "status": {"privacyStatus": privacy},
    }
    res = (
        yt.videos()
        .insert(
            part="snippet,status",
            body=body,
            media_body=MediaFileUpload(vid_path, chunksize=-1, resumable=True),
        )
        .execute()
    )
    if thumb_path and os.path.exists(thumb_path):
        yt.thumbnails().set(
            videoId=res["id"],
            media_body=MediaFileUpload(thumb_path, mimetype="image/png"),
        ).execute()
    print("Uploaded Short ID:", res["id"])


def run_loop(geo="IN", privacy="private", d="output"):
    fetch_trends(geo=geo, limit=1)
    day_num = int(subprocess.check_output(["date", "+%j"], text=True).strip() or "1")
    story = STORIES[day_num % len(STORIES)]

    with open(os.path.join(d if os.path.exists(d) else ".", "story_script.json"), "w", encoding="utf-8") as f:
        json.dump(story, f, ensure_ascii=False, indent=2)

    vid_path, thumb_path = build_story_short(story, d=d)
    auto_upload_final(vid_path, thumb_path, story, privacy=privacy)
    print("Story Short uploaded:", story["topic"])


if __name__ == "__main__":
    run_loop(
        geo=os.environ.get("TREND_GEO", "IN"),
        privacy=os.environ.get("YT_PRIVACY", "private"),
    )
    
