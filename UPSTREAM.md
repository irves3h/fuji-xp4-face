# 来源与许可

2026-12-08从GFX100S主研究工作区提取，目录对应关系如下：

| 本项目 | 研究工作区来源 |
|---|---|
| `src/` | `tools/xp4-face-rust/src/` |
| `strategies/` | `adapters/face-detector/native_xp4_af3*`、`native_xp4_170*` |
| `firmware/` | `adapters/face-detector/` 中XP4接入、空槽补救与独立眼搜索代码 |
| `integrations/gfx100s-emulator/` | `adapters/gfx100s-emulator/v031/` |
| `tools/prepare_model.py` | 整理分类器描述解析、姿态路由及method-4解包；解包规则沿用公开固件工程 |

整合研究源码采用GPL-2.0-only，完整文本见根目录LICENSE。Kotlin模拟器适配包含 [moeKiwiSAMA/gfx100s-emulator v0.3.1](https://github.com/moeKiwiSAMA/gfx100s-emulator/tree/v0.3.1) 的MIT来源内容，原声明保存在 `integrations/gfx100s-emulator/LICENSE`。

既有GFX100S固件构建与FujiMod来源见 [gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware)。本项目模型准备从用户提供的GFX100S 2.13 DAT读取原厂分类器及预处理参数，生成数据保存在本地models目录。眼排序模型来自研究工作区的自研整数模型。

Rust依赖在Cargo.lock固定，当前直接依赖为serde和serde_json。FFmpeg、Clang、Kotlin及模拟器发行包由本地工具链提供。

主工作区继续研究；本目录维护可独立运行的公开源码快照。后续同步以功能和回归结果为单位提交。
