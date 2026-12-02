"""Stream Translator 启动入口。

    python main.py                 正常启动（带黑色控制台窗口）
    pythonw main.py                无窗口启动（start_no_console.bat 用的就是这个）
    python main.py --list-devices  列出可以录制的声音设备
    python main.py --device 12     指定录制某个设备（编号来自 --list-devices）
    python main.py --test          不开字幕窗，只测试 API Key 能不能用
"""
import argparse
import os
import sys
from pathlib import Path

# 用 pythonw 无窗口启动时没有控制台：把输出写进日志文件，出错时弹窗提示
WINDOWLESS = sys.stdout is None
LOG_PATH = Path(__file__).resolve().parent / "stream_translator.log"
if WINDOWLESS:
    _log = open(LOG_PATH, "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log

import numpy as np  # noqa: E402

from stream_translator.config import Config  # noqa: E402


def fatal(message: str):
    """打印错误并退出；无窗口模式下改用弹窗显示。"""
    print(message)
    if WINDOWLESS:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Stream Translator", message)
        root.destroy()
    sys.exit(1)


def cmd_list_devices():
    from stream_translator.audio_capture import list_loopback_devices

    print("可录制的声音设备（回环）：")
    for idx, name, rate in list_loopback_devices():
        print(f"  [{idx}] {name}  ({rate} Hz)")


def cmd_test(cfg):
    from stream_translator.asr import build_asr
    from stream_translator.translator import Translator

    print("1/2 测试语音识别……")
    asr = build_asr(cfg)
    t = np.linspace(0, 1.0, 16000, endpoint=False)
    tone = (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    asr.transcribe(tone)  # 纯音，识别结果为空是正常的；只要不报错就说明连接正常
    print("    ✔ 语音识别连接正常")
    print("2/2 测试翻译……")
    tr = Translator(cfg.translate_base_url, cfg.translate_api_key, cfg.translate_models,
                    cfg.source_lang, cfg.target_lang)
    out = tr.translate("みんな、こんばんは！今日も配信に来てくれてありがとう！")
    print(f"    ✔ 翻译正常（{tr.last_model}）：{out}")


def main():
    parser = argparse.ArgumentParser(description="VTuber 直播实时翻译字幕")
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--device", type=int, default=None)
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()

    if args.list_devices:
        cmd_list_devices()
        return

    cfg = Config()
    problems = cfg.check()
    if problems:
        fatal("配置有问题，请打开 .env 文件修改：\n"
              + "\n".join("  - " + p for p in problems)
              + "\n\n（第一次用？把 .env.example 复制一份改名为 .env，再填入 API Key）")

    if args.test:
        cmd_test(cfg)
        return

    from stream_translator.asr import build_asr
    from stream_translator.audio_capture import LoopbackCapture
    from stream_translator.overlay import Overlay
    from stream_translator.pipeline import Pipeline
    from stream_translator.segmenter import Segmenter
    from stream_translator.translator import Translator

    print(f"加载语音识别（{cfg.asr_backend}）……")
    try:
        asr = build_asr(cfg)
    except Exception as e:
        fatal(f"语音识别加载失败：{e}")
    translator = Translator(cfg.translate_base_url, cfg.translate_api_key, cfg.translate_models,
                            cfg.source_lang, cfg.target_lang)

    capture = None
    pipeline = None

    def shutdown():
        if capture:
            capture.stop()
        if pipeline:
            pipeline.stop()

    overlay = Overlay(cfg, on_close=shutdown)
    pipeline = Pipeline(cfg, asr, translator, overlay.push_result, overlay.push_status)
    segmenter = Segmenter(pipeline.add_segment, cfg.silence_ms, cfg.max_segment_s,
                          cfg.min_segment_s)
    capture = LoopbackCapture(segmenter.feed, device_index=args.device)
    try:
        capture.start()
    except Exception as e:
        overlay.root.destroy()
        fatal(f"无法录制电脑声音：{e}\n\n"
              "试试 start.bat --list-devices 看看有哪些设备，再用 --device 编号 指定。")
    print(f"正在录制：{capture.device_name}")
    if getattr(asr, "device", None):
        print(f"本地识别运行在：{asr.device}")
    pipeline.start()
    overlay.run()
    # 字幕窗关掉后直接结束整个进程：录音线程可能卡在等待声音数据，
    # 正常退出会被它拖住，导致程序挂在后台、留下空白窗口
    print("已退出")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
