// SPDX-License-Identifier: GPL-2.0-only
//! 中文模块说明：加载原厂XP4表和输入请求，运行期间共享只读模型。
use serde::{Deserialize, Serialize};
use std::{fs, path::Path};

/// 中文类说明：原厂一个分类表的坐标描述、查找评分与逐项门槛。
#[derive(Clone)]
pub struct Group {
    pub coordinates: Vec<u64>,
    pub lookup: Vec<i8>,
    pub thresholds: Vec<i16>,
}

/// 中文类说明：一个姿态和倾角所对应的50项、200项及完整长短表。
#[derive(Clone, Deserialize)]
pub struct Route {
    pub pose: u8,
    pub roll: u8,
    pub indices: Vec<usize>,
}

/// 中文类说明：二进制表的段位置描述。
#[derive(Deserialize)]
struct GroupSpec {
    features: usize,
    offsets: [usize; 3],
}

/// 中文类说明：离线导出的原厂尺寸、根采样相位与参数表。
#[derive(Deserialize)]
struct Spec {
    dimensions: Vec<[usize; 2]>,
    roots: Vec<[i64; 4]>,
    tone: Vec<u8>,
    gain: Vec<i64>,
    groups: Vec<GroupSpec>,
    routes: Vec<Route>,
    request: Vec<u8>,
    geometry: Vec<[u32; 3]>,
    weights: Vec<u32>,
    threshold: u32,
    margins: Vec<u32>,
    #[serde(default)]
    empty_rescue: bool,
}

/// 中文类说明：所有输入共享的完整XP4检测模型。
pub struct Model {
    pub dimensions: Vec<[usize; 2]>,
    pub roots: Vec<[i64; 4]>,
    pub tone: Vec<u8>,
    pub gain: Vec<i64>,
    pub groups: Vec<Group>,
    pub routes: Vec<Route>,
    pub request: Vec<u8>,
    pub geometry: Vec<[u32; 3]>,
    pub weights: Vec<u32>,
    pub threshold: u32,
    pub margins: Vec<u32>,
    pub empty_rescue: bool,
}
impl Model {
    /// 方法说明：一次读取模型描述和连续表数据，将数值转换为本机明确整数宽度。
    pub fn load(path: &Path) -> Result<Self, String> {
        let spec: Spec = serde_json::from_slice(&fs::read(path).map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
        let bytes = fs::read(path.with_file_name("banks.bin")).map_err(|e| e.to_string())?;
        let groups = spec
            .groups
            .iter()
            .map(|s| Group {
                coordinates: (0..s.features)
                    .map(|i| {
                        u64::from_le_bytes(
                            bytes[s.offsets[0] + i * 8..s.offsets[0] + i * 8 + 8]
                                .try_into()
                                .unwrap(),
                        )
                    })
                    .collect(),
                lookup: bytes[s.offsets[1]..s.offsets[1] + s.features * 128]
                    .iter()
                    .map(|&v| v as i8)
                    .collect(),
                thresholds: (0..s.features)
                    .map(|i| {
                        i16::from_le_bytes(
                            bytes[s.offsets[2] + i * 2..s.offsets[2] + i * 2 + 2]
                                .try_into()
                                .unwrap(),
                        )
                    })
                    .collect(),
            })
            .collect();
        Ok(Self {
            dimensions: spec.dimensions,
            roots: spec.roots,
            tone: spec.tone,
            gain: spec.gain,
            groups,
            routes: spec.routes,
            request: spec.request,
            geometry: spec.geometry,
            weights: spec.weights,
            threshold: spec.threshold,
            margins: spec.margins,
            empty_rescue: spec.empty_rescue,
        })
    }
}

/// 中文类说明：一路输入中的一帧，以及可选择覆盖的原厂工作参数。
#[derive(Clone, Serialize, Deserialize)]
pub struct Job {
    pub id: String,
    pub source_id: String,
    pub path: String,
    #[serde(default)]
    pub format: String,
    #[serde(default = "default_width")]
    pub width: usize,
    #[serde(default = "default_height")]
    pub height: usize,
    #[serde(default)]
    pub request: Option<Vec<u8>>,
    #[serde(default = "default_scalar")]
    pub scalar: u32,
    #[serde(default)]
    pub geometry: Option<Vec<[u32; 3]>>,
    #[serde(default)]
    pub weights: Option<Vec<u32>>,
    #[serde(default)]
    pub threshold: Option<u32>,
    #[serde(default)]
    pub frame_id: Option<usize>,
    #[serde(default)]
    pub timestamp_ms: Option<f64>,
}
/// 方法说明：固定检测输入默认宽度。
fn default_width() -> usize {
    640
}
/// 方法说明：固定检测输入默认高度。
fn default_height() -> usize {
    480
}
/// 方法说明：Q8单位亮度增益。
fn default_scalar() -> u32 {
    256
}

/// 中文类说明：输入任务清单，可同时包含多个来源。
#[derive(Serialize, Deserialize)]
pub struct Manifest {
    pub jobs: Vec<Job>,
}

/// 方法说明：读取原厂小端半字参数。
pub fn word16(bytes: &[u8], offset: usize) -> u16 {
    u16::from_le_bytes([bytes[offset], bytes[offset + 1]])
}
