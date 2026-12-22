"""irves3h PR 7f93058 中仅依赖跟踪模块的 20 项回归。"""

from tracking import TrackingLayerV19, V19Config, Box, FaceObs, EyeObs


def check(name, cond):
    """失败时输出原用例名。"""
    if not cond:
        raise AssertionError(name)


face = Box(200, 150, 120, 150)  # cx=260 cy=225
eyes = [EyeObs(Box(226, 205, 20, 10), "L"), EyeObs(Box(274, 205, 20, 10), "R")]
far_eyes = [EyeObs(Box(286, 205, 20, 10), "L"), EyeObs(Box(334, 205, 20, 10), "R")]

c = V19Config()
check(
    "配置采纳值",
    (
        c.adapt_small_num,
        c.adapt_small_permille,
        c.adapt_axis,
        c.large_eye_gate,
        c.large_eye_permille,
        c.large_noise_num,
        c.adapt_large_permille,
        c.coast_round,
        c.out_noise_alpha_num,
        c.out_noise_alpha_den,
    )
    == (2, 28, 1, 1, 45, 5, 85, 1, 3, 4),
)


def bound_layer(layer=None):
    """预热四次并返回已绑定轨迹。"""
    layer = layer or TrackingLayerV19()
    tid = None
    for _ in range(4):
        tid = layer.step([FaceObs(face, True)], eyes)[0]["tid"]
    return layer, tid


# 小档 2/8 + 脸框噪声门退回 4/8（V1.8 门沿用）
layer, tid = bound_layer()
tr = layer.tracks[0]
check("干净小档强平滑2/8", layer._smooth_alpha(tr, 1) == (2, 8))
tr.innov_abs_ema = (5, 0)
check("脸抖噪声门退回4/8", layer._smooth_alpha(tr, 1) == (4, 8))
tr.innov_abs_ema = (0, 0)
# 大档阈值 85‰：脸宽120，创新11（91‰）判大档 7/8，
# 眼创新 EMA 大（>45‰脸高=6.75）时退回 5/8
check("大档弱平滑7/8", layer._smooth_alpha(tr, 11) == (7, 8))
tr.innov_ema = (10, 0)
check("大档眼噪声门退回5/8", layer._smooth_alpha(tr, 11) == (5, 8))
check("眼噪声门不影响小档", layer._smooth_alpha(tr, 1) == (2, 8))

# 逐轴平滑：x 大创新弱平滑跟随、y 小创新强平滑压抖，互不拖累
layer, tid = bound_layer()
snap = layer.step(
    [FaceObs(face, True)],
    [EyeObs(Box(238, 206, 20, 10), "L"), EyeObs(Box(286, 206, 20, 10), "R")],
)[0]
# 实测 L 中心 (248,211)，预测 (236,210)：dx=12 大档 7/8 -> +10
# （截断 int(10.5)=10），dy=1 小档 2/8 -> int(0.25)=0；
# 双眼同跳 20px 会把眼噪声 EMA 顶过 45‰ 门退回 5/8（机制本身）
check("逐轴大创新轴跟随", snap["eyes"]["L"]["center"][0] >= 236 + 9)
check("逐轴小创新轴压抖", snap["eyes"]["L"]["center"][1] == 210)

# 滑行衰减舍入：速度 5 衰减 7/8，舍入 round(4.375)=4，
# 速度 6 -> round(5.25)=5；截断版同值，速度 4 -> round(3.5)=4
# 截断 3，构造滑行核速度不被截断多吃
layer = TrackingLayerV19()
for i in range(8):
    f = Box(100 + 4 * i, 150, 120, 150)
    e = [
        EyeObs(Box(126 + 4 * i, 205, 20, 10), "L"),
        EyeObs(Box(174 + 4 * i, 205, 20, 10), "R"),
    ]
    layer.step([FaceObs(f, True)], e)
check("恒速4速度到达", layer.tracks[0].vel[0] == 4)
layer.step([], [])
layer.step([], [])
layer.step([], [])
check("滑行衰减舍入保速", layer.tracks[0].vel[0] == 4)

# V1.8 回归：收缩舍入、显示衰减梯、半按、弱脸、速度固定点
layer, tid = bound_layer()
snap = layer.step(
    [FaceObs(face, True)],
    [EyeObs(Box(226, 204, 20, 10), "L"), EyeObs(Box(274, 206, 20, 10), "R")],
)[0]
dy_out = snap["eyes"]["R"]["center"][1] - snap["eyes"]["L"]["center"][1]
layer_old, _ = bound_layer(TrackingLayerV19(V19Config(pair_round=0)))
snap_old = layer_old.step(
    [FaceObs(face, True)],
    [EyeObs(Box(226, 204, 20, 10), "L"), EyeObs(Box(274, 206, 20, 10), "R")],
)[0]
dy_old = snap_old["eyes"]["R"]["center"][1] - snap_old["eyes"]["L"]["center"][1]
check("双眼收缩舍入修正更足", dy_out <= dy_old)
layer, tid = bound_layer()
s1 = layer.step([], eyes)[0]
s2 = layer.step([], eyes)[0]
s3 = layer.step([], eyes)[0]
s4 = layer.step([], eyes)
check("伪更新1实心", s1["display_tier"] == "solid")
check(
    "伪更新2衰减仍计召回不驱动",
    s2["display_tier"] == "decayed"
    and all(
        e["counts_for_recall"] and not e["drive_new_focus"] for e in s2["eyes"].values()
    ),
)
check("第3帧滑行幽灵", s3["source"] == "coast" and s3["display_tier"] == "ghost")
check("第4帧起静默保留", s4 == [] and len(layer.tracks) == 1)
layer, tid = bound_layer()
shown = [bool(layer.step([], eyes, half_press=True)) for _ in range(5)]
check("半按显示不抑制", all(shown))
layer, tid = bound_layer()
layer.step([FaceObs(face, False)], eyes)
check("弱脸证据恢复实心", layer.step([], eyes)[0]["display_tier"] == "solid")
check("弱脸单独不建轨迹", TrackingLayerV19().step([FaceObs(face, False)], eyes) == [])
check("无脸假眼对零输出", TrackingLayerV19().step([], eyes) == [])
layer, tid = bound_layer()
drive = False
for _ in range(8):
    snap = layer.step([], far_eyes)
    drive = drive or any(s["drive_new_focus"] for s in snap)
check("脸消失偏移眼不驱动合焦", not drive)

from algo_v19 import ConditionalSchedulerV19

log = []


def miss(b, cfg):
    """记录冷启动窗口宽度。"""
    log.append(None if b is None else b.w)


scheduler = ConditionalSchedulerV19(miss)
for expected in ([None, 404, 508], [None, 508], [None, 320, 404, 508]):
    log.clear()
    scheduler.run_frame(320, 240)
    check("冷启动窗序", log == expected)
scheduler = ConditionalSchedulerV19(
    lambda b, c: Box(300, 210, 40, 50) if b is None else None
)
check("首次观察", not scheduler.run_frame(320, 240)["confirmed"])
check("连续确认", scheduler.run_frame(320, 240)["confirmed"])
