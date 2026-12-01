import argparse
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
EVIDENCE = ROOT / "evidence"
DEVECO_BIN = Path(r"D:\DevEco\DevEco Studio\sdk\default\openharmony\native\build-tools\cmake\bin")


def find_tool(name, fallback):
    if fallback.is_file():
        return fallback
    path = shutil.which(name)
    if path is not None:
        return Path(path)
    raise RuntimeError(f"Missing {name}. Expected {fallback} or a command on Path.")


def build():
    cmake = find_tool("cmake.exe", DEVECO_BIN / "cmake.exe")
    ninja = find_tool("ninja.exe", DEVECO_BIN / "ninja.exe")
    gcc = find_tool("arm-none-eabi-gcc.exe", Path(r"D:\tool_app\ARM_GNU_Toolchain\bin\arm-none-eabi-gcc.exe"))
    configure = [cmake, "-S", ROOT, "-B", BUILD, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
                 f"-DCMAKE_MAKE_PROGRAM:FILEPATH={ninja.as_posix()}",
                 f"-DSTM32_ARM_GCC:FILEPATH={gcc.as_posix()}"]
    if not (BUILD / "CMakeCache.txt").exists():
        configure.append("-DCMAKE_TOOLCHAIN_FILE:FILEPATH=cmake/arm-none-eabi.cmake")
    subprocess.run(configure, check=True)
    subprocess.run([cmake, "--build", BUILD], check=True)
    return BUILD / "environment_monitor.elf"


def main():
    parser = argparse.ArgumentParser(description="STM32L475 environment monitor")
    parser.add_argument("mode", nargs="?", choices=("run", "demo", "build", "verify", "train", "capture"), default="run")
    mode = parser.parse_args().mode
    try:
        if mode == "train":
            from pc.model import export
            result = export()
            print(f"K={result['chosen_k']}, held-out accuracy={result['test_accuracy']:.1%}")
            return 0
        firmware = build()
        if mode == "build":
            print(firmware)
            return 0
        qemu = find_tool("qemu-system-arm.exe", Path(r"D:\tool_app\QEMU\qemu-system-arm.exe"))
        EVIDENCE.mkdir(exist_ok=True)
        if mode == "verify":
            from pc.checks import verify
            verify(qemu, firmware, EVIDENCE)
        else:
            from pc.dashboard import launch
            display = "sdl" if mode == "demo" else "none"
            launch(qemu, firmware, EVIDENCE, capture=mode == "capture", display=display)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
