from instagrapi import Client
from pathlib import Path
from dotenv import load_dotenv
import os
load_dotenv()

SESSION_FILE = "session.json"

def get_client(username: str, password: str) -> Client:
    cl = Client()
    cl.delay_range = [2, 6]  # random delay between requests, looks less bot-like

    if Path(SESSION_FILE).exists():
        cl.load_settings(SESSION_FILE)

    cl.login(username, password)
    cl.dump_settings(SESSION_FILE)  # reuse the session next time
    return cl

def post_photo(cl: Client, image_path: str, caption: str):
    return cl.photo_upload(Path(image_path), caption)

def post_reel(cl: Client, video_path: str, caption: str):
    return cl.clip_upload(Path(video_path), caption)

def post_carousel(cl: Client, image_paths: list[str], caption: str):
    return cl.album_upload([Path(p) for p in image_paths], caption)
client = get_client(os.environ['IG_USERNAME'], os.environ['IG_PASSWORD'])
images =[
    "https://burst.shopifycdn.com/photos/coding-on-laptop.jpg?width=1200&format=pjpg&exif=0&iptc=0"
]
post_photo(client, images[0], 'testing')
