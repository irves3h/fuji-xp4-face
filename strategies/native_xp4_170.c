// SPDX-License-Identifier: GPL-2.0-only
/* 中文类说明：将已评测170主链的固定策略移植为无堆、定点C代码，原厂继续生成基础请求。 */
#include "native_xp4_170.h"
#include "native_xp4_170_lut.h"

/* 方法说明：复制请求配置，不携带上一帧的输入图像地址。 */
static void copy_config(af3_u8 *target,const af3_u8 *source) {
    for (af3_u32 i=0;i<136;++i) target[i]=source[i];
}
/* 方法说明：按原输入定义读取亮度，灰度和YYUV使用相同640×480坐标。 */
static af3_u32 y_at(const af3_u8 *source,af3_u32 format,af3_u32 x,af3_u32 y) {
    return source[format ? y*1280+(x>>1)*4+(x&1) : y*640+x];
}
/* 方法说明：将有理数亮度舍入到最近偶数并饱和至8bit，与原numpy输入变换一致。 */
static __attribute__((always_inline)) inline af3_u32 pixel_round(af3_i32 numerator,af3_u32 denominator) {
    if (numerator<=0) return 0;
    if ((af3_u32)numerator>=255*denominator) return 255;
    af3_u32 value=(af3_u32)numerator/denominator,rem=(af3_u32)numerator%denominator;
    return value+(rem*2>denominator || (rem*2==denominator && (value&1)));
}
/* 方法说明：初始化全部策略状态，确认缓冲在发现候选时由真实请求覆盖。 */
void gfx_170_reset(Gfx170State *s) {
    af3_u8 *data=(af3_u8 *)s;
    for (af3_u32 i=0;i<sizeof(*s);++i) data[i]=0;
    s->tracking_factor=256;s->last_factor=256;
}
/* 方法说明：保留原厂基础几何，修改固定策略覆盖的字段并选择下一输入档。 */
void gfx_170_prepare(Gfx170State *s,af3_u8 *request,af3_u32 stage,af3_i32 position,af3_u32 scalar) {
    static const af3_u32 tones[13]={1,5,8,2,6,9,3,7,10,4,0,11,12};
    if (position>=0 && (af3_u32)position%4==1) request[1]=24;
    if (stage==4 && s->tracking_misses) *(unsigned short *)(request+14)=4095;
    if (s->remaining) {copy_config(request,s->confirmation);--s->remaining;}
    s->last_cold=stage<4;
    static const af3_u32 factors[3]={256,288,224};
    s->last_factor=s->last_cold ? factors[(s->empty/6)%3] : s->tracking_factor;
    s->scalar=(scalar*s->last_factor)>>8;if (s->scalar>4095) s->scalar=4095;
    s->last_tone=!s->last_cold ? s->tracking_tone : s->unpublished<6 ? 0 : tones[((s->unpublished-6)/3)%13];
    s->phase_x=s->last_tone==5 || s->last_tone==6 ? 2 : s->last_tone==7 ? 3 : 0;
    s->phase_y=s->last_tone==13 || s->last_tone==6 ? 2 : s->last_tone==7 ? 3 : 0;
}
/* 方法说明：按原始候选及SDK数量更新四次确认和成功输入保持。 */
void gfx_170_feedback(Gfx170State *s,const af3_u8 *request,af3_u32 raw,af3_u32 sdk) {
    if (s->last_cold && raw && !sdk) {copy_config(s->confirmation,request);s->remaining=4;}
    if (sdk) s->remaining=0;
    s->unpublished=sdk ? 0 : s->unpublished+1;
    s->tracking_misses=raw || s->last_cold ? 0 : s->tracking_misses+1;
    if (raw) {s->tracking_factor=s->last_factor;s->tracking_tone=s->last_tone;}
    if (sdk) s->empty=0;else if (s->last_cold && !raw) ++s->empty;
}
/* 方法说明：输出一个像素，YYUV成对组合为32位写入，色度固定为128。 */
static void store_pixel(af3_u8 *output,af3_u32 format,af3_u32 x,af3_u32 y,af3_u32 value,af3_u32 *pair) {
    if (!format) output[y*640+x]=(af3_u8)value;
    else if (!(x&1u)) *pair=value;
    else *(af3_u32 *)(output+y*1280+(x>>1)*4)=0x80800000u|*pair|(value<<8);
}

/* 方法说明：求指定列的三个纵向亮度和，复制上、下边界像素。 */
static af3_u32 column_sum(const af3_u8 *source,af3_u32 format,af3_u32 x,af3_u32 top,af3_u32 y,af3_u32 bottom) {
    return y_at(source,format,x,top)+y_at(source,format,x,y)+y_at(source,format,x,bottom);
}

/* 方法说明：用滑动列和计算原3×3均值，保持先均值舍入再锐化舍入的顺序。 */
static void sharpen(const af3_u8 *source,af3_u32 format,af3_u8 *output,af3_u32 output_format) {
    for (af3_u32 y=0;y<480;++y) {
        af3_u32 top=y ? y-1 : 0,bottom=y<479 ? y+1 : 479,pair=0;
        af3_u32 left=column_sum(source,format,0,top,y,bottom),center=left,right=column_sum(source,format,1,top,y,bottom);
        for (af3_u32 x=0;x<640;++x) {
            af3_u32 sum=left+center+right,value=y_at(source,format,x,y);
            value=pixel_round((af3_i32)(3*value)-(af3_i32)((sum+4)/9),2);
            store_pixel(output,output_format,x,y,value,&pair);
            left=center;center=right;
            if (x<638) right=column_sum(source,format,x+2,top,y,bottom);
        }
    }
}

/* 方法说明：对一对或一个像素执行固定变换，档位选择位于图像循环外。 */
#define TRANSFORM_LOOP(EXPRESSION) do { \
    for (af3_u32 y=0;y<480;++y) {af3_u32 pair=0; \
        for (af3_u32 x=0;x<640;++x) {af3_u32 value=(EXPRESSION);store_pixel(output,output_format,x,y,value,&pair);} \
    } \
} while (0)

/* 方法说明：按固定色通道计算灰度，沿用原有有理数舍入与饱和。 */
static __attribute__((always_inline)) inline af3_u32 color_pixel(const af3_u8 *source,af3_u32 format,af3_u32 x,af3_u32 y,af3_u32 tone) {
    af3_i32 value=y_at(source,format,x,y);af3_u32 at=y*1280+(x>>1)*4;
    af3_i32 u=format ? (af3_i32)source[at+2]-128 : 0,v=format ? (af3_i32)source[at+3]-128 : 0;
    if (tone==8) return pixel_round(value*500+v*701,500);
    if (tone==9) return pixel_round(value*250+u*443,250);
    return pixel_round(value*1000+v*701,1000);
}

/* 方法说明：每个请求只选择一次专用循环；像素仍来自本次输入，全部输出规则保持。 */
void gfx_170_transform(const af3_u8 *source,af3_u32 format,af3_u8 *output,af3_u32 output_format,af3_u32 tone) {
    if (tone>=1 && tone<=4) {
        const af3_u8 *lut=gfx_170_gamma[tone-1];TRANSFORM_LOOP(lut[y_at(source,format,x,y)]);
    } else if ((tone>=5 && tone<=7) || tone==13) {
        af3_u32 dx=tone==13 ? 0 : tone==7 ? 3 : 2,dy=tone==5 ? 0 : tone==7 ? 3 : 2;
        TRANSFORM_LOOP(y_at(source,format,x+dx<640 ? x+dx : 639,y+dy<480 ? y+dy : 479));
    } else if (tone==8) {TRANSFORM_LOOP(color_pixel(source,format,x,y,8));}
    else if (tone==9) {TRANSFORM_LOOP(color_pixel(source,format,x,y,9));}
    else if (tone==10) {TRANSFORM_LOOP(color_pixel(source,format,x,y,10));}
    else if (tone==11) {TRANSFORM_LOOP(y_at(source,format,x,y)*3/4+32);}
    else if (tone==12) sharpen(source,format,output,output_format);
    else {TRANSFORM_LOOP(y_at(source,format,x,y));}
}
#undef TRANSFORM_LOOP
