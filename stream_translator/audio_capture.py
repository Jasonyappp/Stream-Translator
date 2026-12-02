"""抓取电脑正在播放的声音（Windows WASAPI 回环），转成 16kHz 单声道 float32。"""
import threading

import numpy as np

TARGET_RATE = 16000


def to_mono_16k(raw: bytes, channels: int, rate: int) -> np.ndarray:
    """把 int16 交错多声道数据转成 16kHz 单声道 float32（-1~1）。"""
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        usable = len(data) - len(data) % channels
        data = data[:usable].reshape(-1, channels).mean(axis=1)
    if rate == TARGET_RATE or len(data) == 0:
        return data
    if rate % TARGET_RATE == 0:
        # 48000 -> 16000：每 3 个点取平均，顺便起到简单低通的作用
        factor = rate // TARGET_RATE
        usable = len(data) - len(data) % factor
        return data[:usable].reshape(-1, factor).mean(axis=1)
    # 其他采样率（如 44100）用线性插值
    n_out = int(len(data) * TARGET_RATE / rate)
    if n_out <= 0:
        return np.zeros(0, dtype=np.float32)
    x_old = np.linspace(0.0, 1.0, num=len(data), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, data).astype(np.float32)


class LoopbackCapture:
    """在后台线程里录制默认扬声器的输出，每 ~30ms 回调一次 on_audio(np.ndarray)。"""

    def __init__(self, on_audio, device_index=None):
        self.on_audio = on_audio
        self.device_index = device_index
        self._stop = threading.Event()
        self._thread = None
        self.device_name = ""

    def _open(self):
        import pyaudiowpatch as pyaudio  # 只在 Windows 上可用

        pa = pyaudio.PyAudio()
        if self.device_index is not None:
            info = pa.get_device_info_by_index(self.device_index)
        else:
            info = pa.get_default_wasapi_loopback()
        channels = int(info["maxInputChannels"]) or 2
        rate = int(info["defaultSampleRate"])
        frames = int(rate * 0.03)
        stream = pa.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=int(info["index"]),
            frames_per_buffer=frames,
        )
        self.device_name = info["name"]
        return pa, stream, channels, rate, frames

    def _run(self, pa, stream, channels, rate, frames):
        try:
            while not self._stop.is_set():
                raw = stream.read(frames, exception_on_overflow=False)
                self.on_audio(to_mono_16k(raw, channels, rate))
        finally:
            stream.stop_stream()
            stream.close()
            pa.terminate()

    def start(self):
        pa, stream, channels, rate, frames = self._open()
        self._thread = threading.Thread(
            target=self._run, args=(pa, stream, channels, rate, frames), daemon=True
        )
        self._thread.start()

    def stop(self):
        self._stop.set()


def list_loopback_devices():
    """列出所有可以录制的回环设备，用于 --list-devices。"""
    import pyaudiowpatch as pyaudio

    pa = pyaudio.PyAudio()
    try:
        return [
            (d["index"], d["name"], int(d["defaultSampleRate"]))
            for d in pa.get_loopback_device_info_generator()
        ]
    finally:
        pa.terminate()
