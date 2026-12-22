"""移植 irves3h 的 XP4 跟踪层（fuji-xp4-face PR #1，7f93058），含本地观测依赖。"""

from typing import NamedTuple

BASE_W, BASE_H = 640, 480


class Box(NamedTuple):
    """使用整数左上坐标、宽高及中心点。"""

    x: int
    y: int
    w: int
    h: int

    @property
    def cx(self):
        """水平中心。"""
        return self.x + self.w // 2

    @property
    def cy(self):
        """垂直中心。"""
        return self.y + self.h // 2


class FaceObs(NamedTuple):
    """原有 SDK 已发布的脸。"""

    box: Box
    confirmed: bool = True


class EyeObs(NamedTuple):
    """图像左右眼标记及眼框。"""

    box: Box
    side: str = None


def clamp(v, a, b):
    """截到边界。"""
    return max(a, min(b, v))


def _dist2(x, y, u, v):
    """中心点距离平方。"""
    return (x - u) ** 2 + (y - v) ** 2


def overlap(a, b):
    """返回交集、并集面积。"""
    n = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x)) * max(
        0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
    )
    return n, a.w * a.h + b.w * b.h - n


def iou_at_least(a, b, n, m):
    """整数比较交并比。"""
    i, u = overlap(a, b)
    return i * m >= u * n


def _rdiv(a, n, d, rounding):
    """a*n/d 整数除：rounding=1 时四舍五入（负数对称），否则截断。"""
    v = a * n
    if not rounding:
        return int(v / d)
    return (v + d // 2) // d if v >= 0 else -((-v + d // 2) // d)


class V19Config:
    """保存跟踪状态与参数。"""

    __slots__ = (
        "max_tracks",
        "coast_max_frames",
        "gate_top_permille",
        "eye_w_min_permille",
        "eye_w_max_permille",
        "rescue_top_permille",
        "rescue_eye_w_max_permille",
        "rescue_dist_permille",
        "rescue_confirm_frames",
        "deadband_permille",
        "deadband_min",
        "deadband_max",
        "jump_permille",
        "jump_min",
        "jump_max",
        "rescue_vert_permille",
        "pseudo_eye_max_frames",
        "eye_rel_alpha_num",
        "eye_rel_alpha_den",
        "vel_alpha_num",
        "vel_alpha_den",
        "coast_decay_num",
        "coast_decay_den",
        "out_smooth_num",
        "out_smooth_den",
        "out_smooth_vel_comp",
        "pseudo_gate_permille",
        "pseudo_require_pair",
        "pseudo_sep_tol_permille",
        "strict_dist_permille",
        "assoc_size_penalty",
        "assoc_pred_iou_num",
        "assoc_cur_iou_num",
        "sibling_coast_permille",
        "retain_noeye_frames",
        "young_rescue",
        "young_rescue_pair",
        "pair_y_shrink_num",
        "pair_y_shrink_den",
        "pair_sep_shrink_num",
        "pair_sep_shrink_den",
        "pair_shrink_real_only",
        "rescue_smooth",
        "posture_coast_suppress",
        "absence_display_budget",
        "absence_fresh_display_bonus",
        "pseudo_decay_streak",
        "weak_face_solid",
        "weak_face_display_bonus",
        "adapt_smooth",
        "adapt_small_permille",
        "adapt_large_permille",
        "adapt_small_num",
        "adapt_small_den",
        "adapt_large_num",
        "adapt_large_den",
        "rel_adapt",
        "rel_small_num",
        "rel_small_den",
        "rel_large_num",
        "rel_large_den",
        "rel_adapt_permille",
        "adapt_axis",
        "round_smooth",
        "sib_dx_num",
        "sib_dx_den",
        "sib_dy_num",
        "sib_dy_den",
        "coast_blend_num",
        "coast_blend_den",
        "prior_fusion_num",
        "prior_fusion_den",
        "face_smooth",
        "face_small_permille",
        "face_small_num",
        "face_small_den",
        "face_large_permille",
        "vel_adapt",
        "vel_small_num",
        "vel_small_den",
        "vel_adapt_permille",
        "assign_optimal",
        "young_single_permille",
        "vel_comp_num",
        "vel_comp_den",
        "rel_mode",
        "vel_mode",
        "face_vel_smooth",
        "face_smooth2",
        "face_smooth3",
        "assign_lambda",
        "pair_round",
        "out_noise_gate",
        "out_noise_permille",
        "out_noise_num",
        "rel_noise_gate",
        "rel_noise_permille",
        "rel_eye_gate",
        "rel_eye_permille",
        "out_noise_alpha_num",
        "out_noise_alpha_den",
        "eye_ema_alpha_num",
        "eye_ema_alpha_den",
        "large_eye_gate",
        "large_eye_permille",
        "large_noise_num",
        "mid_clean_num",
        "face_round",
        "coast_round",
        "round_small",
        "rel_small_round",
        "rescue_alpha_num",
        "pair_common_num",
        "pair_common_den",
    )

    def __init__(
        self,
        max_tracks=8,
        coast_max_frames=6,
        gate_top_permille=650,
        eye_w_min_permille=40,
        eye_w_max_permille=450,
        rescue_top_permille=900,
        rescue_eye_w_max_permille=600,
        rescue_dist_permille=300,
        rescue_confirm_frames=1,
        deadband_permille=30,
        deadband_min=1,
        deadband_max=1,
        jump_permille=400,
        jump_min=12,
        jump_max=60,
        rescue_vert_permille=550,
        pseudo_eye_max_frames=2,
        eye_rel_alpha_num=1,
        eye_rel_alpha_den=2,
        vel_alpha_num=1,
        vel_alpha_den=2,
        coast_decay_num=7,
        coast_decay_den=8,
        out_smooth_num=5,
        out_smooth_den=8,
        out_smooth_vel_comp=1,
        pseudo_gate_permille=200,
        pseudo_require_pair=0,
        pseudo_sep_tol_permille=0,
        strict_dist_permille=300,
        assoc_size_penalty=0,
        assoc_pred_iou_num=1,
        assoc_cur_iou_num=3,
        sibling_coast_permille=150,
        retain_noeye_frames=2,
        young_rescue=1,
        young_rescue_pair=1,
        pair_y_shrink_num=3,
        pair_y_shrink_den=4,
        pair_sep_shrink_num=3,
        pair_sep_shrink_den=4,
        pair_shrink_real_only=0,
        rescue_smooth=1,
        posture_coast_suppress=1,
        absence_display_budget=2,
        absence_fresh_display_bonus=1,
        pseudo_decay_streak=2,
        weak_face_solid=1,
        weak_face_display_bonus=0,
        adapt_smooth=1,
        adapt_small_permille=28,
        adapt_large_permille=85,
        adapt_small_num=2,
        adapt_small_den=8,
        adapt_large_num=7,
        adapt_large_den=8,
        rel_adapt=1,
        rel_small_num=1,
        rel_small_den=4,
        rel_large_num=1,
        rel_large_den=2,
        rel_adapt_permille=45,
        adapt_axis=1,
        round_smooth=0,
        sib_dx_num=0,
        sib_dx_den=4,
        sib_dy_num=0,
        sib_dy_den=4,
        coast_blend_num=0,
        coast_blend_den=4,
        prior_fusion_num=0,
        prior_fusion_den=8,
        face_smooth=1,
        face_small_permille=40,
        face_small_num=4,
        face_small_den=8,
        face_large_permille=150,
        vel_adapt=0,
        vel_small_num=1,
        vel_small_den=4,
        vel_adapt_permille=40,
        assign_optimal=0,
        young_single_permille=0,
        vel_comp_num=1,
        vel_comp_den=1,
        rel_mode=0,
        vel_mode=2,
        face_vel_smooth=0,
        face_smooth2=0,
        face_smooth3=1,
        assign_lambda=0,
        pair_round=1,
        out_noise_gate=1,
        out_noise_permille=3,
        out_noise_num=4,
        rel_noise_gate=1,
        rel_noise_permille=60,
        rel_eye_gate=1,
        rel_eye_permille=35,
        out_noise_alpha_num=3,
        out_noise_alpha_den=4,
        eye_ema_alpha_num=1,
        eye_ema_alpha_den=4,
        large_eye_gate=1,
        large_eye_permille=45,
        large_noise_num=5,
        mid_clean_num=0,
        face_round=0,
        coast_round=1,
        round_small=0,
        rel_small_round=0,
        rescue_alpha_num=0,
        pair_common_num=0,
        pair_common_den=8,
    ):
        """初始化对应配置或轨迹状态。"""
        for k in self.__slots__:
            setattr(self, k, int(locals()[k]))


class _TrackV19:
    """保存跟踪状态与参数。"""

    __slots__ = (
        "tid",
        "face",
        "vel",
        "age",
        "coast",
        "eye_rel",
        "eye_size",
        "eye_coast",
        "eye_fresh",
        "eye_rescued",
        "prev_rescued",
        "fresh_box",
        "out_eye",
        "pending",
        "pending_streak",
        "rescue_streak",
        "rescue_pos",
        "eye_rescue_streak",
        "pseudo_streak",
        "rel_posture",
        "rebound",
        "absence_streak",
        "absence_fresh",
        "absence_weak",
        "coast_disp",
        "coast_disp_frame",
        "frame_no",
        "sm_center",
        "sm_offset",
        "prev_innov",
        "innov_ema",
        "innov_abs_ema",
    )

    def __init__(self, tid, face):
        """初始化对应配置或轨迹状态。"""
        self.tid, self.face = tid, face
        self.vel = (0, 0)
        self.age = 1
        self.coast = 0
        self.eye_rel, self.eye_size, self.eye_coast = {}, {}, {}
        self.eye_fresh, self.eye_rescued, self.prev_rescued = set(), set(), set()
        self.fresh_box = {}
        self.out_eye, self.pending, self.pending_streak = {}, {}, {}
        self.rescue_streak, self.rescue_pos = {}, {}
        self.eye_rescue_streak = {}
        self.pseudo_streak = 0
        self.rel_posture, self.rebound = set(), set()
        self.absence_streak = 0
        self.absence_fresh = 0
        self.absence_weak = 0
        self.coast_disp = {}
        self.coast_disp_frame = {}
        self.frame_no = 0
        self.sm_center = None
        self.sm_offset = (0, 0)
        self.prev_innov = (0, 0)
        self.innov_ema = (0, 0)
        self.innov_abs_ema = (0, 0)


class TrackingLayerV19:
    """软门控救回 + 速度滑行 + 自适应迟滞。输出形态同 V0，
    眼 source ∈ real|rescue|coast；rescue 单独计数、计 Recall
    （是真实候选）但报告须分开列；coast 永不计 Recall。"""

    retry_offset = False

    def __init__(self, config=None):
        """初始化对应配置或轨迹状态。"""
        self.distance_rejects = 0
        self.cfg = config or V19Config()
        self.tracks = []
        self.next_tid = 1
        self.stats = {
            "tracks_created": 0,
            "tracks_released": 0,
            "gated_eyes": 0,
            "rescued_eyes": 0,
            "coasted_frames": 0,
            "held_outputs": 0,
            "display_suppressed_frames": 0,
        }

    def reset(self):
        """清除历史轨迹。"""
        self.tracks, self.next_tid = [], 1

    def _gate(self, face, eye, top_permille, w_max_permille):
        """检查眼框范围和尺寸。"""
        if face.w <= 0 or eye.w <= 0:
            return False
        bottom = face.y + face.h * top_permille // 1000
        if not (face.x <= eye.cx < face.x + face.w and face.y <= eye.cy < bottom):
            return False
        wp = eye.w * 1000 // face.w
        return self.cfg.eye_w_min_permille <= wp <= w_max_permille

    def gate_eye(self, face, eye):
        """应用标准眼框门限。"""
        return self._gate(
            face, eye, self.cfg.gate_top_permille, self.cfg.eye_w_max_permille
        )

    def _rescue_gate(self, face, eye):
        """检查补救眼点的几何范围。"""
        return self._gate(
            face, eye, self.cfg.rescue_top_permille, self.cfg.rescue_eye_w_max_permille
        )

    @staticmethod
    def _side(face, eye):
        """取得眼侧。"""
        return eye.side or ("L" if eye.box.cx < face.cx else "R")

    def _absence_tick(self, tr, weak_near):
        """脸缺失一帧：推进 episode 计数与弱脸证据标记。"""
        tr.absence_streak += 1
        if weak_near:
            tr.absence_weak = 1

    def _display_allowed(self, tr, half_press):
        """显示/保留解耦：超显示预算只抑制快照，轨迹保留不变。
        半按时用户主动保持显示，不抑制。budget=0 为不限（关）。"""
        cfg = self.cfg
        if half_press or not cfg.absence_display_budget:
            return True
        budget = cfg.absence_display_budget
        if tr.absence_fresh:
            budget += cfg.absence_fresh_display_bonus
        if tr.absence_weak:
            budget += cfg.weak_face_display_bonus
        return tr.absence_streak <= budget

    def _emit(self, output, tr, snap, half_press):
        """按显示预算发布。"""
        if self._display_allowed(tr, half_press):
            output.append(snap)
        else:
            self.stats["display_suppressed_frames"] += 1

    def step(self, faces, eyes, half_press=False):
        """执行当帧人眼关联并输出轨迹。"""
        cfg = self.cfg
        self._frame_no = getattr(self, "_frame_no", 0) + 1
        face_obs = [
            (
                f
                if isinstance(f, FaceObs)
                else FaceObs(f[0], f[1]) if isinstance(f, tuple) else FaceObs(f)
            )
            for f in (faces or [])
        ]
        eye_obs = [e if isinstance(e, EyeObs) else EyeObs(e) for e in (eyes or [])]
        confirmed = [f for f in face_obs if f.confirmed]
        if not confirmed and not self.tracks:
            self.stats["gated_eyes"] += len(eye_obs)
            return []

        # 关联：预测中心距 + IoU  plausible（速度预测参与）
        pairs = []
        for fi, fo in enumerate(confirmed):
            for tr in self.tracks:
                px, py = tr.face.cx + tr.vel[0], tr.face.cy + tr.vel[1]
                pred = Box(
                    px - tr.face.w // 2, py - tr.face.h // 2, tr.face.w, tr.face.h
                )
                if iou_at_least(
                    fo.box, pred, cfg.assoc_pred_iou_num, 10
                ) or iou_at_least(fo.box, tr.face, cfg.assoc_cur_iou_num, 10):
                    cost = _dist2(fo.box.cx, fo.box.cy, px, py)
                    if cfg.assoc_size_penalty:
                        dw = fo.box.w - tr.face.w
                        cost += cfg.assoc_size_penalty * dw * dw
                    pairs.append((cost, tr.tid, fi, tr))
        pairs.sort(key=lambda t: (t[0], t[1], t[2]))
        matched, used = {}, set()
        for _d, tid, fi, _tr in pairs:
            if tid not in matched and fi not in used:
                matched[tid] = confirmed[fi]
                used.add(fi)
        new_tracks = []
        for fi, fo in enumerate(confirmed):
            if fi in used or half_press:
                continue
            if any(
                iou_at_least(fo.box, t.face, 3, 10) for t in self.tracks + new_tracks
            ):
                continue
            if len(self.tracks) + len(new_tracks) >= cfg.max_tracks:
                continue
            tr = _TrackV19(self.next_tid, fo.box)
            self.next_tid += 1
            new_tracks.append(tr)
            matched[tr.tid] = fo
            self.stats["tracks_created"] += 1
        all_tracks = self.tracks + new_tracks

        # V1.7 脸缺失原因信号：未确认弱脸候选落在预测脸位附近 =
        # 部分脸/低分响应（短暂缺失倾向），全无响应 = 真消失倾向。
        # 弱脸永不建轨迹、永不作真实观测，只调制显示层级/预算。
        weak_boxes = [f.box for f in face_obs if not f.confirmed]
        weak_near = {}
        if weak_boxes and (cfg.weak_face_solid or cfg.weak_face_display_bonus):
            for tr in all_tracks:
                if tr.tid in matched:
                    continue
                px, py = tr.face.cx + tr.vel[0], tr.face.cy + tr.vel[1]
                weak_near[tr.tid] = any(
                    abs(w.cx - px) <= tr.face.w // 2
                    and abs(w.cy - py) <= tr.face.h // 2
                    for w in weak_boxes
                )

        # V1.2 脸缺失帧眼更新（V1.3 沿用）：已确认轨迹头 pseudo_eye_max_frames 帧
        # 用速度预测脸框接眼（伪匹配只供眼分配，不算真实脸观测）
        pseudo_tids = set()
        for tr in all_tracks:
            if (
                tr.tid not in matched
                and tr.age >= 2
                and tr.eye_rel
                and tr.pseudo_streak < cfg.pseudo_eye_max_frames
                and not half_press
            ):
                px = clamp(tr.face.x + tr.vel[0], 0, BASE_W - tr.face.w)
                py = clamp(tr.face.y + tr.vel[1], 0, BASE_H - tr.face.h)
                matched[tr.tid] = FaceObs(Box(px, py, tr.face.w, tr.face.h), True)
                pseudo_tids.add(tr.tid)

        # 眼分配：严格门控优先；救回候选须近预测位 + 连续确认
        cand = []  # (is_rescue, cost, tid, eye_idx, track, side)
        for ei, eo in enumerate(eye_obs):
            for tr in all_tracks:
                fo = matched.get(tr.tid)
                if fo is None:
                    continue
                face, side = fo.box, self._side(fo.box, eo)
                if side in tr.eye_rel:
                    _ox, _oy = tr.sm_offset if cfg.face_smooth2 else (0, 0)
                    px = face.cx + _ox + tr.eye_rel[side][0]
                    py = face.cy + _oy + tr.eye_rel[side][1]
                else:
                    px = face.cx + (-face.w // 5 if side == "L" else face.w // 5)
                    py = face.y + face.h * 2 // 5
                cost = _dist2(eo.box.cx, eo.box.cy, px, py)
                if self.gate_eye(face, eo.box):
                    # V1.3 距离门（strict 300 / pseudo 200）：已绑眼时眼候选
                    # 须近预测眼位；伪更新帧可单独收紧（脸缺失时
                    # 预测脸框本身带误差，接进远处假眼/他人眼风险最高）
                    gate_p = cfg.strict_dist_permille
                    if tr.tid in pseudo_tids and cfg.pseudo_gate_permille:
                        gate_p = cfg.pseudo_gate_permille
                    if (
                        gate_p
                        and side in tr.eye_rel
                        and cost > (face.w * gate_p // 1000) ** 2
                        and not (
                            cfg.young_rescue
                            and side in tr.rel_posture
                            and tr.tid not in pseudo_tids
                        )
                    ):
                        self.distance_rejects += 1
                        # 仅单张真实脸、同侧有界偏移可走低优先级复核，严格候选优先。
                        if (
                            self.retry_offset
                            and len(confirmed) == 1
                            and tr.tid not in pseudo_tids
                            and cost * 4 <= face.w**2
                        ):
                            cand.append((2, cost, tr.tid, ei, tr, side))
                    else:
                        cand.append((0, cost, tr.tid, ei, tr, side))
                elif (
                    (tr.age >= 2 and side in tr.eye_rel)
                    or (cfg.young_rescue and side not in tr.eye_rel)
                ) and self._rescue_gate(face, eo.box):
                    # 各向异性：低头时眼位纵向漂移大、横向稳定，
                    # 故横向严、纵向宽（仍须连续确认防假眼）
                    maxdx = face.w * cfg.rescue_dist_permille // 1000
                    maxdy = face.h * cfg.rescue_vert_permille // 1000
                    if abs(eo.box.cx - px) <= maxdx and abs(eo.box.cy - py) <= maxdy:
                        cand.append((1, cost, tr.tid, ei, tr, side))
        cand.sort(key=lambda t: (t[0], t[1], t[2], t[3]))
        if cfg.assign_optimal and cand:
            # 眼分配最优匹配：最大基数、最小总代价（救回边大罚），
            # 替代贪心逐边占用；候选边少，分支定界枚举。
            best = [None]

            def _search(i, chosen, used_e, used_s, cost):
                """递归比较候选分配代价。"""
                if best[0] is not None and cfg.assign_lambda:
                    if (
                        cost - cfg.assign_lambda * (len(chosen) + len(cand) - i)
                        >= best[0][0]
                    ):
                        return
                if i == len(cand):
                    obj = cost - cfg.assign_lambda * len(chosen)
                    if best[0] is None or obj < best[0][0]:
                        best[0] = (obj, list(chosen))
                    return
                is_r, c, tid, ei, tr, side = cand[i]
                if ei not in used_e and (tid, side) not in used_s:
                    chosen.append(cand[i])
                    used_e.add(ei)
                    used_s.add((tid, side))
                    _search(
                        i + 1,
                        chosen,
                        used_e,
                        used_s,
                        cost
                        + c
                        + ((10**9 if not cfg.assign_lambda else 100) if is_r else 0),
                    )
                    chosen.pop()
                    used_e.discard(ei)
                    used_s.discard((tid, side))
                _search(i + 1, chosen, used_e, used_s, cost)

            _search(0, [], set(), set(), 0)
            cand = best[0][1] if best[0] else []
            cand.sort(key=lambda t: (t[0], t[1], t[2], t[3]))
        eyes_by_tid, used_eye = {}, set()
        for is_rescue, _c, tid, ei, tr, side in cand:
            if is_rescue == 2 and eyes_by_tid.get(tid):
                continue
            if ei in used_eye or side in eyes_by_tid.get(tid, {}):
                continue
            if is_rescue:
                pos = (eye_obs[ei].box.cx, eye_obs[ei].box.cy)
                prev = tr.rescue_pos.get(side)
                tol = max(6, matched[tid].box.w // 10)
                if (
                    prev
                    and abs(pos[0] - prev[0]) <= tol
                    and abs(pos[1] - prev[1]) <= tol
                ):
                    tr.rescue_streak[side] = tr.rescue_streak.get(side, 0) + 1
                else:
                    tr.rescue_streak[side] = 1
                tr.rescue_pos[side] = pos
                if tr.rescue_streak[side] < cfg.rescue_confirm_frames:
                    continue  # 未连续确认：不放行、眼仍可被他轨使用
                self.stats["rescued_eyes"] += 1
            eyes_by_tid.setdefault(tid, {})[side] = (eye_obs[ei].box, bool(is_rescue))
            used_eye.add(ei)
        self.stats["gated_eyes"] += len(eye_obs) - len(used_eye)

        if cfg.young_rescue and cfg.young_rescue_pair:
            by_tid = {tr.tid: tr for tr in all_tracks}
            for tid, fresh in list(eyes_by_tid.items()):
                tr = by_tid[tid]
                unbound = [
                    sd for sd, (_b, r) in fresh.items() if r and sd not in tr.eye_rel
                ]
                if unbound and len(fresh) < 2:
                    for sd in unbound:
                        # 单眼年轻救回守卫：眼须近 canonical 预测位
                        # （young_single_permille=0 时沿用双眼齐全要求）
                        keep = False
                        if cfg.young_single_permille and tid in matched:
                            fb_ = matched[tid].box
                            px_ = fb_.cx + (-fb_.w // 5 if sd == "L" else fb_.w // 5)
                            py_ = fb_.y + fb_.h * 2 // 5
                            b_ = fresh[sd][0]
                            keep = (
                                _dist2(b_.cx, b_.cy, px_, py_)
                                <= (fb_.w * cfg.young_single_permille // 1000) ** 2
                            )
                        if not keep:
                            del fresh[sd]
                            self.stats["gated_eyes"] += 1
        # V1.3 伪更新整组守卫（默认关，扫过不采纳）：双眼齐全 / 眼距一致。
        # 不过守卫的伪轨迹整组丢弃新鲜眼，走正常滑行（不续命）。
        if pseudo_tids and (cfg.pseudo_require_pair or cfg.pseudo_sep_tol_permille):
            by_tid = {tr.tid: tr for tr in all_tracks}
            for tid in list(pseudo_tids):
                fresh = eyes_by_tid.get(tid, {})
                if not fresh:
                    continue
                tr = by_tid[tid]
                drop = bool(cfg.pseudo_require_pair and len(fresh) < 2)
                if (
                    not drop
                    and cfg.pseudo_sep_tol_permille
                    and len(fresh) == 2
                    and "L" in tr.eye_rel
                    and "R" in tr.eye_rel
                ):
                    sep = abs(fresh["R"][0].cx - fresh["L"][0].cx)
                    want = abs(tr.eye_rel["R"][0] - tr.eye_rel["L"][0])
                    tol = max(4, tr.face.w * cfg.pseudo_sep_tol_permille // 1000)
                    drop = abs(sep - want) > tol
                if drop:
                    self.stats["gated_eyes"] += len(fresh)
                    eyes_by_tid[tid] = {}

        if self.retry_offset:
            # 连续复核只允许相邻帧累计。
            for tr in all_tracks:
                for side in list(tr.rescue_streak):
                    if not eyes_by_tid.get(tr.tid, {}).get(side, (None, False))[1]:
                        tr.rescue_streak.pop(side)
                        tr.rescue_pos.pop(side, None)
        survivors, output = [], []
        for tr in all_tracks:
            fo = matched.get(tr.tid)
            if fo is not None and tr.tid in pseudo_tids:
                fresh = eyes_by_tid.get(tr.tid, {})
                if fresh:
                    tr.rebound = set()
                    tr.pseudo_streak += 1
                    self._absence_tick(tr, weak_near.get(tr.tid, False))
                    tr.absence_fresh = 1
                    tr.face = fo.box
                    tr.coast += 1
                    tr.eye_fresh = set(fresh)
                    tr.prev_rescued = tr.eye_rescued
                    tr.eye_rescued = {s for s, (_b, r) in fresh.items() if r}
                    tr.fresh_box = {s: b for s, (b, _r) in fresh.items()}
                    tr.eye_rescue_streak = {
                        s: tr.rescue_streak.get(s, 0)
                        for s, (_b, r) in fresh.items()
                        if r
                    }
                    for side, (ebox, rescued) in fresh.items():
                        tr.eye_coast[side] = 0
                    self._age_eyes(tr)
                    survivors.append(tr)
                    # 显示衰减：伪更新第 decay 帧起淡显，弱脸证据恢复实心；
                    # 位置仍新鲜计召回，驱动合焦恒关（沿用伪更新纪律）
                    tier = "solid"
                    if (
                        cfg.pseudo_decay_streak
                        and tr.pseudo_streak >= cfg.pseudo_decay_streak
                        and not (cfg.weak_face_solid and tr.absence_weak)
                    ):
                        tier = "decayed"
                    snap = self._snapshot(tr, "real", half_press, tier)
                    snap["pseudo_face"] = True
                    for e in snap["eyes"].values():
                        e["drive_new_focus"] = False
                    snap["drive_new_focus"] = False
                    self._emit(output, tr, snap, half_press)
                else:
                    # 伪匹配无眼命中：不续命，走正常滑行计数
                    tr.pseudo_streak = cfg.pseudo_eye_max_frames
                    self._absence_tick(tr, weak_near.get(tr.tid, False))
                    if tr.coast < cfg.coast_max_frames and tr.eye_rel:
                        tr.eye_fresh, tr.eye_rescued = set(), set()
                        tr.coast += 1
                        vx, vy = tr.vel
                        tr.face = Box(
                            clamp(tr.face.x + vx, 0, BASE_W - tr.face.w),
                            clamp(tr.face.y + vy, 0, BASE_H - tr.face.h),
                            tr.face.w,
                            tr.face.h,
                        )
                        tr.vel = (
                            _rdiv(
                                vx,
                                cfg.coast_decay_num,
                                cfg.coast_decay_den,
                                cfg.coast_round,
                            ),
                            _rdiv(
                                vy,
                                cfg.coast_decay_num,
                                cfg.coast_decay_den,
                                cfg.coast_round,
                            ),
                        )
                        self._age_eyes(tr)
                        self.stats["coasted_frames"] += 1
                        if tr.eye_rel:
                            survivors.append(tr)
                            self._emit(
                                output,
                                tr,
                                self._snapshot(tr, "coast", half_press, "ghost"),
                                half_press,
                            )
                        else:
                            self.stats["tracks_released"] += 1
                    else:
                        self.stats["tracks_released"] += 1
            elif fo is not None:
                tr.pseudo_streak = 0
                tr.absence_streak = 0
                tr.absence_fresh = 0
                tr.absence_weak = 0
                _prev_coast = tr.coast
                dx, dy = fo.box.cx - tr.face.cx, fo.box.cy - tr.face.cy
                if tr.age >= 1 and tr.coast == 0:
                    vn, vd = cfg.vel_alpha_num, cfg.vel_alpha_den
                    if cfg.vel_adapt:
                        innov = max(abs(dx - tr.vel[0]), abs(dy - tr.vel[1]))
                        if innov * 1000 <= fo.box.w * cfg.vel_adapt_permille:
                            vn, vd = cfg.vel_small_num, cfg.vel_small_den
                    if cfg.vel_mode == 0 and not cfg.vel_adapt:
                        tr.vel = (
                            int((tr.vel[0] * (vd - vn) + dx * vn) / vd),
                            int((tr.vel[1] * (vd - vn) + dy * vn) / vd),
                        )
                    else:
                        tr.vel = (
                            tr.vel[0]
                            + _rdiv(dx - tr.vel[0], vn, vd, cfg.vel_mode == 2),
                            tr.vel[1]
                            + _rdiv(dy - tr.vel[1], vn, vd, cfg.vel_mode == 2),
                        )
                tr.face, tr.coast = fo.box, 0
                if cfg.face_smooth and tr.age >= 2 and not _prev_coast:
                    # 脸框创新自适应平滑：预测位=上帧脸心+速度；小创新
                    # 多为脸框抖动，强平滑；大创新为真实位移，全跟随。
                    # 只平滑脸心（宽高用观测），眼位/滑行/偏移同用平滑脸心。
                    pcx = fo.box.cx - dx + tr.vel[0]
                    pcy = fo.box.cy - dy + tr.vel[1]
                    innov = max(abs(fo.box.cx - pcx), abs(fo.box.cy - pcy))
                    # V1.9 脸框噪声估计：创新绝对值 EMA（alpha 1/2
                    # 四舍五入），供输出平滑/偏移阈值噪声门判
                    # 速度预测可靠性；只读估计，不改脸框本身。
                    tr.innov_abs_ema = (
                        tr.innov_abs_ema[0]
                        + _rdiv(
                            innov - tr.innov_abs_ema[0],
                            cfg.out_noise_alpha_num,
                            cfg.out_noise_alpha_den,
                            1,
                        ),
                        0,
                    )
                    if innov * 1000 <= fo.box.w * cfg.face_small_permille:
                        fn, fd = cfg.face_small_num, cfg.face_small_den
                    elif innov * 1000 >= fo.box.w * cfg.face_large_permille:
                        fn, fd = 1, 1
                    else:
                        fn, fd = 6, 8
                    if cfg.face_smooth3:
                        # 创新方向一致性门：创新同号持续=真实加速/滞后，
                        # 全跟随；创新符号交替=脸框抖动，强平滑。
                        ix, iy = fo.box.cx - pcx, fo.box.cy - pcy
                        px_, py_ = tr.prev_innov
                        if (ix * px_ > 0 and abs(ix) >= abs(iy)) or (
                            iy * py_ > 0 and abs(iy) > abs(ix)
                        ):
                            fn, fd = 1, 1
                        tr.prev_innov = (ix, iy)
                    ncx = pcx + _rdiv(fo.box.cx - pcx, fn, fd, cfg.face_round)
                    ncy = pcy + _rdiv(fo.box.cy - pcy, fn, fd, cfg.face_round)
                    if cfg.face_vel_smooth:
                        sdx = ncx - (fo.box.cx - dx)
                        sdy = ncy - (fo.box.cy - dy)
                        vn2, vd2 = cfg.vel_alpha_num, cfg.vel_alpha_den
                        tr.vel = (
                            tr.vel[0] + _rdiv(sdx - tr.vel[0], vn2, vd2, 0),
                            tr.vel[1] + _rdiv(sdy - tr.vel[1], vn2, vd2, 0),
                        )
                    tr.face = Box(
                        ncx - fo.box.w // 2, ncy - fo.box.h // 2, fo.box.w, fo.box.h
                    )
                    fo = FaceObs(tr.face, True)
                if cfg.face_smooth2:
                    ocx, ocy = fo.box.cx, fo.box.cy
                    if tr.sm_center is None:
                        tr.sm_center = (ocx, ocy)
                    else:
                        pcx = tr.sm_center[0] + tr.vel[0]
                        pcy = tr.sm_center[1] + tr.vel[1]
                        innov = max(abs(ocx - pcx), abs(ocy - pcy))
                        if innov * 1000 <= fo.box.w * cfg.face_small_permille:
                            fn, fd = cfg.face_small_num, cfg.face_small_den
                        elif innov * 1000 >= fo.box.w * cfg.face_large_permille:
                            fn, fd = 1, 1
                        else:
                            fn, fd = 6, 8
                        tr.sm_center = (
                            pcx + _rdiv(ocx - pcx, fn, fd, 0),
                            pcy + _rdiv(ocy - pcy, fn, fd, 0),
                        )
                    tr.sm_offset = (tr.sm_center[0] - ocx, tr.sm_center[1] - ocy)
                tr.age += 1
                fresh = eyes_by_tid.get(tr.tid, {})
                tr.eye_fresh = set(fresh)
                tr.prev_rescued = tr.eye_rescued
                tr.eye_rescued = {s for s, (_b, r) in fresh.items() if r}
                tr.fresh_box = {s: b for s, (b, _r) in fresh.items()}
                tr.eye_rescue_streak = {
                    s: tr.rescue_streak.get(s, 0) for s, (_b, r) in fresh.items() if r
                }
                tr.rebound = set()
                for side, (ebox, rescued) in fresh.items():
                    if rescued and cfg.young_rescue and side not in tr.eye_rel:
                        tr.eye_rel[side] = (
                            ebox.cx
                            - (
                                tr.sm_center[0]
                                if cfg.face_smooth2 and tr.sm_center
                                else fo.box.cx
                            ),
                            ebox.cy
                            - (
                                tr.sm_center[1]
                                if cfg.face_smooth2 and tr.sm_center
                                else fo.box.cy
                            ),
                        )
                        tr.rel_posture.add(side)
                        tr.eye_size[side] = (ebox.w, ebox.h)
                    if not rescued and side in tr.rel_posture:
                        tr.eye_rel[side] = (
                            ebox.cx
                            - (
                                tr.sm_center[0]
                                if cfg.face_smooth2 and tr.sm_center
                                else fo.box.cx
                            ),
                            ebox.cy
                            - (
                                tr.sm_center[1]
                                if cfg.face_smooth2 and tr.sm_center
                                else fo.box.cy
                            ),
                        )
                        tr.rel_posture.discard(side)
                        tr.rebound.add(side)
                        tr.eye_size[side] = (ebox.w, ebox.h)
                    elif not rescued:
                        # 救回是临时姿态，不污染 canonical 眼-脸偏移
                        _rcx = (
                            tr.sm_center[0]
                            if cfg.face_smooth2 and tr.sm_center
                            else fo.box.cx
                        )
                        _rcy = (
                            tr.sm_center[1]
                            if cfg.face_smooth2 and tr.sm_center
                            else fo.box.cy
                        )
                        new_rel = (ebox.cx - _rcx, ebox.cy - _rcy)
                        old_rel = tr.eye_rel.get(side)
                        en, ed = cfg.eye_rel_alpha_num, cfg.eye_rel_alpha_den
                        if cfg.rel_adapt and old_rel is not None:
                            innov = max(
                                abs(new_rel[0] - old_rel[0]),
                                abs(new_rel[1] - old_rel[1]),
                            )
                            # V1.9 双噪声门：脸框抖或眼创新 EMA 大时
                            # 阈值退回 rel_noise_permille(60) 慢更新
                            # 护 canonical，干净时才用 45 快跟随。
                            _rp = cfg.rel_adapt_permille
                            if (
                                cfg.rel_noise_gate
                                and tr.innov_abs_ema[0] * 1000
                                > fo.box.w * cfg.out_noise_permille
                            ):
                                _rp = cfg.rel_noise_permille
                            if (
                                cfg.rel_eye_gate
                                and tr.innov_ema[0] * 1000
                                > fo.box.h * cfg.rel_eye_permille
                            ):
                                _rp = cfg.rel_noise_permille
                            tr.innov_ema = (
                                tr.innov_ema[0]
                                + _rdiv(
                                    innov - tr.innov_ema[0],
                                    cfg.eye_ema_alpha_num,
                                    cfg.eye_ema_alpha_den,
                                    1,
                                ),
                                0,
                            )
                            if innov * 1000 <= fo.box.h * _rp:
                                en, ed = cfg.rel_small_num, cfg.rel_small_den
                            else:
                                en, ed = cfg.rel_large_num, cfg.rel_large_den
                        if old_rel is None:
                            tr.eye_rel[side] = new_rel
                        elif cfg.rel_mode == 0 and not cfg.rel_adapt:
                            tr.eye_rel[side] = (
                                (old_rel[0] * (ed - en) + new_rel[0] * en) // ed,
                                (old_rel[1] * (ed - en) + new_rel[1] * en) // ed,
                            )
                        else:
                            _rr = cfg.rel_mode == 2 or (
                                cfg.rel_small_round
                                and en == cfg.rel_small_num
                                and ed == cfg.rel_small_den
                            )
                            tr.eye_rel[side] = (
                                old_rel[0]
                                + _rdiv(new_rel[0] - old_rel[0], en, ed, _rr),
                                old_rel[1]
                                + _rdiv(new_rel[1] - old_rel[1], en, ed, _rr),
                            )
                        tr.eye_size[side] = (ebox.w, ebox.h)
                    tr.eye_coast[side] = 0
                self._age_eyes(tr)
                survivors.append(tr)
                output.append(self._snapshot(tr, "real", half_press))
            elif tr.coast < cfg.coast_max_frames and tr.eye_rel:
                tr.eye_fresh, tr.eye_rescued = set(), set()
                tr.coast += 1
                self._absence_tick(tr, weak_near.get(tr.tid, False))
                # 速度外推滑行：逐帧衰减 7/8（V1.3 扫过已饱和），有界不飞出
                vx, vy = tr.vel
                nx = clamp(tr.face.x + vx, 0, BASE_W - tr.face.w)
                ny = clamp(tr.face.y + vy, 0, BASE_H - tr.face.h)
                tr.face = Box(nx, ny, tr.face.w, tr.face.h)
                tr.vel = (
                    _rdiv(
                        vx, cfg.coast_decay_num, cfg.coast_decay_den, cfg.coast_round
                    ),
                    _rdiv(
                        vy, cfg.coast_decay_num, cfg.coast_decay_den, cfg.coast_round
                    ),
                )
                self._age_eyes(tr)
                self.stats["coasted_frames"] += 1
                if tr.eye_rel:
                    survivors.append(tr)
                    self._emit(
                        output,
                        tr,
                        self._snapshot(tr, "coast", half_press, "ghost"),
                        half_press,
                    )
                else:
                    self.stats["tracks_released"] += 1
            elif (
                cfg.retain_noeye_frames
                and not tr.eye_rel
                and tr.coast < cfg.retain_noeye_frames
            ):
                tr.eye_fresh, tr.eye_rescued = set(), set()
                tr.coast += 1
                self._absence_tick(tr, weak_near.get(tr.tid, False))
                vx, vy = tr.vel
                tr.face = Box(
                    clamp(tr.face.x + vx, 0, BASE_W - tr.face.w),
                    clamp(tr.face.y + vy, 0, BASE_H - tr.face.h),
                    tr.face.w,
                    tr.face.h,
                )
                tr.vel = (
                    _rdiv(
                        vx, cfg.coast_decay_num, cfg.coast_decay_den, cfg.coast_round
                    ),
                    _rdiv(
                        vy, cfg.coast_decay_num, cfg.coast_decay_den, cfg.coast_round
                    ),
                )
                survivors.append(tr)
                self._emit(
                    output,
                    tr,
                    self._snapshot(tr, "coast", half_press, "ghost"),
                    half_press,
                )
            else:
                self.stats["tracks_released"] += 1
        self.tracks = survivors
        return output

    def _age_eyes(self, tr):
        """清除过期眼点。"""
        for side in list(tr.eye_rel):
            if side in tr.eye_fresh:
                tr.eye_coast[side] = 0
            else:
                tr.eye_coast[side] = tr.eye_coast.get(side, 0) + 1
                if tr.eye_coast[side] > self.cfg.coast_max_frames:
                    for d in (
                        tr.eye_rel,
                        tr.eye_size,
                        tr.out_eye,
                        tr.pending,
                        tr.pending_streak,
                        tr.eye_coast,
                        tr.rescue_streak,
                        tr.rescue_pos,
                    ):
                        d.pop(side, None)
                    tr.rel_posture.discard(side)
                    tr.rebound.discard(side)

    def _smooth_alpha(self, tr, innov):
        """创新自适应平滑档位：小创新强平滑压抖、大创新弱平滑跟随。"""
        cfg = self.cfg
        if not cfg.adapt_smooth:
            return cfg.out_smooth_num, cfg.out_smooth_den
        if innov * 1000 <= tr.face.w * cfg.adapt_small_permille:
            # V1.9 脸框噪声门：脸创新 EMA 大=速度预测不可靠，
            # 小档平滑退回 out_noise_num/den(4/8，V1.7 值)，
            # 干净时才用强平滑 3/8。
            if (
                cfg.out_noise_gate
                and tr.innov_abs_ema[0] * 1000 > tr.face.w * cfg.out_noise_permille
            ):
                return cfg.out_noise_num, cfg.adapt_small_den
            return cfg.adapt_small_num, cfg.adapt_small_den
        if innov * 1000 >= tr.face.w * cfg.adapt_large_permille:
            # V1.9 大档眼噪声门（采纳）：眼创新 EMA 大
            # 时大创新多为眼抖，弱平滑退回中档压抖。
            if (
                cfg.large_eye_gate
                and tr.innov_ema[0] * 1000 > tr.face.h * cfg.large_eye_permille
            ):
                return cfg.large_noise_num, cfg.adapt_large_den
            return cfg.adapt_large_num, cfg.adapt_large_den
        # V1.9 中档干净强平滑（默认关，扫过不采纳）：预测干净时
        # 中档由 5/8 降 mid_clean_num/8，脸抖时保持 5/8。
        if (
            cfg.mid_clean_num
            and tr.innov_abs_ema[0] * 1000 <= tr.face.w * cfg.out_noise_permille
        ):
            return cfg.mid_clean_num, cfg.out_smooth_den
        return cfg.out_smooth_num, cfg.out_smooth_den

    def _hysteresis(self, tr, side, cx, cy, half_press):
        """处理死区和异常跳变。"""
        cfg = self.cfg
        deadband = clamp(
            tr.face.w * cfg.deadband_permille // 1000,
            cfg.deadband_min,
            cfg.deadband_max,
        )
        jump = clamp(tr.face.w * cfg.jump_permille // 1000, cfg.jump_min, cfg.jump_max)
        prev = tr.out_eye.get(side)
        if prev is None:
            tr.out_eye[side] = (cx, cy)
            return cx, cy, False, False
        if half_press:
            return prev[0], prev[1], False, True
        dx, dy = cx - prev[0], cy - prev[1]
        if abs(dx) < deadband and abs(dy) < deadband:
            tr.pending.pop(side, None)
            tr.pending_streak.pop(side, None)
            self.stats["held_outputs"] += 1
            return prev[0], prev[1], True, False
        if abs(dx) > jump or abs(dy) > jump:
            # 方向与轨迹速度一致：快移跟随，1 帧确认；否则 2 帧
            vx, vy = tr.vel
            aligned = dx * vx + dy * vy > 0 and abs(vx) + abs(vy) >= 4
            need = 1 if aligned else 2
            pend = tr.pending.get(side)
            if pend and abs(cx - pend[0]) < deadband and abs(cy - pend[1]) < deadband:
                tr.pending_streak[side] = tr.pending_streak.get(side, 0) + 1
            else:
                tr.pending[side] = (cx, cy)
                tr.pending_streak[side] = 1
            if tr.pending_streak[side] < need:
                self.stats["held_outputs"] += 1
                return prev[0], prev[1], True, False
        # V1.3 输出平滑（采纳 alpha=5/8）：守卫已按实测值判完，
        # 接受后才平滑。预测位 = 上帧输出 + 轨迹速度（速度补偿，
        # 恒速不滞后）；输出 = 预测位 + alpha*(实测-预测位)。
        vx, vy = tr.vel if cfg.out_smooth_vel_comp else (0, 0)
        vx = _rdiv(vx, cfg.vel_comp_num, cfg.vel_comp_den, cfg.round_smooth)
        vy = _rdiv(vy, cfg.vel_comp_num, cfg.vel_comp_den, cfg.round_smooth)
        px, py = prev[0] + vx, prev[1] + vy
        if cfg.adapt_axis:
            snx, sdx = self._smooth_alpha(tr, abs(cx - px))
            sny, sdy = self._smooth_alpha(tr, abs(cy - py))
            cx = px + _rdiv(cx - px, snx, sdx, cfg.round_smooth)
            cy = py + _rdiv(cy - py, sny, sdy, cfg.round_smooth)
        else:
            sn, sd = self._smooth_alpha(tr, max(abs(cx - px), abs(cy - py)))
            if sn < sd:
                _rs = cfg.round_smooth or (
                    cfg.round_small and sn == cfg.adapt_small_num
                )
                cx = px + _rdiv(cx - px, sn, sd, _rs)
                cy = py + _rdiv(cy - py, sn, sd, _rs)
        tr.out_eye[side] = (cx, cy)
        tr.pending.pop(side, None)
        tr.pending_streak.pop(side, None)
        return cx, cy, False, False

    def _snapshot(self, tr, source, half_press, tier="solid"):
        """生成显示坐标与合焦许可。"""
        cfg = self.cfg
        eyes_out = {}
        sib_delta = {}
        if cfg.sibling_coast_permille:
            for side in tr.eye_rel:
                other = "R" if side == "L" else "L"
                if (
                    side not in tr.eye_fresh
                    and other in tr.eye_fresh
                    and other in tr.fresh_box
                    and other in tr.eye_rel
                ):
                    fb = tr.fresh_box[other]
                    dx = fb.cx - (
                        tr.face.cx
                        + (tr.sm_offset[0] if cfg.face_smooth2 else 0)
                        + tr.eye_rel[other][0]
                    )
                    dy = fb.cy - (
                        tr.face.cy
                        + (tr.sm_offset[1] if cfg.face_smooth2 else 0)
                        + tr.eye_rel[other][1]
                    )
                    ax = _rdiv(dx, cfg.sib_dx_num, cfg.sib_dx_den, cfg.round_smooth)
                    if abs(dy) > tr.face.h * cfg.sibling_coast_permille // 1000:
                        ay = dy
                    else:
                        ay = _rdiv(dy, cfg.sib_dy_num, cfg.sib_dy_den, cfg.round_smooth)
                    sib_delta[side] = (ax, ay)
        for side in sorted(tr.eye_rel):
            if (
                cfg.posture_coast_suppress
                and side in tr.rel_posture
                and side not in tr.eye_fresh
            ):
                continue
            dx, dy = tr.eye_rel[side]
            _ox, _oy = tr.sm_offset if cfg.face_smooth2 else (0, 0)
            raw = (tr.face.cx + _ox + dx, tr.face.cy + _oy + dy)
            fresh = side in tr.eye_fresh
            if fresh and side in tr.fresh_box:
                fb = tr.fresh_box[side]
                raw = (fb.cx, fb.cy)
                if cfg.prior_fusion_num and side in tr.eye_rel:
                    # 先验融合：实测眼位与脸+偏移先验加权（先验占比小），
                    # 两路噪声部分独立时压方差；救回姿态帧先验失效不用
                    if side not in tr.eye_rescued and side not in tr.rel_posture:
                        prx = tr.face.cx + _ox + tr.eye_rel[side][0]
                        pry = tr.face.cy + _oy + tr.eye_rel[side][1]
                        raw = (
                            raw[0]
                            + _rdiv(
                                prx - raw[0],
                                cfg.prior_fusion_num,
                                cfg.prior_fusion_den,
                                cfg.round_smooth,
                            ),
                            raw[1]
                            + _rdiv(
                                pry - raw[1],
                                cfg.prior_fusion_num,
                                cfg.prior_fusion_den,
                                cfg.round_smooth,
                            ),
                        )
            if not fresh:
                eye_source = "coast"
                sd_ = sib_delta.get(side, (0, 0))
                cx, cy = raw[0] + sd_[0], raw[1] + sd_[1]
                if (
                    cfg.coast_blend_num
                    and tr.coast_disp_frame.get(side) == self._frame_no - 1
                ):
                    # 滑行过渡混合：上帧显示+速度预测与脸+偏移预测加权，
                    # 压新鲜->滑行切换跳变（权重为上帧预测占比）
                    qx = tr.coast_disp[side][0] + tr.vel[0]
                    qy = tr.coast_disp[side][1] + tr.vel[1]
                    cx += _rdiv(
                        qx - cx,
                        cfg.coast_blend_num,
                        cfg.coast_blend_den,
                        cfg.round_smooth,
                    )
                    cy += _rdiv(
                        qy - cy,
                        cfg.coast_blend_num,
                        cfg.coast_blend_den,
                        cfg.round_smooth,
                    )
                tr.out_eye[side] = raw
                tr.coast_disp[side] = (cx, cy)
                tr.coast_disp_frame[side] = self._frame_no
                held = frozen = False
            else:
                eye_source = "rescue" if side in tr.eye_rescued else "real"
                if (
                    eye_source == "rescue"
                    or side in tr.prev_rescued
                    or side in tr.rebound
                ) and not half_press:
                    if (
                        cfg.rescue_smooth
                        and eye_source == "rescue"
                        and side in tr.prev_rescued
                        and side in tr.out_eye
                    ):
                        prev = tr.out_eye[side]
                        px, py = prev[0] + tr.vel[0], prev[1] + tr.vel[1]
                        if cfg.adapt_axis:
                            snx, sdx = self._smooth_alpha(tr, abs(raw[0] - px))
                            sny, sdy = self._smooth_alpha(tr, abs(raw[1] - py))
                            cx = px + _rdiv(raw[0] - px, snx, sdx, cfg.round_smooth)
                            cy = py + _rdiv(raw[1] - py, sny, sdy, cfg.round_smooth)
                        else:
                            if cfg.rescue_alpha_num:
                                sn, sd = cfg.rescue_alpha_num, 8
                            else:
                                sn, sd = self._smooth_alpha(
                                    tr, max(abs(raw[0] - px), abs(raw[1] - py))
                                )
                            cx = px + _rdiv(raw[0] - px, sn, sd, cfg.round_smooth)
                            cy = py + _rdiv(raw[1] - py, sn, sd, cfg.round_smooth)
                        tr.out_eye[side] = (cx, cy)
                        held, frozen = False, False
                    else:
                        tr.out_eye[side] = raw
                        cx, cy, held, frozen = raw[0], raw[1], False, False
                else:
                    cx, cy, held, frozen = self._hysteresis(
                        tr, side, raw[0], raw[1], half_press
                    )
            w, h = tr.eye_size.get(
                side, (max(4, tr.face.w // 8), max(3, tr.face.h // 16))
            )
            counts = eye_source in ("real", "rescue")
            eyes_out[side] = {
                "box": Box(cx - w // 2, cy - h // 2, w, h),
                "center": (cx, cy),
                "source": eye_source,
                "counts_for_recall": counts,
                "display_tier": tier,
                "display_decayed": tier != "solid",
                # 救回首帧只显示不驱动合焦，连续第 2 帧才驱动，
                # 防单帧假眼拉风箱（标定后算法优化，指标口径不变）
                "drive_new_focus": counts
                and not frozen
                and (eye_source == "real" or tr.eye_rescue_streak.get(side, 0) >= 2),
                "coast_frames": tr.eye_coast.get(side, 0),
                "held": held,
                "frozen": frozen,
            }
        if (
            (cfg.pair_y_shrink_num or cfg.pair_sep_shrink_num)
            and "L" in eyes_out
            and "R" in eyes_out
            and eyes_out["L"]["source"] in ("real", "rescue")
            and eyes_out["R"]["source"] in ("real", "rescue")
            and (
                not cfg.pair_shrink_real_only
                or (
                    eyes_out["L"]["source"] == "real"
                    and eyes_out["R"]["source"] == "real"
                )
            )
            and "L" in tr.eye_rel
            and "R" in tr.eye_rel
        ):
            el, er = eyes_out["L"], eyes_out["R"]
            lx, ly = el["center"]
            rx, ry = er["center"]
            if cfg.pair_y_shrink_num:
                excess = (ry - ly) - (tr.eye_rel["R"][1] - tr.eye_rel["L"][1])
                adj = _rdiv(
                    excess,
                    cfg.pair_y_shrink_num,
                    cfg.pair_y_shrink_den,
                    cfg.round_smooth or cfg.pair_round,
                )
                ly += adj // 2
                ry -= adj - adj // 2
            if cfg.pair_sep_shrink_num:
                excess = (rx - lx) - (tr.eye_rel["R"][0] - tr.eye_rel["L"][0])
                adj = _rdiv(
                    excess,
                    cfg.pair_sep_shrink_num,
                    cfg.pair_sep_shrink_den,
                    cfg.round_smooth or cfg.pair_round,
                )
                lx += adj // 2
                rx -= adj - adj // 2
            if cfg.pair_common_num:
                # V1.9 双眼共模收缩（默认关，扫过爆误差不采纳）：双眼共同
                # 偏离脸+canonical 偏移预测的部分按比例拉回，
                # 差模收缩管几何、共模管共同噪声/姿态。
                _ox, _oy = tr.sm_offset if cfg.face_smooth2 else (0, 0)
                pcx2 = tr.face.cx + _ox + (tr.eye_rel["L"][0] + tr.eye_rel["R"][0]) // 2
                pcy2 = tr.face.cy + _oy + (tr.eye_rel["L"][1] + tr.eye_rel["R"][1]) // 2
                ax = _rdiv(
                    (lx + rx) // 2 - pcx2,
                    cfg.pair_common_num,
                    cfg.pair_common_den,
                    cfg.pair_round,
                )
                ay = _rdiv(
                    (ly + ry) // 2 - pcy2,
                    cfg.pair_common_num,
                    cfg.pair_common_den,
                    cfg.pair_round,
                )
                lx -= ax
                rx -= ax
                ly -= ay
                ry -= ay
            for e, side, (cx, cy) in ((el, "L", (lx, ly)), (er, "R", (rx, ry))):
                w, h = e["box"].w, e["box"].h
                e["center"] = (cx, cy)
                e["box"] = Box(cx - w // 2, cy - h // 2, w, h)
                tr.out_eye[side] = (cx, cy)
        for _sd, _e in eyes_out.items():
            if _e["source"] in ("real", "rescue"):
                tr.coast_disp[_sd] = _e["center"]
                tr.coast_disp_frame[_sd] = self._frame_no
        real_face = source == "real"
        return {
            "tid": tr.tid,
            "face": Box(tr.face.x, tr.face.y, tr.face.w, tr.face.h),
            "source": source,
            "counts_for_recall": real_face,
            "display_tier": tier,
            "drive_new_focus": real_face and bool(eyes_out),
            "coast_frames": tr.coast,
            "identity_key": None,
            "eyes": eyes_out,
        }
