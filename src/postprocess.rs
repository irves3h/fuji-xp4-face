// SPDX-License-Identifier: GPL-2.0-only
//! 中文模块说明：按原厂尺度／姿态选峰及整数邻域融合生成最终脸框。
use crate::{detect::Candidate, model::Model};
use serde::{Deserialize, Serialize};

/// 中文类说明：投影后的原候选与Q6合成评分。
#[derive(Clone)]
struct Projected {
    index: usize,
    x: u32,
    y: u32,
    fused: u32,
}

/// 中文类说明：原厂脸记录中供评测及显示使用的字段。
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Face {
    pub scale: u8,
    pub roll: u8,
    pub pose: u8,
    pub score: u32,
    pub position_q7: [u32; 2],
    pub xywh: [f64; 4],
    pub support: u32,
}

/// 方法说明：按投影后的32方窗口计算原IoU抑制规则。
fn overlap(a: &Projected, b: &Projected, rows: &[Candidate], geometry: &[[u32; 3]]) -> f64 {
    let side_a = geometry[rows[a.index].scale as usize][0] as f64 / 8.0;
    let side_b = geometry[rows[b.index].scale as usize][0] as f64 / 8.0;
    let ax = a.x as f64 / 128.0;
    let ay = a.y as f64 / 128.0;
    let bx = b.x as f64 / 128.0;
    let by = b.y as f64 / 128.0;
    let area = ((ax + side_a).min(bx + side_b) - ax.max(bx)).max(0.0)
        * ((ay + side_a).min(by + side_b) - ay.max(by)).max(0.0);
    area / (side_a * side_a + side_b * side_b - area)
}

/// 方法说明：同分保持DMA顺序，依次选取不与已有峰重叠的候选。
fn suppress(
    indices: &[usize],
    projected: &[Projected],
    rows: &[Candidate],
    geometry: &[[u32; 3]],
    fused: bool,
) -> Vec<usize> {
    let mut sorted = indices.to_vec();
    sorted.sort_by_key(|&i| {
        std::cmp::Reverse(if fused {
            projected[i].fused
        } else {
            rows[i].score_a as u32
        })
    });
    let mut peaks: Vec<usize> = Vec::new();
    for i in sorted {
        if !peaks
            .iter()
            .any(|&j| overlap(&projected[i], &projected[j], rows, geometry) > 0.3)
        {
            peaks.push(i);
        }
    }
    peaks
}

/// 方法说明：按首次出现顺序分尺度、再分姿态选峰，最后按Q6合成评分竞争16槽。
fn seeds(
    rows: &[Candidate],
    projected: &[Projected],
    geometry: &[[u32; 3]],
    threshold: u32,
) -> Vec<usize> {
    let mut active: Vec<usize> = (0..rows.len()).collect();
    for stage in 0..2 {
        let mut groups: Vec<(u8, Vec<usize>)> = Vec::new();
        for &i in &active {
            let key = if stage == 0 {
                rows[i].scale
            } else {
                rows[i].pose
            };
            if let Some((_, items)) = groups.iter_mut().find(|(k, _)| *k == key) {
                items.push(i)
            } else {
                groups.push((key, vec![i]));
            }
        }
        active = groups
            .iter()
            .flat_map(|(_, items)| suppress(items, projected, rows, geometry, false))
            .collect();
    }
    suppress(&active, projected, rows, geometry, true)
        .into_iter()
        .filter(|&i| rows[i].pose <= 4 && projected[i].fused >= threshold)
        .take(16)
        .collect()
}

/// 方法说明：复现原厂025AB9B0的加权门槛、归一化邻域和位置／尺度平均，输出原始Q7位置。
// 原厂算法在支持数为零时保留种子字段，按原有分支执行。
#[allow(clippy::manual_checked_ops)]
pub fn run(
    model: &Model,
    rows: &[Candidate],
    geometry: &[[u32; 3]],
    weights: &[u32],
    threshold: u32,
) -> (Vec<usize>, Vec<Face>) {
    run_internal(model, rows, geometry, weights, threshold, false)
}

/// 方法说明：空种子池时按相机C模块的原门槛及1/8余量补入最高融合分候选。
pub fn run_with_rescue(
    model: &Model,
    rows: &[Candidate],
    geometry: &[[u32; 3]],
    weights: &[u32],
    threshold: u32,
) -> (Vec<usize>, Vec<Face>) {
    run_internal(model, rows, geometry, weights, threshold, true)
}

/// 方法说明：原厂融合规则共用同一实现，补救开关仅决定空池的种子来源。
#[allow(clippy::manual_checked_ops)]
fn run_internal(
    model: &Model,
    rows: &[Candidate],
    geometry: &[[u32; 3]],
    weights: &[u32],
    threshold: u32,
    rescue: bool,
) -> (Vec<usize>, Vec<Face>) {
    let projected: Vec<Projected> = rows
        .iter()
        .enumerate()
        .map(|(index, r)| {
            let g = geometry[r.scale as usize];
            let family = if r.pose == 0 {
                0
            } else if r.pose <= 2 {
                1
            } else {
                2
            };
            Projected {
                index,
                x: (g[0] * r.grid_x as u32 + g[1]) >> 1,
                y: (g[0] * r.grid_y as u32 + g[2]) >> 1,
                fused: (weights[family * 2] * r.score_a as u32
                    + weights[family * 2 + 1] * r.score_b as u32)
                    >> 6,
            }
        })
        .collect();
    let mut selected = seeds(rows, &projected, geometry, threshold);
    if rescue
        && selected.is_empty()
        && let Some(best) = projected
            .iter()
            .filter(|p| {
                rows[p.index].pose <= 4
                    && p.fused >= threshold
                    && p.fused.wrapping_sub(threshold).wrapping_shl(3) >= threshold
            })
            .min_by(|a, b| b.fused.cmp(&a.fused).then(a.index.cmp(&b.index)))
    {
        selected.push(best.index);
    }
    let mut faces = Vec::with_capacity(selected.len());
    for &index in &selected {
        let seed = &rows[index];
        let point = &projected[index];
        let mut scale = seed.scale;
        let mut x = point.x;
        let mut y = point.y;
        let mut support = 0u32;
        if x != 0 && y != 0 {
            let cx = (x.wrapping_mul(10000) / 640) >> 7;
            let cy = (y.wrapping_mul(10000) / 480) >> 7;
            let margin = model.margins[seed.scale as usize];
            let low_x = cx.wrapping_sub(margin);
            let high_x = cx + margin;
            let low_y = cy.wrapping_sub(margin);
            let high_y = cy + margin;
            let mut sx = 0u32;
            let mut sy = 0u32;
            let mut ss = 0u32;
            for row in rows {
                if row.pose > 4 {
                    continue;
                }
                let family = if row.pose == 0 {
                    0
                } else if row.pose <= 2 {
                    1
                } else {
                    2
                };
                let wa = weights[family * 2].wrapping_mul(10000) >> 6;
                let wb = weights[family * 2 + 1].wrapping_mul(10000) >> 6;
                let score = wa
                    .wrapping_mul(row.score_a as u32)
                    .wrapping_add(wb.wrapping_mul(row.score_b as u32));
                if score < threshold.wrapping_mul(10000) {
                    continue;
                }
                let g = geometry[row.scale as usize];
                let step = ((g[0] as u64 * 10000) >> 8) as u32;
                let rx = step
                    .wrapping_mul(row.grid_x as u32)
                    .wrapping_add(((g[1] as u64 * 10000) >> 8) as u32);
                let ry = step
                    .wrapping_mul(row.grid_y as u32)
                    .wrapping_add(((g[2] as u64 * 10000) >> 8) as u32);
                let nx = rx / 640;
                let ny = ry / 480;
                if nx < low_x || nx > high_x || ny < low_y || ny > high_y {
                    continue;
                }
                sx = sx.wrapping_add(rx);
                sy = sy.wrapping_add(ry);
                ss = ss.wrapping_add(row.scale as u32 * 10000);
                support += 1;
            }
            if support > 0 {
                scale = ((ss / support + 5000) / 10000) as u8;
                x = ((sx / support) as u64 * 128 / 10000) as u32;
                y = (((sy / support) as u64 * 128 / 10000) as u32) & 65535;
            }
        }
        let side = geometry[scale as usize][0] as f64 / 8.0;
        faces.push(Face {
            scale,
            roll: seed.roll,
            pose: seed.pose,
            score: point.fused,
            position_q7: [x, y],
            xywh: [x as f64 / 128.0, y as f64 / 128.0, side, side],
            support,
        });
    }
    (selected, faces)
}
