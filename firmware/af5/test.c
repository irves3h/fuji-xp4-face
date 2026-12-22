/* AF5 无外部素材的 ARM 状态转换用例。 */
#include "af5.h"
static Af5 state;
static unsigned char frame[640*480*2];
/* 固定双眼反馈，只隔离测试跟踪分支。 */
static int pair(const unsigned char *p,Face5 b){return 2;}
/* 固定入口放在第一段，按位返回测量结果。 */
void test(void){
    Face5 b={300,220,40,40},r;
    for(int i=0;i<640*480*2;i+=4){
        frame[i]=frame[i+1]=(i&16)?170:90;
        frame[i+2]=128;frame[i+3]=140;
    }
    af5_reset(&state,320,240);
    unsigned v=!af5_step(&state,frame,320,240,&b,1,0,pair,&r);
    if(af5_step(&state,frame,320,240,0,0,0,pair,&r)==2&&r.x==300)v|=2;
    for(int i=0;i<640*480*2;i++)frame[i]=0;
    if(!af5_step(&state,frame,320,240,0,0,0,pair,&r)&&!state.until)v|=4;
    af5_step(&state,frame,150,120,0,0,0,pair,&r);
    if(!state.locked&&state.age==1)v|=8;
    af5_predict(&state,frame,0,0,128,&r);
    if(r.w>0&&r.h==r.w)v|=16;
    af5_predict(&state,frame,639,479,160,&r);
    if(r.w>0&&r.h==r.w)v|=32;
    *(volatile unsigned *)0x320000=v;
}
