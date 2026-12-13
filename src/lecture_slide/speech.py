"""Local speech recognition for transcript timing."""

from pathlib import Path
import sys

import av
import numpy as np


SAMPLE_RATE = 16000


def _audio(video, end, cancel_check=None):
    with av.open(str(video)) as container:
        if not container.streams.audio or not container.streams.video:
            raise ValueError("The lecture MP4 must contain both an audio and a video stream.")
        sound, picture = container.streams.audio[0], container.streams.video[0]
        video_start = float((picture.start_time or 0) * picture.time_base)
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        parts = []
        offset = None
        sample_count = 0
        for frame in container.decode(sound):
            if cancel_check:
                cancel_check()
            for sample in resampler.resample(frame):
                if sample.time is None:
                    raise ValueError("The audio stream contains frames without usable timestamps.")
                seconds = sample.time - video_start
                if offset is None:
                    offset = seconds
                if end is not None and seconds >= end:
                    return _combine(parts), offset
                start = round((seconds - offset) * SAMPLE_RATE)
                gap = start - sample_count
                if gap > 0:
                    parts.append(np.zeros(gap, dtype=np.int16))
                    sample_count += gap
                data = sample.to_ndarray().ravel()[max(0, -gap):]
                if end is not None:
                    data = data[:max(0, round((end - offset) * SAMPLE_RATE) - sample_count)]
                parts.append(data)
                sample_count += data.size
    return _combine(parts), offset or 0.0


def _combine(parts):
    if not parts:
        return np.empty(0, dtype=np.float32)
    audio = np.concatenate(parts).astype(np.float32)
    audio /= 32768.0
    return audio


def recognize(video, model_dir, language, end, cancel_check=None):
    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        raise ValueError('Install transcript support with "uv sync --extra alignment".') from error

    from .transcript import speech_tokens

    model_dir = Path(model_dir)
    if not model_dir.is_dir() or not (model_dir / "model.bin").is_file():
        raise ValueError(f"Choose a downloaded faster-whisper model directory. Received {model_dir}.")

    audio, offset = _audio(video, end, cancel_check)
    if not audio.size:
        return []

    model = WhisperModel(str(model_dir.resolve()), device="cpu", compute_type="int8",
                         cpu_threads=6, local_files_only=True)
    segments, _ = model.transcribe(audio, language=language, word_timestamps=True, beam_size=1)
    words = []
    next_update = 300
    for segment in segments:
        if cancel_check:
            cancel_check()
        if segment.end + offset >= next_update:
            print(f"Processed {int(segment.end + offset) // 60} minutes of lecture audio.",
                  file=sys.stderr)
            next_update += 300
        for word in segment.words or []:
            start, stop = word.start + offset, word.end + offset
            if 0 <= start < stop and (end is None or stop <= end):
                words.extend(speech_tokens(word.word, start, stop))
    return words
