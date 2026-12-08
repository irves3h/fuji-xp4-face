/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文类说明：移植已评测连续视频调度，保留全图预热、局部确认和有效扫描丢失判定。 */
#include "native_xp4_af3_live.h"

/* 方法说明：清空一次连续检测会话。 */
void gfx_af3_live_reset(GfxAf3LiveState *s) {
    gfx_af3_reset(&s->schedule);
    s->main_public=0;s->main_misses=0;s->local_misses=0;s->resume_main=0;
    s->active_local=0;s->local_open=0;
}

/* 方法说明：沿已选窗口持续检测；退出后至少给主链一次请求，再尝试下一档。 */
void gfx_af3_live_next(GfxAf3LiveState *s,af3_u32 enabled,af3_i32 x,af3_i32 y,af3_u32 area,GfxAf3Plan *p) {
    if (!enabled || !s->schedule.enabled || s->schedule.center_x!=x || s->schedule.center_y!=y || s->schedule.area_width!=area)
        gfx_af3_live_reset(s);
    /* 中文说明：通用几何函数只负责窗口计算，连续取景使用下方独立的保持条件。 */
    s->schedule.stable_main=0;
    gfx_af3_next(&s->schedule,enabled,x,y,area,p);
    if (s->schedule.requests<20 || s->schedule.roi_index>=3 || s->resume_main ||
        (!s->local_open && s->main_public && s->main_misses<2)) p->local=0;
    if (!p->local) {p->x=0;p->y=0;p->width=640;p->height=480;}
    else s->local_open=1;
    s->active_local=p->local;
}

/* 方法说明：成功局部发布持续保持，实际两次掉检或四次确认仍未发布则返回主链。 */
void gfx_af3_live_feedback(GfxAf3LiveState *s,af3_u32 raw,af3_u32 sdk,af3_u32 budget) {
    if (!s->schedule.enabled) return;
    ++s->schedule.requests;
    if (!s->active_local) {
        s->main_public=sdk!=0;s->resume_main=0;
        if (raw) s->main_misses=0;else if (budget) ++s->main_misses;
    } else {
        ++s->schedule.roi_steps;
        if (raw) s->local_misses=0;else if (budget) ++s->local_misses;
        af3_u32 finished=s->schedule.roi_steps>=4 || (!raw && !sdk && s->schedule.roi_steps==1);
        if (s->local_misses>=2 || (!sdk && finished)) {
            ++s->schedule.roi_index;s->schedule.roi_steps=0;s->local_misses=0;
            s->local_open=0;s->resume_main=1;
        }
    }
}

/* 方法说明：全请求模板保留原接口格式及完整尺度，输入图像地址继续使用本次当前帧。 */
void gfx_af3_local_prepare(GfxAf3LocalState *s,af3_u8 *request,const af3_u8 *full) {
    if (!s->discovery_done || s->force_full_next) {
        for (af3_u32 i=0;i<136;++i) request[i]=full[i];
        request[1]=7;s->discovery_done=1;
    }
}

/* 方法说明：原厂本次未实际搜索时继续沿用确认状态。 */
void gfx_af3_local_feedback(GfxAf3LocalState *s,af3_u32 raw,af3_u32 budget) {
    s->force_full_next=!raw && budget!=0;
}
