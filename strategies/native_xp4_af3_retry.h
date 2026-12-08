/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文模块说明：有效局部三次、两次全图间隔及周期重试的独立调度接口。 */
#ifndef GFX_AF3_RETRY_H
#define GFX_AF3_RETRY_H
#include "native_xp4_af3_live.h"
/* 方法说明：清空重试会话，保持原连续调度状态的64字节布局。 */
AF3_API void gfx_af3_retry_reset(GfxAf3LiveState *state);
/* 方法说明：按现有AF区域生成当前输入，成功发布的目标继续原输入跟踪。 */
AF3_API void gfx_af3_retry_next(GfxAf3LiveState *state,af3_u32 enabled,af3_i32 x,af3_i32 y,af3_u32 area,GfxAf3Plan *plan);
/* 方法说明：完成回调推进预算计数，零预算局部请求留在当前档。 */
AF3_API void gfx_af3_retry_feedback(GfxAf3LiveState *state,af3_u32 raw,af3_u32 sdk,af3_u32 budget);
#endif
