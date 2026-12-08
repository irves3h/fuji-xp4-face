/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文模块说明：连续取景的AF三窗调度及局部发现／确认请求接口。 */
#ifndef GFX_NATIVE_XP4_AF3_LIVE_H
#define GFX_NATIVE_XP4_AF3_LIVE_H
#include "native_xp4_af3.h"
/* 中文结构说明：主链与当前局部链各自维护有效扫描丢失数，命中后保持当前窗口。 */
typedef struct {
    GfxAf3State schedule;
    af3_u32 main_public,main_misses,local_misses,resume_main,active_local;
    af3_u32 local_open;
} GfxAf3LiveState;
/* 中文结构说明：局部首次宽搜索，其后由原厂生成确认；有效扫描无候选后再次宽搜。 */
typedef struct { af3_u32 discovery_done,force_full_next; } GfxAf3LocalState;
/* 中文结构说明：原厂几何函数输出的640×480普通AF框与中心。 */
typedef struct { af3_u32 x,y,width,height,center_x,center_y; } GfxAf3Area;
/* 方法说明：清空连续取景会话，下一次先执行20个完整输入请求。 */
AF3_API void gfx_af3_live_reset(GfxAf3LiveState *state);
/* 方法说明：当前AF输入决定窗口位置，检测反馈决定下一请求使用主链还是局部链。 */
AF3_API void gfx_af3_live_next(GfxAf3LiveState *state,af3_u32 enabled,af3_i32 x_q16,af3_i32 y_q16,af3_u32 area_width,GfxAf3Plan *plan);
/* 方法说明：只把实际有搜索预算的空结果计为丢失，局部稳定目标继续原窗跟踪。 */
AF3_API void gfx_af3_live_feedback(GfxAf3LiveState *state,af3_u32 raw,af3_u32 sdk,af3_u32 budget);
/* 方法说明：初次发现或有效空扫描后的请求覆盖为姿态7、全倾角及全合法尺度。 */
AF3_API void gfx_af3_local_prepare(GfxAf3LocalState *state,af3_u8 *request,const af3_u8 *full_request);
/* 方法说明：保存局部本次反馈，供下一次确认／重新发现使用。 */
AF3_API void gfx_af3_local_feedback(GfxAf3LocalState *state,af3_u32 raw,af3_u32 budget);
/* 方法说明：调用原厂几何函数，读取真实摇杆点、AF区域类型、尺寸及显示比例。 */
void gfx_af3_native_area(GfxAf3Area *area);
#endif
