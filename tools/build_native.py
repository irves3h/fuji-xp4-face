# SPDX-License-Identifier: GPL-2.0-only
"""中文模块说明：通过显式Clang工具链构建共享调度库及机内ARM对象文件。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def rank_source(output):
    """方法说明：将已训练整数模型写入编译副本，保持版本化C源码及模型数据独立。"""
    model = json.loads((ROOT/'configs/eye-ranker.json').read_text('utf8'))
    data = bytes.fromhex(model['binary_hex'])
    head = struct.unpack_from('<4i', data)
    roots = struct.unpack_from('<12h', data, 16)
    nodes = [struct.unpack_from('<6h', data, 40+i*12) for i in range(180)]
    literal = '{'+','.join(map(str, head))+',{'+','.join(map(str, roots))+'},{'+','.join('{'+','.join(map(str, row))+'}' for row in nodes)+'}}'
    text = (ROOT/'firmware/native_eye_flow.c').read_text('utf8')
    text = text.replace('EyeRankModel gfx_eye_rank_model = {0};', 'EyeRankModel gfx_eye_rank_model = '+literal+';')
    target = output/'native_eye_flow.c'
    target.write_text(text, 'utf8')
    return target


def build(clang, target, output):
    """方法说明：主机生成共享库；ARM四线程编译现有模块，供固件工程链接。"""
    output.mkdir(parents=True, exist_ok=True)
    sources = [ROOT/'strategies'/name for name in ['native_xp4_af3.c', 'native_xp4_170.c', 'native_xp4_af3_live.c']]
    common = [str(clang), '-O2', '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-I'+str(ROOT/'strategies')]
    products = []
    if target == 'host':
        library = output/('af3.dll' if os.name == 'nt' else 'libaf3.so')
        if os.name == 'nt':
            objects = []
            for source in sources:
                obj = output/(source.stem+'.obj')
                subprocess.run(common+['--target=x86_64-pc-windows-msvc', '-DGFX_AF3_HOST', '-c', str(source), '-o', str(obj)], check=True)
                objects.append(str(obj))
            subprocess.run([str(clang.with_name('ld.lld.exe')), '-flavor', 'link', '/dll', '/noentry', '/nodefaultlib', '/out:'+str(library), *objects], check=True)
        else:
            subprocess.run(common+['-fPIC', '-shared', *map(str, sources), '-o', str(library)], check=True)
        products.append(str(library.relative_to(ROOT)))
    else:
        config = json.loads((ROOT/'configs/gfx100s-2.13-runtime.json').read_text('utf8'))
        defines = ['-D'+value for value in config['defines']]
        sources += [ROOT/'firmware'/name for name in ['native_xp4_af3_geometry.c', 'native_xp4_af3_runtime.c', 'native_xp4_empty_rescue.c', 'native_eye_window36.c']]
        sources.append(rank_source(output))

        def one(source):
            """方法说明：将一个ARM模块编译为独立对象，保留函数符号供后续链接。"""
            obj = output/(source.stem+'.o')
            flags = ['-Os'] if source.name == 'native_xp4_af3_runtime.c' else []
            subprocess.run(common+flags+['--target=armv7-none-eabi', '-mcpu=cortex-a7', '-marm', '-mfloat-abi=soft', *defines, '-c', str(source), '-o', str(obj)], check=True)
            return str(obj.relative_to(ROOT))

        with ThreadPoolExecutor(max_workers=4) as pool:
            products = list(pool.map(one, sources))
    report = dict(target=target, products=products, workers=4 if target == 'arm' else 1)
    (output/'build.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', 'utf8')
    return report


def main():
    """方法说明：读取工具链路径和目标架构，所有产物写入artifacts。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clang', type=Path, required=True)
    parser.add_argument('--target', choices=['host', 'arm'], default='host')
    args = parser.parse_args()
    print(json.dumps(build(args.clang, args.target, ROOT/'artifacts'/args.target), ensure_ascii=False))


if __name__ == '__main__':
    main()
