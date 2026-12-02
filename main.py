"""Stream Translator 启动入口。

    python main.py                 正常启动
    python main.py --list-devices  列出可以录制的声音设备
    python main.py --device 12     指定录制某个设备（编号来自 --list-devices）
    python main.py --test          不开字幕窗，只测试 API Key 能不能用
"""
import argparse
import sys

import numpy as np

from stream_translator.config import Config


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
        print("配置有问题，请打开 .env 文件修改：")
        for p in problems:
            print("  - " + p)
        print("\n（第一次用？把 .env.example 复制一份改名为 .env，再填入 API Key）")
        sys.exit(1)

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
    asr = build_asr(cfg)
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
        print(f"无法录制电脑声音：{e}")
        print("试试 python main.py --list-devices 看看有哪些设备，再用 --device 编号 指定。")
        overlay.root.destroy()
        sys.exit(1)
    print(f"正在录制：{capture.device_name}")
    if getattr(asr, "device", None):
        print(f"本地识别运行在：{asr.device}")
    pipeline.start()
    overlay.run()


if __name__ == "__main__":
    main()
