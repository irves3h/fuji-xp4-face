/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文模块说明：170固定策略的C接口，输入变换、四次确认和原厂搜索参数共用同一状态。 */
#ifndef GFX_NATIVE_XP4_170_H
#define GFX_NATIVE_XP4_170_H
#include "native_xp4_af3.h"
/* 中文结构说明：保存持续空结果、发现档跟踪和确认配置；请求只保存配置字段。 */
typedef struct {
    af3_u32 empty,unpublished,tracking_misses,remaining;
    af3_u32 tracking_factor,tracking_tone,last_factor,last_tone,last_cold;
    af3_u32 scalar,phase_x,phase_y;
    af3_u8 confirmation[136];
} Gfx170State;
/* 方法说明：新建主链状态，默认增益为256且输入采用原亮度。 */
AF3_API void gfx_170_reset(Gfx170State *state);
/* 方法说明：原厂生成请求后应用170姿态／倾角、确认配置和输入档位。 */
AF3_API void gfx_170_prepare(Gfx170State *state,af3_u8 *request,af3_u32 stage,af3_i32 position,af3_u32 scalar);
/* 方法说明：融合及SDK发布完成后，更新确认和发现档保持。 */
AF3_API void gfx_170_feedback(Gfx170State *state,const af3_u8 *request,af3_u32 raw,af3_u32 sdk);
/* 方法说明：对当前YYUV或灰度输入执行原170档位，输出灰度或亮度等价YYUV；YYUV输出沿机内缓冲4字节对齐。 */
AF3_API void gfx_170_transform(const af3_u8 *source,af3_u32 source_format,af3_u8 *output,af3_u32 output_format,af3_u32 tone);
#endif
