# -*- coding: utf-8 -*-
"""V0 原版 vs V1 发行版 vs V1.1 vs V1.2 vs V1.3 vs V1.4 vs V1.5 vs V1.6 vs V1.7 vs V1.8 vs V1.9 候选，
三遍平均中文柱状图。

范围（洛定）：研究重点 XP4，其他 XP 代不做研究仅参考；本 bench 只按
XP4 形态/口径（xlxsui/fuji-xp4-face 结构形态）推进，不为其他代际
做适配设计。同素材、同观测、同判据；合成只验形态，不验真实检出。

口径与 bench_algo_v15 完全一致（主口径调度 60 集×12 帧、跟踪
40 序×40 帧；多人交叉、负样本、调度延迟 P95/max 八版同口径），
本文件只把 V1.9 加入同一素材回放，不改旧版任何文件与判据。
3 人交叉、脸框抖动±4px 口径沿用 V1.7（十版同口径）。
新增只读量测（不改旧判据）：负样本残留按显示层级拆实心/衰减
（旧版无 display_decayed 字段，全计实心），与旧残留总数对账断言。
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_algo_v1 as B
import bench_algo_v13 as B13
from algo_v1 import (ConditionalScheduler, TrackingLayerV1,
                     make_scheduler_v11, make_tracking_v11)
from algo_v12 import make_scheduler_v12, make_tracking_v12
from algo_v13 import make_scheduler_v13, make_tracking_v13
from algo_v14 import make_scheduler_v14, make_tracking_v14
from algo_v15 import make_scheduler_v15, make_tracking_v15
from algo_v16 import make_scheduler_v16, make_tracking_v16
from algo_v17 import make_scheduler_v17, make_tracking_v17
from algo_v18 import make_scheduler_v18, make_tracking_v18
from algo_v19 import make_scheduler_v19, make_tracking_v19
import random
from af_prototype import Box, clamp, BASE_W, BASE_H
from tracking_layer import FaceObs, EyeObs

SEEDS = B13.SEEDS
VERSIONS = ("v0", "v1", "v11", "v12", "v13", "v14", "v15", "v16", "v17", "v18", "v19")
_MAKERS = {"v11": (make_scheduler_v11, make_tracking_v11),
           "v12": (make_scheduler_v12, make_tracking_v12),
           "v13": (make_scheduler_v13, make_tracking_v13),
           "v14": (make_scheduler_v14, make_tracking_v14),
           "v15": (make_scheduler_v15, make_tracking_v15),
           "v16": (make_scheduler_v16, make_tracking_v16),
           "v17": (make_scheduler_v17, make_tracking_v17),
           "v18": (make_scheduler_v18, make_tracking_v18),
           "v19": (make_scheduler_v19, make_tracking_v19)}


def bench_solid_residual(seed, track_maker):
    """负样本残留显示层级拆分：实心（solid）/衰减（decayed）。
    素材与 bench_negative 同生成；总数须与旧残留判据对账。"""
    solid = decayed = 0
    for kind, seq in B13._gen_negative(seed):
        layer = track_maker()
        for face_obs, eye_obs, gt_face, eyes_gt, tag in seq:
            snaps = layer.step(face_obs, eye_obs)
            if tag != "post":
                continue
            for snap in snaps:
                for e in snap["eyes"].values():
                    if e["source"] in ("real", "rescue"):
                        if e.get("display_decayed"):
                            decayed += 1
                        else:
                            solid += 1
    return {"neg_post_solid_outputs": solid,
            "neg_post_decayed_outputs": decayed}


def _gen_tri(seed, seqs=40, frames=48):
    """3 人交叉（V1.7 新增口径，九版同口径补量）：两人相向交叉 +
    一人纵向穿越，缺失率同主口径（脸缺失12%、眨眼15%、低头18%）。"""
    rng = random.Random(seed + 4000); all_seqs = []
    for si in range(seqs):
        fw = [rng.choice((80, 100, 120)) for _ in range(3)]
        fh = [w * 5 // 4 for w in fw]
        y0 = rng.randrange(90, 200); sp = rng.choice((5, 6, 7))
        persons = [(fw[0], fh[0], 40, y0, sp, rng.choice((-1, 0, 1))),
                   (fw[1], fh[1], BASE_W - 40 - fw[1],
                    clamp(y0 + rng.choice((-30, 0, 30)), 40, BASE_H - 40 - fh[1]),
                    -sp, rng.choice((-1, 0, 1))),
                   (fw[2], fh[2], rng.randrange(200, 340), 20,
                    rng.choice((-2, 0, 2)), rng.choice((4, 5, 6)))]
        seq = []
        for f in range(frames):
            gt, fo, eo = [], [], []
            for (w, h, x0, yy, vx, vy) in persons:
                fx = clamp(x0 + vx * f, 0, BASE_W - w)
                fy = clamp(yy + vy * f, 0, BASE_H - h)
                face = Box(fx, fy, w, h); low = rng.random() < 0.18
                ey = fy + (h * 3 // 4 if low else h * 2 // 5)
                gt.append((face, {"L": (fx + w * 3 // 10, ey),
                                  "R": (fx + w * 7 // 10, ey)}))
                if rng.random() > 0.12:
                    fo.append(FaceObs(face, True))
                for side, (ex, eyy) in gt[-1][1].items():
                    if rng.random() < 0.15:
                        continue
                    ew = max(8, w // 6)
                    eo.append(EyeObs(Box(ex - ew // 2 + rng.randrange(-3, 4),
                                         eyy - ew // 4 + rng.randrange(-3, 4),
                                         ew, ew // 2), side))
            if rng.random() < 0.25:
                eo.append(EyeObs(Box(rng.randrange(0, 580),
                                     rng.randrange(0, 420), 18, 9), None))
            seq.append((gt, fo, eo))
        all_seqs.append(seq)
    return all_seqs


def bench_tri(seed, track_maker):
    real = rescue = false = gt_eyes = idsw = err = errn = 0
    for seq in _gen_tri(seed):
        layer = track_maker(); last = [None] * 3
        for gt, fo, eo in seq:
            snaps = layer.step(fo, eo); gt_eyes += 6; assign = {}
            for snap in snaps:
                best = min(range(3), key=lambda pi: abs(snap["face"].cx - gt[pi][0].cx)
                           + abs(snap["face"].cy - gt[pi][0].cy))
                d = (abs(snap["face"].cx - gt[best][0].cx)
                     + abs(snap["face"].cy - gt[best][0].cy))
                if d > gt[best][0].w:
                    false += len(snap["eyes"]); continue
                if best not in assign or d < assign[best][0]:
                    assign[best] = (d, snap)
                face, egt = gt[best]
                for side, e in snap["eyes"].items():
                    cx, cy = e["center"]; gx, gy = egt[side]
                    er = abs(cx - gx) + abs(cy - gy)
                    if e["source"] == "real":
                        real += 1; err += er; errn += 1
                    elif e["source"] == "rescue":
                        rescue += 1; err += er; errn += 1
                    if er > face.w:
                        false += 1
            for pi, (_d, snap) in assign.items():
                if last[pi] is not None and snap["tid"] != last[pi]:
                    idsw += 1
                last[pi] = snap["tid"]
    return {"tri_eye_recall": round((real + rescue) / gt_eyes, 4),
            "tri_eye_mae_px": round(err / errn, 2) if errn else None,
            "tri_false_eye_outputs": false, "tri_id_switches": idsw}


def _gen_facejit(seed, face_jit=4, seqs=40, frames=40):
    """脸框抖动口径（V1.7 新增，九版同口径）：主口径生成 + 脸观测
    位置均匀 ±4px 抖动（真脸/真眼不变），验脸框抖动鲁棒性。"""
    rng = random.Random(seed + 1000); all_seqs = []
    for _ in range(seqs):
        fw = rng.choice((80, 110, 150, 200)); fh = fw * 5 // 4
        x, y = rng.randrange(80, 380), rng.randrange(60, 220)
        vx, vy = rng.choice((-8, -5, -3, 3, 5, 8)), rng.choice((-2, 0, 2))
        seq = []
        for f in range(frames):
            fx = clamp(x + vx * f, 0, BASE_W - fw)
            fy = clamp(y + vy * f, 0, BASE_H - fh)
            face = Box(fx, fy, fw, fh); low = rng.random() < 0.18
            eye_y = fy + (fh * 3 // 4 if low else fh * 2 // 5)
            gt = {"L": (fx + fw * 3 // 10, eye_y),
                  "R": (fx + fw * 7 // 10, eye_y)}
            face_obs = None
            if rng.random() > 0.12:
                jx = rng.randrange(-face_jit, face_jit + 1)
                jy = rng.randrange(-face_jit, face_jit + 1)
                face_obs = Box(clamp(fx + jx, 0, BASE_W - fw),
                               clamp(fy + jy, 0, BASE_H - fh), fw, fh)
            eye_obs = []
            for side, (ex, ey) in gt.items():
                if rng.random() < 0.15:
                    continue
                jx, jy = rng.randrange(-3, 4), rng.randrange(-3, 4)
                ew = max(8, fw // 6)
                eye_obs.append(EyeObs(Box(ex - ew // 2 + jx,
                                          ey - ew // 4 + jy, ew, ew // 2), side))
            if rng.random() < 0.25:
                eye_obs.append(EyeObs(Box(rng.randrange(0, 580),
                                          rng.randrange(0, 420), 18, 9), None))
            seq.append((face, gt, face_obs, eye_obs))
        all_seqs.append(seq)
    return all_seqs


def bench_facejit(seed, track_maker):
    real = rescue = gt_eyes = err = errn = cerr = cn = 0
    for seq in _gen_facejit(seed):
        layer = track_maker()
        for face, gt, fo, eo in seq:
            snaps = layer.step([FaceObs(fo, True)] if fo else [], eo)
            gt_eyes += len(gt)
            for snap in snaps:
                for side, e in snap["eyes"].items():
                    cx, cy = e["center"]; gx, gy = gt[side]
                    er = abs(cx - gx) + abs(cy - gy)
                    if e["source"] == "real":
                        real += 1; err += er; errn += 1
                    elif e["source"] == "rescue":
                        rescue += 1; err += er; errn += 1
                    else:
                        cerr += er; cn += 1
    return {"fj_eye_recall": round((real + rescue) / gt_eyes, 4),
            "fj_eye_mae_px": round(err / errn, 2) if errn else None,
            "fj_coast_mae_px": round(cerr / cn, 2) if cn else None,
            "fj_coast_n": cn}


def collect_all():
    rows = {v: [] for v in VERSIONS}
    for seed in SEEDS:
        s = B.bench_scheduler(seed); t = B.bench_tracking(seed)
        rows["v0"].append({**s["v0"], **t["v0"]})
        rows["v1"].append({**s["v1"], **t["v1"]})
        for ver, (sm, tm) in _MAKERS.items():
            B.ConditionalScheduler = lambda d, sm=sm: sm(d)
            B.TrackingLayerV1 = lambda tm=tm: tm()
            s = B.bench_scheduler(seed); t = B.bench_tracking(seed)
            rows[ver].append({**s["v1"], **t["v1"]})
        B.ConditionalScheduler = ConditionalScheduler
        B.TrackingLayerV1 = TrackingLayerV1
    for idx, seed in enumerate(SEEDS):
        for ver in VERSIONS:
            if ver in _MAKERS:
                sm, tm = _MAKERS[ver]
            else:
                sm, tm = B13._sched_maker(ver), B13._track_maker(ver)
            rows[ver][idx].update(B13.bench_latency(seed, sm))
            rows[ver][idx].update(B13.bench_multi(seed, tm))
            rows[ver][idx].update(B13.bench_negative(seed, tm))
            rows[ver][idx].update(bench_solid_residual(seed, tm))
            rows[ver][idx].update(bench_tri(seed, tm))
            rows[ver][idx].update(bench_facejit(seed, tm))
    for ver in VERSIONS:  # P95 口径与主口径对账（同 V1.3/V1.4）
        for r in rows[ver]:
            assert r["lat_confirm_rate"] == r["confirm_rate"], (ver, r)
            assert r["lat_mean_frames"] == r["mean_latency_frames"], (ver, r)
            assert r["lat_calls_per_frame"] == r["calls_per_frame"], (ver, r)
            assert r["lat_false_confirms"] == r["false_confirms"], (ver, r)
            # 显示层级拆分与旧残留判据对账
            assert (r["neg_post_solid_outputs"]
                    + r["neg_post_decayed_outputs"]
                    == r["neg_post_face_outputs"]), (ver, r)
    return {ver: {k: {"mean": round(sum(r[k] for r in rs) / 3, 4),
                      "per_seed": [r[k] for r in rs]}
                  for k in rs[0] if isinstance(rs[0][k], (int, float))}
            for ver, rs in rows.items()}


PANELS = [
    ("confirm_rate", "调度确认率（越高越好）"),
    ("mean_latency_frames", "平均确认延迟/帧（越低越好）"),
    ("latency_p95_frames", "确认延迟P95/帧（越低越好）"),
    ("latency_max_frames", "确认延迟max/帧（越低越好）"),
    ("calls_per_frame", "每帧检测调用（越低越好）"),
    ("false_confirms", "误确认次数/遍（越低越好）"),
    ("eye_recall", "眼召回率（越高越好）"),
    ("eye_mae_px", "眼位平均误差/像素（越低越好）"),
    ("coast_mae_px", "滑行眼位误差/像素（越低越好）"),
    ("jitter_px", "眼位抖动/像素（越低越好）"),
    ("false_eye_outputs", "假眼输出（越低越好）"),
    ("id_switches", "身份跳变次数（越低越好）"),
    ("multi_id_switches", "多人交叉身份跳变（越低越好）"),
    ("multi_eye_recall", "多人交叉眼召回率（越高越好）"),
    ("multi_eye_mae_px", "多人交叉眼位误差/像素（越低越好）"),
    ("multi_false_eye_outputs", "多人交叉假眼输出（越低越好）"),
    ("neg_false_eye_outputs", "负样本假眼输出（越低越好）"),
    ("neg_pseudo_false_accepts", "伪更新假接数（越低越好）"),
    ("neg_post_face_outputs", "脸消失后残留眼输出（越低越好）"),
    ("neg_post_solid_outputs", "残留中实心显示（越低越好）"),
    ("neg_survival_frames", "脸消失后显示存活帧（越低越好）"),
    ("tri_eye_recall", "3人交叉眼召回率（越高越好）"),
    ("tri_eye_mae_px", "3人交叉眼位误差/像素（越低越好）"),
    ("fj_eye_mae_px", "脸抖±4眼位误差/像素（越低越好）"),
    ("fj_coast_mae_px", "脸抖±4滑行误差/像素（越低越好）"),
]


def chart(summary, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Noto Sans CJK JP"
    plt.rcParams["axes.unicode_minus"] = False
    fig, axes = plt.subplots(5, 5, figsize=(32, 16))
    labels = ["V0 原版基准", "V1 发行版", "V1.1 标定候选",
              "V1.2 迭代候选", "V1.3 迭代候选", "V1.4 迭代候选",
              "V1.5 迭代候选", "V1.6 迭代候选", "V1.7 迭代候选",
              "V1.8 迭代候选", "V1.9 迭代候选"]
    colors = ["#8a8f98", "#1f7a4d", "#d97706", "#2563eb", "#7c3aed",
              "#0e7490", "#b91c1c", "#15803d", "#be185d", "#0369a1",
              "#a16207"]
    for ax, (metric, title) in zip(axes.flat, PANELS):
        vals = [summary[v][metric]["mean"] for v in VERSIONS]
        bars = ax.bar(labels, vals, color=colors)
        ax.set_title(title, fontsize=11)
        ax.set_ylim(0, max(vals) * 1.3 if max(vals) > 0 else 1)
        ax.tick_params(axis="x", labelsize=6, rotation=25)
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                    "%g" % v, ha="center", va="bottom", fontsize=9)
    fig.suptitle("富士 AF（XP4 形态）：V0 原版 vs V1 发行版 vs V1.1 vs V1.2 vs V1.3 vs V1.4 vs V1.5 vs V1.6 vs V1.7 vs V1.8 vs V1.9 候选"
                 "（同口径合成，三遍平均；合成只验形态不验真实检出）", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path, dpi=150)
    print("chart:", path)


if __name__ == "__main__":
    summary = collect_all()
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    chart(summary, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "af_charts",
                                "algo_v19_vs_v18_v17_v16_v15_v14_v13_v12_v11_v1_v0_zh.png"))
