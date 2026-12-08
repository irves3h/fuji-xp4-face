/* SPDX-License-Identifier: GPL-2.0-only */
/* 中文类说明：独立C实现190主链与AF三窗调度、当前帧定点缩放及脸眼坐标回映。 */
#include "native_xp4_af3.h"

/* 方法说明：按Python既有协议使用最近偶数舍入，并将源窗口平移到输入图范围内。 */
static af3_u32 origin(af3_i32 center,af3_u32 length,af3_u32 bound) {
    af3_i32 value=center-(af3_i32)(length*32768u);
    if (value<=0) return 0;
    af3_u32 first=(af3_u32)value>>16,part=(af3_u32)value&65535u;
    if (part>32768u || (part==32768u && (first&1u))) ++first;
    return first>bound-length ? bound-length : first;
}

/* 方法说明：清空一次会话，不保留上一输入窗口的候选计数。 */
void gfx_af3_reset(GfxAf3State *s) {
    s->requests=0;s->recent_raw=0;s->stable_main=0;s->roi_index=0;
    s->roi_steps=0;s->last_local=0;s->enabled=0;
    s->center_x=0;s->center_y=0;s->area_width=0;
}

/* 方法说明：完整输入先运行20次；稳定目标继续主链，其他情况依次选择AF附近三档。 */
void gfx_af3_next(GfxAf3State *s,af3_u32 enabled,af3_i32 x,af3_i32 y,af3_u32 area,GfxAf3Plan *p) {
    if (!enabled) gfx_af3_reset(s);
    else if (!s->enabled || s->center_x!=x || s->center_y!=y || s->area_width!=area) {
        gfx_af3_reset(s);s->enabled=1;s->center_x=x;s->center_y=y;s->area_width=area;
    }
    p->local=enabled && s->requests>=20 && !s->stable_main && s->roi_index<3;
    p->x=0;p->y=0;p->width=640;p->height=480;p->index=s->roi_index;
    if (p->local) {
        static const af3_u32 widths[3]={320,404,508},heights[3]={240,303,381};
        af3_u32 start=area<=32 ? 0 : area<=64 ? 1 : 2;
        af3_u32 index=(start+s->roi_index)%3;
        p->width=widths[index];p->height=heights[index];
        p->x=origin(x,p->width,640);p->y=origin(y,p->height,480);
    }
    s->last_local=p->local;
}

/* 方法说明：保留原20次稳定判断和每窗最多4次确认，首轮全空立即换窗。 */
void gfx_af3_feedback(GfxAf3State *s,af3_u32 raw,af3_u32 sdk) {
    if (!s->enabled) return;
    s->recent_raw=((s->recent_raw<<1)|(raw!=0))&31u;++s->requests;
    if (s->requests==20) {
        af3_u32 bits=s->recent_raw,count=0;
        for (;bits;bits>>=1) count+=bits&1u;
        s->stable_main=sdk!=0 && count>=4;
    }
    if (s->last_local) {
        ++s->roi_steps;
        if (s->roi_steps>=4 || (s->roi_steps==1 && !raw && !sdk)) {
            ++s->roi_index;s->roi_steps=0;
        }
    }
}

/* 方法说明：按原YYUV的两个亮度后接U/V排列读取当前源像素。 */
static af3_u32 luma(const af3_u8 *source,af3_u32 format,af3_u32 x,af3_u32 y) {
    return source[format ? y*1280+(x>>1)*4+(x&1) : y*640+x];
}

/* 中文结构说明：只缓存尺寸相关系数；两行像素缓存每次调用重新填充当前帧。 */
typedef struct {
    af3_u32 width,height,ix[640],wx[640],iy[480],wy[480];
    af3_u8 rows[2][640];
} ResizeWork;

/* 方法说明：使首次缩放重新生成系数，后续尺寸相同时复用。 */
void gfx_af3_resize_init(af3_u8 *scratch) {
    ResizeWork *w=(ResizeWork *)scratch;w->width=0;w->height=0;
}

/* 方法说明：沿用原22位权重和像素中心取整，按横纵长度生成映射。 */
static void coefficients(af3_u32 length,af3_u32 count,af3_u32 *indices,af3_u32 *weights) {
    for (af3_u32 i=0;i<count;++i) {
        af3_i32 position=(af3_i32)((2*i+1)*length)-(af3_i32)count;
        if (position<=0) {indices[i]=0;weights[i]=0;}
        else if ((af3_u32)position>=(length-1)*count*2) {indices[i]=length-1;weights[i]=0;}
        else {
            indices[i]=(af3_u32)position/(count*2);
            af3_u32 remainder=(af3_u32)position%(count*2);
            weights[i]=count==640 ? (remainder*16384+2)/5 : (remainder*65536+7)/15;
        }
    }
}

/* 方法说明：生成当前帧指定源行的横向8位结果，保持原先横向独立舍入。 */
static void horizontal(const af3_u8 *source,af3_u32 format,const GfxAf3Plan *p,ResizeWork *w,af3_u32 row) {
    af3_u8 *out=w->rows[row&1u];
    for (af3_u32 x=0;x<640;++x) {
        af3_u32 a=luma(source,format,p->x+w->ix[x],p->y+row);
        af3_u32 b=w->wx[x] ? luma(source,format,p->x+w->ix[x]+1,p->y+row) : a;
        out[x]=(af3_u8)((a*(4194304-w->wx[x])+b*w->wx[x]+2097152)>>22);
    }
}

/* 方法说明：流式复用两行横向结果；每个请求读取当前帧，尺寸变化时更新系数。 */
void gfx_af3_resize(const af3_u8 *source,af3_u32 format,const GfxAf3Plan *p,af3_u8 *scratch,af3_u8 *output,af3_u32 output_format) {
    ResizeWork *w=(ResizeWork *)scratch;
    if (w->width!=p->width || w->height!=p->height) {
        coefficients(p->width,640,w->ix,w->wx);coefficients(p->height,480,w->iy,w->wy);
        w->width=p->width;w->height=p->height;
    }
    af3_u32 loaded[2]={~0u,~0u};
    for (af3_u32 y=0;y<480;++y) {
        af3_u32 row=w->iy[y],weight=w->wy[y];
        if (loaded[row&1u]!=row) {horizontal(source,format,p,w,row);loaded[row&1u]=row;}
        if (weight && loaded[(row+1)&1u]!=row+1) {horizontal(source,format,p,w,row+1);loaded[(row+1)&1u]=row+1;}
        const af3_u8 *a=w->rows[row&1u],*b=weight ? w->rows[(row+1)&1u] : a;
        if (output_format) {
            af3_u32 *out=(af3_u32 *)(output+y*1280);
            for (af3_u32 x=0;x<640;x+=2) {
                af3_u32 first=(a[x]*(4194304-weight)+b[x]*weight+2097152)>>22;
                af3_u32 second=(a[x+1]*(4194304-weight)+b[x+1]*weight+2097152)>>22;
                out[x/2]=0x80800000u|first|(second<<8);
            }
        } else {
            for (af3_u32 x=0;x<640;++x)
                output[y*640+x]=(af3_u8)((a[x]*(4194304-weight)+b[x]*weight+2097152)>>22);
        }
    }
}

/* 方法说明：脸框宽高与两个眼点均可使用同一仿射比例，保留1/128像素精度。 */
void gfx_af3_map_q7(const GfxAf3Plan *p,const af3_u32 *local,af3_u32 *global) {
    global[0]=local[0]*p->width/640+p->x*128;
    global[1]=local[1]*p->height/480+p->y*128;
    global[2]=local[2]*p->width/640;
    global[3]=local[3]*p->height/480;
}
