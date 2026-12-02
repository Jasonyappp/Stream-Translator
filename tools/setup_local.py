"""本地识别安装后的设置和测试（install_local.bat 会自动运行它）。

1. 把 .env 改成本地识别模式（只改相关的几行，你的 API Key 等其他设置不动）
2. 下载模型到 models 文件夹，先试显卡、不行再用 CPU
3. 测一下识别 5 秒音频要多久
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
ENV = ROOT / ".env"


def set_env(updates: dict):
    if not ENV.exists():
        example = ROOT / ".env.example"
        ENV.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    raw = ENV.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:  # 被记事本存成了 ANSI/GBK：顺便转回 UTF-8
        text = raw.decode("gbk", errors="replace")
    lines = text.splitlines()
    done = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in updates and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={updates[key]}"
            done.add(key)
    for key, value in updates.items():
        if key not in done:
            lines.append(f"{key}={value}")
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else "small"
    print(f"[1/3] 设置 .env：本地识别，模型 {model}，优先用显卡")
    set_env({"ASR_BACKEND": "local", "LOCAL_MODEL": model, "LOCAL_DEVICE": "cuda"})

    print(f"[2/3] 加载模型（第一次会下载到 models 文件夹，请耐心等待）……")
    import numpy as np

    from stream_translator.asr import LocalASR

    t0 = time.time()
    asr = LocalASR(model, "cuda", "ja")
    print(f"      加载完成，用时 {time.time() - t0:.0f} 秒")
    if asr.device == "cuda":
        print("      ✔ 正在用显卡识别")
    else:
        print("      ⚠ 显卡用不了，已改用 CPU（会慢一些）。原因：")
        for err in asr.errors:
            print("        " + err[:300])

    print("[3/3] 测试识别速度……")
    rng = np.random.default_rng(0)
    audio = (rng.standard_normal(16000 * 5) * 0.05).astype(np.float32)
    t0 = time.time()
    asr.transcribe(audio)
    cost = time.time() - t0
    print(f"      识别 5 秒音频用时 {cost:.2f} 秒", end="")
    print("（很快）" if cost < 1.5 else "（偏慢，可以考虑换回云端识别）" if cost > 4 else "")
    print("\n全部完成！双击 start_no_console.bat 启动即可。")
    print("想换回云端识别：用记事本打开 .env，把 ASR_BACKEND=local 改回 ASR_BACKEND=groq")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n出错了：{e}")
        print("把这个窗口的内容截图发给 Claude 帮你看看。")
        sys.exit(1)
