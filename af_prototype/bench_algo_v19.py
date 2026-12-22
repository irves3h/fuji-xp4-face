"""多线程对比固定 XP4 回放、原始跟踪及连续对焦策略。"""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from tracking import Box, EyeObs, FaceObs, overlap, TrackingLayerV19
from continuous import Continuous
import collections, json, sys, time, statistics


def observations(obs):
    """按 R6 左右槽位创建原生观测，原版复用同一组中心坐标。"""
    fs = []
    es = []
    raw = []
    for box, pts in obs:
        b = Box(*map(round, box))
        fs.append(FaceObs(b))
        ew = max(4, b.w // 6)
        eh = ew // 2
        ptsout = {}
        for (x, y), side in zip([pts[:2], pts[2:]], "RL"):
            if not (x and y):
                continue
            es.append(EyeObs(Box(x - ew // 2, y - eh // 2, ew, eh), side))
            ptsout[side] = dict(center=(x, y), source="real", drive_new_focus=True)
        raw.append(dict(face=b, eyes=ptsout, source="real", tid=-1))
    return fs, es, raw


def timing(video, cuts):
    """预生成输入，不含评分和文件读取，按实际运行时间统计跟踪层。"""
    samples = [observations(o)[:2] for _, o in video]
    for maker in (TrackingLayerV19, Continuous):
        elapsed = []
        for repeat in range(12):
            layer = maker()
            start = time.perf_counter_ns()
            for i, (faces, eyes) in enumerate(samples):
                if maker == Continuous:
                    layer.step(faces, eyes, True, ms=i * 100, cut=i in cuts)
                else:
                    layer.step(faces, eyes)
            elapsed.append((time.perf_counter_ns() - start) / len(samples) / 1000)
        print(maker.__name__, statistics.median(elapsed[1:]), "us/frame")


def calc(seq, maker, half=False, cuts=()):
    """按原始时间连续执行，标注只在生成输出后参与评分。"""
    layer = maker() if maker else None
    out = []
    for index, (t, obs) in enumerate(seq):
        fs, es, raw = observations(obs)
        nr = layer.distance_rejects if layer else 0
        if maker == Continuous:
            snaps = layer.step(fs, es, half, ms=index * 100, cut=index in cuts)
        else:
            snaps = layer.step(fs, es, half) if layer else raw
        best = 0.2999999
        snap = None
        if t:
            for a in snaps:
                i, u = overlap(a["face"], Box(*t))
                if i / u > best:
                    best = i / u
                    snap = a
        gaze = snap["eyes"] if snap else {}
        out.append(
            dict(
                face=int(bool(snap)),
                other=int(bool(snaps) and not snap),
                eye=int(bool(gaze)),
                live=int(
                    bool(
                        snap
                        and snap["source"] == "real"
                        and any(
                            e["source"] in ("real", "rescue") for e in gaze.values()
                        )
                    )
                ),
                held=int(any("observed" in e for e in gaze.values())),
                drive=int(any(e["drive_new_focus"] for e in gaze.values())),
                pts={
                    k: e["center"]
                    for k, e in gaze.items()
                    if e["source"] in ("real", "rescue")
                },
                reject=layer.distance_rejects - nr if layer else 0,
            )
        )
    return out


def score(item):
    """对相同连续三帧眼点计算二阶差分。"""
    key, seq, cuts = item
    runs = [
        calc(seq, None),
        calc(seq, TrackingLayerV19),
        calc(seq, Continuous, False, cuts),
    ]
    res = []
    for rr in runs:
        c = {
            k: sum(t[k] for t in rr)
            for k in ("face", "eye", "live", "drive", "other", "held")
        }
        c.update(
            gaps=sum(
                a["eye"] > b["eye"]
                for j, (a, b) in enumerate(zip(rr, rr[1:]), 1)
                if key != "video" or j % 40
            ),
            blank=sum(bool(t["other"]) and not seq[i][0] for i, t in enumerate(rr)),
            found=int(c["face"] > 0),
            firsteye=int(c["eye"] > 0),
            jitter=0,
            n=0,
        )
        res.append(c)
    for i in range(2, len(seq)):
        if key == "video" and i % 40 < 2:
            continue
        for side in "LR":
            if not all(side in r[j]["pts"] for r in runs for j in range(i - 2, i + 1)):
                continue
            for c, rr in zip(res, runs):
                a, b, z = [rr[j]["pts"][side] for j in range(i - 2, i + 1)]
                c["jitter"] += sum(abs(x - 2 * y + w) for x, y, w in zip(a, b, z))
                c["n"] += 1
    return key, res, runs if key == "video" else None


def report(path, video_log):
    """按视频与照片分别汇总并保留逐帧对照。"""
    data = json.loads(path.read_text())
    cuts = {
        i for i, r in enumerate(json.loads(video_log.read_text())["frames"]) if r["cut"]
    }
    with ThreadPoolExecutor(6) as pool:
        z = list(
            pool.map(
                score, [(k, s, cuts if k == "video" else ()) for k, s in data.items()]
            )
        )
    timing(data["video"], cuts)
    (path.parent / "p0_result.json").write_text(json.dumps(z), "utf8")
    for video in (True, False):
        for v in range(3):
            c = collections.Counter()
            for k, y, _ in z:
                if (k == "video") == video:
                    c.update(y[v])
            print(video, v, dict(c), round(c["jitter"] / max(1, c["n"]), 3))
    a, b, c = next(r for k, _, r in z if k == "video")
    print(
        collections.Counter(
            (bool(y["reject"]), w["live"], w["drive"])
            for x, y, w in zip(a, b, c)
            if x["live"] and not y["live"]
        )
    )


if __name__ == "__main__":
    report(Path(sys.argv[1]), Path(sys.argv[2]))
