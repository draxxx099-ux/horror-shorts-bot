import argparse
import os
import json
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def get_youtube_client(lang: str):
    token_env = "YT_REFRESH_TOKEN_HI" if lang == "hi" else "YT_REFRESH_TOKEN_EN"
    creds = Credentials(
        token=None,
        refresh_token=os.environ[token_env],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=SCOPES,
    )
    return build("youtube", "v3", credentials=creds)


def upload_short(file_path: str, title: str, description: str, tags: list[str], lang: str, privacy: str):
    youtube = get_youtube_client(lang)
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": "24",  # Entertainment
            "defaultLanguage": "hi" if lang == "hi" else "en-US",
            "defaultAudioLanguage": "hi" if lang == "hi" else "en-US",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(file_path, mimetype="video/mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    print(f"Uploaded [{lang}]: https://youtube.com/shorts/{video_id}")
    return video_id


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--file", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--description", default="#shorts #horror")
    p.add_argument("--tags", default="shorts,horror,scary")
    p.add_argument("--lang", choices=["en", "hi"], required=True)
    p.add_argument("--privacy", choices=["private", "unlisted", "public"], default="public")
    args = p.parse_args()
    tag_list = [t.strip() for t in args.tags.split(",") if t.strip()]
    video_id = upload_short(args.file, args.title, args.description, tag_list, args.lang, args.privacy)
    mode = "hindi" if args.lang == "hi" else "english"
    if os.path.exists("history.json"):
        with open("history.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        for item in reversed(data):
            if item.get("mode") == mode and not item.get("video_id"):
                item["video_id"] = video_id
                break
        with open("history.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            
  
