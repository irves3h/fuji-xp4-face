// SPDX-License-Identifier: GPL-2.0-only
/* 中文模块说明：连续检测时限制未发布候选的保留期，三窗耗尽后按原有请求轮换单窗。 */
typedef struct {
    unsigned idle,trial,empty,wait,turn,again;
} AfRecovery;
static AfRecovery recovery;

/* 方法说明：主链和局部链都以用户当前AF点为准，移动后重新计时。 */
static void restart_recovery(void) {
#ifdef GFX_AF3_FOURTH
    reset_fourth();
#endif
    recovery.idle=recovery.trial=recovery.empty=recovery.wait=recovery.turn=recovery.again=0;
}

/* 方法说明：主链长期无发布时每三次轮换输入，避免保持一次偶然的硬件候选。 */
static void release_stale_tone(Gfx170State *p) {
    static const unsigned tones[]={0,2,6,10,5,1},factors[]={256,288,224};
    if(recovery.idle<8 || p->remaining)return;
    unsigned j=(recovery.idle-8)/3;
    p->tracking_tone=tones[j%6];p->tracking_factor=factors[(j/2)%3];
}

/* 方法说明：给予原始候选四次确认机会，持续未发布就释放临时输入档。 */
static void feedback_trial(Gfx170State *p,unsigned raw,unsigned sdk,unsigned budget) {
    if(sdk){recovery.idle=recovery.trial=0;return;}
    recovery.idle+=budget!=0;
    if(!recovery.trial){recovery.trial=raw!=0;return;}
    if(++recovery.trial>4){
        recovery.trial=0;p->remaining=0;p->tracking_tone=0;p->tracking_factor=256;
    }
}

/* 方法说明：三档全部用过后至少间隔64次，连续12次有效空缺才重开下一档。 */
static void resume_window(GfxAf3LiveState *s,unsigned sdk,unsigned budget) {
    if(recovery.again && s->active_local && !s->local_open){
        s->schedule.roi_index=3;recovery.again=0;
    }
    recovery.empty=sdk?0:recovery.empty+(budget!=0);
    recovery.wait=s->schedule.roi_index>=3?recovery.wait+1:0;
    if(recovery.wait>=64 && recovery.empty>=12){
        s->schedule.roi_index=recovery.turn++%3;
        recovery.wait=0;s->resume_main=0;recovery.again=1;
    }
}
