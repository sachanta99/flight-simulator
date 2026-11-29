"""Procedural flight audio synthesis using NumPy and pygame.mixer."""

from __future__ import annotations

import numpy as np
import pygame

import config


class FlightAudio:
    """Synthesizes engine hum, airflow rush, stall warning, and touchdown thump."""

    def __init__(self) -> None:
        self.enabled: bool = False
        self.muted: bool = False
        self.master_volume: float = 0.75

        self._ch_low: pygame.mixer.Channel | None = None
        self._ch_high: pygame.mixer.Channel | None = None
        self._ch_wind: pygame.mixer.Channel | None = None
        self._ch_stall: pygame.mixer.Channel | None = None
        self._ch_fx: pygame.mixer.Channel | None = None

        self._snd_touchdown: pygame.mixer.Sound | None = None
        self._stall_active: bool = False
        self._rpm_smooth: float = 0.08

        self._init_mixer()

    def _init_mixer(self) -> None:
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(
                    frequency=config.AUDIO_SAMPLE_RATE,
                    size=-16,
                    channels=2,
                    buffer=512,
                )
            pygame.mixer.set_num_channels(8)
            init_info = pygame.mixer.get_init()
            if not init_info:
                return
            sample_rate, _fmt, num_channels = init_info

            snd_low = self._make_sound(self._synth_engine_low(sample_rate), num_channels)
            snd_high = self._make_sound(self._synth_engine_high(sample_rate), num_channels)
            snd_wind = self._make_sound(self._synth_wind(sample_rate), num_channels)
            snd_stall = self._make_sound(self._synth_stall_tone(sample_rate), num_channels)
            self._snd_touchdown = self._make_sound(self._synth_touchdown(sample_rate), num_channels)

            self._ch_low = pygame.mixer.Channel(0)
            self._ch_high = pygame.mixer.Channel(1)
            self._ch_wind = pygame.mixer.Channel(2)
            self._ch_stall = pygame.mixer.Channel(3)
            self._ch_fx = pygame.mixer.Channel(4)

            self._ch_low.play(snd_low, loops=-1)
            self._ch_high.play(snd_high, loops=-1)
            self._ch_wind.play(snd_wind, loops=-1)
            self._ch_stall.play(snd_stall, loops=-1)

            self._ch_low.set_volume(0.0)
            self._ch_high.set_volume(0.0)
            self._ch_wind.set_volume(0.0)
            self._ch_stall.set_volume(0.0)

            self.enabled = True
        except Exception:
            self.enabled = False

    @staticmethod
    def _make_sound(mono: np.ndarray, num_channels: int) -> pygame.mixer.Sound:
        pcm = np.clip(mono, -1.0, 1.0)
        pcm16 = (pcm * 32767.0).astype(np.int16)
        if num_channels >= 2:
            stereo = np.column_stack([pcm16] * num_channels)
            return pygame.sndarray.make_sound(stereo)
        return pygame.sndarray.make_sound(pcm16)

    @staticmethod
    def _synth_engine_low(sr: int) -> np.ndarray:
        """1-second seamless loop of low-RPM piston/turbine rumble."""
        dur = 1.0
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        wave = (
            0.52 * np.sin(2.0 * np.pi * 48.0 * t)
            + 0.28 * np.sin(2.0 * np.pi * 96.0 * t + 0.4)
            + 0.14 * np.sin(2.0 * np.pi * 144.0 * t + 1.1)
            + 0.08 * np.sin(2.0 * np.pi * 192.0 * t)
        )
        mod = 0.85 + 0.15 * np.sin(2.0 * np.pi * 8.0 * t)
        return (wave * mod * 0.45).astype(np.float32)

    @staticmethod
    def _synth_engine_high(sr: int) -> np.ndarray:
        """1-second seamless loop of high-RPM power hum."""
        dur = 1.0
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        wave = (
            0.40 * np.sin(2.0 * np.pi * 110.0 * t)
            + 0.30 * np.sin(2.0 * np.pi * 220.0 * t + 0.2)
            + 0.18 * np.sin(2.0 * np.pi * 330.0 * t + 0.8)
            + 0.10 * np.sin(2.0 * np.pi * 440.0 * t + 1.4)
            + 0.05 * np.sin(2.0 * np.pi * 660.0 * t)
        )
        mod = 0.88 + 0.12 * np.sin(2.0 * np.pi * 14.0 * t)
        return (wave * mod * 0.42).astype(np.float32)

    @staticmethod
    def _synth_wind(sr: int) -> np.ndarray:
        """2-second smoothed airflow noise loop with seamless crossfade."""
        dur = 2.0
        n = int(sr * dur)
        rng = np.random.default_rng(42)
        white = rng.standard_normal(n)
        kernel = np.ones(24) / 24.0
        filtered = np.convolve(white, kernel, mode="same")
        fade_n = int(sr * 0.08)
        ramp = np.linspace(0.0, 1.0, fade_n)
        filtered[:fade_n] = filtered[:fade_n] * ramp + filtered[-fade_n:] * (1.0 - ramp)
        peak = np.max(np.abs(filtered)) + 1e-6
        return (filtered / peak * 0.32).astype(np.float32)

    @staticmethod
    def _synth_stall_tone(sr: int) -> np.ndarray:
        """0.5-second pulsed dual-tone stall warning horn."""
        dur = 0.5
        n = int(sr * dur)
        t = np.linspace(0.0, dur, n, endpoint=False)
        tone = 0.55 * np.sin(2.0 * np.pi * 880.0 * t) + 0.45 * np.sin(2.0 * np.pi * 1140.0 * t)
        pulse = np.where((t % 0.25) < 0.15, 1.0, 0.0)
        kernel = np.ones(int(sr * 0.008)) / int(sr * 0.008)
        env = np.convolve(pulse, kernel, mode="same")
        return (tone * env * 0.40).astype(np.float32)

    @staticmethod
    def _synth_touchdown(sr: int) -> np.ndarray:
        """Short damped landing gear thump + tire chirp."""
        dur = 0.35
        n = int(sr * dur)
        t = np.linspace(0.0, dur, n, endpoint=False)
        thump = np.sin(2.0 * np.pi * 68.0 * t * np.exp(-3.0 * t)) * np.exp(-14.0 * t)
        rng = np.random.default_rng(7)
        chirp = rng.standard_normal(n) * np.exp(-28.0 * t) * 0.35
        return ((thump * 0.8 + chirp) * 0.75).astype(np.float32)

    def update(self, throttle: float, tas_kts: float, stall_warning: bool, touchdown_pulse: bool, paused: bool) -> None:
        """Update live channel volumes and trigger event sounds."""
        if not self.enabled:
            return

        if paused or self.muted:
            self._ch_low.set_volume(0.0)
            self._ch_high.set_volume(0.0)
            self._ch_wind.set_volume(0.0)
            self._ch_stall.set_volume(0.0)
            return

        target_rpm = 0.12 + 0.88 * throttle
        self._rpm_smooth += (target_rpm - self._rpm_smooth) * 0.12

        mv = self.master_volume
        low_vol = mv * (0.28 + 0.35 * (1.0 - self._rpm_smooth * 0.4))
        high_vol = mv * (0.04 + 0.65 * (self._rpm_smooth ** 1.35))
        wind_vol = mv * min(0.45, max(0.0, (tas_kts - 25.0) / 140.0) * 0.45)

        self._ch_low.set_volume(low_vol)
        self._ch_high.set_volume(high_vol)
        self._ch_wind.set_volume(wind_vol)

        stall_vol = mv * 0.55 if stall_warning else 0.0
        self._ch_stall.set_volume(stall_vol)

        if touchdown_pulse and self._snd_touchdown is not None:
            self._ch_fx.set_volume(mv * 0.8)
            self._ch_fx.play(self._snd_touchdown)

    def stop_all(self) -> None:
        if not self.enabled:
            return
        for ch in (self._ch_low, self._ch_high, self._ch_wind, self._ch_stall):
            if ch:
                ch.set_volume(0.0)
