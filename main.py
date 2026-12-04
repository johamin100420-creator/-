import asyncio
import base64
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
    image_prompt: str
    fallback_keyword: str


class ShortsPlanV5(BaseModel):
    title: str
    description: str
    hook_line_1: str
    hook_line_2: str
    visual_style: str
    scenes: list[Scene]


def generate_script():
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
    themes = [
        "전 세계를 경악시킨 소름 돋는 실제 미제 사건 또는 생존 실화",
        "주인을 살리거나 기이한 경고를 보낸 고양이의 실제 미스터리 사건",
        "의사와 과학자들도 아직 설명 못 한 인체와 뇌의 소름 돋는 비밀",
        "FBI 프로파일러가 심문실에서 범인을 무너뜨린 충격적인 심리 실화",
        "평범한 집 안에서 발견된 소름 돋는 비밀 공간과 반전 실화",
        "역사상 가장 치밀하고 잔혹했던 천재적 복수극 실화",
    ]
    chosen_theme = random.choice(themes)

    prompt = f"""
    너는 올리는 쇼츠마다 300만 뷰를 찍는 대한민국 1티어 미스터리·실화 쇼츠 PD야.
    오늘의 주제 분야: "{chosen_theme}"

    [절대 금지]
    - '부탁을 해봐라', '왼쪽 눈을 봐라', '잘 때 떨어지는 느낌' 같은 인터넷에 100번 도배된 뻔한 심리 팁/상식 절대 금지!
    - 뜬구름 잡는 추상적인 교훈 금지!

    [필수 규칙]
    1. 한 편의 기승전결이 완벽한 '충격 스토리'를 7~8개 장면(총 28~34초)으로 짜줘.
       - 1~2번 scene(훅): 1.5초 안에 무조건 멈추게 만드는 구체적 사건/숫자/금기 질문.
       - 3~5번 scene(고조): 구체적인 현장 디테일로 긴장감을 끝까지 끌어올려.
       - 6~8번 scene(소름 반전): 뒤통수 치는 진짜 이유나 소름 돋는 결말로 끝내.
    2. hook_line_1, hook_line_2: 상단 고정 제목 2줄. 각각 공백 포함 6~10자 이내. (시청자가 제목 보고 멈출 만큼 강렬하게!)
    3. visual_style: 모든 장면에 공통으로 붙일 영어 영화 화풍 1문장.
       (예: "cinematic dark thriller photography, 35mm film grain, moody teal and amber lighting, ultra detailed, realistic")
    4. 각 scene 작성 규칙:
       - narration: 성우가 읽었을 때 2.5~3.5초 길이(한국어 공백 포함 15~25자)의 몰입감 넘치는 구어체 1문장. (이모지, 괄호, 별표 금지)
       - highlight_word: narration 안에 실제로 똑같이 들어있는 가장 자극적인 핵심 단어 1개.
       - image_prompt: AI 이미지 생성기용 영어 묘사 15~25단어. (피사체, 표정, 조명, 카메라 앵글 구체적으로! 글자/텍스트는 그리지 말라고 "no text, no watermark" 포함)
       - fallback_keyword: 비상용 Pixabay 영어 검색어 2단어 (실사 배경용).
    5. title: 클릭 폭발 한국어 제목 (#Shorts 포함 45자 이내).
    6. description: 짧은 요약 + 해시태그 (#쇼츠 #미스터리 #실화 #소름 #Shorts).
    """

    res = client.interactions.create(
        model="gemini-3.8-flash",
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ShortsPlanV5.model_json_schema(),
        },
    )
    return json.loads(res.output_text)


def download_fonts():
    urls = {
        "BlackHanSans-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/blackhansans/BlackHanSans-Regular.ttf",
        "DoHyeon-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/dohyeon/DoHyeon-Regular.ttf",
    }
    loaded_names = {}
    for fname, url in urls.items():
        if not os.path.exists(fname):
            try:
                r = requests.get(url, timeout=25)
                if r.ok and len(r.content) > 50000:
                    with open(fname, "wb") as f:
                        f.write(r.content)
            except Exception as e:
                print(f"폰트 다운 실패({fname}): {e}")
        if os.path.exists(fname):
            try:
                fam = subprocess.check_output(
                    ["fc-query", "--format=%{family[0]}", fname], text=True
                ).strip()
                if fam:
                    loaded_names[fname] = fam
                    print(f"고급 폰트 장착 완료: {fname} -> {fam}")
            except Exception:
                pass
    return loaded_names


def generate_cloudflare_image(prompt, idx):
    acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not acc_id or not token:
        return None

    headers = {"Authorization": f"Bearer {token}"}
    out_path = f"media_{idx}.png"

    # 1순위: FLUX.2 Klein 4B (네이티브 9:16 세로 생성, 하루 ~96장 무료)
    try:
        url1 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-2-klein-4b"
        files = {
            "prompt": (None, prompt),
            "width": (None, "576"),
            "height": (None, "1024"),
            "steps": (None, "4"),
        }
        r = requests.post(url1, headers=headers, files=files, timeout=90)
        if r.ok:
            ctype = r.headers.get("content-type", "")
            if "image/" in ctype:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return "image", out_path
            data = r.json()
            b64 = data.get("result", {}).get("image")
            if b64:
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(b64))
                return "image", out_path
        else:
            print(f"FLUX.2 에러({r.status_code}): {r.text[:200]}")
    except Exception as e:
        print(f"FLUX.2 예외: {e}")

    # 2순위: FLUX.1 Schnell (하루 ~170장 무료)
    try:
        url2 = f"https://api.cloudflare.com/client/v4/accounts/{acc_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        r2 = requests.post(url2, headers=headers, json={"prompt": prompt, "steps": 6}, timeout=90)
        if r2.ok:
            ctype = r2.headers.get("content-type", "")
            if "image/" in ctype:
                with open(out_path, "wb") as f:
                    f.write(r2.content)
                return "image", out_path
            b64 = r2.json().get("result", {}).get("image")
            if b64:
                with open(out_path, "wb") as f:
                    f.write(base64.b64decode(b64))
                return "image", out_path
        else:
            print(f"FLUX.1 에러({r2.status_code}): {r2.text[:200]}")
    except Exception as e:
        print(f"FLUX.1 예외: {e}")

    return None


def safe_get(url, params=None, headers=None, timeout=30, stream=False):
    for _ in range(2):
        r = requests.get(url, params=params, headers=headers, timeout=timeout, stream=stream)
        if r.status_code == 429:
            time.sleep(4)
            continue
        return r
    return r


def fetch_scene_visual(scene, visual_style, idx, used_urls, fallback_pool):
    full_prompt = f"{visual_style}, {scene['image_prompt']}, vertical 9:16 portrait composition, no text, no words, no watermark"
    cf_res = generate_cloudflare_image(full_prompt, idx)
    if cf_res:
        fallback_pool.append(cf_res)
        return cf_res

    # Cloudflare 키가 없거나 일시 오류 시 Pixabay 백업
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if api_key:
        headers = {"User-Agent": "Mozilla/5.0"}
        for q in [scene["fallback_keyword"], "dark thriller night"]:
            time.sleep(1.2)
            r = safe_get(
                "https://pixabay.com/api/",
                params={"key": api_key, "q": q, "image_type": "photo", "orientation": "vertical", "per_page": 10, "safesearch": "true"},
                headers=headers,
            )
            if r.ok:
                hits = [h["largeImageURL"] for h in r.json().get("hits", []) if h.get("largeImageURL") and h["largeImageURL"] not in used_urls]
                for url in random.sample(hits, len(hits)):
                    try:
                        time.sleep(1.0)
                        with safe_get(url, headers=headers, timeout=60, stream=True) as img_r:
                            img_r.raise_for_status()
                            fname = f"media_{idx}.jpg"
                            with open(fname, "wb") as f:
                                for chunk in img_r.iter_content(8192):
                                    f.write(chunk)
                        used_urls.add(url)
                        fallback_pool.append(("image", fname))
                        return "image", fname
                    except Exception:
                        pass

    if fallback_pool:
        return fallback_pool[idx % len(fallback_pool)]
    raise RuntimeError(f"장면 {idx} 이미지 생성 실패 (Cloudflare 키를 확인하세요)")


def get_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    ).strip()
    return float(out)


async def generate_snappy_audio(narration, idx):
    raw_mp3 = f"audio_{idx}_raw.mp3"
    clean_wav = f"audio_{idx}.wav"
    speech = narration.replace("*", "").strip()

    try:
        comm = edge_tts.Communicate(speech, voice="ko-KR-HyunsuMultilingualNeural", rate="+22%", pitch="+8Hz")
        await comm.save(raw_mp3)
    except Exception:
        comm = edge_tts.Communicate(speech, voice="ko-KR-InJoonNeural", rate="+22%", pitch="+10Hz")
        await comm.save(raw_mp3)

    # 앞뒤 불필요한 AI 정적을 칼같이 컷편집해서 숨 쉴 틈 없는 찰진 호흡으로 변환!
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_mp3,
        "-af", "silenceremove=start_periods=1:start_silence=0.01:start_threshold=-42dB,areverse,silenceremove=start_periods=1:start_silence=0.05:start_threshold=-42dB,areverse,aresample=44100",
        "-ac", "2", clean_wav
    ], check=True)
    return clean_wav, get_duration(clean_wav)


def render_scene_video(media_path, dur, idx):
    out_path = f"scene_{idx}.mp4"
    frames = max(24, int(round(dur * 30)))

    motion_type = idx % 4
    if motion_type == 0:
        zp = f"zoompan=z='1+0.25*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    elif motion_type == 1:
        zp = f"zoompan=z='1.25-0.25*(on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    elif motion_type == 2:
        zp = f"zoompan=z='1.22':x='(iw-iw/zoom)*min(1,on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    else:
        zp = f"zoompan=z='1.22':x='(iw-iw/zoom)*(1-min(1,on/{frames}))':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"

    # 반전/주요 컷(2, 4, 6번)에는 0.07초 번쩍! 화이트 플래시 전환 (검은 깜빡임 방지!)
    flash = ",fade=t=in:st=0:d=0.07:color=white" if idx in (2, 4, 6) else ""
    vf = (
        "scale=2160:3840:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=2160:3840,"
        f"{zp},setsar=1,eq=contrast=1.12:saturation=1.15:brightness=-0.03,vignette=PI/6{flash}"
    )
    subprocess.run([
        "ffmpeg", "-y", "-i", media_path,
        "-vf", vf,
        "-t", f"{dur:.3f}",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        out_path,
    ], check=True)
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
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://mixkit.co/"}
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
        "sfx_whoosh.wav": ("https://assets.mixkit.co/active_storage/sfx/1490/1490-preview.mp3", 0.7, True),
        "sfx_ding.wav": ("https://assets.mixkit.co/active_storage/sfx/586/586-preview.mp3", 1.1, True),
    }
    for fname, (url, max_s, trim_s) in sfx_sources.items():
        try:
            download_audio_to_wav(url, fname, max_sec=max_s, trim_silence=trim_s)
        except Exception:
            sr = 44100
            arr = [math.sin(2 * math.pi * 880 * (i / sr)) * math.exp(-(i / sr) * 8) * 0.7 for i in range(int(sr * 0.35))]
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
            print(f"스튜디오 BGM 적용 완료: {b_url}")
            return "bgm_ready.wav"
        except Exception:
            pass

    sr = 44100
    arr = [
        math.sin(2 * math.pi * 1200 * (i / sr % 0.5)) * math.exp(-(i / sr % 0.5) * 45) * 0.3
        + math.sin(2 * math.pi * 110 * (i / sr)) * math.exp(-(i / sr % 0.5) * 6) * 0.4
        for i in range(int(sr * 4.0))
    ]
    write_wav("bgm_ready.wav", arr, sr)
    return "bgm_ready.wav"


def format_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def split_caption_chunks(text, max_chars=7):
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


def create_ass_subtitles(hook1, hook2, scene_data, total_dur, font_map, ass_path="subs.ass"):
    title_font = font_map.get("BlackHanSans-Regular.ttf", "Noto Sans CJK KR")
    sub_font = font_map.get("BlackHanSans-Regular.ttf", font_map.get("DoHyeon-Regular.ttf", "Noto Sans CJK KR"))

    clean1 = hook1.replace("{", "").replace("}", "").strip()
    clean2 = hook2.replace("{", "").replace("}", "").strip()

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TopTitle,{title_font},84,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,8,4,8,50,50,86,1
Style: MainSub,{sub_font},98,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,0,0,0,0,100,100,1,0,1,10,4,2,55,55,440,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    top_text = f"{{\\c&HFFFFFF&}}{clean1}\\N{{\\c&H00E6FF&}}{clean2}"
    lines.append(f"Dialogue: 1,0:00:00.00,{format_ass_time(total_dur)},TopTitle,,0,0,0,,{top_text}\n")

    cur_t = 0.0
    for text, hw, dur in scene_data:
        chunks = split_caption_chunks(text, max_chars=7)
        weights = [max(1, len(c.replace(" ", ""))) for c in chunks]
        total_w = sum(weights)

        t_ptr = cur_t
        any_highlighted = False
        chunk_entries = []
        for c, w in zip(chunks, weights):
            c_dur = dur * (w / total_w)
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
            pop_anim = "{\\fscx116\\fscy116\\t(0,70,\\fscx100\\fscy100)}"
            lines.append(
                f"Dialogue: 0,{format_ass_time(t_s)},{format_ass_time(t_end)},MainSub,,0,0,0,,{pop_anim}{styled_c}\n"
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
        "-map", "[aout]", "-ar", "44100", "-ac", "2", "voice_full.wav"
    ], check=True)

    vf_final = (
        "drawbox=x=0:y=0:w=1080:h=316:color=black@0.72:t=fill,"
        "drawbox=x=120:y=316:w=840:h=6:color=0xFFE600@0.98:t=fill,"
        f"subtitles=filename={ass_path}:fontsdir=."
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", "video_merged.mp4",
        "-i", "voice_full.wav",
        "-stream_loop", "-1", "-i", bgm_path,
        "-i", "sfx_boom.wav",
    ]
    filter_parts = [
        f"[0:v]{vf_final}[vout]",
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.55[voice]",
        "[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.21[bgm]",
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.90[boom]",
    ]
    mix_labels = ["[voice]", "[bgm]", "[boom]"]
    input_idx = 4

    for s_idx, start_sec in enumerate(scene_starts[1:], start=1):
        ms = int(round(start_sec * 1000))
        if s_idx in (2, 4, 6) or s_idx == len(scene_starts) - 1:
            cmd.extend(["-i", "sfx_ding.wav"])
            filter_parts.append(
                f"[{input_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=0.68[sfx{s_idx}]"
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
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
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
            "tags": ["Shorts", "쇼츠", "미스터리", "실화", "소름"],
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
    print("0. 쇼츠 폰트 및 스튜디오 오디오 세팅 중...")
    font_map = download_fonts()
    bgm_path = prepare_studio_audio()

    print("1. 제미나이 v5 스토리 대본 생성 중...")
    plan = generate_script()
    print("제목:", plan["title"])
    print("화풍:", plan["visual_style"])

    used_urls = set()
    fallback_pool = []
    scene_videos = []
    audio_files = []
    scene_data = []
    scene_starts = []
    cur_sec = 0.0

    for idx, sc in enumerate(plan["scenes"]):
        print(f"2-{idx+1}. 장면 생성: {sc['narration']} (강조: {sc['highlight_word']})")
        _, m_path = fetch_scene_visual(sc, plan["visual_style"], idx, used_urls, fallback_pool)
        a_path, dur = asyncio.run(generate_snappy_audio(sc["narration"], idx))
        v_path = render_scene_video(m_path, dur, idx)

        scene_starts.append(cur_sec)
        cur_sec += dur
        scene_videos.append(v_path)
        audio_files.append(a_path)
        scene_data.append((sc["narration"], sc["highlight_word"], dur))

    print(f"3. 검은고딕 팝업 자막 생성 중 (총 {cur_sec:.1f}초)...")
    create_ass_subtitles(plan["hook_line_1"], plan["hook_line_2"], scene_data, cur_sec, font_map)

    print("4. 시네마틱 v5 렌더링 중...")
    build_final_video(scene_videos, audio_files, scene_starts, bgm_path)

    print("5. 유튜브 업로드 중...")
    upload_to_youtube("final_shorts.mp4", plan["title"], plan["description"])
