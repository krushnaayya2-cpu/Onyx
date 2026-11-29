import numpy as np

import config
from voice.vad import Segmenter, calibrate_threshold

FRAME = int(config.SAMPLE_RATE * config.FRAME_MS / 1000)
rng = np.random.default_rng(0)


def noise(level, n=1):
    return [rng.normal(0, level, FRAME).astype(np.float32) for _ in range(n)]


def tone(amp, n):
    t = np.arange(FRAME) / config.SAMPLE_RATE
    return [(amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32) for _ in range(n)]


def frames_for(seconds):
    return int(seconds * 1000 / config.FRAME_MS)


def test_calibration_tracks_room_noise():
    quiet_floor, quiet_thr = calibrate_threshold(noise(0.002, 50))
    loud_floor, loud_thr = calibrate_threshold(noise(0.01, 50))
    assert loud_thr > quiet_thr
    assert quiet_thr >= config.MIN_THRESHOLD
    assert loud_thr == loud_floor * config.NOISE_MULTIPLIER


def test_calibration_ignores_single_click():
    frames = noise(0.003, 49) + [np.full(FRAME, 0.9, np.float32)]
    _, thr = calibrate_threshold(frames)
    assert thr < 0.05


def test_talking_during_calibration_does_not_deafen():
    t = np.arange(FRAME) / config.SAMPLE_RATE
    speech = [(0.2 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)] * 20
    _, thr = calibrate_threshold(noise(0.003, 30) + speech)
    assert thr < 0.02


def test_threshold_is_clamped():
    _, thr = calibrate_threshold(noise(0.5, 20))
    assert thr == config.MAX_THRESHOLD
    _, thr = calibrate_threshold([])
    assert thr == config.MIN_THRESHOLD


def run(seg, frames):
    out = []
    for f in frames:
        u = seg.feed(f)
        if u is not None:
            out.append(u)
    return out


def test_segmenter_finds_one_utterance():
    floor, _ = calibrate_threshold(noise(0.003, 30))
    seg = Segmenter(floor)
    speech = tone(0.2, frames_for(1.0))
    out = run(seg, noise(0.003, 20) + speech + noise(0.003, frames_for(config.SILENCE_SECONDS) + 5))
    assert len(out) == 1
    # includes pre-roll, all of the speech and the trailing silence
    assert len(out[0]) >= len(speech) * FRAME


def test_segmenter_ignores_short_click_and_noise():
    floor, _ = calibrate_threshold(noise(0.003, 30))
    seg = Segmenter(floor)
    out = run(seg, noise(0.003, 50) + tone(0.3, 2) + noise(0.003, 60))
    assert out == []


def test_segmenter_caps_long_utterance():
    floor, _ = calibrate_threshold(noise(0.003, 30))
    seg = Segmenter(floor)
    out = run(seg, tone(0.2, frames_for(config.MAX_UTTERANCE_SECONDS) + 10))
    assert len(out) == 1


def test_noise_floor_adapts_while_idle():
    seg = Segmenter(0.002)
    before = seg.threshold
    run(seg, noise(0.006, 400))  # a fan turns on
    assert seg.threshold > before
