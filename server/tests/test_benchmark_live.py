import asyncio
import json
import wave
from pathlib import Path

import pytest
from websockets.asyncio.server import serve

from tools.benchmark_live import load_wav, percentiles, run_once, validate_url


def test_percentiles_and_small_samples():
    assert percentiles([])["p99"] is None
    result = percentiles([5, 1, 3, 2, 4])
    assert (result["p50"], result["p95"], result["p99"], result["max"]) == (3, 5, 5, 5)
    assert not result["high_percentiles_robust"]


def test_target_protection():
    validate_url("ws://127.0.0.1:8766/ws", False, False)
    with pytest.raises(ValueError):
        validate_url("ws://127.0.0.1:8765/ws", False, False)
    with pytest.raises(ValueError):
        validate_url("ws://example.com/ws", True, True)
    with pytest.raises(ValueError):
        validate_url("wss://example.com/ws?token=secret", True, True)


def test_wav_format(tmp_path: Path):
    path = tmp_path / "test.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(bytes(3200))
    assert len(load_wav(path)) == 3200


async def test_receives_final_during_send_without_exposing_text():
    async def handler(ws):
        await ws.recv()
        await ws.send(json.dumps({"type": "ready", "session_id": "test", "whisper_model": "tiny"}))
        await ws.recv()
        await ws.send(
            json.dumps(
                {
                    "type": "final",
                    "segment_id": 0,
                    "start_ms": 0,
                    "end_ms": 50,
                    "text_src": "secret conversation",
                }
            )
        )
        async for message in ws:
            if isinstance(message, str):
                break
        await ws.close()

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        settings = {
            "model": "tiny",
            "source": "ja",
            "target": "fr",
            "translate": False,
            "partials": False,
            "mode": "live",
            "frame_ms": 100,
        }
        result = await asyncio.wait_for(
            run_once(f"ws://127.0.0.1:{port}/ws", bytes(9600), settings, "token", 3), 5
        )
    assert result["finals"][0]["arrival_ms"] < result["audio_ms"]
    assert result["all_bytes_accepted_locally"]
    assert "secret conversation" not in json.dumps(result)
