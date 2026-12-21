// SPDX-License-Identifier: GPL-2.0-only
/* 中文类说明：把190主链与AF三窗接入原厂fdet任务，分别持有搜索历史、定时器和当前帧输入。 */
#include "native_xp4_170.h"
#include "native_xp4_af3_live.h"

typedef unsigned short u16;
#define BYTE(at) (*(volatile af3_u8 *)(at))
#define WORD(at) (*(volatile af3_u32 *)(at))
#define DRIVER 0x0290B4CCu
#define REQUEST 0x03ADDFE0u
#define CONTEXT_BYTES 0x20000u

/* 中文结构说明：原厂脸池、双跟踪bank、搜索状态及SDK历史均按输入链保存。 */
typedef struct { af3_u32 address,bytes; } ContextRange;
static const ContextRange ranges[]={
    {0x028ED84F,1},{0x03AB8B64,0x104},{0x03AB8CBC,0x988},
    {0x03ABA414,0x10},{0x03ABA4BC,0x1C854},{0x03AD6D10,0xB4},
    {0x03AD7ABC,0x4A8},{0x03AD9D84,0x48},{0x03ADA5FC,0x1334},
    {0x03ADB930,0x48},{0x03ADDFC8,0x18},{0x03ADE070,0x988},{0x03ADEEC0,0x130}
};

/* 中文结构说明：每条链保存原厂定时器句柄；到期事件在该链下次激活时消费。 */
typedef struct {
    af3_u32 handle,live,due,timer_state;
    af3_u8 bytes[CONTEXT_BYTES];
} NativeContext;

/* 中文结构说明：单个fdet任务独占两个历史槽、初始模板和输入缓冲，不申请堆内存。 */
typedef struct {
    GfxAf3LiveState live;
    GfxAf3Plan plan;
    Gfx170State main_policy;
    GfxAf3LocalState local_policy;
    af3_u32 context_ready,active_lane,pending,requests,raw,sdk,budget,base_scalar;
    af3_u32 switches,main_requests,local_requests,phase_x,phase_y,feedback_busy;
    af3_u8 full_request[136];
    af3_u8 public_records[528];
    NativeContext context[2];
    af3_u8 initial[CONTEXT_BYTES];
    af3_u8 main_input[614400];
    af3_u8 local_input[614400];
    af3_u8 resize_work[GFX_AF3_RESIZE_WORK_BYTES];
} Af3Runtime;

__attribute__((section(".bss.af3"))) Af3Runtime gfx_af3_runtime;
/* 中文说明：保存变换前的本次原厂图像地址，供电脑同帧验证裁切。 */
af3_u32 gfx_af3_source_address;
/* 中文说明：公开读取接口观察关闭状态，下一次接受任务时再重建调度。 */
af3_u32 gfx_af3_disabled_seen;
/* 方法说明：复用原有后台环形日志，每请求只追加三个32字节短事件。 */
static void trace(af3_u32 event,af3_u32 a,af3_u32 b,af3_u32 c,af3_u32 d) {
    ((void (*)(af3_u32,af3_u32,af3_u32,af3_u32,af3_u32))GFX_AF3_LOG_EMIT)(event,a,b,c,d);
}

/* 方法说明：复制已声明原厂数据范围，原厂传输状态和完成回调保留在公共驱动中。 */
static void context_copy(af3_u8 *storage,af3_u32 restore) {
    af3_u32 offset=0;
    for (af3_u32 range=0;range<sizeof(ranges)/sizeof(ranges[0]);++range) {
        volatile af3_u8 *source=(volatile af3_u8 *)ranges[range].address;
        for (af3_u32 i=0;i<ranges[range].bytes;++i) {
            if (restore) source[i]=storage[offset+i];else storage[offset+i]=source[i];
        }
        offset+=ranges[range].bytes;
    }
}

/* 方法说明：沿用SDK及单条脸读取的两个原厂互斥量，历史搬运时保持一致顺序。 */
static void context_lock(void) {
    ((af3_u32 (*)(af3_u32,af3_i32))0x012B6834)(0x91,-1);
    ((af3_u32 (*)(af3_u32,af3_i32))0x012B6834)(0x97,-1);
}
/* 方法说明：结束历史切换后归还两个原厂互斥量。 */
static void context_unlock(void) {
    ((af3_u32 (*)(af3_u32))0x012B6884)(0x97);
    ((af3_u32 (*)(af3_u32))0x012B6884)(0x91);
}

static void trust_reset(void);
#ifdef GFX_AF3_FOURTH
#include "native_xp4_scene.h"
static void reset_fourth(void);
static void fourth_publish(const af3_u8 *out);
#endif
#ifdef GFX_AF3_REARM
    #include "native_xp4_recovery.h"
#endif
/* 方法说明：在原厂fdet初始化结束后建立本模块状态，输入和历史缓冲随后按首次使用填充。 */
af3_u32 gfx_af3_native_init(void) {
    af3_u32 result=((af3_u32 (*)(void))0x025AA398)();
    Af3Runtime *s=&gfx_af3_runtime;
    gfx_af3_live_reset(&s->live);gfx_170_reset(&s->main_policy);trust_reset();
    gfx_af3_resize_init(s->resize_work);
    s->context_ready=0;s->active_lane=0;s->pending=0;s->requests=0;s->raw=0;s->sdk=0;
    gfx_af3_disabled_seen=0;gfx_af3_source_address=0;
#ifdef GFX_AF3_FOURTH
    scene.ready=scene.active=scene.release=scene.completed=0;
#endif
#ifdef GFX_AF3_REARM
    restart_recovery();
#endif
    s->budget=0;s->switches=0;s->main_requests=0;s->local_requests=0;s->feedback_busy=0;
    s->local_policy.discovery_done=0;s->local_policy.force_full_next=0;
    for (af3_u32 i=0;i<2;++i) {
        s->context[i].handle=0;s->context[i].live=0;s->context[i].due=0;s->context[i].timer_state=0;
    }
    /* 中文说明：640×480原厂尺度缓存只提供前12档，末三档几何与使能均保持原厂零值。 */
    static const u16 dimensions[15][2]={{640,480},{508,381},{404,303},{320,240},{252,189},
        {200,150},{160,120},{128,96},{100,75},{80,60},{64,48},{52,39},{0,0},{0,0},{0,0}};
    for (af3_u32 i=0;i<136;++i) s->full_request[i]=0;
    s->full_request[1]=7;*(u16 *)(s->full_request+2)=0x0fff;
    s->full_request[4]=1;*(u16 *)(s->full_request+14)=4095;
    for (af3_u32 i=0;i<15;++i) {
        *(u16 *)(s->full_request+20+i*8)=dimensions[i][0];
        *(u16 *)(s->full_request+22+i*8)=dimensions[i][1];
    }
    return result;
}

/* 方法说明：保存当前链并恢复下一链；新局部窗口使用初始原厂历史模板。 */
static void switch_context(af3_u32 lane,af3_u32 new_local) {
    Af3Runtime *s=&gfx_af3_runtime;
    context_lock();
    if (!s->context_ready) {
        context_copy(s->initial,0);s->context_ready=1;
    }
    if (lane!=s->active_lane || new_local) {
        NativeContext *old=&s->context[s->active_lane],*next=&s->context[lane];
        context_copy(old->bytes,0);old->handle=WORD(DRIVER+0x10);old->timer_state=BYTE(DRIVER+0x14);
        if (new_local) {
            if (next->live) ((af3_u32 (*)(af3_u32))0x01296E74)(next->handle);
            next->live=0;next->due=0;next->handle=0;next->timer_state=0;
            context_copy(s->initial,1);
            s->local_policy.discovery_done=0;s->local_policy.force_full_next=0;
        } else context_copy(next->bytes,1);
        s->active_lane=lane;WORD(DRIVER+0x10)=next->handle;
        BYTE(DRIVER+0x14)=(af3_u8)(next->due ? 2 : next->timer_state);next->due=0;
        ++s->switches;
    }
    context_unlock();
}

/* 方法说明：接受当前请求时读取真实AF区域，先切换对应历史，再由原厂生成请求。 */
void gfx_af3_native_accept(const af3_u8 *descriptor) {
    Af3Runtime *s=&gfx_af3_runtime;GfxAf3Area area;
#ifdef GFX_AF3_FOURTH
    if(gfx_af3_disabled_seen || !BYTE(0x01C982B7))scene.ready=scene.active=scene.release=scene.completed=0;
    /* 仅消费上次完成时记录的切换，提交前不访问图像。 */
    unsigned changed=scene.release;scene.release=0;
    if (changed || gfx_af3_disabled_seen) {
#else
    if (gfx_af3_disabled_seen) {
#endif
        if (s->active_lane) switch_context(0,0);
        context_lock();
        if (s->context_ready) context_copy(s->initial,1);
        for (af3_u32 i=0;i<2;++i) {
            NativeContext *context=&s->context[i];
            if (context->live) ((af3_u32 (*)(af3_u32))0x01296E74)(context->handle);
            context->handle=0;context->live=0;context->due=0;context->timer_state=0;
        }
        WORD(DRIVER+0x10)=0;BYTE(DRIVER+0x14)=0;
        context_unlock();
        gfx_af3_live_reset(&s->live);gfx_170_reset(&s->main_policy);trust_reset();
        s->plan.local=0;s->pending=0;gfx_af3_disabled_seen=0;
    }
    gfx_af3_native_area(&area);
    af3_u32 was_open=s->live.local_open;
#ifdef GFX_AF3_REARM
    if(!s->live.schedule.enabled || s->live.schedule.center_x!=(af3_i32)(area.center_x<<16) ||
       s->live.schedule.center_y!=(af3_i32)(area.center_y<<16) || s->live.schedule.area_width!=area.width)restart_recovery();
#endif
    gfx_af3_live_next(&s->live,BYTE(0x01C982B7),area.center_x<<16,area.center_y<<16,area.width,&s->plan);
#ifdef GFX_AF3_FOURTH
    was_open=scene_plan(s,was_open);
#endif
    if (!s->context_ready) trace(163,0x02100003u,48,GFX_AF3_DATA_ADDRESS,sizeof(*s));
    switch_context(s->plan.local,s->plan.local && !was_open);
    s->base_scalar=*(const u16 *)(descriptor+0x16);
    s->pending=0;
    trace(160,WORD(GFX_AF3_REQUEST_ID),s->plan.local|(s->plan.index<<8),
          s->plan.x|(s->plan.y<<16),s->plan.width|(s->plan.height<<16));
}

/* 方法说明：将CPU新写的检测缓冲交给XP4 DMA，沿原厂缓存行大小清理。 */
static void clean_input(af3_u8 *input) {
    af3_u32 ctr;
    __asm__ volatile("mrc p15,0,%0,c0,c0,1":"=r"(ctr));
    af3_u32 step=4u<<((ctr>>16)&15u);
    __asm__ volatile("dsb sy":::"memory");
    for (af3_u32 at=(af3_u32)input;at<(af3_u32)input+614400;at+=step)
        __asm__ volatile("mcr p15,0,%0,c7,c10,1"::"r"(at):"memory");
    __asm__ volatile("dsb sy":::"memory");
}

/* 方法说明：计算当前原厂请求的有效搜索单元，空预算不会触发连续丢失计数。 */
static af3_u32 route_budget(const af3_u8 *request) {
    af3_u32 scales=*(const u16 *)(request+2),cells=0;
    for (af3_u32 i=0;i<15;++i) {
        af3_u32 width=*(const u16 *)(request+20+i*8),height=*(const u16 *)(request+22+i*8);
        if ((scales&(1u<<i)) && width>=36 && height>=36) cells+=((width-32)/4)*((height-32)/4);
    }
    af3_u32 pose=request[1]&31u,roll=*(const u16 *)(request+14),poses=0,rolls=0;
    for (;pose;pose>>=1) poses+=pose&1u;
    for (;roll;roll>>=1) rolls+=roll&1u;
    return cells*poses*rolls;
}

#include "native_xp4_trust.h"
#ifdef GFX_AF3_FOURTH
#include "native_xp4_fourth.h"
#endif

/* 方法说明：原厂请求生成后接入190输入策略或局部发现，当前帧地址仍由原调用方提供。 */
void gfx_af3_native_prepare(af3_u8 *request) {
    Af3Runtime *s=&gfx_af3_runtime;const af3_u8 *input=(const af3_u8 *)(*(af3_u32 *)(request+136));
    gfx_af3_source_address=(af3_u32)input;
    s->phase_x=0;s->phase_y=0;trust.retry=0;
    u16 scalar;
    if (s->plan.local) {
        s->full_request[0]=request[0];*(af3_u32 *)(s->full_request+8)=*(af3_u32 *)(request+8);
#ifdef GFX_AF3_REARM
    unsigned discovery=!s->local_policy.discovery_done || s->local_policy.force_full_next;
#endif
        gfx_af3_local_prepare(&s->local_policy,request,s->full_request);
#ifdef GFX_AF3_REARM
    if(recovery.again && discovery)request[1]=1;
#ifdef GFX_AF3_FOURTH
    if(scene.active && scene.probe && discovery)request[1]=1;
#endif
#endif
        gfx_af3_resize(input,1,&s->plan,s->resize_work,s->local_input,1);
        *(af3_u32 *)(request+136)=(af3_u32)s->local_input;clean_input(s->local_input);scalar=256;
        ++s->local_requests;
    } else {
        af3_u32 stage=BYTE(0x03AD6D10);af3_i32 position=-1;
        if (stage<4) {
            position=BYTE(0x03AD6DB0);
            for (af3_u32 i=0;i<stage;++i) {af3_u32 dwell=BYTE(0x03ADEC27+i);position+=dwell ? dwell : 1;}
        }
        unsigned confirming=s->main_policy.remaining;
#ifdef GFX_AF3_REARM
    release_stale_tone(&s->main_policy);
#endif
        gfx_170_prepare(&s->main_policy,request,stage,position,s->base_scalar);
        trust_prepare(&s->main_policy,request,confirming,input);
#ifdef GFX_AF3_FOURTH
        /* 原厂阶段4也可能连续空扫，换图后以本轮实际发布和复核状态为准。 */
        if(scene.active && !confirming && !trust.seen && !trust.retry){
            unsigned age=scene.age;
            if(age>=2 && age<=5){
                s->main_policy.last_tone=age<4?6:age==4?13:7;
                s->main_policy.phase_x=age<4?2:age==4?0:3;
                s->main_policy.phase_y=age==5?3:2;
            }
            /* 空扫时只保留已有的一种姿态，继续执行原厂完成回调。 */
            if(age>=7 && scene.idle>=4 && age%3 && request[1])request[1]&=-request[1];
        }
#endif
        scalar=(u16)s->main_policy.scalar;s->phase_x=s->main_policy.phase_x;s->phase_y=s->main_policy.phase_y;
        if (s->main_policy.last_tone) {
            gfx_170_transform(input,1,s->main_input,1,s->main_policy.last_tone);
            *(af3_u32 *)(request+136)=(af3_u32)s->main_input;clean_input(s->main_input);
        }
        ++s->main_requests;
    }
    ((af3_u32 (*)(const u16 *))0x011FF9D8)(&scalar);
    s->budget=route_budget(request);s->pending=1;++s->requests;
    trace(162,WORD(GFX_AF3_REQUEST_ID),scalar|(s->plan.local ? 0 : s->main_policy.last_tone<<16),
          *(af3_u32 *)(request+136),s->budget);
}

/* 方法说明：输入平移后的几何原点同步给XP4和原厂后续投影。 */
void gfx_af3_native_phase(void) {
    Af3Runtime *s=&gfx_af3_runtime;
    for (af3_u32 i=0;i<15;++i) {
        af3_u32 x=0xFFF7C33Cu+i*20,y=0xFFF7C340u+i*20;
        WORD(x)=(WORD(x)&~0x3FFFFu)|(((WORD(x)&0x3FFFFu)+s->phase_x*256)&0x3FFFFu);
        WORD(y)=(WORD(y)&~0x1FFFFu)|(((WORD(y)&0x1FFFFu)+s->phase_y*256)&0x1FFFFu);
        if(i<12 && !s->plan.local) {
            trust.geometry[i][0]=WORD(x-4)&65535;
            trust.geometry[i][1]=WORD(x)&0x3ffff;
            trust.geometry[i][2]=WORD(y)&0x1ffff;
        }
    }
}

/* 方法说明：只映射脸几何；原厂眼搜索读取全图，眼坐标继续保留全图坐标。 */
void gfx_af3_native_map_face(af3_u8 *record) {
    Af3Runtime *s=&gfx_af3_runtime;if (!s->plan.local || s->feedback_busy) return;
    const GfxAf3Plan *p=&s->plan;
    *(af3_u32 *)(record)=*(af3_u32 *)(record)*p->width/640+p->x*128;
    *(af3_u32 *)(record+4)=*(af3_u32 *)(record+4)*p->height/480+p->y*128;
    *(af3_u32 *)(record+12)=*(af3_u32 *)(record+12)*p->width/640+p->x*128;
    *(af3_u32 *)(record+16)=*(af3_u32 *)(record+16)*p->height/480+p->y*128;
    *(u16 *)(record+20)=(u16)(*(u16 *)(record+20)*p->width/640);
    *(u16 *)(record+22)=(u16)(*(u16 *)(record+22)*p->height/480);
}

/* 方法说明：眼搜索另有192字节原厂描述，几何与历史眼初值一起从局部回映全图。 */
void gfx_af3_native_map_eye_descriptor(af3_u8 *record) {
    Af3Runtime *s=&gfx_af3_runtime;if (!s->plan.local) return;
    const GfxAf3Plan *p=&s->plan;
    for (af3_u32 at=4;at<=12;at+=8) {
        *(af3_u32 *)(record+at)=*(af3_u32 *)(record+at)*p->width/640+p->x*128;
        *(af3_u32 *)(record+at+4)=*(af3_u32 *)(record+at+4)*p->height/480+p->y*128;
    }
    *(u16 *)(record+0x16)=(u16)(*(u16 *)(record+0x16)*p->width/640);
    *(u16 *)(record+0x18)=(u16)(*(u16 *)(record+0x18)*p->height/480);
    for (af3_u32 at=0xa8;at<=0xb0;at+=8) {
        af3_u32 *point=(af3_u32 *)(record+at);
        if (point[0] && point[1]) {
            point[0]=point[0]*p->width/640+p->x;
            point[1]=point[1]*p->height/480+p->y;
        }
    }
}

/* 方法说明：公开SDK的脸几何在原厂视口转换前映回全图，内部历史保持局部坐标。 */
af3_u32 gfx_af3_native_box(af3_u32 mode,const void *viewport,const af3_u8 *record,void *output) {
    af3_u32 copy[18];af3_u8 *bytes=(af3_u8 *)copy;
    for (af3_u32 i=0;i<72;++i) bytes[i]=record[i];
    /* 按投影前的中心和尺寸识别候选，视口变化不会串框。 */
    volatile unsigned sdk_base=ranges[6].address; /* 保留可迁移的正地址常量。 */
    unsigned i=((unsigned)output-sdk_base-4)/72;
    if(i<10){trust.key[i][0]=copy[0];trust.key[i][1]=copy[1];trust.key[i][2]=copy[5];}
    gfx_af3_native_map_face(bytes);
    return ((af3_u32 (*)(af3_u32,const void *,const void *,void *))0x025B0464)(mode,viewport,copy,output);
}

/* 方法说明：原厂发布bank完成后读取本次SDK数量，再推进与电脑评测相同的反馈状态。 */
void gfx_af3_native_complete(void) {
    Af3Runtime *s=&gfx_af3_runtime;
    static const u16 viewport[12]={0,0,640,480,640,480,0,0,640,480,640,480};
    s->feedback_busy=1;
    ((af3_u32 (*)(af3_u32,const void *,af3_u32,void *))0x025B3C3C)(3,viewport,1,s->public_records);
    s->feedback_busy=0;s->raw=BYTE(0x03ABA4BC);s->sdk=s->public_records[0];
    if (s->plan.local) gfx_af3_local_feedback(&s->local_policy,s->raw,s->budget);
    else gfx_170_feedback(&s->main_policy,(const af3_u8 *)REQUEST,s->raw,s->sdk);
    gfx_af3_live_feedback(&s->live,s->raw,s->sdk,s->budget);s->pending=0;
#ifdef GFX_AF3_REARM
    if(!s->plan.local)feedback_trial(&s->main_policy,s->raw,s->sdk,s->budget);
    resume_window(&s->live,s->sdk,s->budget);
#endif
#ifdef GFX_AF3_FOURTH
    if(!gfx_af3_disabled_seen)scene_result(s);
    fourth_feedback(s);
#endif
    trace(161,WORD(GFX_AF3_REQUEST_ID),s->raw|(s->sdk<<8)|(s->active_lane<<16),
          s->budget,s->live.main_misses|(s->live.local_misses<<16));
}

/* 方法说明：原厂取消已经结束且脸检测关闭时，归还主链历史并重置下一次开启的调度。 */
void gfx_af3_native_cancelled(void) {
    Af3Runtime *s=&gfx_af3_runtime;
#ifdef GFX_AF3_FOURTH
    reset_fourth();
#endif
    if (!BYTE(0x01C982B7)) {
        if (s->active_lane) switch_context(0,0);
        gfx_af3_live_reset(&s->live);gfx_170_reset(&s->main_policy);trust_reset();
        s->plan.local=0;s->pending=0;
        trace(164,s->requests,0,s->main_requests,s->local_requests);
    }
}

/* 方法说明：原厂读取公开候选时记录检测关闭，任务的历史切换留在下次接受入口执行。 */
void gfx_af3_native_observe(void) {
    if (!BYTE(0x01C982B7)) gfx_af3_disabled_seen=1;
}

/* 方法说明：定时器到期时按所属输入链处理，非当前链保留到期状态。 */
void gfx_af3_native_timer_fire(af3_u32 lane) {
    Af3Runtime *s=&gfx_af3_runtime;NativeContext *context=&s->context[lane];
    ((af3_u32 (*)(af3_u32,af3_i32))0x012B6834)(0x91,-1);
    if (lane==s->active_lane) ((void (*)(af3_u32))0x025B495C)(0);
    else {((af3_u32 (*)(af3_u32))0x01296E74)(context->handle);context->due=1;context->live=0;}
    ((af3_u32 (*)(af3_u32))0x012B6884)(0x91);
}

/* 方法说明：原厂回调入参是句柄，主链使用固定入口登记自身归属。 */
void gfx_af3_native_main_timer(void) { gfx_af3_native_timer_fire(0); }
/* 方法说明：局部链使用另一固定入口，沿用原厂回调入参约定。 */
void gfx_af3_native_local_timer(void) { gfx_af3_native_timer_fire(1); }

/* 方法说明：保留原厂第二参数，按当前输入链选择固定回调入口。 */
af3_u32 gfx_af3_native_timer_create(af3_u32 delay,af3_u32 argument,void *callback,af3_u32 *handle) {
    Af3Runtime *s=&gfx_af3_runtime;NativeContext *context=&s->context[s->active_lane];
    (void)callback;
    void *entry=s->active_lane ? gfx_af3_native_local_timer : gfx_af3_native_main_timer;
    af3_u32 result=((af3_u32 (*)(af3_u32,af3_u32,void *,af3_u32 *))0x01296C04)(delay,argument,entry,handle);
    context->handle=*handle;context->live=result==0;context->due=0;
    return result;
}

/* 方法说明：原厂取消当前链定时器时同步句柄所有权。 */
af3_u32 gfx_af3_native_timer_cancel(af3_u32 handle) {
    Af3Runtime *s=&gfx_af3_runtime;s->context[s->active_lane].live=0;
    return ((af3_u32 (*)(af3_u32))0x01296E74)(handle);
}
