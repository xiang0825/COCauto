"""打包版的基础运行环境（Windows onedir / macOS .app）。"""
import ctypes
import os
import sys


if getattr(sys, "frozen", False):
    if sys.platform == "darwin":
        # macOS .app 包内部必须只读：所有可写数据与工作目录统一路由到用户目录。
        数据根目录 = os.environ.get("COCAUTO_DATA_ROOT", "").strip() or os.path.join(
            os.path.expanduser("~"), "Library", "Application Support", "COCauto"
        )
        os.makedirs(os.path.join(数据根目录, "数据库"), exist_ok=True)
        os.chdir(数据根目录)
        os.environ.setdefault("PYTHONUTF8", "1")
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        if not os.environ.get("SSL_CERT_FILE"):
            try:
                import certifi

                证书路径 = certifi.where()
                if 证书路径 and os.path.isfile(证书路径):
                    os.environ["SSL_CERT_FILE"] = 证书路径
            except Exception:
                pass
    else:
        # 以 exe 所在目录为工作目录，保证数据库、日志和相对路径稳定。
        程序目录 = os.path.dirname(os.path.abspath(sys.executable))
        内部目录 = os.path.join(程序目录, "_internal")
        os.chdir(程序目录)

        # PyInstaller 6 的 onedir 包会把原生 DLL 放进 _internal。Windows 在
        # 不同版本/不同安全策略下对“由 DLL 再加载 DLL”的搜索路径并不完全
        # 一致，尤其会影响 onnxruntime、OpenCV 和 OCR。启动早期显式加入
        # 目录，避免运行到一半才出现“LoadLibrary: module not found”。
        if os.path.isdir(内部目录):
            try:
                os.add_dll_directory(内部目录)
            except (AttributeError, OSError):
                pass
            os.environ["PATH"] = 内部目录 + os.pathsep + os.environ.get("PATH", "")
            try:
                ctypes.windll.kernel32.SetDllDirectoryW(内部目录)
            except (AttributeError, OSError):
                pass

        # 单文件解包目录每次启动都会变化；持久数据要放在 EXE 所在目录。
        os.makedirs(os.path.join(程序目录, "数据库"), exist_ok=True)
        os.environ.setdefault("PYTHONUTF8", "1")
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")

        # 运行时默认指向 MuMu 的 ADB 目录；具体设备地址从数据库读取。
        MuMu默认目录 = r"C:\Program Files\Netease\MuMuPlayer\nx_main"
        if os.path.isdir(MuMu默认目录):
            os.environ.setdefault("COC_MUMU_DIR", MuMu默认目录)

# 无控制台的 GUI 程序仍会调用 print；将输出安全丢弃，避免 None stdout 导致线程异常。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
