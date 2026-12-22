"""连续对焦策略。按实际时间分离轨迹寿命、显示和合焦许可。"""

from tracking import TrackingLayerV19


class Continuous(TrackingLayerV19):
    """保留 V1.9 关联，在真实单脸内补救被历史距离拒绝的眼点。"""

    retry_offset = True

    def __init__(self):
        """只记录近期真实观测的时间。"""
        super().__init__()
        self.reset()

    def reset(self):
        """检测关闭、重新开启或明确切景时重置。"""
        super().reset()
        self.last = {}
        self.anchor = {}
        self.stable = set()
        self.primary = None

    def step(
        self,
        faces,
        eyes,
        half_press=False,
        *,
        ms,
        mode="AF-C",
        locked=False,
        enabled=True,
        cut=False
    ):
        """半按保留人物优先级，坐标继续跟随。AF-S 已合焦时停止下发新目标。"""
        if not enabled or cut:
            self.reset()
        if not enabled:
            return []

        self.tracks = [tr for tr in self.tracks if ms - self.last[tr.tid] <= 450]
        out = super().step(faces, eyes, False)
        ids = {t.tid for t in self.tracks}
        self.stable.intersection_update(ids)
        self.last = {k: t for k, t in self.last.items() if k in ids}
        self.anchor = {k: t for k, t in self.anchor.items() if k[0] in ids}
        visible = []
        for s in out:
            tid = s["tid"]
            real = s["source"] == "real"
            face = s["face"]
            if real:
                if tid in self.last and ms - self.last[tid] <= 150:
                    self.stable.add(tid)
                else:
                    self.stable.discard(tid)
                self.last[tid] = ms
            elif faces or tid not in self.stable or ms - self.last[tid] > 120:
                continue
            for side, e in list(s["eyes"].items()):
                k = (tid, side)
                if real and e["source"] in ("real", "rescue"):
                    if e["drive_new_focus"]:
                        self.anchor[k] = (ms, face, e["center"])
                    elif k in self.anchor:
                        # 首次偏移只沿用短期已确认点，随脸平移，保留新观测供下一帧复核。
                        stamp, old, point = self.anchor[k]
                        dx, dy = face.cx - old.cx, face.cy - old.cy
                        if (
                            ms - stamp <= 150
                            and max(abs(dx), abs(dy), abs(face.w - old.w)) * 8 <= old.w
                        ):
                            x, y = point[0] + dx, point[1] + dy
                            e["observed"] = e["center"]
                            e["center"] = (x, y)
                            b = e["box"]
                            e["box"] = type(b)(x - b.w // 2, y - b.h // 2, b.w, b.h)
                            e["held"] = True
                elif k not in self.anchor or ms - self.anchor[k][0] > 150:
                    del s["eyes"][side]
                    continue
                else:
                    e["drive_new_focus"] = False
                if locked and mode == "AF-S":
                    e["drive_new_focus"] = False
            s["drive_new_focus"] = real and any(
                e["drive_new_focus"] for e in s["eyes"].values()
            )
            visible.append(s)
        if (
            len(faces) == 1
            and len(visible) == 1
            and visible[0]["source"] == "real"
            and len(self.tracks) > 1
        ):
            self.tracks = [
                tr for tr in self.tracks if tr.tid == visible[0]["tid"] or tr.coast == 0
            ]
        if half_press and self.primary is not None:
            visible.sort(key=lambda s: s["tid"] != self.primary)
        self.primary = visible[0]["tid"] if visible else None
        return visible
