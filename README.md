# fuji-xp4-face

XP4人脸检测单元的行为级复刻、模拟器接口，以及GFX100S人脸／人眼优化源码。提供独立Rust库和CLI，可处理图片、视频、灰度及YYUV输入，适合研究原厂检测机制、比较参数和开发机内优化。

## 开始使用

基础依赖：Rust工具链、Python 3标准库。图片／视频解码另使用PATH中的FFmpeg；灰度、YYUV回放由Rust直接读取。

```powershell
cargo build --release --locked
python tools/prepare_model.py --dat "原厂固件目录/GXUP0004.DAT"
cargo run --release -- --input "素材目录/照片.jpg" --workers 4
cargo run --release -- --input "素材目录/视频.mp4" --fps 5 --limit 100 --workers 4 --output artifacts/video.jsonl
```

模型准备支持初代GFX100S 2.13，四线程解析分类表及60种姿态／倾角路由，生成本地的 `models/stock/model.json` 和 `banks.bin`。生成目录由Git忽略。用户提供的原厂DAT只读，图像素材路径由命令行指定。

默认请求执行640×480单次完整搜索，覆盖五姿态和十二倾角；原厂连续发现、确认与跟踪由模拟器中的固件或独立调度模块提供。

## 包含什么

| 目录 | 内容 |
|---|---|
| `src/` | Rust定点预处理、特征评分、级联扫描、候选和脸记录整理；CLI与库共用实现 |
| `strategies/` | 190主链输入策略、AF三窗调度与流式裁切缩放；周期重试候选独立保留 |
| `firmware/` | GFX100S原厂任务接入、几何回映、空槽补救、36窗缺眼补搜、快速眼采样与区域排序 |
| `integrations/gfx100s-emulator/` | v0.3.1模拟器的XP4 MMIO、DMA和两阶段完成接口 |
| `tools/` | 标准库模型导出、C／ARM构建、模拟器适配构建及结果对照 |
| `configs/` | 固件布局、几何参数、运行模块参数和自研眼排序模型 |

```mermaid
flowchart TD
    dat["用户提供原厂DAT"] --> export["Python标准库提取\n原表或A/C门槛−48"]
    export --> model["本地模型数据"]
    media["图片／视频／YYUV"] --> cli["Rust库与CLI"]
    model --> cli
    cli --> output["候选、脸框、分阶段耗时"]
    model --> hardware["模拟器XP4接口\nMMIO→评分→16槽／DMA→中断"]
    hardware --> stock["固件继续确认、跟踪\n眼搜索、选眼与AF"]
    c["可选C优化模块"] --> stock
    classDef data fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef compute fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef result fill:#dcfce7,stroke:#16a34a,color:#14532d
    class dat,model,media data
    class export,cli,hardware,c compute
    class output,stock result
```

## 对比与优化

保持默认模型作为基线，另生成A/C表门槛放宽48的候选：

```powershell
python tools/prepare_model.py --dat "原厂固件目录/GXUP0004.DAT" --profile ac48 --output models/ac48
cargo run --release -- --model models/ac48/model.json --input "素材目录" --workers 4 --output artifacts/ac48.json
```

CLI还支持 `--manifest jobs.json` 逐帧覆盖原厂请求、输入增益、几何、权重和门槛；格式见 [输入与输出](docs/接口与构建.md)。`--processes 4` 可选择四个常驻计算进程。

眼搜索固定200脸、347只可见眼的已有研究结果：原厂288点，36窗补搜与快速采样组合313点；参考眼落AF区域247→262，ARM指令量139.55百万→46.63百万。计时与版本范围见 [验证记录](docs/验证记录.md)。

周期重试调度位于 `native_xp4_af3_retry.*`，研究对照显示其收益低于既有调度，保留为可比较实验。原有连续调度位于 `native_xp4_af3_live.*`。

## 本地验证

```powershell
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
python tools/verify.py
```

验证工具生成四种灰度输入，分别通过四线程和四进程执行，比较完整候选、种子及脸记录。另支持显式传入外部素材清单和独立参考结果。

C调度库、ARM对象和模拟器覆盖JAR使用显式工具链参数构建，步骤见 [接口与构建](docs/接口与构建.md)。机内模块由现有GFX100S固件工程完成接点安装、链接、SD装载与功能合成。

项目来源与许可见 [UPSTREAM.md](UPSTREAM.md)，工作区提取记录及检查清单见 [验证记录](docs/验证记录.md)。
