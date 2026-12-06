import asyncio
import io
import math
import os
import random
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import wave

for pkg in [
    "numpy",
    "Pillow",
    "moviepy==1.0.3",
    "edge-tts",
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
from moviepy.editor import AudioFileClip, CompositeAudioClip, VideoClip, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFilter, ImageFont

TARGET_DURATION = 40.0
TOTAL_SHOTS = 80
SHOT_DURATION = TARGET_DURATION / TOTAL_SHOTS
FPS = 24
FRAME_W = 1080
FRAME_H = 1920

VOICES = [
    "hi-IN-MadhurNeural",
    "hi-IN-SwaraNeural",
]

THEMES = [
    [(18, 8, 36), (72, 24, 96), (255, 165, 60), (10, 5, 20)],
    [(8, 18, 38), (22, 68, 118), (80, 220, 255), (5, 10, 22)],
    [(38, 10, 14), (115, 25, 35), (255, 110, 75), (14, 4, 6)],
    [(10, 28, 22), (24, 88, 68), (110, 255, 180), (4, 14, 10)],
    [(32, 20, 8), (105, 62, 18), (255, 215, 110), (14, 8, 3)],
]

FALLBACK_TOPICS = [
    "कलयुग का अंतिम युद्ध और भगवान कल्कि",
    "रात 12 बजे बजने वाली रहस्यमयी घंटी",
]

FALLBACK_STORIES = [
    (
        "प्राचीन मंदिर के बंद दरवाज़े का रहस्य #shorts #mystery",
        "भारत के एक प्राचीन मंदिर के नीचे आज भी एक रहस्यमयी दरवाज़ा बंद है जिसे कोई नहीं खोल पाया। "
        "सदियों पहले ऋषियों ने वहां असीम ऊर्जा को छिपाया था। "
        "जो भी उस द्वार के पास गया वहां अचानक तेज़ हवाएं चलने लगीं। "
        "आधुनिक तकनीक भी उस दीवार के पार कुछ नहीं देख सकी। "
        "जब समय का चक्र पूरा होगा तब यह द्वार खुद खुलेगा।",
    ),
    (
        "रात 12 बजे बजने वाली रहस्यमयी घंटी #shorts #mystery",
        "एक पुराने खंडहर के पास हर रात ठीक बारह बजे एक घंटी की आवाज़ सुनाई देती है। "
        "आसपास कोई मंदिर या इंसान मौजूद नहीं है फिर भी वह गूंज साफ आती है। "
        "गांव के बुजुर्ग कहते हैं यह किसी अनदेखे समय का संकेत है। "
        "जो भी आधी रात को वहां गया उसका अनुभव हमेशा के लिए बदल गया। "
        "आज भी इस आवाज़ का असली कारण कोई नहीं जान पाया।",
    ),
]

MOTIONS = [
    (1.03, 1.24, 0.50, 0.50, 0.50, 0.46),
    (1.24, 1.04, 0.52, 0.48, 0.48, 0.52),
]

STYLE_ANCHORS = [
    (
        "hand-painted 2D cinematic illustration, rich gouache and ink brushwork, "
        "consistent expressive character design, dramatic volumetric lighting, deep atmospheric depth, "
        "vertical 9:16 composition, no text, no watermarks, no 3D render"
    ),
    (
        "cinematic 2D mythic concept art, expressive characters and atmospheric temples, "
        "warm golden and deep shadow contrast, rich painterly textures, "
        "vertical 9:16 composition, no text, no watermarks, no 3D render"
    ),
]


def _get_genai_client():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    try:
        return genai.Client(api_key=key)
    except Exception as e:
        print("GenAI client fallback:", e)
        return None


def get_story(client=None):
    if client is None:
        client = _get_genai_client()
    fb_title, fb_story = random.choice(FALLBACK_STORIES)
    topic = random.choice(FALLBACK_TOPICS)
    if client is None:
        return fb_title, fb_story, topic
    try:
        ideas_res = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                "Give 5 gripping Hindi YouTube Shorts story topics on mystery or mythology. "
                "Only plain topic titles, one per line, no numbers, no bullets."
            ),
        )
        ideas = [
            re.sub(r"^[0-9.\-*#\s]+", "", line).strip()
            for line in (ideas_res.text or "").splitlines()
            if len(line.strip()) > 5
        ]
        if ideas:
            topic = random.choice(ideas)

        prompt = (
            f"Write a gripping 100-word Hindi YouTube Shorts narration on '{topic}' "
            "with short sentences ending in '।'. No emojis, no markdown, no scene notes."
        )
        res = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        txt = re.sub(r"[*#\[\]()]", "", res.text or "").strip()
        if len(txt.split()) >= 40:
            return f"{topic[:55]} #shorts #hindistory", txt, topic
    except Exception as e:
        print("Gemini fallback:", e)
    return fb_title, fb_story, topic


def _enrich_scene_prompt(raw_prompt, topic, sentence, shot_idx):
    angles = ["wide establishing shot", "low-angle heroic shot"]
    lights = [
        "golden rim light with deep shadow contrast",
        "moonlit mist with glowing ember highlights",
    ]
    angle = angles[shot_idx % len(angles)]
    light = lights[shot_idx % len(lights)]
    anchor = STYLE_ANCHORS[shot_idx % len(STYLE_ANCHORS)]
    base = raw_prompt.strip().rstrip(".")
    return (
        f"{angle} of {base}. Scene action for line: '{sentence}' in story '{topic}'. "
        f"Lighting: {light}. Style: {anchor}."
    )


def generate_scene_prompts(client, topic, sentences):
    count = min(6, max(4, len(sentences)))
    selected = sentences[:count]
    raw_prompts = []

    if client is not None:
        try:
            res = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=(
                    f"Topic: {topic}\n"
                    f"Lines: {selected}\n"
                    f"Write {count} detailed visual 2D scene prompts in English.\n"
                    "Each prompt must describe: character appearance/clothing/expression, "
                    "background setting (ancient temple, house, misty valley, glowing portal, etc.), "
                    "and dramatic atmosphere. Keep character consistency across shots. "
                    "Output only one prompt per line, no numbers, no bullets."
                ),
            )
            raw_prompts = [
                re.sub(r"^[0-9.\-*#\s]+", "", line).strip()
                for line in (res.text or "").splitlines()
                if len(line.strip()) > 15
            ]
        except Exception as e:
            print("Scene prompt fallback:", e)

    if len(raw_prompts) < count:
        raw_prompts = [
            f"Expressive main character in scene for '{s}' around '{topic}', "
            "detailed attire, dramatic surroundings, flying dust and atmospheric light"
            for s in selected
        ]

    enriched = [
        _enrich_scene_prompt(raw_prompts[i], topic, selected[i], i)
        for i in range(count)
    ]
    for idx, ep in enumerate(enriched):
        print(f"Scene {idx + 1} Prompt: {ep}")
    return enriched


def _is_valid_image(img):
    if img is None:
        return False
    arr = np.asarray(img, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] != 3:

        
