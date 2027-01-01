"""V0 | MiniCPM-o 5.5 video Q&A. Run from the project root.

uv run v0/minicpm_api.py           # Preview sampled frames offline.
uv run v0/minicpm_api.py --check   # Test the connection with one second of silence.
uv run v0/minicpm_api.py --send    # Send sampled frames. Charges may apply.

Frame extraction requires FFmpeg and FFprobe. Online requests use
MODELBEST_API_KEY from the environment, then the project's .env file.
If neither provides a key, the script prompts for one without echoing it.
Protocol https://platform.modelbest.ai/console/docs/api/o5_5
"""

import argparse
import base64
from datetime import datetime
import getpass
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from dotenv import dotenv_values

RUNS = Path(__file__).resolve().parent / "runs"
CLIP = RUNS / "C0422_0-8s_silent.mp4"
MODEL = "MiniCPM-o-5.5"
URL = f"wss://api.modelbest.ai/v1/realtime?model={MODEL}&mode="
SYSTEM = ("你是视频观察员。观察时保持安静，收到“片段结束”的外部事件后，"
          "用中文回答其中的问题。只描述可见事实，区分观察和推断。")
QUESTION = ("片段结束时能否看到操作者？如果能，正在做什么，可能处于天花板装配的哪个步骤？"
            "请指出可见依据。看不清或无法判断时请说不确定。请在三句话内回答。")
# Each input unit carries one second of silent 16 kHz mono float32 audio.
SILENCE = base64.b64encode(bytes(16000 * 4)).decode("ascii")
MAX_HOLD = 20  # Repeat the last frame with silence while waiting for an answer.


def get_api_key():
    key = os.getenv("MODELBEST_API_KEY", "").strip()
    if not key:
        values = dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
        key = (values.get("MODELBEST_API_KEY") or "").strip()
    return key or getpass.getpass("面壁 API Key（隐藏输入）：").strip()


def sample(video, end):
    """Select the last frame of each second in [0, end) by presentation time."""
    info = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals",
        f"%+{end + 1}", "-show_entries", "frame=best_effort_timestamp_time",
        "-of", "json", str(video)
    ])
    chosen = {}
    for index, frame in enumerate(json.loads(info)["frames"]):
        t = float(frame["best_effort_timestamp_time"])
        if 0 <= t < end:
            chosen[int(t)] = (index, t)
    if sorted(chosen) != list(range(end)):
        raise ValueError("部分秒段没有画面。请检查视频长度、起始时间和 --end。")

    # Keep the original audio, filename, ELAN annotations and preview local.
    select = "+".join(f"eq(n,{i})" for i, _ in chosen.values())
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(video), "-map", "0:v:0", "-an",
            "-vf", f"select='{select}',scale=1280:720:force_original_aspect_ratio=decrease",
            "-frames:v", str(end), "-fps_mode", "vfr", "-q:v", "2",
            "-map_metadata", "-1", str(Path(tmp) / "%03d.jpg")
        ], check=True)
        frames = [p.read_bytes() for p in sorted(Path(tmp).glob("*.jpg"))]
        if len(frames) != end:
            raise ValueError("解码帧数与预计数量不符，已停止。")
        preview = RUNS / f"{video.stem}_preview.jpg"
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-i", str(Path(tmp) / "%03d.jpg"),
            "-vf", f"scale=400:-2,tile=2x{(end + 1)//2}:padding=3:margin=3",
            "-frames:v", "1", "-q:v", "2", str(preview)
        ], check=True)
    print("预览图（按行从左到右）", preview)
    return [t for _, t in chosen.values()], [base64.b64encode(f).decode() for f in frames]


def session(ws, frames, log):
    """Test the connection with silence or send one video frame per input unit."""
    def send(message):
        ws.send(json.dumps(message, ensure_ascii=False))

    deadline = time.monotonic() + 90

    def receive():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("会话超过 90 秒，已停止。")
        event = json.loads(ws.recv(timeout=min(30, remaining)))
        if event["type"] in ("error", "session.closed"):
            error = event.get("error") or {}
            code = error.get("code") if isinstance(error, dict) else None
            raise RuntimeError(code or event.get("code") or event.get("reason") or "服务端终止会话")
        return event

    config = {"fc_duplex": True, "generate_audio": not frames,
              "system": {"segments": [{"kind": "text", "text": SYSTEM if frames else "你是一个语音助手。"}]}}
    if frames:
        config["max_slice_nums"] = 4
    send({"type": "session.init", "payload": config})
    while receive()["type"] != "session.created":
        pass
    print("会话已建立。")

    # Ask after the last frame. Track the event receipt separately from the answer.
    for i in range(len(frames) + MAX_HOLD if frames else 1):
        if frames and i == len(frames):
            send({"type": "input.standalone_event", "event_id": "clip_end",
                  "content": "片段结束。" + log["question"]})
        unit = {"input_id": f"unit_{i:06d}", "audio_base64": SILENCE}
        if frames:
            unit["video_frames"] = [frames[min(i, len(frames) - 1)]]
        send({"type": "input.append", "input": unit})
        log["units_sent"] = i + 1
        while True:
            event = receive()
            kind = event["type"]
            if kind == "response.unit.started":
                for item in event.get("standalone_events") or []:
                    if item.get("event_id") == "clip_end":
                        log["question_received"] = True
            if kind == "response.spoken.delta" and frames:
                field = "answer" if log["question_received"] else "before_question"
                log[field] += "".join(s.get("text", "") for s in event.get("steps", [])
                                      if s.get("kind") == "text")
            if kind == "response.spoken.end" and event.get("reason") == "turn_eos":
                if log["question_received"]:
                    log["answer"] = event.get("full_text") or log["answer"]
                    if log["answer"].strip():
                        return "answered"
            if kind == "response.unit.committed":
                break
    if not frames:
        return "connection_ok"
    return "incomplete" if log["answer"] else "no_answer"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="仅向面壁发送一秒静音")
    mode.add_argument("--send", action="store_true", help="向面壁发送抽样画面和静音")
    parser.add_argument("--video", type=Path, default=CLIP)
    parser.add_argument("--end", type=int, choices=range(1, 31), default=8, metavar="秒")
    parser.add_argument("--question", default=QUESTION)
    args = parser.parse_args()
    frames = []
    log = {"model": MODEL, "status": "started", "answer": "", "before_question": "",
           "question_received": False, "units_sent": 0}
    if not args.check:
        RUNS.mkdir(exist_ok=True)
        times, frames = sample(args.video, args.end)
        print("输入视频中的采样秒数", times)
        if not args.send:
            print("离线预览完成，未联网。")
            return
        log.update(video=args.video.name, start_s=0, end_exclusive_s=args.end,
                   frame_times_s=times, system=SYSTEM, question=args.question,
                   max_slice_nums=4, audio="synthetic silence", elan=None, difference=None)
        if args.video.resolve() == CLIP.resolve():
            # Map the 24 fps preview timestamps back to the 24000/1001 fps source.
            log.update(source="C0422.MP4", source_frame_times_s=[
                round(round(t * 24) * 1001 / 24000, 6) for t in times])
        print("提问", args.question)
        print(f"将向 api.modelbest.ai 发送 {len(frames)} 帧和静音，等待时重复末帧，可能计费。")
        if input("确认素材允许外发后，输入 SEND 继续：").strip() != "SEND":
            return

    from websockets.sync.client import connect
    key = get_api_key()
    if not key:
        raise ValueError("未输入 API Key。")
    try:
        with connect(URL + ("omni" if frames else "audio"),
                     additional_headers={"Authorization": "Bearer " + key},
                     open_timeout=20, close_timeout=3) as ws:
            try:
                log["status"] = session(ws, frames, log)
            finally:
                try:
                    ws.send(json.dumps({"type": "session.close"}))
                except Exception:
                    pass  # The server may have already closed the connection.
    except Exception as exc:
        log["status"] = "failed"
        log["error"] = type(exc).__name__
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if status == 401:
            print("HTTP 401 鉴权失败，请确认 MODELBEST_API_KEY 来自 platform.modelbest.ai 且已启用。")
            if request_id := response.headers.get("X-Request-Id"):
                print("面壁请求号", request_id)
        else:
            print("调用失败", log["error"], status or "", str(exc) if isinstance(exc, RuntimeError) else "")
    finally:
        if frames:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            path = RUNS / f"trial_{stamp}.json"
            path.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
            print("本地记录", path)
    print("状态", log["status"])
    if log["answer"]:
        print("模型输出", log["answer"])
    if log["status"] not in ("connection_ok", "answered"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
