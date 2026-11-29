#!/usr/bin/env python3
"""Replay PCM WAV in real time against an explicitly selected isolated server.

AUDIO_LENS_BENCH_TOKEN supplies the token; never put credentials in the URL.
The target server's configuration must be provisioned independently.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import time
import wave
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from websockets.exceptions import ConnectionClosed

from tools.benchmark_real_ws import HEADER_ARGUMENT, connect, environment_info


def percentiles(values: list[float]) -> dict[str, Any]:
    values = sorted(values)
    if not values:
        return {
            "count": 0,
            "p50": None,
            "p95": None,
            "p99": None,
            "max": None,
            "high_percentiles_robust": False,
        }
    return {
        "count": len(values),
        "p50": statistics.median(values),
        "p95": values[math.ceil(len(values) * 0.95) - 1],
        "p99": values[math.ceil(len(values) * 0.99) - 1],
        "max": values[-1],
        "high_percentiles_robust": len(values) >= 100,
    }


def validate_url(url: str, allow_remote: bool, allow_default_port: bool) -> None:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("ws", "wss")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("URL must be ws(s), without credentials, query or fragment")
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1") and not allow_remote:
        raise ValueError("remote target requires --allow-remote")
    if parsed.port == 8765 and not allow_default_port:
        raise ValueError("port 8765 requires --allow-default-port")
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1") and parsed.scheme != "wss":
        raise ValueError("remote target must use wss")


def load_wav(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (
            1,
            2,
            16000,
            "NONE",
        ):
            raise ValueError("expected uncompressed mono PCM16 16000 Hz WAV")
        return wav.readframes(wav.getnframes())


async def run_once(
    url: str, audio: bytes, settings: dict[str, Any], token: str, timeout_s: float
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "audio_ms": len(audio) / 32,
        "bytes_sent": 0,
        "finals": [],
        "partial_arrivals_ms": [],
        "errors": [],
        "write_buffer_peak_bytes": 0,
        "max_send_lateness_ms": 0.0,
        "timeout": False,
        "done_count": 0,
    }
    start_message = {
        "type": "start",
        "whisper_model": settings["model"],
        "source_lang": settings["source"],
        "target_lang": settings["target"],
        "translate": settings["translate"],
        "partials": settings["partials"],
        "mode": settings["mode"],
    }
    options: dict[str, Any] = {HEADER_ARGUMENT: {"Authorization": f"Bearer {token}"}}
    async with connect(
        url,
        **options,
        open_timeout=timeout_s,
        close_timeout=3,
    ) as ws:
        await ws.send(json.dumps(start_message))
        ready = json.loads(await asyncio.wait_for(ws.recv(), timeout_s))
        if ready.get("type") != "ready":
            raise RuntimeError("server did not return ready")
        # Only fixed protocol fields; never copy arbitrary server payloads.
        result["ready"] = {
            k: ready.get(k)
            for k in (
                "session_id",
                "server_version",
                "protocol",
                "whisper_model",
                "whisper_model_accepted",
                "whisper_device",
                "whisper_compute_type",
                "translation_engine",
            )
        }
        started = time.monotonic()
        stop_time: float | None = None

        async def receive() -> None:
            try:
                async for message in ws:
                    item = json.loads(message)
                    now = time.monotonic()
                    elapsed = (now - started) * 1000
                    if item.get("type") == "partial":
                        result["partial_arrivals_ms"].append(round(elapsed, 3))
                    elif item.get("type") == "final":
                        end = item.get("end_ms")
                        result["finals"].append(
                            {
                                "segment_id": item.get("segment_id"),
                                "whisper_model": item.get("whisper_model"),
                                "whisper_device": item.get("whisper_device"),
                                "whisper_compute_type": item.get("whisper_compute_type"),
                                "start_ms": item.get("start_ms"),
                                "end_ms": end,
                                "arrival_ms": round(elapsed, 3),
                                "estimated_media_lag_ms": round(elapsed - end, 3)
                                if isinstance(end, (int, float))
                                else None,
                                "after_stop_ms": round((now - stop_time) * 1000, 3)
                                if stop_time is not None
                                else None,
                            }
                        )
                    elif item.get("type") == "error":
                        # The server's free-form error may contain private data.
                        result["errors"].append("server_error")
                    elif item.get("type") == "done":
                        result["done_count"] += 1
            except ConnectionClosed:
                result["errors"].append("connection_closed_abnormally")

        receiver = asyncio.create_task(receive())
        try:
            frame_bytes = settings["frame_ms"] * 32
            for offset in range(0, len(audio), frame_bytes):
                deadline = started + offset / 32000
                await asyncio.sleep(max(0, deadline - time.monotonic()))
                result["max_send_lateness_ms"] = max(
                    result["max_send_lateness_ms"], (time.monotonic() - deadline) * 1000
                )
                frame = audio[offset : offset + frame_bytes]
                await asyncio.wait_for(ws.send(frame), timeout_s)
                result["bytes_sent"] += len(frame)
                result["write_buffer_peak_bytes"] = max(
                    result["write_buffer_peak_bytes"], ws.transport.get_write_buffer_size()
                )
            await asyncio.sleep(max(0, started + len(audio) / 32000 - time.monotonic()))
            stop_time = time.monotonic()
            await ws.send('{"type":"stop"}')
            await asyncio.wait_for(receiver, timeout_s)
            result["stop_to_close_ms"] = round((time.monotonic() - stop_time) * 1000, 3)
            result["wall_rtf"] = (
                (time.monotonic() - started) / (len(audio) / 32000) if audio else None
            )
        except TimeoutError:
            result["timeout"] = True
        except ConnectionClosed:
            result["errors"].append("connection_closed_during_send")
        finally:
            if not receiver.done():
                receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)
    ids = [x["segment_id"] for x in result["finals"] if isinstance(x["segment_id"], int)]
    result["duplicate_ids"] = len(ids) - len(set(ids))
    result["out_of_order_ids"] = ids != sorted(ids)
    result["missing_ids"] = [i for i in range(max(ids) + 1) if i not in ids] if ids else []
    result["all_bytes_accepted_locally"] = result["bytes_sent"] == len(audio)
    result["invalid_timestamps"] = sum(
        not isinstance(f["start_ms"], (int, float))
        or not isinstance(f["end_ms"], (int, float))
        or f["start_ms"] > f["end_ms"]
        for f in result["finals"]
    )
    return result


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--url", required=True, help="isolated WebSocket endpoint; never include credentials"
    )
    p.add_argument("--wav", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--warmup-runs", type=int, default=0)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--frame-ms", type=int, choices=(20, 50, 100), default=100)
    p.add_argument("--model", default=None)
    p.add_argument("--source", default="auto")
    p.add_argument("--target", default="fr")
    p.add_argument("--translate", action="store_true")
    p.add_argument("--partials", action="store_true")
    p.add_argument("--mode", choices=("live", "clip"), default="live")
    p.add_argument("--profile-label", default="unspecified")
    p.add_argument("--allow-remote", action="store_true")
    p.add_argument("--allow-default-port", action="store_true")
    return p


async def benchmark(args: argparse.Namespace) -> dict[str, Any]:
    validate_url(args.url, args.allow_remote, args.allow_default_port)
    if args.runs < 1 or args.warmup_runs < 0 or args.timeout <= 0:
        raise ValueError("runs and timeout must be positive")
    token = os.environ.get("AUDIO_LENS_BENCH_TOKEN")
    if not token:
        raise ValueError("AUDIO_LENS_BENCH_TOKEN must be set")
    audio = load_wav(args.wav)
    if not audio:
        raise ValueError("WAV must not be empty")
    settings = {
        key: getattr(args, key)
        for key in (
            "model",
            "source",
            "target",
            "translate",
            "partials",
            "mode",
            "frame_ms",
            "profile_label",
        )
    }
    runs = []
    for index in range(args.warmup_runs + args.runs):
        item = await run_once(args.url, audio, settings, token, args.timeout)
        item["warmup"] = index < args.warmup_runs
        runs.append(item)
    measured = [r for r in runs if not r["warmup"]]
    report = {
        "schema": 1,
        "environment": environment_info(),
        "settings_requested": settings,
        "runs": runs,
        "summary": {
            "stop_to_close_ms": percentiles(
                [r["stop_to_close_ms"] for r in measured if "stop_to_close_ms" in r]
            ),
            "estimated_media_lag_ms": percentiles(
                [
                    f["estimated_media_lag_ms"]
                    for r in measured
                    for f in r["finals"]
                    if f["estimated_media_lag_ms"] is not None
                ]
            ),
            "max_send_lateness_ms": percentiles([r["max_send_lateness_ms"] for r in measured]),
            "timeouts": sum(r["timeout"] for r in measured),
            "server_errors": sum(len(r["errors"]) for r in measured),
        },
        "limitations": [
            "Segment media timestamps can omit trimmed silence; media lag is only an estimate.",
            "Local send acceptance does not prove server receipt; no audio acknowledgement exists.",
            "Per-final metadata identifies inference; older servers do not provide it.",
            "Warmup is session warmup, not a controlled cold model restart.",
        ],
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        report = asyncio.run(benchmark(args))
    except (ValueError, OSError, TimeoutError, RuntimeError) as exc:
        # Avoid printing exception text, URL, credentials or potentially private server payloads.
        parser.exit(1, f"benchmark failed: {type(exc).__name__}\n")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
