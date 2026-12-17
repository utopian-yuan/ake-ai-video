"""离线查看依赖、角色与封面是否就绪。不读作品、账号和密钥。"""
from importlib.util import find_spec
from pathlib import Path
from shutil import which
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent

def show(label, ready, tip):
    print(('✓ ' if ready else '· ')+label+('' if ready else '　'+tip))

def main():
    basic=sys.version_info>=(3,10) and all(find_spec(x) for x in ('PIL','numpy','scipy'))
    show('Python 和基础包',basic,'使用 Python 3.10+，运行 python -m pip install -r requirements.txt')
    show('浏览器组件',which('node') and all((HERE/'node_modules'/x).is_dir() for x in
        ('playwright-core','monaco-editor')),'安装 Node.js 20+，按 README 安装依赖与 Chromium')
    show('媒体工具',which('ffmpeg') and which('ffprobe'),'导出前安装 FFmpeg 及 ffprobe')
    show('字幕编译器',sys.platform=='darwin' and which('swiftc'),'字幕合成依赖 macOS 与 Swift')
    show('Blender',which('blender'),'三维试拍和翻页道具需要 Blender')
    show('本地频道设定',(ROOT/'IP设计/频道.md').is_file(),'可按 AGENTS.md 创作，也可先用纯图解')
    show('角色模型',any((ROOT/'角色').glob('*/*/角色.blend')),'可自创角色，或用 placeholder 测试走位')
    show('配对封面',any(p.with_name(p.stem+'-横.png').is_file() for p in
        (ROOT/'IP设计/封面').glob('*.png')),'参照 IP设计/README.md 准备正式底图')
    print('只检测入口和默认路径，不启动软件。试排不需要音色或 API 密钥。')

if __name__=='__main__':
    main()
