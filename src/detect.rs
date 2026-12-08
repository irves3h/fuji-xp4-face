// SPDX-License-Identifier: GPL-2.0-only
//! 中文模块说明：纯Rust实现四模式特征、原LUT级联、姿态竞争及多尺度候选生成。
use crate::{
    model::{Group, Model, word16},
    pyramid::Plane,
};
use serde::{Deserialize, Serialize};

/// 中文类说明：XP4原始8字节候选对应的语义字段。
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct Candidate {
    pub scale: u8,
    pub pose: u8,
    pub roll: u8,
    pub grid_x: u16,
    pub grid_y: u16,
    pub score_a: i32,
    pub score_b: i32,
}

/// 方法说明：按原联合量化规则将单分量放入对应符号和幅度桶。
#[inline(always)]
fn bucket(v: i32, bins: i32, raw: i32) -> i32 {
    match bins {
        1 => 0,
        2 => (raw >= 0) as i32,
        3 => {
            if v < 0 {
                0
            } else if v > 0 {
                2
            } else {
                1
            }
        }
        _ => {
            if raw >= 0 {
                2 + (v >= 2) as i32
            } else {
                1 - (v <= -2) as i32
            }
        }
    }
}

/// 方法说明：计算模式0／2／3的整数差，或模式1二倍差分所用的联合LUT索引。
#[inline(always)]
fn address(raw: [i32; 3], half: bool) -> usize {
    let values = if half { raw.map(|v| (v + 1) >> 1) } else { raw };
    let [a, b, c] = values;
    let maximum = a.abs().max(b.abs()).max(c.abs());
    if maximum == 0 {
        return if half { (raw[0] >= 0) as usize } else { 1 };
    }
    let band = if maximum < 2 {
        1
    } else if maximum < 4 {
        2
    } else {
        3
    };
    let threshold = 1 << (band - 1);
    let after = band + 1;
    let signs = if half { raw } else { values };
    let result = if a.abs() >= threshold {
        [0, 8, 36, 96][band as usize]
            + (a >= 0) as i32 * after * after
            + bucket(b, after, signs[1]) * after
            + bucket(c, after, signs[2])
    } else if b.abs() >= threshold {
        [0, 4, 24, 72][band as usize]
            + (b >= 0) as i32 * band * after
            + bucket(a, band, signs[0]) * after
            + bucket(c, after, signs[2])
    } else {
        [0, 2, 16, 54][band as usize]
            + (c >= 0) as i32 * band * band
            + bucket(a, band, signs[0]) * band
            + bucket(b, band, signs[1])
    };
    result as usize
}

/// 方法说明：读取四位图层，模式2／3按原规则计算横向／纵向三点均值。
#[inline(always)]
fn sample(p: &Plane, x: usize, y: usize, mode: usize) -> i32 {
    let center = p.pixels[y * p.stride + x] as i32;
    match mode {
        2 => {
            (p.pixels[y * p.stride + x.saturating_sub(1)] as i32
                + center
                + p.pixels[y * p.stride + (x + 1).min(p.width - 1)] as i32)
                / 3
        }
        3 => {
            (p.pixels[y.saturating_sub(1) * p.stride + x] as i32
                + center
                + p.pixels[(y + 1).min(p.height - 1) * p.stride + x] as i32)
                / 3
        }
        _ => center,
    }
}

/// 方法说明：按ROI分层原点、原表顺序评分，首个门槛不通过时立即返回。
#[inline]
fn classify(
    group: &Group,
    limit: usize,
    planes: &[Plane],
    roi: [usize; 2],
    xy: [usize; 2],
) -> Option<i32> {
    let mut score = 0;
    for feature in 0..limit {
        let word = group.coordinates[feature];
        let level = ((word >> 60) & 3) as usize;
        let mode = (word >> 62) as usize;
        let p = &planes[level];
        let ox = (roi[0] >> level) + (xy[0] >> level);
        let oy = (roi[1] >> level) + (xy[1] >> level);
        let mut s = [0; 6];
        for pair in 0..3 {
            let shift = pair * 20;
            s[pair * 2] = sample(
                p,
                ox + ((word >> shift) & 31) as usize,
                oy + ((word >> (shift + 5)) & 31) as usize,
                mode,
            );
            s[pair * 2 + 1] = sample(
                p,
                ox + ((word >> (shift + 10)) & 31) as usize,
                oy + ((word >> (shift + 15)) & 31) as usize,
                mode,
            );
        }
        let values = if mode == 1 {
            [
                s[1] + s[2] - 2 * s[0],
                s[3] + s[4] - 2 * s[0],
                s[1] + s[3] - 2 * s[5],
            ]
        } else {
            [s[0] - s[1], s[2] - s[3], s[4] - s[5]]
        };
        score += group.lookup[feature * 128 + address(values, mode == 1)] as i32;
        if score < group.thresholds[feature] as i32 {
            return None;
        }
    }
    Some(score)
}

/// 方法说明：按原厂中心2×2优先、随后局部块行序生成5×5细扫顺序。
fn local_order() -> Vec<[usize; 2]> {
    let mut starts = vec![[2, 2]];
    for y in [0, 2, 4] {
        for x in [0, 2, 4] {
            if [x, y] != [2, 2] {
                starts.push([x, y]);
            }
        }
    }
    let mut out = Vec::with_capacity(25);
    for [x, y] in starts {
        for dy in 0..2 {
            for dx in 0..2 {
                if x + dx <= 4 && y + dy <= 4 {
                    out.push([x + dx, y + dy]);
                }
            }
        }
    }
    out
}

/// 方法说明：按请求启用位、ROI和最小完整扫描单元确定当前工作尺度。
pub fn scales(model: &Model, request: &[u8]) -> Vec<usize> {
    let mask = word16(request, 2);
    (0..15)
        .filter(|&i| {
            mask & (1 << i) != 0
                && word16(request, 0x14 + i * 8) >= 36
                && word16(request, 0x16 + i * 8) >= 36
                && model.dimensions[i][0] >= 36
                && model.dimensions[i][1] >= 36
        })
        .collect()
}

/// 方法说明：执行P0粗筛、50项姿态竞争、200项复筛和长短表细扫，保持DMA输出次序。
pub fn run(model: &Model, request: &[u8], images: &[Plane], scales: &[usize]) -> Vec<Candidate> {
    let mut output = Vec::new();
    let order = local_order();
    let rolls = word16(request, 14);
    let routes: Vec<_> = model
        .routes
        .iter()
        .filter(|r| request[1] & (1 << r.pose) != 0 && rolls & (1 << r.roll) != 0)
        .collect();
    for &scale in scales.iter().rev() {
        let roi = [
            (word16(request, 0x10 + scale * 8) as usize) & !3,
            word16(request, 0x12 + scale * 8) as usize,
        ];
        let width = word16(request, 0x14 + scale * 8) as usize;
        let height = word16(request, 0x16 + scale * 8) as usize;
        let planes = [
            images[scale].clone(),
            images[scale + 3].clone(),
            images[scale + 6].clone(),
        ];
        let mut cells: Vec<Vec<[usize; 2]>> = vec![Vec::new(); routes.len()];
        for y in (0..((height - 32) / 4) * 4).step_by(4) {
            for x in (0..((width - 32) / 4) * 4).step_by(4) {
                let center = [x + 2, y + 2];
                if classify(
                    &model.groups[0],
                    model.groups[0].coordinates.len(),
                    &planes,
                    roi,
                    center,
                )
                .is_none()
                {
                    continue;
                }
                let mut winner = None;
                let mut best = i32::MIN;
                for (index, route) in routes.iter().enumerate() {
                    let group = &model.groups[route.indices[0]];
                    if let Some(score) =
                        classify(group, group.coordinates.len(), &planes, roi, center)
                        && score > best
                    {
                        best = score;
                        winner = Some(index);
                    }
                }
                if let Some(index) = winner {
                    cells[index].push([x, y]);
                }
            }
        }
        for (index, route) in routes.iter().enumerate() {
            let second = &model.groups[route.indices[1]];
            let long = &model.groups[route.indices[2]];
            let short = &model.groups[route.indices[3]];
            for &[x, y] in &cells[index] {
                if classify(
                    second,
                    second.coordinates.len(),
                    &planes,
                    roi,
                    [x + 2, y + 2],
                )
                .is_none()
                {
                    continue;
                }
                for &[dx, dy] in &order {
                    let xy = [x + dx, y + dy];
                    if let Some(a) = classify(long, long.coordinates.len(), &planes, roi, xy)
                        && a >= 0
                        && let Some(b) = classify(short, short.coordinates.len(), &planes, roi, xy)
                        && b >= 0
                    {
                        output.push(Candidate {
                            scale: scale as u8,
                            pose: route.pose,
                            roll: route.roll,
                            grid_x: xy[0] as u16,
                            grid_y: xy[1] as u16,
                            score_a: a,
                            score_b: b,
                        });
                    }
                }
            }
        }
    }
    output.sort_by_key(|r| (r.pose, std::cmp::Reverse(r.scale), r.roll));
    output
}
