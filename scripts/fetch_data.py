import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import requests
import yaml

DEFAULT_CONFIG = {
    "site": {
        "version": "v2.2",
        "title": "zyreex_tv — Community Hub",
        "tagline": "Zentraler Hub für Streams, Videos, Uncut-VODs, Clips und die Zyrex-Streams-Community.",
        "avatar_url": "./favicon.png",
    },
    "announcement": {
        "enabled": False,
        "text": "",
        "link_text": "",
        "link_url": "",
    },
    "stream": {
        "twitch_channel": "zyreex_tv",
        "banned": False,
        "ban_message": "Sorry, zyrex ist aktuell von Twitch gebannt.",
        "on_break": False,
        "break_message": "Aktuell ist Stream-Pause – alle Updates gibt es auf Discord.",
        "show_chat_default": False,
    },
    "channels": {
        "youtube_main_url": "https://www.youtube.com/channel/UC_LPcw9EC06mOgtAjauAcNA",
        "youtube_uncut_url": "https://www.youtube.com/channel/UCEOV41X-EflLj5SdlVhZqKg",
        "discord_url": "https://discord.gg/kjgb3KeqCz",
    },
    "sections": {
        "show_videos": True,
        "show_clips": True,
        "show_rules": True,
    },
}

YT_MAIN_ID = "UC_LPcw9EC06mOgtAjauAcNA"
YT_UNCUT_ID = "UCEOV41X-EflLj5SdlVhZqKg"


def deep_merge(base, override):
    if not isinstance(override, dict):
        return base
    result = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        elif v is not None:
            result[k] = v
    return result


def load_config():
    if not os.path.exists("config.yml"):
        return DEFAULT_CONFIG
    try:
        with open("config.yml", "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f) or {}
        return deep_merge(DEFAULT_CONFIG, loaded)
    except Exception as e:
        print(f"Fehler beim Lesen von config.yml: {e}")
        return DEFAULT_CONFIG


def fetch_youtube_rss(channel_id, limit=4):
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        res = requests.get(url, timeout=10)
        res.raise_for_status()
        root = ET.fromstring(res.content)
        ns = {
            "atom": "http://www.w3.org/2005/Atom",
            "yt": "http://www.youtube.com/xml/schemas/2015",
        }
        videos = []
        for entry in root.findall("atom:entry", ns)[:limit]:
            video_id = entry.find("yt:videoId", ns).text
            title = entry.find("atom:title", ns).text
            published = entry.find("atom:published", ns).text
            videos.append({
                "id": video_id,
                "title": title,
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                "published": published[:10],
            })
        return videos
    except Exception as e:
        print(f"Fehler bei YouTube RSS ({channel_id}): {e}")
        return []


def fetch_twitch_data(twitch_login, is_banned):
    if is_banned or not twitch_login:
        return {"is_live": False, "title": "", "game": "", "clips": []}

    client_id = os.environ.get("TWITCH_CLIENT_ID")
    client_secret = os.environ.get("TWITCH_CLIENT_SECRET")
    if not client_id or not client_secret:
        print("Keine Twitch Secrets gesetzt – überspringe Twitch API.")
        return {"is_live": False, "title": "", "game": "", "clips": []}

    try:
        token_res = requests.post(
            "https://id.twitch.tv/oauth2/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "client_credentials",
            },
            timeout=10,
        )
        token_res.raise_for_status()
        access_token = token_res.json()["access_token"]
        headers = {
            "Client-ID": client_id,
            "Authorization": f"Bearer {access_token}",
        }

        user_res = requests.get(
            f"https://api.twitch.tv/helix/users?login={twitch_login}",
            headers=headers,
            timeout=10,
        )
        user_res.raise_for_status()
        users = user_res.json().get("data", [])
        if not users:
            return {"is_live": False, "title": "", "game": "", "clips": []}
        broadcaster_id = users[0]["id"]

        stream_res = requests.get(
            f"https://api.twitch.tv/helix/streams?user_id={broadcaster_id}",
            headers=headers,
            timeout=10,
        )
        stream_res.raise_for_status()
        streams = stream_res.json().get("data", [])
        is_live = len(streams) > 0
        title = streams[0]["title"] if is_live else ""
        game = streams[0]["game_name"] if is_live else ""

        clips_res = requests.get(
            f"https://api.twitch.tv/helix/clips?broadcaster_id={broadcaster_id}&first=4",
            headers=headers,
            timeout=10,
        )
        clips_res.raise_for_status()
        clips = []
        for c in clips_res.json().get("data", []):
            clips.append({
                "id": c["id"],
                "title": c["title"],
                "url": c["url"],
                "thumbnail": c["thumbnail_url"],
                "view_count": c["view_count"],
                "created_at": c["created_at"][:10],
            })

        return {
            "is_live": is_live,
            "title": title,
            "game": game,
            "clips": clips,
        }
    except Exception as e:
        print(f"Fehler bei Twitch API: {e}")
        return {"is_live": False, "title": "", "game": "", "clips": []}


def main():
    cfg = load_config()
    twitch_channel = (cfg.get("stream", {}).get("twitch_channel") or "zyreex_tv").strip()
    is_banned = bool(cfg.get("stream", {}).get("banned", False))

    data = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "config": cfg,
        "twitch": fetch_twitch_data(twitch_channel, is_banned),
        "youtube": fetch_youtube_rss(YT_MAIN_ID, limit=4),
        "youtube_uncut": fetch_youtube_rss(YT_UNCUT_ID, limit=4),
    }
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("data.json erfolgreich aktualisiert.")


if __name__ == "__main__":
    main()
