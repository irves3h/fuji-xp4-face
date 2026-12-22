# V1.9 跟踪与 AF-C
保留 irves3h 的跟踪和条件窗口顺序。独立模块使用标准库，默认固定输入、局部原像素坐标和双帧确认。历史 V1.1 至 V1.8 对照依赖由当前三路回放替代。V1.8 的逐项等价测试需要原作者历史源码。

在本目录运行 python test_algo_v19.py 和 python -m unittest -v。连续跟踪使用 continuous.Continuous，输入 ms 为毫秒，cut 表示切景，enabled 为检测开关，locked 为 AF-S 合焦状态。原始跟踪类保持半按行为，Continuous 的 AF-C 半按保留人物优先级并持续更新。

使用 python bench_algo_v19.py inputs.json video.json 运行六线程对比，结果在输入旁的 p0_result.json。输入是按素材名索引的序列，video 表示视频，每条为 [目标框或空值, [[人脸 xywh, 右眼和左眼 xyxy], ...]]。video.json 的 frames 每帧含 cut 字段。眼点为整图坐标。个人素材和运行结果保留在本地。
