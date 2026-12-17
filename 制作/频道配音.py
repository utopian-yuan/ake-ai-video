"""用本机指定的授权音色合成一段纯文本定稿，保存 ElevenLabs 原声和原文时间戳。"""
import argparse
import base64
import json
import http.client
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from 取材边界 import exclude_company


VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
MODEL_ID = os.environ.get("ELEVENLABS_MODEL_ID", "").strip()
SPEED = 1.0
SAMPLE_RATE = 44100


def channel_api_key():
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key or not MODEL_ID:
        raise ValueError("将 ELEVENLABS_API_KEY 和 ELEVENLABS_MODEL_ID 配置到本机环境，或改用本地录音。")
    return key


def synthesize(text, directory, source=None, *, voice_id=VOICE_ID):
    if not (isinstance(voice_id,str) and voice_id.isascii() and voice_id.replace('_','').replace('-','').isalnum()):
        raise ValueError("请指定已授权的 ELEVENLABS_VOICE_ID 或 --voice-id。")
    exclude_company(text, str(directory))
    if not text.strip():
        raise ValueError("口播正文为空。")
    from 稿件 import voice
    voice(text, source, directory, voice_id=voice_id)
    if directory.exists():
        raise FileExistsError(f"目标目录已存在：{directory}")
    key = channel_api_key()
    if not shutil.which("ffprobe"):
        raise FileNotFoundError("请先安装 ffprobe，用于核对音频时长。")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        stage = Path(tmp) / "take"
        stage.mkdir()
        connection = http.client.HTTPSConnection("api.elevenlabs.io", timeout=180)
        try:
            body = {"model_id": MODEL_ID, "voice_settings": {"speed": SPEED}, "language_code": "zh", "text": text}
            connection.request("POST", f"/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128",
                               body=json.dumps(body).encode("utf-8"),
                               headers={"xi-api-key": key, "Content-Type": "application/json"})
            reply = connection.getresponse()
            if reply.status != 200:
                raise RuntimeError(f"ElevenLabs 合成失败，HTTP {reply.status} {reply.reason}")
            result = json.load(reply)
        finally:
            connection.close()
        timing = result["alignment"]
        if "".join(timing["characters"]) != text:
            raise ValueError("原文时间戳与提交的口播稿不一致。")
        audio = stage / "旁白.mp3"
        audio.write_bytes(base64.b64decode(result["audio_base64"], validate=True))
        frame_sizes = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_frames",
             "-show_entries", "frame=nb_samples", "-of", "csv=p=0", str(audio)], text=True)
        duration_ms = round(1000 * sum(map(int, frame_sizes.split())) / SAMPLE_RATE)
        if duration_ms <= 0:
            raise ValueError("返回的文件没有可解码的人声帧。")
        if len({len(timing[k]) for k in ("characters", "character_start_times_seconds", "character_end_times_seconds")}) != 1:
            raise ValueError("原文与起止时间戳数量不一致。")
        characters = []
        for index, (char, start, end) in enumerate(zip(
            timing["characters"], timing["character_start_times_seconds"],
            timing["character_end_times_seconds"]
        )):
            if not 0 <= start <= end or (characters and round(start * 1000) < characters[-1]["start_ms"]):
                raise ValueError(f"第 {index + 1} 个字符的时间戳无效。")
            characters.append({"index": index, "char": char, "start_ms": min(duration_ms, round(start * 1000)),
                               "end_ms": min(duration_ms, round(end * 1000))})
        manifest = {"audio_file": audio.name, "duration_ms": duration_ms, "voice_id": voice_id,
                    "model_id": MODEL_ID, "speed": SPEED, "language_code": "zh", "text": text, "time_unit": "ms",
                    "characters": characters, "alignment": timing, "normalized_alignment": result.get("normalized_alignment")}
        (stage / "逐字符时间戳.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        stage.rename(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", type=Path, help="本段纯文本口播稿")
    parser.add_argument("out", type=Path, help="本段的新输出目录")
    parser.add_argument("--voice-id", default=VOICE_ID, help="已授权音色，默认读取 ELEVENLABS_VOICE_ID")
    args = parser.parse_args()
    exclude_company(str(args.text), str(args.out))
    synthesize(args.text.read_text(encoding="utf-8-sig").strip(), args.out, args.text, voice_id=args.voice_id)
