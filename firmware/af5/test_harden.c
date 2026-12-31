/* AF5 硬化件主机测试：切眼/队列/S曲线/验证器插口。 */
#include <stdio.h>
#include "af5.h"
static int deny(const unsigned char *p,Face5 b){(void)p;(void)b;return 0;}
int main(void){
    Af5 s={0}; Af5Queue q={0,0,0}; int fails=0;
    if(af5_eye_switch(&s,10,20)!=0)fails++;
    if(af5_eye_switch(&s,10,20)!=0)fails++;
    if(af5_eye_switch(&s,10,20)!=1)fails++;
    af5_queue_push(&q,2,20);af5_queue_push(&q,0,10);af5_queue_push(&q,1,15);
    if(af5_queue_pop(&q)!=10||af5_queue_pop(&q)!=15||af5_queue_pop(&q)!=20)fails++;
    if(af5_scurve_step(0,100,30)!=30)fails++;
    if(af5_scurve_step(90,100,30)!=95)fails++;
    af5_set_verifier(&s,deny);
    if(!s.verify||s.verify(0,(Face5){0,0,1,1}))fails++;
    printf(fails?"FAIL %d\n":"PASS harden\n",fails);
    return fails!=0;
}
