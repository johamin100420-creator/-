import asyncio
import json
import math
import os
import random
import struct
import subprocess
import time
import wave
import requests
import edge_tts
from google import genai
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


class Scene(BaseModel):
    narration: str
    highlight_word: str
    keyword: str


class ShortsPlanV4(BaseModel):
    title: str
    description: str
    hook_line_1: str
    hook_line_2: str
    scenes: list[Scene]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    themes = [
        "소름 돋는 인간 심리학 법칙 (연애·인간관계·심리 트릭)",
        "고양이나 강아지가 주인에게만 보이는 진짜 비밀 행동",
        "실제로 일어났지만 믿기 힘든 충격적인 미스터리 실화",
        "뇌과학자가 절대 하지 말라고 경고하는 뜻밖의 습관",
        "우리가 평생 잘못 알고 있었던 일상 속 소름 돋는 진실",
        "상위 1% 사람들이 사람을 단번에 간파하는 심리 기술",
    ]
    chosen_theme = random.choice(themes)

    prompt = f"""
    너는 조회수 300만 회를 터뜨리는 한국 유튜브 쇼츠 전문 PD야.
    오늘의 주제 분야: "{chosen_theme}"

    반드시 아래 규칙을 지켜서 대본을 짜줘:
    1. hook_line_1, hook_line_2: 영상 맨 위에 계속 고정될 2줄 제목. 각각 공백 포함 6~11자 이내로 호기심이 터지게 써줘.
    2. scenes: 총 7~8개의 짧은 장면으로 구성해줘.
       - 1번 scene은 1.5초 안에 시선을 잡는 충격 질문/반전 팩트로 시작해.
       - narration: 성우가 읽었을 때 2.5~3.5초 분량(한국어 공백 포함 16~26자)의 찰진 구어체 존댓말 1문장. (이모지, 괄호 지문, 별표 금지)
       - highlight_word: narration 안에 실제로 포함된 단어 중 가장 자극적인 핵심 단어 1개 (예: "사망 경고", "가짜 기억", "전기충격").
       - keyword: Pixabay 실사 검색용 영어 2단어.
         ⚠️ 절대 주의: "heart", "love", "mind", "warning" 같은 추상 단어는 하트 구름 같은 엉뚱한 사진이 나오니 금지!
         대신 카메라로 직접 찍은 듯한 구체적인 실사 장면만 써줘! (예: "sleeping person dark", "terrified man face", "lightning storm night", "black cat eyes", "dark hospital corridor", "human brain xray")
    3. title: 유튜브 업로드용 제목 (#Shorts 포함 45자 이내).
    4. description: 짧은 설명과 해시태그 (#쇼츠 #심리학 #미스터리 #정보 #Shorts).
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlanV4.model_json_schema(),
        },
    )
    return json.loads(res.output_text)


def safe_get(url, params=None, headers=None, timeout=30, stream=False):
    for attempt in range(2):
        r = requests.get(url, params=params, headers=headers, timeout=timeout, stream=stream)
        if r.status_code == 429:
            print("잠시 429 제한 걸림 -> 5초 대기 후 재시도...")
            time.sleep(5)
            continue
        return r
    return r


def download_file(url, filename, headers):
    time.sleep(1.2)
    with safe_get(url, headers=headers, timeout=60, stream=True) as r:
        r.raise_for_status()
        with open(filename, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                f.write(chunk)


def fetch_media_for_scene(keyword, idx, used_urls, fallback_pool):
    api_key = os.environ["PIXABAY_API_KEY"].strip()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    search_terms = [keyword, keyword.split()[0] if " " in keyword else keyword, "dark night street"]

    for q in search_terms:
        time.sleep(1.2)
        other_hits = []

        # 0, 3, 6번 장면은 영상 우선, 나머지는 API 절약 겸 세로 고화질 사진 우선
        if idx % 3 == 0:
            v_resp = safe_get(
                "https://pixabay.com/api/videos/",
                params={"key": api_key, "q": q, "per_page": 10, "safesearch": "true"},
                headers=headers,
                timeout=30,
            )
            if v_resp.ok:
                vertical_hits = []
                for h in v_resp.json().get("hits", []):
                    v_info = h.get("videos", {}).get("medium") or h.get("videos", {}).get("large")
                    if not v_info or not v_info.get("url") or v_info["url"] in used_urls:
                        continue
                    if v_info.get("height", 0) >= v_info.get("width", 1):
                        vertical_hits.append(v_info["url"])
                    else:
                        other_hits.append(v_info["url"])
                for url in random.sample(vertical_hits, len(vertical_hits)):
                    try:
                        fname = f"media_{idx}.mp4"
                        download_file(url, fname, headers)
                        used_urls.add(url)
                        fallback_pool.append(("video", fname))
                        return "video", fname
                    except Exception as e:
                        print(f"영상 다운 실패 건너뜀: {e}")

        i_resp = safe_get(
            "https://pixabay.com/api/",
            params={
                "key": api_key,
                "q": q,
                "image_type": "photo",
                "orientation": "vertical",
                "per_page": 10,
                "safesearch": "true",
            },
            headers=headers,
            timeout=30,
        )
        if i_resp.ok:
            ihits = [
                h["largeImageURL"]
                for h in i_resp.json().get("hits", [])
                if h.get("largeImageURL") and h["largeImageURL"] not in used_urls
            ]
            for url in random.sample(ihits, len(ihits)):
                try:
                    fname = f"media_{idx}.jpg"
                    download_file(url, fname, headers)
                    used_urls.add(url)
                    fallback_pool.append(("image", fname))
                    return "image", fname
                except Exception as e:
                    print(f"사진 다운 실패 건너뜀: {e}")

        for url in random.sample(other_hits, len(other_hits)):
            try:
                fname = f"media_{idx}.mp4"
                download_file(url, fname, headers)
                used_urls.add(url)
                fallback_pool.append(("video", fname))
                return "video", fname
            except Exception as e:
                print(f"보조 영상 실패 건너뜀: {e}")

    if fallback_pool:
        print(f"장면 {idx}: Pixabay 일시 제한으로 기존 이미지/영상 재활용")
        return fallback_pool[idx % len(fallback_pool)]

    raise RuntimeError(f"장면 {idx}의 미디어 검색에 실패했습니다.")


def get_duration(path):
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        text=True,
    ).strip()
    return float(out)


async def generate_scene_audio(narration, idx):
    audio_path = f"audio_{idx}.mp3"
    clean_speech = narration.replace("*", "").strip()
    try:
        comm = edge_tts.Communicate(
            clean_speech,
            voice="ko-KR-HyunsuMultilingualNeural",
            rate="+22%",
            pitch="+8Hz",
        )
        await comm.save(audio_path)
    except Exception:
        comm = edge_tts.Communicate(
            clean_speech,
            voice="ko-KR-InJoonNeural",
            rate="+22%",
            pitch="+10Hz",
        )
        await comm.save(audio_path)
    return audio_path, get_duration(audio_path)


def render_scene_video(media_type, media_path, dur, idx):
    out_path = f"scene_{idx}.mp4"
    color_grade = "eq=contrast=1.10:saturation=1.12:brightness=-0.04,fade=t=in:st=0:d=0.09"

    if media_type == "video":
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,{color_grade}"
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", media_path,
            "-t", f"{dur:.3f}",
            "-vf", vf,
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            out_path,
        ]
    else:
        frames = max(30, int(round(dur * 30)))
        motion_type = idx % 3
        if motion_type == 0:
            zp = f"zoompan=z='1+0.24*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
        elif motion_type == 1:
            zp = f"zoompan=z='1.24-0.24*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
        else:
            zp = f"zoompan=z='1.20':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"

        vf = (
            "scale=2160:3840:force_original_aspect_ratio=increase,"
            "crop=2160:3840,"
            f"{zp},setsar=1,{color_grade}"
        )
        cmd = [
            "ffmpeg", "-y", "-i", media_path,
            "-vf", vf,
            "-t", f"{dur:.3f}",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            out_path,
        ]
    subprocess.run(cmd, check=True)
    return out_path


def write_wav(path, samples, sr=44100):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for s in samples:
            val = max(-32767, min(32767, int(s * 32767)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def download_audio_to_wav(url, out_wav, max_sec=None, trim_silence=True):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://mixkit.co/",
    }
    r = requests.get(url, headers=headers, timeout=25)
    r.raise_for_status()
    if len(r.content) < 2000:
        raise RuntimeError("빈 오디오 파일")
    raw_mp3 = f"raw_{out_wav}.mp3"
    with open(raw_mp3, "wb") as f:
        f.write(r.content)

    cmd = ["ffmpeg", "-y", "-i", raw_mp3]
    if trim_silence:
        cmd.extend(["-af", "silenceremove=start_periods=1:start_threshold=-38dB"])
    if max_sec:
        cmd.extend(["-t", str(max_sec)])
    cmd.extend(["-ar", "44100", "-ac", "2", out_wav])
    subprocess.run(cmd, check=True)


def prepare_studio_audio():
    sfx_sources = {
        "sfx_boom.wav": ("https://assets.mixkit.co/active_storage/sfx/2908/2908-preview.mp3", 2.0, True),
        "sfx_whoosh.wav": ("https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.8, True),
        "sfx_ding.wav": ("https://assets.mixkit.co/active_storage/sfx/586/586-preview.mp3", 1.2, True),
    }
    for fname, (url, max_s, trim_s) in sfx_sources.items():
        try:
            download_audio_to_wav(url, fname, max_sec=max_s, trim_silence=trim_s)
            print(f"스튜디오 효과음 다운로드 완료: {fname}")
        except Exception as e:
            print(f"{fname} 다운로드 실패({e}), 백업 효과음 생성")
            sr = 44100
            if fname == "sfx_whoosh.wav":
                arr = [random.uniform(-1, 1) * (math.sin(math.pi * i / int(sr * 0.35)) ** 1.4) for i in range(int(sr * 0.35))]
                write_wav("tmp_w.wav", arr, sr)
                subprocess.run(["ffmpeg", "-y", "-i", "tmp_w.wav", "-af", "highpass=f=400,lowpass=f=3200", "-ar", "44100", "-ac", "2", fname], check=True)
            else:
                arr = [math.sin(2 * math.pi * 880 * (i / sr)) * math.exp(-(i / sr) * 8) * 0.7 for i in range(int(sr * 0.4))]
                write_wav(fname, arr, sr)

    if os.path.exists("bgm.mp3"):
        subprocess.run(["ffmpeg", "-y", "-i", "bgm.mp3", "-ar", "44100", "-ac", "2", "bgm_ready.wav"], check=True)
        return "bgm_ready.wav"

    bgm_urls = [
        "https://assets.mixkit.co/music/132/132.mp3",
        "https://assets.mixkit.co/music/32/32.mp3",
        "https://assets.mixkit.co/music/736/736.mp3",
        "https://files.freemusicarchive.org/storage-freemusicarchive-org/tracks/0BJeQ5LxFZFAwUdexbeR3sVentOpAZSevoDgzTPc.mp3",
    ]
    random.shuffle(bgm_urls)
    for b_url in bgm_urls:
        try:
            download_audio_to_wav(b_url, "bgm_ready.wav", trim_silence=False)
            print(f"스튜디오 BGM 다운로드 완료: {b_url}")
            return "bgm_ready.wav"
        except Exception as e:
            print(f"BGM 후보 실패({b_url}): {e}")

    print("모든 온라인 BGM 실패 -> 백업 비트 생성")
    sr = 44100
    arr = []
    for i in range(int(sr * 4.0)):
        t = i / sr
        beat_pos = t % 0.5
        tick = math.sin(2 * math.pi * 1200 * beat_pos) * math.exp(-beat_pos * 45) * 0.35
        bass = math.sin(2 * math.pi * 110 * t) * math.exp(-beat_pos * 6) * 0.45
        arr.append(tick + bass)
    write_wav("bgm_ready.wav", arr, sr)
    return "bgm_ready.wav"


def format_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def split_caption_chunks(text, max_chars=8):
    words = text.split()
    chunks, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            chunks.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def apply_yellow_highlight(chunk_text, highlight_word):
    clean = chunk_text.replace("{", "").replace("}", "")
    hw = (highlight_word or "").replace("{", "").replace("}", "").strip()
    if not hw:
        return clean
    if hw in clean:
        return clean.replace(hw, f"{{\\c&H00E6FF&}}{hw}{{\\c&HFFFFFF&}}")
    for part in hw.split():
        if len(part) >= 2 and part in clean:
            return clean.replace(part, f"{{\\c&H00E6FF&}}{part}{{\\c&HFFFFFF&}}")
    return clean


def create_ass_subtitles(hook1, hook2, scene_data, total_dur, ass_path="subs.ass"):
    clean1 = hook1.replace("{", "").replace("}", "").strip()
    clean2 = hook2.replace("{", "").replace("}", "").strip()

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopTitle,Noto Sans CJK KR,78,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,8,3,8,60,60,88,1
Style: MainSub,Noto Sans CJK KR,94,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,10,4,2,60,60,460,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    top_text = f"{{\\c&HFFFFFF&}}{clean1}\\N{{\\c&H00E6FF&}}{clean2}"
    lines.append(f"Dialogue: 1,0:00:00.00,{format_ass_time(total_dur)},TopTitle,,0,0,0,,{top_text}\n")

    cur_t = 0.0
    for text, hw, dur in scene_data:
        chunks = split_caption_chunks(text, max_chars=8)
        speak_dur = max(0.3, dur - 0.08)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        t_ptr = cur_t
        any_highlighted = False
        chunk_entries = []
        for idx_c, (c, w) in enumerate(zip(chunks, weights)):
            c_dur = speak_dur * (w / total_w)
            t_end = t_ptr + c_dur
            hl = apply_yellow_highlight(c, hw)
            if "&H00E6FF&" in hl:
                any_highlighted = True
            chunk_entries.append((t_ptr, t_end, hl, c))
            t_ptr = t_end

        if not any_highlighted and chunk_entries:
            t_s, t_e, _, orig_c = chunk_entries[-1]
            chunk_entries[-1] = (t_s, t_e, f"{{\\c&H00E6FF&}}{orig_c}{{\\c&HFFFFFF&}}", orig_c)

        for t_s, t_e, styled_c, _ in chunk_entries:
            pop_anim = "{\\fscx115\\fscy115\\t(0,75,\\fscx100\\fscy100)}"
            lines.append(
                f"Dialogue: 0,{format_ass_time(t_s)},{format_ass_time(t_e)},MainSub,,0,0,0,,{pop_anim}{styled_c}\n"
            )
        cur_t += dur

    with open(ass_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def build_final_video(scene_videos, audio_files, scene_starts, bgm_path, ass_path="subs.ass", output_path="final_shorts.mp4"):
    with open("v_concat.txt", "w", encoding="utf-8") as f:
        for sv in scene_videos:
            f.write(f"file '{sv}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "v_concat.txt",
        "-c", "copy", "video_merged.mp4"
    ], check=True)

    a_inputs = []
    for af in audio_files:
        a_inputs.extend(["-i", af])
    n = len(audio_files)
    concat_filter = "".join([f"[{i}:a]" for i in range(n)]) + f"concat=n={n}:v=0:a=1[aout]"
    subprocess.run([
        "ffmpeg", "-y", *a_inputs, "-filter_complex", concat_filter,
        "-map", "[aout]", "-c:a", "libmp3lame", "-q:a", "2", "voice_full.mp3"
    ], check=True)

    vf_final = (
        "drawbox=x=0:y=0:w=1080:h=320:color=black@0.68:t=fill,"
        "drawbox=x=140:y=320:w=800:h=5:color=0xFFE600@0.95:t=fill,"
        f"subtitles={ass_path}"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", "video_merged.mp4",
        "-i", "voice_full.mp3",
        "-stream_loop", "-1", "-i", bgm_path,
        "-i", "sfx_boom.wav",
    ]
    filter_parts = [
        f"[0:v]{vf_final}[vout]",
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.45[voice]",
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.22[bgm]",
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.85[boom]",
    ]
    mix_labels = ["[voice]", "[bgm]", "[boom]"]
    input_idx = 4

    for s_idx, start_sec in enumerate(scene_starts[1:], start=1):
        ms = int(round(start_sec * 1000))
        if s_idx == len(scene_starts) - 1 or s_idx == 2:
            cmd.extend(["-i", "sfx_ding.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.65[sfx{s_idx}]"
            )
        else:
            cmd.extend(["-i", "sfx_whoosh.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.85[sfx{s_idx}]"
            )
        mix_labels.append(f"[sfx{s_idx}]")
        input_idx += 1

    filter_parts.append(
        "".join(mix_labels) + f"amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]"
    )

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p",
        output_path,
    ])
    subprocess.run(cmd, check=True)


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
            "tags": ["Shorts", "쇼츠", "심리학", "미스터리", "지식"],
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
    print("0. 스튜디오 효과음 및 BGM 준비 중...")
    bgm_path = prepare_studio_audio()

    print("1. 제미나이 v4 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])
    print("상단 배너:", plan["hook_line_1"], "/", plan["hook_line_2"])

    used_urls = set()
    fallback_pool = []
    scene_videos = []
    audio_files = []
    scene_data = []
    scene_starts = []
    cur_sec = 0.0

    for idx, sc in enumerate(plan["scenes"]):
        print(f"2-{idx+1}. 장면 제작 중: [{sc['keyword']}] {sc['narration']} (강조: {sc['highlight_word']})")
        m_type, m_path = fetch_media_for_scene(sc["keyword"], idx, used_urls, fallback_pool)
        a_path, dur = asyncio.run(generate_scene_audio(sc["narration"], idx))
        v_path = render_scene_video(m_type, m_path, dur, idx)

        scene_starts.append(cur_sec)
        cur_sec += dur
        scene_videos.append(v_path)
        audio_files.append(a_path)
        scene_data.append((sc["narration"], sc["highlight_word"], dur))

    print(f"3. 대왕 팝업 노란 강조 자막 생성 중 (총 길이 {cur_sec:.1f}초)...")
    create_ass_subtitles(plan["hook_line_1"], plan["hook_line_2"], scene_data, cur_sec)

    print("4. 스튜디오 SFX + BGM + 최종 v4 렌더링 중...")
    build_final_video(scene_videos, audio_files, scene_starts, bgm_path)

    print("5. 유튜브 업로드 중...")
    upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
