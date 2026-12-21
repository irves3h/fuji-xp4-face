// SPDX-License-Identifier: GPL-2.0-only
/* 中文模块说明：在有效任务完成后比对稀疏亮度，换人后临时优先全图，必要时借用中窗。 */
typedef struct {
    unsigned ready,age,active,wait,idle,held,attempt,probe,face;
    af3_u8 grid[192],patch[25];
    unsigned offsets[25],release,completed;
} Scene32;
static Scene32 scene;
#define SCENE_FN __attribute__((section(".eye4"),noinline))
/* 方法说明：从当前640×480 YYUV帧识别切换，旧脸相似时再等一次原始槽反馈。 */
static SCENE_FN unsigned scene_change(const af3_u8 *im) {
    Scene32 *c=&scene;
    unsigned n=0,k=0,weak=0,strong=0;
    for(unsigned y=20;y<480;y+=40)for(unsigned x=20;x<640;x+=40){
        int v=im[y*1280+x*2];n+=__builtin_abs(v-c->grid[k])>22;c->grid[k++]=v;
    }
    if(!c->ready){c->ready=1;c->age=c->face=c->wait=c->active=0;return 0;}
    ++c->age;
    if(c->age<8)return 0;
    if(c->face && n>=20)for(k=0;k<25;k++){
        unsigned d=__builtin_abs((int)im[c->offsets[k]]-c->patch[k]);
        weak+=d>18;strong+=d>32;
    }
    unsigned cut=c->wait || (n>=32 && (!c->face || weak>=7)) || strong>=17;
    c->wait=!cut && n>=32;
    if(cut){
        c->active=1;c->age=c->face=c->held=c->idle=c->attempt=c->probe=0;
    }
    return cut;
}
/* 方法说明：在有效原图的寿命内保存框内亮度，只保留偏移和采样值。 */
static SCENE_FN void scene_result(Af3Runtime *s) {
    Scene32 *c=&scene;
    /* 复用原有20次预热期。只在有图像且原厂完成回调到达后采样。 */
    if(!gfx_af3_source_address || !s->live.schedule.enabled)return;
    if(c->completed<20){++c->completed;return;}
    c->release=scene_change((const af3_u8 *)gfx_af3_source_address);
    if(c->release)return;
    if(s->raw)c->wait=0;
    c->idle=(s->raw||s->sdk)?0:c->idle+1;
    c->held=(!s->raw&&s->sdk)?c->held+1:0;
    if(c->probe && (!(s->raw||s->sdk)||c->age>=32))c->probe=0;
    c->face=0;
    if(!s->sdk)return;
    const u16 *f=(const u16 *)(s->public_records+4);
    unsigned x=f[3],y=f[4],w=f[5],h=f[6];
    if(s->plan.local){x=s->plan.x+x*s->plan.width/640;y=s->plan.y+y*s->plan.height/480;
        w=w*s->plan.width/640;h=h*s->plan.height/480;}
    if(x+w>640||y+h>480||!w||!h)return;
    c->face=1;
    for(unsigned j=1,k=0;j<=5;j++)for(unsigned i=1;i<=5;i++,k++){
        unsigned u=x+i*w/6;
        unsigned at=(y+j*h/6)*1280+(u>>1)*4+(u&1);
        c->offsets[k]=at;c->patch[k]=((const af3_u8 *)gfx_af3_source_address)[at];
    }
}
/* 方法说明：沿用原局部链路和图像大小，切换后仅给中窗一次发现机会。 */
static SCENE_FN unsigned scene_plan(Af3Runtime *s,unsigned open) {
    Scene32 *c=&scene;
    if(!c->active || !s->live.schedule.enabled)return open;
    if(c->age>=48){c->active=0;return open;}
    unsigned prior=c->probe;
    if(!c->attempt && c->age>=6 && c->age<34 && (c->idle>=4||c->held>=3))
        c->attempt=c->probe=1;
    if(c->age<40){
        s->live.schedule.roi_index=3;
        s->plan.local=s->live.active_local=c->probe;
        s->live.local_open=0;
        if(c->probe){
            s->plan.index=1;s->plan.x=66;s->plan.y=50;s->plan.width=508;s->plan.height=381;
        }
        return prior;
    }
    return open;
}
