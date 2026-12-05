import base64
import json
import os
import pickle
import re
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from google.oauth2.credentials import Credentials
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
    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()

    if client_id and client_secret and refresh_token:
        return Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=["https://www.googleapis.com/auth/youtube.upload"],
        )

    b64_token = os.environ.get("YT_TOKEN_B64", "").strip()
    if b64_token:
        cleaned = re.sub(r"[^A-Za-z0-9+/=]", "", b64_token)
        cleaned = cleaned.rstrip("=")
        cleaned += "=" * (-len(cleaned) % 4)
        with open(token_path, "wb") as f:
            f.write(base64.b64decode(cleaned))


