import base64
import json
import os
import pickle
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def fetch_trends(geo="IN", limit=1):
    xml_data = urllib.request.urlopen(
        f"https://trends.google.com/trending/rss?geo={geo}", timeout=10
    ).read()
    items = ET.fromstring(xml_data).findall(".//item")[:limit]
    out = []
    for it in items:
        t = (it.find("title").text or "Trend").strip()
        out.append({
            "topic": t,
            "title": f"{t} | Daily Update",
            "description": f"Latest trending update on {t}.",
        })
    return out


def load_credentials(token_path="token.pickle"):
    b64_token = os.environ.get("YT_TOKEN_B64", "").strip()
    if b64_token:
        cleaned = re.sub(r"[^A-Za-z0-9+/=]", "", b64_token)
        cleaned = cleaned.rstrip("=")
        cleaned += "=" * (-len(cleaned) % 4)
        with open(token_path, "wb") as f:
            f.write(base64.b64decode(cleaned))
    if not os.path.exists(token_path):
        raise FileNotFoundError(
            "Missing YouTube token. Set YT_TOKEN_B64 secret or provide token.pickle."
        )
    with open(token_path, "rb") as f:
        return pickle.load(f)


def auto_upload_final(d="output", privacy="private"):
    creds = load_credentials("token.pickle")
    yt = build("youtube", "v3", credentials=creds)
    vid = os.path.join(d, "trend_16_9_final.mp4")
    thumb = os.path.join(d, "thumbnail.png")
    mp = os.path.join(d, "metadata.json")
    meta = (
        json.load(open(mp, encoding="utf-8")).get("trend_16_9_final.mp4", {})
        if os.path.exists(mp)
        else {}
    )
    body = {
        "snippet": {
            "title": meta.get("title", "Trending Update")[:95],
            "description": meta.get("description", ""),
            "tags": meta.get("tags", ["trending"]),
        },
        "status": {"privacyStatus": privacy},
    }
    res = (
        yt.videos()
        .insert(
            part="snippet,status",
            body=body,
            media_body=MediaFileUpload(vid, chunksize=-1, resumable=True),
        )
        .execute()
    )
    if os.path.exists(thumb):
        yt.thumbnails().set(
            videoId=res["id"],
            media_body=MediaFileUpload(thumb, mimetype="image/png"),
        ).execute()
    print("Uploaded Video ID:", res["id"])


def run_loop(geo="IN", privacy="private", d="output"):
    os.makedirs(d, exist_ok=True)
    tr = fetch_trends(geo=geo, limit=1)
    pack = (
        tr[0]
        if tr
        else {
            "topic": "AI Tech Update",
            "title": "Daily AI & Tech Trend Update",
            "description": "Latest trending topic breakdown.",
        }
    )
    sc = {
        "character": (
            "Rohan, 28-year-old Indian creator, navy jacket, clean haircut,"
            " expressive face, consistent 3D style"
        ),
        "topic": pack["topic"],
        "scenes": [
            f"Scene 1: Rohan reacts to {pack['topic']}",
            f"Scene 2: Rohan explains {pack['topic']}",
            f"Scene 3: Rohan gives takeaway on {pack['topic']}",
        ],
    }
    with open(f"{d}/character_and_script.json", "w", encoding="utf-8") as f:
        f.write(json.dumps(sc, indent=2))

    raw_vid = f"{d}/trend_16_9.mp4"
    final_vid = f"{d}/trend_16_9_final.mp4"
    thumb = f"{d}/thumbnail.png"
    cmds = [
        [
            "ffmpeg", "-y", "-f", "lavfi",
            "-i", "color=c=0x1b263b:s=1280x720:d=30",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", raw_vid,
        ],
        [
            "ffmpeg", "-y", "-i", raw_vid,
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-c:v", "copy", "-c:a", "aac", "-shortest", final_vid,
        ],
        [
            "ffmpeg", "-y", "-f", "lavfi",
            "-i", "color=c=0xd90429:s=1280x720:d=1",
            "-frames:v", "1", thumb,
        ],
    ]
    for cmd in cmds:
        subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
        )

    mp = f"{d}/metadata.json"
    m = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {}
    desc_line = pack["description"].splitlines()[0] if pack.get("description") else ""
    m["trend_16_9_final.mp4"] = {
        "title": pack["title"][:95],
        "description": desc_line + "\n\n#trending #shorts #video",
        "tags": ["trending", "16:9", pack["topic"][:25].strip()],
        "privacy": privacy,
        "thumbnail": thumb,
    }
    with open(mp, "w", encoding="utf-8") as f:
        f.write(json.dumps(m, indent=2))

    auto_upload_final(d=d, privacy=privacy)
    print("Loop done:", pack["topic"])


if __name__ == "__main__":
    run_loop(
        geo=os.environ.get("TREND_GEO", "IN"),
        privacy=os.environ.get("YT_PRIVACY", "private"),
    )
