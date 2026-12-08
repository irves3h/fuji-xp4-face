# SPDX-License-Identifier: GPL-2.0-only
"""中文模块说明：直接调用编译后的C调度库，输出逐请求全图／局部窗口轨迹。"""
import argparse
import ctypes as ct
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
U32 = ct.c_uint32


class Schedule(ct.Structure):
    """中文结构说明：与C头文件一致的40字节基础调度状态。"""
    _fields_ = [(name, U32) for name in ['requests', 'recent_raw', 'stable_main', 'roi_index', 'roi_steps', 'last_local', 'enabled']]+[
        ('center_x', ct.c_int32), ('center_y', ct.c_int32), ('area_width', U32)]


class LiveState(ct.Structure):
    """中文结构说明：原连续取景和实验周期重试共用的64字节状态。"""
    _fields_ = [('schedule', Schedule)]+[(name, U32) for name in ['main_public', 'main_misses', 'local_misses', 'resume_main', 'active_local', 'local_open']]


class Plan(ct.Structure):
    """中文结构说明：当前输入链、原图裁切几何和逻辑档位。"""
    _fields_ = [(name, U32) for name in ['local', 'x', 'y', 'width', 'height', 'index']]


def replay(library, policy, steps, feedback):
    """方法说明：逐次调用真实C入口，反馈来自文件或默认有效空搜索。"""
    lib = ct.CDLL(str(library))
    reset = getattr(lib, f'gfx_af3_{policy}_reset')
    next_plan = getattr(lib, f'gfx_af3_{policy}_next')
    complete = getattr(lib, f'gfx_af3_{policy}_feedback')
    reset.argtypes = [ct.POINTER(LiveState)]
    next_plan.argtypes = [ct.POINTER(LiveState), U32, ct.c_int32, ct.c_int32, U32, ct.POINTER(Plan)]
    complete.argtypes = [ct.POINTER(LiveState), U32, U32, U32]
    reset.restype = next_plan.restype = complete.restype = None
    state, plan = LiveState(), Plan()
    reset(ct.byref(state))
    rows = []
    for i in range(steps):
        next_plan(ct.byref(state), 1, 320 << 16, 240 << 16, 64, ct.byref(plan))
        row = dict(request=i+1, **{name: getattr(plan, name) for name, _ in plan._fields_})
        values = feedback[i] if i < len(feedback) else dict(raw=0, sdk=0, budget=1)
        complete(ct.byref(state), values['raw'], values['sdk'], values['budget'])
        rows.append(dict(**row, **values))
    return dict(policy=policy, requests=steps, local_requests=sum(r['local'] for r in rows), timeline=rows)


def main():
    """方法说明：选择调度版本及反馈文件，保存可直接对比的轨迹。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', choices=['live', 'retry'], default='live')
    parser.add_argument('--steps', type=int, default=80)
    parser.add_argument('--feedback', type=Path)
    parser.add_argument('--library', type=Path, default=ROOT/'artifacts/host'/('af3.dll' if os.name == 'nt' else 'libaf3.so'))
    parser.add_argument('--output', type=Path, default=ROOT/'artifacts/schedule.json')
    args = parser.parse_args()
    feedback = json.loads(args.feedback.read_text('utf8')) if args.feedback else []
    report = replay(args.library, args.policy, args.steps, feedback)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', 'utf8')
    print(json.dumps({k: v for k, v in report.items() if k != 'timeline'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
