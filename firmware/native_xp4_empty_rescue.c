/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文模块说明：原厂XP4空结果槽的单候选补救原型；只读DMA和工作描述，沿用原厂CPU融合。 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

/* 中文结构说明：原厂216字节工作描述，计数在+4，姿态权重在+8，15尺度几何在+0x24。 */
typedef struct {
    const u32 *candidates;
    u16 count, flags;
    u32 weights[6];
    u32 threshold;
    struct { u32 step, x_bias, y_bias; } geometry[15];
} NativeXp4Work;

/* 方法说明：空槽时选最高融合分数，余量达到原门槛1/8后写一条种子，返回DMA索引加1。 */
u32 gfx_xp4_empty_rescue(u8 *pool, const NativeXp4Work *work, u32 enabled) {
    if (!enabled || pool[0]) return 0;
    u32 selected = 0, best_score = 0;
    for (u32 index = 0; index < work->count; ++index) {
        u32 low = work->candidates[index * 2], high = work->candidates[index * 2 + 1];
        u32 pose = (high >> 25) & 7u, scale = high >> 28;
        if (pose > 4 || scale == 15) continue;
        u32 family = pose == 0 ? 0 : pose <= 2 ? 1 : 2;
        u32 a = low & 0x3FFFFu, b = (low >> 18) | ((high & 3u) << 14);
        u32 score = (work->weights[family * 2] * a + work->weights[family * 2 + 1] * b) >> 6;
        if (score < work->threshold || ((score - work->threshold) << 3) < work->threshold) continue;
        if (!selected || score > best_score) { selected = index + 1; best_score = score; }
    }
    if (!selected) return 0;
    u32 high = work->candidates[(selected - 1) * 2 + 1], scale = high >> 28;
    pool[0] = 1;
    pool[4] = (u8)scale; pool[5] = (u8)((high >> 21) & 15u);
    pool[6] = (u8)((high >> 25) & 7u); pool[7] = 0;
    *(u32 *)(pool + 8) = best_score;
    *(u32 *)(pool + 12) = (work->geometry[scale].step * ((high >> 2) & 1023u) + work->geometry[scale].x_bias) >> 1;
    *(u32 *)(pool + 16) = (work->geometry[scale].step * ((high >> 12) & 511u) + work->geometry[scale].y_bias) >> 1;
    return selected;
}
