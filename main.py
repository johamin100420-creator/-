import asyncio
import json
import os
import random
import subprocess
import requests
import edge_tts
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class ShortsPlan(BaseModel):
    title: str
    description: str
    script: str
    keywords: list[str]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    themes = [
        "소름 돋는 인간 심리학 또는 뇌과학 사실",
        "고양이·강아지 등 동물들의 기막힌 비밀과 습성",
        "일상에서 알면 인생이 편해지는 의외의 잡지식",
        "역사 속 믿기 힘들지만 진짜였던 기이한 실화",
        "상위 1% 부자나 천재들의 독특한 습관",
    ]
    chosen_theme = random.choice(themes)

    prompt = f"""
    너는 유튜브 쇼츠 조회수 100만 회를 만들어내는 전문 작가야.
    오늘의 주제 분야: "{chosen_theme}"

    조건:
    1. 첫 문장(2초)에 시청자의 시선을 무조건 끄는 강력한 훅(Hook)을 넣어줘.
    2. 전체 대본은 성우가 읽었을 때 약 35~40초 분량(한국어 공백 포함 220~260자 내외)의 구어체로 작성해줘.
    3. 이모지나 괄호 지문(예: [효과음]) 없이 오직 성우가 실제로 읽을 대사만 script에 넣어줘.
    4. 배경 영상으로 쓸 영어 검색어 2개를 추천해줘 (Pixabay 검색용, 예: "cute cat", "night city").
    5. title은 클릭을 부르는 한국어 쇼츠 제목으로 #Shorts 포함 45자 이내로 써줘.
    6. description은 짧은 요약과 해시태그(#쇼츠 #지식 #정보 #Shorts)를 넣어줘.
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlan.model_json_schema(),
        },
    )
    return json.loads(res.output_text)


def download_pixabay_videos(keywords):
    api_key = os.environ["PIXABAY_API_KEY"].strip()
    search_list = keywords + ["abstract dark background"]
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    downloaded = []

    for kw in search_list:
        if len(downloaded) >= 3:
            break
        url = "https://pixabay.com/api/videos/"
        params = {"key": api_key, "q": kw, "per_page": 10, "safesearch": "true"}
        r = requests.get(url, params=params, headers=headers, timeout=30)
        if not r.ok:
            raise RuntimeError(f"Pixabay 응답 오류 ({r.status_code}): {r.text[:300]}")
        try:
            resp = r.json()
        except Exception:
            raise RuntimeError(f"Pixabay JSON 아님 ({r.status_code}): {r.text[:300]}")

        hits = resp.get("hits", [])
        random.shuffle(hits)

        for hit in hits:
            if len(downloaded) >= 3:
                break
            videos = hit.get("videos", {})
            video_info = videos.get("medium") or videos.get("large") or videos.get("small")
            if not video_info or not video_info.get("url"):
                continue

            filename = f"clip_{len(downloaded)}.mp4"
            with requests.get(video_info["url"], headers=headers, stream=True, timeout=60) as vid:
                vid.raise_for_status()
                with open(filename, "wb") as f:
                    for chunk in vid.iter_content(chunk_size=8192):
                        f.write(chunk)
            downloaded.append(filename)

    if not downloaded:
        raise RuntimeError("Pixabay에서 영상을 찾지 못했습니다.")
    return downloaded


async def generate_voice_and_subs(text, audio_path="voice.mp3", srt_path="subs.srt"):
    communicate = edge_tts.Communicate(text, voice="ko-KR-SunHiNeural", rate="+12%")
    submaker = edge_tts.SubMaker()

    with open(audio_path, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)

    with open(srt_path, "w", encoding="utf-8") as srt_file:
        srt_file.write(submaker.get_srt())


def build_video(clips, audio_path="voice.mp3", srt_path="subs.srt", output_path="final_shorts.mp4"):
    norm_clips = []
    for idx, clip in enumerate(clips):
        norm_name = f"norm_{idx}.mp4"
        cmd = [
            "ffmpeg", "-y", "-i", clip,
            "-t", "12",
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,eq=brightness=-0.08",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            norm_name
        ]
        subprocess.run(cmd, check=True)
        norm_clips.append(norm_name)

    with open("concat_list.txt", "w", encoding="utf-8") as f:
        for nc in norm_clips:
            f.write(f"file '{nc}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat_list.txt",
        "-c", "copy", "bg_concat.mp4"
    ], check=True)

    subtitle_style = (
        "FontName=Noto Sans CJK KR,FontSize=15,Bold=1,"
        "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
        "BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginL=25,MarginR=25,MarginV=65"
    )
    subprocess.run([
        "ffmpeg", "-y",
        "-stream_loop", "-1", "-i", "bg_concat.mp4",
        "-i", audio_path,
        "-vf", f"subtitles={srt_path}:force_style='{subtitle_style}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-pix_fmt", "yuv420p",
        output_path
    ], check=True)


def upload_to_youtube(video_path, title, description):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"].strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"].strip(),
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"].strip(),
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title[:95],
            "description": description,
            "tags": ["Shorts", "쇼츠", "지식", "정보"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = request.execute()
    print("유튜브 업로드 완료! Video ID:", response["id"])


if __name__ == "__main__":
    print("1. 제미나이 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])

    print("2. Pixabay 무료 영상 다운로드 중...")
    clips = download_pixabay_videos(plan["keywords"])

    print("3. 무료 성우 음성 및 자막 생성 중...")
    asyncio.run(generate_voice_and_subs(plan["script"]))

    print("4. 쇼츠 영상 합성 중...")
    build_video(clips)

    print("5. 유튜브 업로드 중...")
    upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
