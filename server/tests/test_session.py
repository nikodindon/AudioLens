from __future__ import annotations

import numpy as np
import pytest
from app.config import Config
from app.session import AudioError, Session
from app.stt import ModelSpec, Segment, Transcription


class FakeEngine:
    def __init__(self, spec: ModelSpec, text: str = " hello") -> None:
        self.spec = spec
        self.text = text
        self.calls: list[dict] = []

    async def ensure_model(self, requested_model: str | None = None) -> ModelSpec:
        return self.spec

    async def transcribe(self, audio, **kwargs) -> Transcription:
        self.calls.append({"samples": audio.size, **kwargs})
        return Transcription(
            segments=[Segment(start_s=0.0, end_s=audio.size / 16000, text=self.text)],
            language="ja",
            language_probability=0.97,
            duration_s=audio.size / 16000,
            inference_s=0.1,
            spec=self.spec,
        )

    async def load_model(self, *args, **kwargs):
        return self.spec


def make_spec() -> ModelSpec:
    return ModelSpec(model="small", device="cpu", compute_type="int8")


async def _force_vad(session: Session, monkeypatch) -> None:
    async def fake_vad(audio):
        return np.ones(max(1, audio.size // 512), dtype=np.float32)

    async def fake_ensure():
        return None

    monkeypatch.setattr(session, "_vad_probs", fake_vad)
    monkeypatch.setattr(session, "_ensure_vad", fake_ensure)


async def test_finalize_on_stop(config: Config, monkeypatch) -> None:
    engine = FakeEngine(make_spec())
    session = Session(config, engine)  # type: ignore[arg-type]
    await _force_vad(session, monkeypatch)
    session.accept_audio(np.zeros(16000, dtype=np.float32).astype("<i2").tobytes())

    finals = await session.finalize()
    assert len(finals) == 1
    assert finals[0].src_lang == "ja"


async def test_clip_buffers_past_segment_limit_until_stop(config: Config, monkeypatch) -> None:
    engine = FakeEngine(make_spec())
    session = Session(config, engine)  # type: ignore[arg-type]
    session.set_live_config(mode="clip", partials=True)
    await _force_vad(session, monkeypatch)
    audio = np.zeros(int((config.vad.max_segment_s + 1) * 16000), dtype="<i2")
    session.accept_audio(audio.tobytes())

    assert await session.process() == []
    assert engine.calls == []
    result = await session.finalize()
    assert [item.type for item in result] == ["final", "done"]
    assert len(engine.calls) == 1
    assert await session.finalize() == []


async def test_finalize_without_audio_is_noop(config: Config, monkeypatch) -> None:
    engine = FakeEngine(make_spec())
    session = Session(config, engine)  # type: ignore[arg-type]
    await _force_vad(session, monkeypatch)
    assert await session.finalize() == []
    assert await session.finalize() == []


async def test_target_equal_source_translates_passthrough(config: Config, monkeypatch) -> None:
    engine = FakeEngine(make_spec())
    session = Session(config, engine)  # type: ignore[arg-type]
    await _force_vad(session, monkeypatch)
    session.set_live_config(target_lang="ja", translate=True)
    session.accept_audio(np.zeros(16000, dtype=np.float32).astype("<i2").tobytes())
    finals = await session.finalize()
    assert finals[0].text_tgt == finals[0].text_src


async def test_finalize_is_idempotent(config: Config, monkeypatch) -> None:
    engine = FakeEngine(make_spec())
    session = Session(config, engine)  # type: ignore[arg-type]
    await _force_vad(session, monkeypatch)
    session.accept_audio(np.zeros(16000, dtype=np.float32).astype("<i2").tobytes())
    first = await session.finalize()
    second = await session.finalize()
    assert len(first) == 1
    assert second == []


def test_odd_frame_length_is_rejected(config: Config) -> None:
    session = Session(config, FakeEngine(make_spec()))  # type: ignore[arg-type]
    with pytest.raises(AudioError, match="even byte length") as excinfo:
        session.accept_audio(b"\x00")
    assert excinfo.value.code == "bad_audio_frame"


def test_audio_limit_is_enforced(config_factory) -> None:
    config = config_factory(server={"max_audio_seconds": 10})
    session = Session(config, FakeEngine(make_spec()))  # type: ignore[arg-type]
    with pytest.raises(AudioError) as excinfo:
        session.accept_audio(np.zeros(16000 * 10 + 1, dtype="<i2").tobytes())
    assert excinfo.value.code == "audio_too_long"


def test_audio_after_finalize_is_rejected(config: Config) -> None:
    session = Session(config, FakeEngine(make_spec()))  # type: ignore[arg-type]
    session._finalized = True
    with pytest.raises(AudioError) as excinfo:
        session.accept_audio(b"\x00\x00")
    assert excinfo.value.code == "session_closed"


async def test_model_selected_for_partial_and_final(config, monkeypatch):
    engine = FakeEngine(ModelSpec("tiny", "cpu", "int8"))
    session = Session(config, engine, requested_model="tiny")
    await _force_vad(session, monkeypatch)
    session.accept_audio(np.zeros(16000, dtype="<i2").tobytes())
    await session.process()
    final = (await session.finalize())[0]
    assert len(engine.calls) == 2
    assert all(call["requested_model"] == "tiny" for call in engine.calls)
    assert (final.whisper_model, final.whisper_device, final.whisper_compute_type) == (
        "tiny",
        "cpu",
        "int8",
    )


async def test_trimmed_silence_does_not_shift_next_segment(config, monkeypatch):
    engine = FakeEngine(make_spec())
    session = Session(config, engine)

    async def vad(audio):
        # The last half of the first second is silent.
        flags = np.zeros(audio.size // 512, dtype=np.float32)
        flags[:15] = 1
        return flags

    monkeypatch.setattr(session, "_vad_probs", vad)
    session.set_live_config(partials=False)
    session.accept_audio(np.zeros(16000, dtype="<i2").tobytes())
    first = (await session.process())[0]
    assert first.start_ms == 0
    assert first.end_ms == 480
    for size in (333, 777, 14890):
        session.accept_audio(np.zeros(size, dtype="<i2").tobytes())
    second = (await session.finalize())[0]
    assert second.start_ms == 1000
    assert second.end_ms == 2000
    assert session.audio_seconds == 2


def test_total_limit_counts_trimmed_silence(config_factory):
    config = config_factory(server={"max_audio_seconds": 10})
    session = Session(config, FakeEngine(make_spec()))
    session.accept_audio(np.zeros(16000 * 6, dtype="<i2").tobytes())
    session._reset_current()
    with pytest.raises(AudioError):
        session.accept_audio(np.zeros(16000 * 5, dtype="<i2").tobytes())


async def test_forced_segment_and_new_session_have_independent_timelines(
    config_factory, monkeypatch
):
    config = config_factory(vad={"max_segment_s": 1.0, "min_speech_ms": 100})
    first = Session(config, FakeEngine(make_spec()))
    await _force_vad(first, monkeypatch)
    first.set_live_config(partials=False)
    for size in (1001, 4099, 10900):
        first.accept_audio(np.zeros(size, dtype="<i2").tobytes())
    final = (await first.process())[0]
    assert (final.start_ms, final.end_ms) == (0, 1000)
    first.accept_audio(np.zeros(8000, dtype="<i2").tobytes())
    final = (await first.finalize())[0]
    assert (final.start_ms, final.end_ms) == (1000, 1500)
    reconnected = Session(config, FakeEngine(make_spec()))
    reconnected.accept_audio(np.zeros(8000, dtype="<i2").tobytes())
    final = (await reconnected.finalize())[0]
    assert (final.start_ms, final.end_ms) == (0, 500)
