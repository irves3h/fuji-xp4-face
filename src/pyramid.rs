// SPDX-License-Identifier: GPL-2.0-only
//! 中文模块说明：原厂Q8缩放、三根金字塔和9方整数归一化的Rust实现。
use crate::model::Model;

/// 中文类说明：一幅连续灰度图层，归一化后每像素保留低四位。
#[derive(Clone, Default)]
pub struct Plane {
    pub width: usize,
    pub height: usize,
    pub stride: usize,
    pub pixels: Vec<u8>,
}

/// 方法说明：按原厂横向截断后纵向截断的顺序生成三条根链之一。
fn root_layer(input: &[u8], iw: usize, ih: usize, size: [usize; 2], root: [i64; 4]) -> Plane {
    let [w, h] = size;
    let mut pixels = vec![0; w * h];
    for y in 0..h {
        let yy = (root[1] + y as i64 * root[3]).clamp(0, (ih as i64 - 1) * 256);
        let y0 = (yy >> 8) as usize;
        let y1 = (y0 + 1).min(ih - 1);
        let fy = yy & 255;
        for x in 0..w {
            let xx = (root[0] + x as i64 * root[2]).clamp(0, (iw as i64 - 1) * 256);
            let x0 = (xx >> 8) as usize;
            let x1 = (x0 + 1).min(iw - 1);
            let fx = xx & 255;
            let a =
                (input[y0 * iw + x0] as i64 * (256 - fx) + input[y0 * iw + x1] as i64 * fx) >> 8;
            let b =
                (input[y1 * iw + x0] as i64 * (256 - fx) + input[y1 * iw + x1] as i64 * fx) >> 8;
            pixels[y * w + x] = ((a * (256 - fy) + b * fy) >> 8) as u8;
        }
    }
    Plane {
        width: w,
        height: h,
        stride: w,
        pixels,
    }
}

/// 方法说明：先横向平均再纵向平均，右下超出整半图的部分延续最后像素。
fn half_layer(parent: &Plane, size: [usize; 2]) -> Plane {
    let [w, h] = size;
    let mut pixels = vec![0; w * h];
    let pw = parent.width / 2;
    let ph = parent.height / 2;
    for y in 0..h {
        for x in 0..w {
            let sx = x.min(pw - 1) * 2;
            let sy = y.min(ph - 1) * 2;
            let a = (parent.pixels[sy * parent.width + sx] as u16
                + parent.pixels[sy * parent.width + sx + 1] as u16)
                >> 1;
            let b = (parent.pixels[(sy + 1) * parent.width + sx] as u16
                + parent.pixels[(sy + 1) * parent.width + sx + 1] as u16)
                >> 1;
            pixels[y * w + x] = ((a + b) >> 1) as u8;
        }
    }
    Plane {
        width: w,
        height: h,
        stride: w,
        pixels,
    }
}

/// 方法说明：计算带边缘延续的9点滑动和，分别供亮度与平方和使用。
fn horizontal(values: &[u8], w: usize, h: usize, squared: bool) -> Vec<i64> {
    let mut result = vec![0; w * h];
    for y in 0..h {
        let value = |x: usize| {
            let v = values[y * w + x] as i64;
            if squared { v * v } else { v }
        };
        let mut sum = 0;
        for dx in -4isize..=4 {
            sum += value(dx.clamp(0, w as isize - 1) as usize);
        }
        for x in 0..w {
            result[y * w + x] = sum;
            sum -= value((x as isize - 4).clamp(0, w as isize - 1) as usize);
            sum += value((x + 5).min(w - 1));
        }
    }
    result
}

/// 方法说明：恢复相邻原表插值后的Q8增益，保持方差指数下限和整数取整顺序。
fn gain_q8(variance: i64, gain: &[i64]) -> i64 {
    let v = variance.max(1);
    let log = 63 - (v as u64).leading_zeros() as i32;
    let exponent = (log / 2 - 5).max(-2);
    let numerator = v << (-2 * exponent).max(0);
    let denominator = 16i64 << (2 * exponent).max(0);
    let index = (numerator / denominator) as usize;
    let rem = numerator % denominator;
    let next = if index + 1 == gain.len() {
        gain[64] / 2
    } else {
        gain[index + 1]
    };
    let value = (gain[index] * (denominator - rem) + next * rem) / denominator;
    let shift = 2 + exponent;
    (value + (1i64 << shift) / 2) >> shift
}

/// 方法说明：亮度查表后执行9×9均值和方差，输出四位特征图。
fn normalize(raw: &Plane, model: &Model) -> Plane {
    let w = raw.width;
    let h = raw.height;
    let values: Vec<u8> = raw.pixels.iter().map(|&v| model.tone[v as usize]).collect();
    let sums = horizontal(&values, w, h, false);
    let squares = horizontal(&values, w, h, true);
    // 中文说明：半字节原格式的奇数列保留零高位，展开图使用相同偶数行跨度和一页零尾部。
    let stride = (w + 1) & !1;
    let mut pixels = vec![0; stride * h + 4096];
    for x in 0..w {
        let mut sum = 0;
        let mut square = 0;
        for dy in -4isize..=4 {
            let i = dy.clamp(0, h as isize - 1) as usize * w + x;
            sum += sums[i];
            square += squares[i];
        }
        for y in 0..h {
            let i = y * w + x;
            let mean = (sum * 12945) >> 20;
            let variance = ((square * 81 - sum * sum) / 6561).max(0);
            let result = (((values[i] as i64 - mean) * gain_q8(variance, &model.gain)) >> 8) + 128;
            pixels[y * stride + x] = (result.clamp(0, 255) >> 4) as u8;
            let old = (y as isize - 4).clamp(0, h as isize - 1) as usize * w + x;
            let new = (y + 5).min(h - 1) * w + x;
            sum += sums[new] - sums[old];
            square += squares[new] - squares[old];
        }
    }
    Plane {
        width: w,
        height: h,
        stride,
        pixels,
    }
}

/// 方法说明：为启用的尺度生成共享父链，再完成各工作图层的定点归一化。
pub fn build(
    model: &Model,
    luma: &[u8],
    iw: usize,
    ih: usize,
    scalar: u32,
    needed: &[usize],
) -> Vec<Plane> {
    let source: Vec<u8> = luma
        .iter()
        .map(|&v| ((v as u32 * scalar) >> 8).min(255) as u8)
        .collect();
    let maximum = *needed.iter().max().unwrap_or(&0);
    let mut raw: Vec<Plane> = Vec::with_capacity(maximum + 1);
    for index in 0..=maximum {
        let size = model.dimensions[index];
        if size[0] == 0 || size[1] == 0 {
            raw.push(Plane::default());
            continue;
        }
        let plane = if index < 3 {
            root_layer(&source, iw, ih, size, model.roots[index])
        } else {
            half_layer(&raw[index - 3], size)
        };
        raw.push(plane);
    }
    raw.iter()
        .enumerate()
        .map(|(i, p)| {
            if needed.contains(&i) {
                normalize(p, model)
            } else {
                Plane::default()
            }
        })
        .collect()
}
