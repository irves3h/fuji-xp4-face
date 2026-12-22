"""irves3h V1.9 跟踪入口和原作者的条件调度，使用独立运行依赖。"""
from tracking import Box,FaceObs,EyeObs,TrackingLayerV19,V19Config,clamp,BASE_W,BASE_H
from scheduler import ConditionalScheduler, CropWindow, WINDOW_SIZES, FaceConfirm, eye_search_plan

class ConditionalSchedulerV19(ConditionalScheduler):
    """调度旋钮沿用 V1.3 采纳值（V1.4 扫描无净增益，见 V1.4 报告）：
    - cold_plan【采纳 ((1,2),(2,),(0,1,2))】：冷启动按 miss_streak
      逐帧试的窗档序列（全图恒先试），末项为全开轮次；中/大窗覆盖
      优先、小窗留到全开轮次。输入轮换仍只在全开失败后。
    - prior_miss_center：先验窗+全图未中后，余窗中心 0=AF 点（旧，
      采纳）/ 1=先验预测中心（扫过不采纳）。
    - prior_win_num/den：先验选窗门 prior.w*num <= 窗宽*den（旧 2/1，
      扫过不采纳）。
    - prior_rest_desc【采纳 1】：余窗顺序 0=档号升序（旧）
      / 1=大窗先（覆盖优先）。
    确认器沿用 V1.1 标定（tol 400 / grace 2）。"""

    def __init__(self, detector, cold_plan=((1, 2), (2,), (0, 1, 2)),
                 prior_miss_center=0, prior_win_num=2, prior_win_den=1,
                 prior_rest_desc=1, confirm=None, **kw):
        super().__init__(detector,
                         confirm=confirm or FaceConfirm(), **kw)
        self.cold_plan = tuple(tuple(p) for p in cold_plan)
        self.prior_miss_center = int(prior_miss_center)
        self.prior_win_num = int(prior_win_num)
        self.prior_win_den = int(prior_win_den)
        self.prior_rest_desc = int(prior_rest_desc)

    def _win_for_prior(self):
        for i, (w, h) in enumerate(WINDOW_SIZES):
            if self.prior.w * self.prior_win_num <= w * self.prior_win_den:
                return i
        return len(WINDOW_SIZES) - 1

    def run_frame(self, af_x, af_y):
        self.stats["frames"] += 1
        cfg = self.input.current()
        hit, source = None, None
        if self.prior is not None:
            px = clamp(self.prior.cx + self.prior_vel[0], 0, BASE_W - 1)
            py = clamp(self.prior.cy + self.prior_vel[1], 0, BASE_H - 1)
            first = self._win_for_prior()
            rest = [i for i in range(len(WINDOW_SIZES)) if i != first]
            if self.prior_rest_desc:
                rest.sort(reverse=True)
            win = CropWindow(px, py, *WINDOW_SIZES[first])
            local = self._call(win.box, cfg)
            if local is not None:
                hit, source = win.to_global(local), "pred%d" % first
            if hit is None:
                hit = self._call(None, cfg)
                source = "full" if hit is not None else None
            if hit is None:
                cx, cy = (px, py) if self.prior_miss_center else (af_x, af_y)
                for i in rest:
                    win = CropWindow(cx, cy, *WINDOW_SIZES[i])
                    local = self._call(win.box, cfg)
                    if local is not None:
                        hit, source = win.to_global(local), "win%d" % i
                        break
        else:
            hit = self._call(None, cfg)
            source = "full" if hit is not None else None
            if hit is None:
                idxs = self.cold_plan[min(self.miss_streak,
                                           len(self.cold_plan) - 1)]
                for i in idxs:
                    win = CropWindow(af_x, af_y, *WINDOW_SIZES[i])
                    local = self._call(win.box, cfg)
                    if local is not None:
                        hit, source = win.to_global(local), "win%d" % i
                        break
        if hit is None:
            self.miss_streak += 1
            if self.prior is not None or self.miss_streak > len(WINDOW_SIZES):
                self.input.on_failure()
            if self.miss_streak > 6 or not self.prior_confirmed:
                self.prior, self.prior_vel = None, (0, 0)
                self.prior_confirmed = False
            self.confirm.feed(None)
            return {"face": None, "confirmed": False, "source": None,
                    "eye_plan": [], "config": cfg}
        self.miss_streak = 0
        self.input.on_success()
        confirmed = self.confirm.feed(hit)
        if self.prior is not None:
            self.prior_vel = (hit.cx - self.prior.cx,
                              hit.cy - self.prior.cy)
        self.prior = hit
        self.prior_confirmed = confirmed
        plan = eye_search_plan(hit, self.eye_budget) if confirmed else []
        return {"face": hit, "confirmed": confirmed, "source": source,
                "eye_plan": plan, "config": cfg}


def make_scheduler_v19(detector):
    return ConditionalSchedulerV19(detector)


def make_tracking_v19():
    return TrackingLayerV19(V19Config())
