// SPDX-License-Identifier: GPL-2.0-only
/* 中文模块说明：在原厂请求内安排首次搜索与短时恢复，按候选自身的方向和亮度计算发布依据。 */
typedef struct {
    int x,y,w,h;
    unsigned quality,eye,keep,visible,key[3],age,supported;
} FaceTrack;

/* 中文结构说明：单个任务保留两代候选、上一次主链命中的局部配置及当前尺度表。 */
typedef struct {
    unsigned age,seen,back,miss,fresh,retry,saved,scale,pose,roll,tone,factor,scalar,dx,dy;
    u16 roi[4];
    unsigned geometry[12][3],key[10][3],bank,count;
    FaceTrack tracks[2][10];
    unsigned trial; /* 0 未用，1 等待一次局部复核，2 已用。 */
} Trust;
static Trust trust;

/* 方法说明：检测关闭或重新初始化时清除有效历史。 */
static void trust_reset(void) {
    trust.age=trust.seen=trust.saved=trust.fresh=trust.miss=trust.count=trust.bank=trust.retry=trust.trial=0;
}

/* 方法说明：第三次仍在搜索时，稀疏读取亮度，按明暗两端同时占比选择逆光补偿。 */
static unsigned backlit(const af3_u8 *image) {
    unsigned n=0,dark=0,bright=0;
    for(unsigned y=8;y<480;y+=16) for(unsigned x=4;x<320;x+=8) {
        unsigned v=image[y*1280+x*4];
        if(v>5){++n;dark+=v<100;bright+=v>=210;}
    }
    return bright*100>18*n && dark*100>23*n;
}

/* 方法说明：复用一次已有搜索，单姿态单角度的范围最多覆盖25个粗网格。 */
static void trust_prepare(Gfx170State *p,af3_u8 *r,unsigned confirming,const af3_u8 *image) {
    Trust *t=&trust;
    t->retry=0;
    /* 换图后只借用下一次主请求验证孤立候选，之后仍由原厂确认发布。 */
    if(t->trial==1){t->trial=2;if(confirming){t->saved=0;return;}}
    if(confirming)return;
    if(!t->seen && p->last_cold && t->age>=2 && t->age<6) {
        t->back=backlit(image);
        p->last_tone=t->back?2:6;
        p->phase_x=p->phase_y=t->back?0:2;
    }
    if(!t->saved || t->age-t->saved>=4 || !(t->fresh || t->miss==1))return;
    unsigned cost=((t->roi[2]-32)/4)*((t->roi[3]-32)/4);
    if(cost>route_budget(r))return;
    r[1]=1u<<t->pose;
    *(u16 *)(r+2)=1u<<t->scale;
    *(u16 *)(r+14)=1u<<t->roll;
    for(unsigned i=0;i<4;++i)((u16 *)(r+16+8*t->scale))[i]=t->roi[i];
    p->last_tone=t->tone;p->last_factor=t->factor;p->scalar=t->scalar;
    p->phase_x=t->dx;p->phase_y=t->dy;
    t->retry=1;
}

/* 方法说明：将原始Q7左上角投回命中尺度的搜索网格，缓存裁切配置。 */
static void remember(const af3_u8 *f,const af3_u8 *r,const Gfx170State *p) {
    Trust *t=&trust;
    unsigned k=f[0];
    if(k>=12 || f[1]>=12 || f[2]>=5 || !t->geometry[k][0])return;
    const u16 *box=(const u16 *)(r+16+8*k);
    unsigned step=t->geometry[k][0];
    u16 roi[4];
    for(unsigned j=0;j<2;++j){
        int d=(int)(WORD(f+8+4*j)*2-t->geometry[k][1+j]);
        int grid=d>0?(d+step/2)/step:0;
        int start=grid>8?(grid&~3)-8:0;
        int size=box[j+2]-start;
        if(size<36)return;
        roi[j]=box[j]+start;roi[j+2]=size>52?52:size;
    }
    for(unsigned j=0;j<4;++j)t->roi[j]=roi[j];
    t->scale=k;t->pose=f[2];t->roll=f[1];t->tone=p->last_tone;t->factor=p->last_factor;
    t->scalar=p->scalar;t->dx=p->phase_x;t->dy=p->phase_y;t->saved=t->age;
}

/* 方法说明：用原厂旋转初值衡量已有双眼的相对方向、距离和中点偏移。 */
static unsigned aligned_eyes(const FaceTrack *a,const u16 *p,unsigned roll) {
    if(roll>=12)return 0;
    for(unsigned i=0;i<4;++i)if(!p[i] || p[i]>=(i&1?480:640))return 0;
    u16 desc[88],seed[4];for(unsigned i=0;i<88;++i)desc[i]=0;
    desc[3]=a->x+a->w/2;desc[4]=a->y+a->h/2;
    desc[6]=a->w;desc[7]=a->h;desc[9]=roll<<8;
    ((void (*)(const u16 *,u16 *))0x025A3C68)(desc,seed);
    for(unsigned i=0;i<4;i+=2)
        if((p[i]==seed[i] && p[i+1]==seed[i+1]) || seed[i]>640 || seed[i+1]>480)return 0;
    int x=seed[2]-seed[0],y=seed[3]-seed[1],dx=p[2]-p[0],dy=p[3]-p[1];
    int mx=p[0]+p[2]-seed[0]-seed[2],my=p[1]+p[3]-seed[1]-seed[3];
    int u=x*x+y*y,v=dx*dx+dy*dy,c=x*dy-y*dx;
    return u>=9 && 36*u<=100*v && 100*v<=225*u && 4LL*c*c<=(long long)u*v && mx*mx+my*my<=u;
}

/* 方法说明：复用重叠率最高且达到35%的上一请求目标。 */
static void inherit_track(FaceTrack *a) {
    unsigned best=0;
    a->age=1;a->supported=0;a->quality=a->eye=a->keep=0;
    for(unsigned i=0;i<trust.count;++i) {
        FaceTrack *b=&trust.tracks[trust.bank][i];
        int w=__builtin_elementwise_min(a->x+a->w,b->x+b->w)-__builtin_elementwise_max(a->x,b->x);
        int h=__builtin_elementwise_min(a->y+a->h,b->y+b->h)-__builtin_elementwise_max(a->y,b->y);
        if(w<=0 || h<=0)continue;
        unsigned ratio=10000u*w*h/(a->w*a->h+b->w*b->h-w*h);
        if(ratio>=3500 && ratio>best){
            a->age=b->age+1;a->supported=b->supported;best=ratio;a->quality=b->quality;a->eye=b->eye;a->keep=b->keep;
        }
    }
}

/* 方法说明：仅在脸内取25个原图样本，弱候选可由历史、亮度覆盖或双眼补足。 */
static void sample_face(const FaceTrack *a,const af3_u8 *image,unsigned *g,unsigned *s) {
    static const af3_u8 pos[]={2,4,5,6,8};
    unsigned good=0,skin=0;
    for(unsigned j=0;j<5;++j)for(unsigned i=0;i<5;++i) {
        unsigned x=(10*a->x+a->w*pos[i])/20,y=a->y+a->h*pos[j]/10;
        const af3_u8 *z=image+(y<480?y:479)*1280+(x<320?x:319)*4;
        good+=z[0]>=36 && z[0]<=247 && __builtin_abs(z[2]-128)+__builtin_abs(z[3]-128)<=65;
        skin+=z[3]+4>=z[2] && z[3]>=124;
    }
    *g=good;*s=skin;
}

/* 方法说明：以原图采样、历史和真实眼点共同评估当前脸。 */
static void assess(FaceTrack *a,const af3_u8 *image,const u16 *eyes,const af3_u8 *face) {
    unsigned good,skin;
    sample_face(a,image,&good,&skin);
    inherit_track(a);
    if(face && (!a->quality || !trust.retry)) {
        unsigned support=WORD(face+20),q=WORD(face+4)+55*(support>4?3:support?support-1:0);
        if(support>=2)a->supported=1;
        if(q>a->quality)a->quality=q;
    }
    int base=(int)(a->quality?a->quality:220)-45*(good<16)-45*(skin<7);
    if(face && !a->eye)a->eye=aligned_eyes(a,eyes,face[1]);
    a->keep|=good>=22 || base+45*(int)a->eye>=180;
    a->visible=good>=10 && a->keep;
#ifdef GFX_AF3_FOURTH
    if(!a->eye && !a->supported && skin<10 && a->age<=12)a->visible=0;
#endif
}
/* 方法说明：在内部反馈读取的同一把原厂锁内保存判定，沿用内部完整候选推进调度。 */
static void evaluate_faces(Af3Runtime *s,unsigned n) {
    Trust *t=&trust;
    unsigned raw=BYTE(0x03ABA4BC);
    ++t->age;
    if(!s->plan.local){
        t->fresh=!t->seen && t->age>=3 && n && raw;
#ifdef GFX_AF3_FOURTH
        if(t->trial==2 && !t->seen)t->saved=0;
        if(scene.active && scene.age<40 && !t->trial && !t->seen && !n && raw==1 &&
           !s->main_policy.last_cold && !t->retry){
            remember((const af3_u8 *)0x03ABA4C0u,(const af3_u8 *)REQUEST,&s->main_policy);
            if(t->saved==t->age)t->trial=t->fresh=1;
        }
#endif
        t->seen|=n;t->miss=raw?0:t->miss+1;
    }
    for(unsigned i=0;i<n;++i) {
        const u16 *r=(const u16 *)(s->public_records+4+52*i);
        FaceTrack *a=&t->tracks[1-t->bank][i];
        for(unsigned k=0;k<3;++k)a->key[k]=t->key[i][k];
        a->x=r[3];a->y=r[4];a->w=r[5];a->h=r[6];
        const af3_u8 *best=0;
        unsigned dist=64*(a->w>a->h?a->w:a->h);
        for(unsigned j=0;j<raw && j<16;++j) {
            const af3_u8 *f=(const af3_u8 *)(0x03ABA4C0u+j*0x1b4);
            unsigned d=__builtin_abs((int)WORD(f+8)-a->x*128)+__builtin_abs((int)WORD(f+12)-a->y*128);
            if(d<dist){best=f;dist=d;}
        }
        if(s->plan.local) {
            const GfxAf3Plan *p=&s->plan;
            a->x=p->x+a->x*p->width/640;a->y=p->y+a->y*p->height/480;
            a->w=a->w*p->width/640;a->h=a->h*p->height/480;
        } else if(!i && best && !t->retry)remember(best,(const af3_u8 *)REQUEST,&s->main_policy);
        assess(a,(const af3_u8 *)gfx_af3_source_address,r+20,best);
    }
    t->count=n;t->bank^=1;
}

/* 方法说明：在SDK解锁前压紧公开列表，仅处理本次内部反馈已匹配的同一候选。 */
void gfx_af3_native_filter(af3_u8 *out) {
    Af3Runtime *s=&gfx_af3_runtime;
    unsigned n=out[0],used=0;
    if(n>10)return;
    if(out==s->public_records){
        if(s->pending && gfx_af3_source_address)evaluate_faces(s,n);
        return;
    }
    if(s->pending || n!=trust.count || gfx_af3_disabled_seen)return;
    for(unsigned i=0;i<n;++i) {
        FaceTrack *a=&trust.tracks[trust.bank][i];
        if(!a->visible && a->key[0]==trust.key[i][0] && a->key[1]==trust.key[i][1] && a->key[2]==trust.key[i][2])continue;
        if(used!=i)for(unsigned j=0;j<52;++j)out[4+52*used+j]=out[4+52*i+j];
        ++used;
    }
    out[0]=used;
#ifdef GFX_AF3_FOURTH
    fourth_publish(out);
#endif
    if(n && !used)out[0x20c]=0;
}
