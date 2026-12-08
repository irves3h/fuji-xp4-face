/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文模块说明：190调度与AF附近三窗的可移植接口，供电脑验证和机内检测适配使用。 */
#ifndef GFX_NATIVE_XP4_AF3_H
#define GFX_NATIVE_XP4_AF3_H
typedef unsigned char af3_u8;
typedef unsigned int af3_u32;
typedef int af3_i32;
#ifdef GFX_AF3_HOST
#define AF3_API __declspec(dllexport)
#else
#define AF3_API
#endif
/* 中文结构说明：外部AF点使用Q16坐标；每个请求保留输入窗口及阶段所有权。 */
typedef struct {
    af3_u32 requests, recent_raw, stable_main, roi_index, roi_steps, last_local, enabled;
    af3_i32 center_x,center_y;
    af3_u32 area_width;
} GfxAf3State;
/* 中文结构说明：640×480原图中的裁切窗口，local为0时沿用完整输入。 */
typedef struct { af3_u32 local,x,y,width,height,index; } GfxAf3Plan;
/* 方法说明：初始化一次检测会话的主链及局部搜索进度。 */
AF3_API void gfx_af3_reset(GfxAf3State *state);
/* 方法说明：读取外部AF点生成下一请求；点移动或检测重开时开始新会话。 */
AF3_API void gfx_af3_next(GfxAf3State *state,af3_u32 enabled,af3_i32 x_q16,af3_i32 y_q16,af3_u32 area_width,GfxAf3Plan *plan);
/* 方法说明：消费本请求的原始候选与SDK数量，推进20次预热及三窗确认。 */
AF3_API void gfx_af3_feedback(GfxAf3State *state,af3_u32 raw_faces,af3_u32 sdk_faces);
enum { GFX_AF3_RESIZE_WORK_BYTES=10248 };
/* 方法说明：初始化缩放系数缓存；工作区4字节对齐，每条检测链独立持有。 */
AF3_API void gfx_af3_resize_init(af3_u8 *scratch);
/* 方法说明：当前帧裁切与双线性缩放；格式0为灰度、1为YYUV，YYUV输出4字节对齐，scratch经初始化后可跨帧复用。 */
AF3_API void gfx_af3_resize(const af3_u8 *source,af3_u32 source_format,const GfxAf3Plan *plan,af3_u8 *scratch,af3_u8 *output,af3_u32 output_format);
/* 方法说明：将局部脸框或眼位的Q7坐标映回640×480原图。 */
AF3_API void gfx_af3_map_q7(const GfxAf3Plan *plan,const af3_u32 *local,af3_u32 *global);
#endif
