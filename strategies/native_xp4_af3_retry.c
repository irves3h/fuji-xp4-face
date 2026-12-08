/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文类说明：复用原几何和历史ABI，仅替换AF三窗选择与有效完成计数。 */
#include "native_xp4_af3_retry.h"

/* 方法说明：重置原状态；recent_raw保存局部完成总次数，local_open的1／2／3表示发现／确认／已发布跟踪。 */
void gfx_af3_retry_reset(GfxAf3LiveState *s) {
    gfx_af3_reset(&s->schedule);
    s->main_public=0;s->main_misses=0;s->local_misses=0;s->resume_main=0;
    s->active_local=0;s->local_open=0;
}

/* 方法说明：首20个完成请求使用全图，间隔与全图跟踪均保留已有窗口进度。 */
void gfx_af3_retry_next(GfxAf3LiveState *s,af3_u32 enabled,af3_i32 x,af3_i32 y,af3_u32 area,GfxAf3Plan *p) {
    if (!enabled || !s->schedule.enabled || s->schedule.center_x!=x ||
        s->schedule.center_y!=y || s->schedule.area_width!=area) gfx_af3_retry_reset(s);
    s->schedule.stable_main=0;
    gfx_af3_next(&s->schedule,enabled,x,y,area,p);
    if (s->schedule.requests<20 || s->resume_main || s->schedule.roi_index>=3 ||
        (!s->local_open && s->main_public && s->main_misses<2)) p->local=0;
    if (!p->local) {p->x=0;p->y=0;p->width=640;p->height=480;}
    else if (!s->local_open) s->local_open=1;
    s->active_local=p->local;
}

/* 方法说明：局部每档完成3次有效空搜索后换档；有候选持续确认，已发布目标按原两次有效丢失规则退出。 */
void gfx_af3_retry_feedback(GfxAf3LiveState *s,af3_u32 raw,af3_u32 sdk,af3_u32 budget) {
    if (!s->schedule.enabled) return;
    ++s->schedule.requests;
    if (!s->active_local) {
        s->main_public=sdk!=0;
        if (raw) s->main_misses=0;else if (budget) ++s->main_misses;
        if (s->resume_main) {
            --s->resume_main;
            if (!s->resume_main && s->schedule.roi_index>=3) s->schedule.roi_index=0;
        }
        return;
    }
    if (budget) ++s->schedule.roi_steps;
    ++s->schedule.recent_raw;
    if (sdk) s->local_open=3;
    else if (raw && s->local_open<3) s->local_open=2;
    if (raw) s->local_misses=0;else if (budget) ++s->local_misses;
    /* 中文说明：已发布后的两次有效丢失或四次确认后SDK清空，完整沿用原跟踪退出条件。 */
    af3_u32 lost=s->local_open>=2 && s->local_misses>=2;
    af3_u32 tracking_end=s->local_open==3 && !sdk && s->schedule.recent_raw>=4;
    af3_u32 empty=s->local_open==1 && s->schedule.roi_steps>=3;
    if (lost || tracking_end || empty) {
        ++s->schedule.roi_index;s->schedule.roi_steps=0;s->local_misses=0;
        s->schedule.recent_raw=0;s->local_open=0;
        /* 中文说明：第三档后的两次间隔与后续20次全图连续执行，共22次。 */
        s->resume_main=s->schedule.roi_index>=3 ? 22 : 2;
    }
}
