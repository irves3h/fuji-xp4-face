# fuji-xp4-face

复刻富士XP4人脸检测流程，提供图片／视频检测CLI，以及人脸、人眼优化C代码。

**面向采用X-Processor 4的富士机型，提供可复用的检测算法、优化策略和固件适配参考。** 以GFX100S 2.13为现有实现样例，同代机型开发者可复用XP4检测复刻、AF三窗补搜、眼搜索优化及评测工具，再按目标固件适配分类表、输入格式、函数接点和内存布局。

可作为适配参考的同代XP4机型：

| 系列 | 机型，链接为富士官方处理器规格或介绍 |
|---|---|
| X系列 | [X-T3、X-T30、X-Pro3](https://www.fujifilm-x.com/en-gb/special/masters_of_microsite/masters_of_design.php)、[X-T4](https://www.fujifilm.com.hk/news/n20200428_1.pdf#page=5)、[X100V](https://www.fujifilm-x.com/en-us/news/introducing-the-fujifilm-x100v/)、[X-T30 II](https://www.fujifilm-x.com/global/products/cameras/x-t30-ii/)、[X-E4](https://www.fujifilm-x.com/en-us/news/fujifilm-announces-new-fujifilm-x-e4-mirrorless-camera/)、[X-S10](https://www.fujifilm-x.com/en-ph/news/fujifilm-introduces-x-s10-mirrorless-digital-camera/) |
| GFX系列 | [GFX100](https://www.fujifilm-x.com/en-gb/special/masters_of_microsite/masters_of_design.php)、[GFX100S](https://www.fujifilm-x.com/en-us/products/cameras/gfx100s/)、[GFX50S II](https://www.fujifilm-x.com/global/products/cameras/gfx50s-ii/) |

## 原厂与 v34 对比

**同一批 340 张照片，原厂策略找到脸的有 203 张，v34 有 321 张，多了 118 张。** 在 38 段有脸视频中，找到目标的片段从 17 段增加到 34 段。

以下是 GFX100S 2.13 的电脑离线回放结果。原厂基线使用 XP4 检测复刻和原厂处理流程，v34 使用相同素材和标注，从正常首搜开始。统计的是检测框命中标注目标的情况，镜头合焦率需另行实拍评测。

| 测试项目 | 原厂策略 | v34 | 变化 |
|---|---:|---:|---:|
| 照片有检出／340 张 | 203（59.7%） | **321（94.4%）** | +118 张 |
| 其中 Cos 子集有检出／200 张 | 110（55.0%） | **183（91.5%）** | +73 张 |
| 前 5 次请求内检出／340 张 | 198 | 254 | +56 张 |
| 照片仅在标注外出框／27,200 次请求 | 321 | 1,533 | +1,212 次 |
| 快速换图后找到目标／24 次 | 3 | 21 | +18 次 |
| 慢速换图后找到目标／24 次 | 3 | 24 | +21 次 |
| 视频找到目标／38 段 | 17（44.7%） | **34（89.5%）** | +17 段 |
| 视频正确出框／1,520 帧 | 406（26.7%） | **1,010（66.4%）** | +604 帧 |
| 视频仅在标注外出框 | 55 | 80 | +25 帧 |
| 视频出框后中断 | 58 | 43 | −15 次 |

每张照片独立发起 80 次请求，至少一次匹配标注就算检出。快翻、慢翻每张分别停留 10、24 次请求，正序、倒序和随机各统计 8 次切换。视频取 38 段有脸素材，每段 40 帧。仅标注外表示有框但没有命中标注目标。中断按同一片段内从命中变为未命中计数。

[340 张逐图对照](docs/原厂与v34照片.csv) · [换图与视频逐段对照](docs/原厂与v34换图视频.csv)

## 从 v33 到 v34，换人后找回目标更快了吗？

v34 增加第四窗，用眼点辅助找脸。画面变化时优先恢复全图搜索，长期没有通过确认的候选会被释放。**已有跟踪目标时，快速换图后前 5 次请求内找回目标的次数从 15 次增加到 19 次。** 同时，视频中的跟踪中断次数增加，仍需改善连续性。

下表各列按 v33 → v34 排列。视频命中按 38 段有脸素材统计，帧数和中断汇总包含另外 6 段无脸素材。

| 起始状态与场景 | 命中 | 前 5 次命中 | 正确帧 | 仅标注外帧 | 中断次数 |
|---|---:|---:|---:|---:|---:|
| 跟踪中快翻 | 15 → 23 | 15 → 19 | 106 → 149 | 6 → 7 | 8 → 13 |
| 跟踪中慢翻 | 22 → 24 | 15 → 20 | 312 → 438 | 5 → 8 | 17 → 19 |
| 跟踪中视频 | 33 → 33 | 26 → 29 | 976 → 1033 | 176 → 165 | 27 → 32 |
| 正常首搜快翻 | 21 → 21 | 14 → 16 | 100 → 111 | 12 → 11 | 9 → 11 |
| 正常首搜慢翻 | 24 → 24 | 14 → 12 | 376 → 380 | 7 → 16 | 25 → 26 |
| 正常首搜视频 | 33 → 34 | 28 → 28 | 1005 → 1010 | 206 → 199 | 37 → 43 |

[完整测试说明](docs/v34.md) · [按换图顺序分组](docs/V34对照.csv) · [逐段结果](docs/连续换图和视频.csv)

## 优化了什么

| 部分 | 做法 | 对应代码 |
|---|---|---|
| 人脸发现 | 调整姿态搜索和检测输入的亮度、Gamma、相位；跟踪时保持成功配置 | [输入策略](strategies/native_xp4_170.c) |
| 小脸补搜 | 围绕AF点选择三档裁切，放大后交给原厂检测器；检出后保持当前窗口跟踪 | [AF三窗调度](strategies/native_xp4_af3_live.c) |
| 第四窗与换人重捕 | 单眼引导搜索，双眼交叉确认，场景变化时恢复全图搜索 | [第四窗](firmware/native_xp4_fourth.h)、[场景变化](firmware/native_xp4_scene.h)、[候选筛选](firmware/native_xp4_trust.h)、[重试](firmware/native_xp4_recovery.h) |
| 候选利用 | A/C分类表门槛调整，以及原厂空候选池的DMA评分余量补救 | [模型准备](tools/prepare_model.py)、[空槽补救](firmware/native_xp4_empty_rescue.c) |
| 缺眼补搜 | 36工作窗搜索后，仅对缺失眼追加40窗搜索 | [眼搜索范围](firmware/native_eye_window36.c) |
| 眼搜索提速 | 复用旋转与坐标计算、零滚转直接采样，使用轻量整数模型辅助选择眼区域 | [眼采样与排序](firmware/native_eye_flow.c) |

机内接入沿用原厂人脸／人眼开关、自动／左眼／右眼选择，以及AF和镜头控制。

```mermaid
flowchart LR
    image["当前检测帧"] --> search["全图搜索／AF附近三窗补搜"]
    search --> face["原厂XP4找脸与确认"]
    face --> map["局部坐标回映原图"]
    map --> eye["眼搜索优化"]
    eye --> af["原厂选眼与AF"]
    classDef input fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef change fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef stock fill:#dcfce7,stroke:#16a34a,color:#14532d
    class image input
    class search,map,eye change
    class face,af stock
```

## 历史评测与沿用的眼搜索结果

以下为早期全图与 AF 三窗实验的独立记录。v34 的人脸成绩以页首配对测试为准。v34 沿用此前的眼搜索核，347 只可见眼的测试单独统计。

人脸对照原厂策略与全图优化＋AF三窗组合，运行XP4复刻评分和原厂ARM后处理，AF点固定在标注目标附近。Cos照片200张，每张80次请求；Cos基准视频44个片段、每段40个采样帧，其中38段有脸、6段无脸。另用3226张WIDER FACE图，每图40次请求，验证通用人脸覆盖。

| 指标 | 早期原厂基线 | 早期优化组合 |
|---|---:|---:|
| Cos照片：找到脸的图片数／200 | 110（55.0%） | 185（92.5%） |
| Cos照片：标注目标外出框请求数 | 210 | 1037 |
| Cos视频：找到目标的有脸片段／38 | 21（55.3%） | 34（89.5%） |
| Cos视频：正确出框帧／1520有脸帧 | 479（31.5%） | 950（62.5%） |
| Cos视频：出框后掉检次数 | 59 | 33 |
| WIDER：检出人脸的图片数／3226 | 1430 | 2288 |
| WIDER：人脸正确发布比例 | 85.93% | 79.50% |
| 找到眼点数／347 | 288 | 313 |
| 标注眼落入AF区域／347 | 247 | 262 |
| 眼搜索总ARM指令／百万 | 139.55 | 46.63 |
| 双眼搜索中位耗时／ms | 0.306 | 0.053 |

人眼使用固定200张人脸、347只可见眼，执行原厂与优化后的ARM搜索代码；耗时来自QEMU Cortex-A7环境，范围为给定脸框后的双眼搜索核。照片覆盖按观察期间至少一次匹配标注统计，视频掉检按相邻采样帧由匹配转为未匹配计数。人脸优化增加了检出覆盖，标注目标外出框也有所增加。

## 怎么运行

准备Rust、Python 3和FFmpeg，以及GFX100S 2.13原厂 `GXUP0004.DAT`。模型提取使用Python标准库，图片／视频由FFmpeg解码。

```powershell
cargo build --release --locked
python tools/prepare_model.py --dat "原厂固件目录/GXUP0004.DAT"
cargo run --release -- --input "照片.jpg" --workers 4
cargo run --release -- --input "视频.mp4" --fps 5 --limit 100 --workers 4 --output artifacts/video.jsonl
```

CLI运行独立Rust人脸检测，输出候选、脸框和分阶段耗时。生成的模型与结果保存在本地 `models/`、`artifacts/`。

选择A/C门槛放宽48的模型：

```powershell
python tools/prepare_model.py --dat "原厂固件目录/GXUP0004.DAT" --profile ac48
cargo run --release -- --model models/ac48/model.json --input "照片.jpg" --workers 4
```

## 源码怎么用

- `src/`：独立Rust检测库与CLI。
- `strategies/`：输入策略、AF三窗状态机和裁切缩放C代码。
- `firmware/`：原厂任务接入、脸眼坐标回映及眼搜索优化C代码。
- `integrations/`：GFX100S模拟器的XP4寄存器、DMA及中断适配。

其他机型可复用三窗与缩放算法，并适配检测输入、AF区域、完成反馈、历史状态和坐标回映。具体入口及编译方法见 [开发与适配](docs/开发与适配.md)，来源和许可见 [UPSTREAM.md](UPSTREAM.md)。
