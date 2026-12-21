// SPDX-License-Identifier: GPL-2.0-only
/* 中文模块说明：AF三窗后以两种眼窗交叉确认脸，第四次用当前帧复核，原厂空池时低频接续。 */
typedef struct { unsigned at; u16 p[4]; } EyeVote;
typedef struct {
    EyeVote votes[15],last;
    u16 desc[88],points[4];
    unsigned next,due,priority,slot,hold,source,id,reported,track,miss,stock;
    int x,y,width,shift_x,shift_y;
    int guide_x,guide_y;
    unsigned guide_due,eye_used,borrowed,interrupted;
} FourthWindow;
static FourthWindow fourth;

/* 方法说明：换点、取消、关闭检测或原厂稳定接手时释放本轮眼位。 */
static __attribute__((noinline)) void reset_fourth(void) {
    FourthWindow *f=&fourth;
    f->next=f->due=f->priority=f->hold=f->source=f->reported=0;
    f->track=f->miss=f->stock=f->last.at=0;
    f->shift_x=f->shift_y=0;
    f->guide_due=f->borrowed=f->interrupted=0;
    f->eye_used=WORD(GFX_EYE_END);
    for(unsigned i=0;i<15;i++)f->votes[i].at=0;
}

/* 方法说明：按两眼间距允许约6至8像素平移，限制眼线方向和长度突变。 */
static __attribute__((noinline)) unsigned same_pair(const u16 *p,const u16 *q) {
    int a=p[0]-q[0],b=p[1]-q[1],c=p[2]-q[2],d=p[3]-q[3];
    int dx=p[0]-p[2],dy=p[1]-p[3],span=dx*dx+dy*dy;
    int limit=span<256?36:span<484?49:64;
    int ux=a-c,uy=b-d;
    return a*a+b*b<=limit && c*c+d*d<=limit && 16*(ux*ux+uy*uy)<=span+96;
}

/* 方法说明：只把不同位置或尺度的近期测量作为发现证据。续跟必须贴近上次复核的眼位。 */
static unsigned support_fourth(unsigned k,unsigned now,const u16 *p,unsigned repeat) {
    FourthWindow *f=&fourth;
    if(repeat)return same_pair(p,f->last.p);
    unsigned matched=0;
    for(unsigned i=0;i<15;i++){
        EyeVote *v=&f->votes[i];
        if(i!=k && v->at && now-v->at<=12 && same_pair(p,v->p)){matched=1;break;}
    }
    f->votes[k].at=now;
    for(unsigned i=0;i<4;i++)f->votes[k].p[i]=p[i];
    return matched;
}

/* 方法说明：沿眼线估计脸中心，保留原图亮度、色度检查与原厂尺度。 */
static unsigned infer_fourth(unsigned k,unsigned now,const af3_u8 *image,unsigned repeat) {
    FourthWindow *f=&fourth;
    const u16 *p=f->points;
    int dx=p[0]-p[2],dy=p[1]-p[3],square=dx*dx+dy*dy;
    int w=1;
    while(w*w*9<64*square)++w;
    FaceTrack a;
    a.x=(p[0]+p[2]-dy-w)/2;a.y=(p[1]+p[3]+dx-w)/2;a.w=a.h=w;
    if(a.x<=0 || a.y<=0 || a.x+w>=640 || a.y+w>=480)return 1;
    unsigned good,skin;
    sample_face(&a,image,&good,&skin);
    if(good<16 || skin<7)return 2;
    int size=w<36?32:w<45?40:w<57?51:64;
    int x=a.x+(w-size)/2,y=a.y+(w-size)/2;
    if(x<=0 || y<=0 || x+size>=640 || y+size>=480)return 1;
    if(!support_fourth(k,now,p,repeat))return 3;
    if(repeat){
        /* 眼对整体平移时，让下一次局部搜索跟随，单眼抖动由两眼均值减弱。 */
        f->shift_x+=(p[0]+p[2]-f->last.p[0]-f->last.p[2])/2;
        f->shift_y+=(p[1]+p[3]-f->last.p[1]-f->last.p[3])/2;
    }
    f->x=x;f->y=y;f->width=size;f->slot=k;
    f->last.at=now;
    for(unsigned i=0;i<4;i++)f->last.p[i]=p[i];
    return 4;
}

/* 方法说明：只消费本轮已发布脸附近的原厂逆变换双眼。复用已提交的 RAM 事件，不调用文件接口。 */
static __attribute__((section(".eye4"),noinline)) unsigned stock_pair(unsigned epoch,u16 *p) {
    FourthWindow *f=&fourth;
    unsigned id=WORD(GFX_AF3_REQUEST_ID);
    /* 复搜丢失时必须用当前帧重新找回，避免自反馈反复维持错误目标。 */
    if(!f->track || !f->reported || f->miss || f->borrowed || epoch==f->eye_used)return 0;
    f->eye_used=epoch;
    unsigned top=__atomic_load_n((unsigned *)GFX_EYE_CURSOR,__ATOMIC_ACQUIRE),found=0;
    for(unsigned n=0;n<32 && n<top;n++){
        unsigned seq=top-n;
        volatile unsigned *r=(volatile unsigned *)(GFX_EYE_RING+32*((seq-1)&511));
        if(__atomic_load_n(r,__ATOMIC_ACQUIRE)!=seq || r[4]!=epoch)continue;
        if(r[1]==69){
            unsigned a=r[6],b=r[7];
            p[0]=a;p[1]=a>>16;p[2]=b;p[3]=b>>16;
            found=1;
        }else if(found && r[1]==68){
            unsigned source=r[5];
            if(id-source>3 || source<f->id || r[0]!=seq)return 0;
            for(unsigned i=0;i<4;i++)if(!p[i] || p[i]>=(i&1?480:640))return 0;
            if(!same_pair(p,f->last.p))return 0;
            int ux=p[0]-p[2]-f->last.p[0]+f->last.p[2];
            int uy=p[1]-p[3]-f->last.p[1]+f->last.p[3];
            if(ux*ux+uy*uy>9)return 0;
            /* 稳定时沿用窗口，避免原厂和补搜的细微眼点差异导致尺度来回切换。 */
            int dx=(p[0]+p[2]-f->last.p[0]-f->last.p[2])/2;
            int dy=(p[1]+p[3]-f->last.p[1]-f->last.p[3])/2;
            /* 小脸的两种眼窗容易有系统偏差，移动超过脸宽八分之一时交给当帧重搜。 */
            if(64*(dx*dx+dy*dy)>f->width*f->width)return 0;
            if(dx*dx+dy*dy<=4){
                for(unsigned i=0;i<4;i++)p[i]=f->last.p[i];
            }else if(ux*ux+uy*uy>1)return 0;
            return 1;
        }
        if(r[0]!=seq)return 0;
    }
    return 0;
}

/* 方法说明：单眼只修正下一次原定搜索中心，两眼仍由不同窗口确认。 */
static __attribute__((section(".eye4"),noinline)) void guide_one(unsigned now,unsigned k,int x,int y,int w,const u16 *p){
    FourthWindow *f=&fourth;
    if(k || (p[0]==0)==(p[2]==0))return;
    unsigned j=p[0]?0:2;
    if(!p[j+1])return;
    int dx=p[j]-x+(j?1:-1)*(w/5),dy=p[j+1]-y+w/5;
    /* 只校正中心小窗的高度偏差，水平不确定时保留预定扫描。 */
    if(__builtin_abs(dx)*2>__builtin_abs(dy) || __builtin_abs(dy)>w/8 || dx*dx+dy*dy<4)return;
    f->guide_x=dx;f->guide_y=dy;f->guide_due=now+4;
}

/* 方法说明：仅在原眼任务空闲时执行一次搜索。首次眼对提前到下一请求复核，随后归还时间预算。 */
static __attribute__((section(".eye4"),noinline)) unsigned try_fourth(Af3Runtime *s) {
    static const signed char offsets[5][2]={{0,0},{-14,10},{14,10},{-14,-10},{14,-10}};
    static const af3_u8 widths[3]={32,40,56};
    FourthWindow *f=&fourth;
    const af3_u8 *image=(const af3_u8 *)gfx_af3_source_address;
    unsigned epoch=WORD(GFX_EYE_BEGIN),now=s->requests;
    if(epoch!=WORD(GFX_EYE_END))return 0;
    unsigned repeat=f->track || f->hold;
    unsigned priority=!repeat && f->priority;
    unsigned k=repeat?f->slot:priority?f->priority-1:f->next;
    if(!repeat && k==f->next)f->next=(k+1)%15;
    f->priority=0;f->due=now+(priority?5:3);
    int cx=(s->live.schedule.center_x+32768)>>16,cy=(s->live.schedule.center_y+32768)>>16;
    int x=cx+offsets[k/3][0]+f->shift_x,y=cy+offsets[k/3][1]+f->shift_y,w=widths[k%3];
    unsigned guided=!repeat && !priority && f->guide_due && now<=f->guide_due;
    if(guided){x+=f->guide_x;y+=f->guide_y;}
    f->guide_due=0;
    if(x<w/2 || y<w/2 || x+w/2>=640 || y+w/2>=480){
        if(repeat)reset_fourth();
        return 0;
    }
    u16 *d=f->desc,*p=f->points;
    unsigned stage=0,interrupted=f->interrupted;
    if(repeat && stock_pair(epoch,p) && infer_fourth(k,now,image,1)==4){
        f->borrowed=1;f->hold=f->miss=0;f->due=now+3;
        stage=9;
    }else{
        f->borrowed=0;
        for(unsigned i=0;i<88;++i)d[i]=0;
        d[3]=x;d[4]=y;d[6]=d[7]=w;
        ((void (*)(const u16 *,u16 *))0x025A3C68)(d,p);
        ((void (*)(const u16 *,const af3_u8 *,unsigned,unsigned,u16 *))0x025A7A4C)(d,image,640,480,p);
        FaceTrack a;
        a.x=x-w/2;a.y=y-w/2;a.w=a.h=w;
        if(epoch==WORD(GFX_EYE_BEGIN) && aligned_eyes(&a,p,0))stage=infer_fourth(k,now,image,repeat);
        if(!stage && !repeat && !priority && !guided && epoch==WORD(GFX_EYE_BEGIN))guide_one(now,k,x,y,w,p);
        if(repeat){
            f->hold=0;f->interrupted=0;
            if(stage==4){
                stage=f->track?7:5;f->miss=0;f->due=now+3;
            }else{
                stage=f->track?8:6;
                if(!f->track || ++f->miss>=2)reset_fourth();
            }
        }else if(stage==4){
            f->hold=now;f->due=now+3;f->reported=0;f->interrupted=0;
        }else if(stage==3 && !priority){
            f->priority=k%3==2?k:k+2;f->due=now+1;
        }
    }
    trace(165,WORD(GFX_AF3_REQUEST_ID),k|(stage<<4)|(cx<<8)|(cy<<18)|(guided<<31)|(interrupted<<30),p[0]|(p[1]<<16),p[2]|(p[3]<<16));
    return stage;
}

/* 方法说明：两次实时复核之间只在当前脸区采样仍合格时沿用，黑场立即停止供给。 */
static unsigned carry_fourth(unsigned now) {
    FourthWindow *f=&fourth;
    if(!f->track || f->miss || now-f->last.at>2)return 0;
    unsigned good,skin;
    FaceTrack a;
    a.x=f->x;a.y=f->y;a.w=a.h=f->width;
    sample_face(&a,(const af3_u8 *)gfx_af3_source_address,&good,&skin);
    return good>=16 && skin>=7;
}

/* 方法说明：原厂池非空时让路并保留短期证据。只有新搜到的眼对才允许续跟供给。 */
void gfx_af3_native_fourth(af3_u8 *pool,const af3_u32 *work) {
    Af3Runtime *s=&gfx_af3_runtime;
    FourthWindow *f=&fourth;
    unsigned now=s->requests;
    if(BYTE(0x01C982B7)!=1 || !BYTE(0x01C982B9))reset_fourth();
    else if(s->pending && !s->plan.local){
        if(f->last.at && now-f->last.at>9)reset_fourth();
        if(pool[0]){
            if(f->hold){
                /* 候选池先让原厂使用，中断后只允许实时双眼复核成功再送回。 */
                if(now-f->hold>4)reset_fourth();
                else {f->interrupted=1;f->due=now+1;}
            }
        }else if(s->budget && gfx_af3_source_address && s->live.schedule.roi_index>=3 &&
                 (f->track || f->hold || recovery.empty>=7)){
            unsigned stage=(int)(now-f->due)>=0?try_fourth(s):0;
            if(stage==5 || stage==7 || stage==9 || (f->hold && !f->interrupted && now-f->hold<=2) || carry_fourth(now)){
                unsigned w=f->width;
                WORD(pool+4)=w==32?0:w==40?1:w==51?2:3;
                WORD(pool+8)=work[8]<240?240:work[8];
                WORD(pool+12)=f->x*128;WORD(pool+16)=f->y*128;pool[0]=1;
                f->source=now;f->id=WORD(GFX_AF3_REQUEST_ID);
                trace(166,f->id,f->x|(f->y<<16),w,stage==9?6:stage==7?4:stage==5?3:f->track?5:now-f->hold);
            }
        }
    }
    ((void (*)(af3_u8 *,const af3_u32 *))0x025AB9B0)(pool,work);
}

/* 方法说明：只接受靠近第四窗反推中心的人脸。 */
static unsigned fourth_match(const af3_u8 *out) {
    FourthWindow *f=&fourth;
    for(unsigned i=0;i<out[0];i++){
        const u16 *r=(const u16 *)(out+4+i*52);
        int dx=2*(r[3]-f->x)+r[5]-f->width,dy=2*(r[4]-f->y)+r[6]-f->width;
        if(dx*dx+dy*dy<=f->width*f->width)return i+1;
    }
    return 0;
}

/* 方法说明：只对已匹配的第四窗脸接续。连续两次原厂有真实候选并发布后交还主链。 */
static void fourth_feedback(Af3Runtime *s) {
    FourthWindow *f=&fourth;
    if(s->plan.local)return;
    unsigned native=s->raw && f->source!=s->requests;
    f->stock=native && s->sdk?f->stock+1:0;
    if(!s->sdk)return;
    if(f->stock>=2 || !f->source || s->requests-f->source>9 || !fourth_match(s->public_records)){
        reset_fourth();return;
    }
    if(!f->hold)f->track=1;
}

/* 方法说明：同一轮只记录一次公开匹配，后续复查用165事件的阶段7和8统计。 */
static void fourth_publish(const af3_u8 *out) {
    FourthWindow *f=&fourth;
    if(f->reported || !f->source || gfx_af3_runtime.requests-f->source>3)return;
    unsigned n=fourth_match(out);
    if(!n)return;
    const u16 *r=(const u16 *)(out+4+(n-1)*52);
    trace(167,f->id,WORD(GFX_AF3_REQUEST_ID),r[3]|(r[4]<<16),r[5]|(r[6]<<16));
    f->reported=1;
}
