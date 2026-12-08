// SPDX-License-Identifier: GPL-2.0-only
//! 中文模块说明：独立的纯Rust XP4人脸检测库，串联预处理、候选扫描和最终脸记录整理。
pub mod detect;
pub mod model;
pub mod postprocess;
pub mod pyramid;
use model::{Job, Model};
use serde::{Deserialize, Serialize};
use std::{sync::Arc, time::Instant};

/// 中文类说明：完整检测输出及分阶段宿主耗时。
#[derive(Clone, Serialize, Deserialize)]
pub struct Detection {
    pub id: String,
    pub source_id: String,
    pub frame_id: usize,
    pub timestamp_ms: Option<f64>,
    pub candidates: Vec<detect::Candidate>,
    pub seeds: Vec<usize>,
    pub faces: Vec<postprocess::Face>,
    pub timing: Timing,
}
/// 中文类说明：单帧各计算阶段的毫秒记录。
#[derive(Clone, Serialize, Deserialize)]
pub struct Timing {
    pub preprocess_ms: f64,
    pub scan_ms: f64,
    pub postprocess_ms: f64,
    pub total_ms: f64,
}

/// 中文类说明：每个计算线程持有的检测工作对象，共享不可变原厂参数。
pub struct Detector {
    pub model: Arc<Model>,
}
impl Detector {
    /// 方法说明：绑定共享模型，按输入请求独立生成本帧结果。
    pub fn new(model: Arc<Model>) -> Self {
        Self { model }
    }
    /// 方法说明：完整执行一帧的原定点规则，记录三个计算阶段。
    pub fn detect(&mut self, job: &Job, luma: &[u8]) -> Detection {
        let start = Instant::now();
        let model = &self.model;
        let request = job.request.as_deref().unwrap_or(&model.request);
        let scales = detect::scales(model, request);
        let mut needed: Vec<usize> = scales.iter().flat_map(|&i| [i, i + 3, i + 6]).collect();
        needed.sort_unstable();
        needed.dedup();
        let images = pyramid::build(model, luma, job.width, job.height, job.scalar, &needed);
        let a = start.elapsed().as_secs_f64() * 1000.0;
        let next = Instant::now();
        let candidates = detect::run(model, request, &images, &scales);
        let b = next.elapsed().as_secs_f64() * 1000.0;
        let next = Instant::now();
        let postprocess = if model.empty_rescue {
            postprocess::run_with_rescue
        } else {
            postprocess::run
        };
        let (seeds, faces) = postprocess(
            model,
            &candidates,
            job.geometry.as_deref().unwrap_or(&model.geometry),
            job.weights.as_deref().unwrap_or(&model.weights),
            job.threshold.unwrap_or(model.threshold),
        );
        Detection {
            id: job.id.clone(),
            source_id: job.source_id.clone(),
            frame_id: job.frame_id.unwrap_or_default(),
            timestamp_ms: job.timestamp_ms,
            candidates,
            seeds,
            faces,
            timing: Timing {
                preprocess_ms: a,
                scan_ms: b,
                postprocess_ms: next.elapsed().as_secs_f64() * 1000.0,
                total_ms: start.elapsed().as_secs_f64() * 1000.0,
            },
        }
    }
}
