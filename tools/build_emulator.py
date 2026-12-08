# SPDX-License-Identifier: GPL-2.0-only
"""中文模块说明：用指定v0.3.1发行包和Kotlin工具链构建XP4接口覆盖JAR。"""
import argparse
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    """方法说明：从参数取得全部外部工具，编译MMIO、DMA及观察接口三份源码。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--kotlinc', type=Path, required=True, help='包含lib/kotlin-compiler.jar的目录')
    parser.add_argument('--java', type=Path, required=True)
    args = parser.parse_args()
    output = ROOT/'artifacts/emulator'
    classes = output/'classes'
    classes.mkdir(parents=True, exist_ok=True)
    classpath = os.pathsep.join(str(p) for p in (args.package/'lib').glob('*.jar'))
    sources = [ROOT/'integrations/gfx100s-emulator'/name for name in ['ImageFace7c000.kt', 'Xp4RustHardware.kt', 'FaceResearchObservation.kt']]
    subprocess.run([str(args.java), '-Xmx768m', '-cp', str(args.kotlinc/'lib/*'), 'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler',
                    '-no-stdlib', '-no-reflect', '-module-name', 'runtime', '-jvm-target', '17', '-jdk-home', str(args.package/'jdk'),
                    '-classpath', classpath, '-Xfriend-paths='+str(args.package/'lib/runtime-0.3.1.jar'), '-d', str(classes), *map(str, sources)], check=True)
    jar = output/'fuji-xp4-face.jar'
    subprocess.run([str(args.java.with_name('jar.exe' if os.name == 'nt' else 'jar')), '--create', '--file', str(jar), '-C', str(classes), '.'], check=True)
    print(jar)


if __name__ == '__main__':
    main()
