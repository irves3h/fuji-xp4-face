/* AF5 独立检测和接管。坐标均指 640×480 原始 YYUV 画面。 */
#pragma once
typedef struct { int x,y,w,h; } Face5;
typedef struct {
    int age,ax,ay,seen,locked,until,start,near,used,probe,attempt;
    int vx,vy,armed,eye_cur,eye_cand,eye_streak,sx,sy,smooth;
    int (*verify)(const unsigned char *,Face5);
    Face5 box,prev,pending;
    int valid,contrast,miss,tries,still;
    int patch[49],check[49];
    unsigned char bank[2496];
    signed char input[1024],a[2048] __attribute__((aligned(4))),b[1200] __attribute__((aligned(4)));
} Af5;
typedef int (*Eye5)(const unsigned char *,Face5);
/* 当前帧独立中心回归，输出定点分数和还原后的框。 */
int af5_predict(Af5 *,const unsigned char *,int,int,int,Face5 *);
/* 独立热图定位，低字节为脸分数，其次为眼分数。 */
int af5_heat(Af5 *,const unsigned char *,int,int,int,Face5 *);
/* 新会话或换人时归还上一目标。 */
void af5_reset(Af5 *,int,int);
/* 处理一轮，已有候选和弱候选均先于 AI 独立确认。 */
int af5_step(Af5 *,const unsigned char *,int,int,const Face5 *,int,const Face5 *,Eye5,Face5 *);

/* 第五代结构差分移植（XP4）：只搬结构不搬数值，阈值须逐机型标定。 */
/* 验证器插口：命中前二次几何/类内验证，0 表示不用。 */
void af5_set_verifier(Af5 *,int (*)(const unsigned char *,Face5));
/* 切眼状态机：连续 3 帧更优才切，返回当前眼 0/1。 */
int af5_eye_switch(Af5 *,int,int);
/* S 曲线刹车：接近目标减速的单步整形。 */
int af5_scurve_step(int,int,int);
/* 主体优先级队列：数值小优先，单巡逻槽排队不并行。 */
typedef struct { int prio[8],id[8],n; } Af5Queue;
int af5_queue_push(Af5Queue *,int,int);
int af5_queue_pop(Af5Queue *);
