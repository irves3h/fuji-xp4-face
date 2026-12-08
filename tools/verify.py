# SPDX-License-Identifier: GPL-2.0-only
"""中文模块说明：四线程运行可再生灰度样例，并可比较外部标注清单的已有参考结果。"""
import argparse
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def run(exe, model, manifest, output, processes=0):
    """方法说明：通过公开CLI运行四个计算单元，读取逐帧结果。"""
    subprocess.run([str(exe), '--model', str(model), '--manifest', str(manifest), '--output', str(output),
                    '--workers', '4', '--processes', str(processes)], check=True, capture_output=True)
    return json.loads(output.read_text('utf8'))


def fields(row):
    """方法说明：选择与处理时间无关的完整检测输出。"""
    return {key: row[key] for key in ['id', 'frame_id', 'candidates', 'seeds', 'faces']}


def main():
    """方法说明：比较线程与进程结果；提供参考文件时追加原厂ARM脸记录回归。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, default=ROOT/'models/stock/model.json')
    parser.add_argument('--exe', type=Path, default=ROOT/('target/release/xp4-face.exe' if os.name == 'nt' else 'target/release/xp4-face'))
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--reference', type=Path)
    args = parser.parse_args()
    output = ROOT/'artifacts/verification'
    output.mkdir(parents=True, exist_ok=True)
    jobs = []
    for index in range(4):
        path = output/f'synthetic-{index}.gray'
        pixels = bytes((0 if index == 0 else 255 if index == 1 else (x//8+y//8)%2*255 if index == 2 else (x*7+y*11)%256)
                       for y in range(480) for x in range(640))
        path.write_bytes(pixels)
        jobs.append(dict(id=f'synthetic-{index}', source_id='generated', path=str(path), format='gray', width=640, height=480))
    manifest = output/'synthetic.json'
    manifest.write_text(json.dumps(dict(jobs=jobs)), 'utf8')
    threaded = run(args.exe, args.model, manifest, output/'threads.json')
    processes = run(args.exe, args.model, manifest, output/'processes.json', 4)
    errors = threaded['summary']['errors']+processes['summary']['errors']
    same = [fields(r) for r in threaded['results']] == [fields(r) for r in processes['results']]
    report = dict(synthetic_frames=len(jobs), workers=4, thread_process_exact=same, errors=errors)
    passed = same and not errors
    if args.manifest and args.reference:
        result = run(args.exe, args.model, args.manifest, output/'external.json')
        expected = {r['id']: r for r in json.loads(args.reference.read_text('utf8'))}
        differences = []
        for row in result['results']:
            old = expected[row['id']]
            faces = [{k: v for k, v in face.items() if k != 'position_q7'} for face in row['faces']]
            if len(row['candidates']) != old['candidates'] or len(row['seeds']) != old['seeds'] or faces != old['faces']:
                differences.append(row['id'])
        report['external'] = dict(frames=len(result['results']), differences=differences, errors=result['summary']['errors'])
        passed = passed and not differences and not result['summary']['errors']
    report['passed'] = passed
    (output/'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', 'utf8')
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(0 if passed else 1)


if __name__ == '__main__':
    main()
