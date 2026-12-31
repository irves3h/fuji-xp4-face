/* 通用骨架实现：深度可分离热图 + 模板距离。
   与人脸原版同构，权重/门槛由方向配置填入。 */
#include "af5_skeleton.h"
#include <string.h>

static int clampi(int a,int hi){return a<0?0:(a>hi?hi:a);}
static u8 act(const SkConfig*c,int v,int j,int cap){
  return (u8)clampi(v>>c->shifts[j],cap);
}
static int dot4(const u8*x,const i8*w,int s){
#ifdef __arm__
  unsigned v,y,a,b;
  __builtin_memcpy(&v,x,4);__builtin_memcpy(&y,w,4);
  __asm__("uxtb16 %0,%2\n\tsxtb16 %1,%3":"=&r"(a),"=&r"(b):"r"(v),"r"(y));
  __asm__("smlad %0,%1,%2,%0":"+r"(s):"r"(a),"r"(b));
  __asm__("uxtb16 %0,%2,ror #8\n\tsxtb16 %1,%3,ror #8":"=&r"(a),"=&r"(b):"r"(v),"r"(y));
  __asm__("smlad %0,%1,%2,%0":"+r"(s):"r"(a),"r"(b));
  return s;
#else
  for(int k=0;k<4;k++)s+=x[k]*w[k];
  return s;
#endif
}

void sk_reset(SkState*s){memset(s,0,sizeof(*s));}

void sk_heat(const SkConfig*c,const u8*gray,u8*out,u8*scratch){
  /* scratch 须 >= win*win*channels 量级，由调用方给 */
  const u8*x=gray; u8*dest=scratch;
  int n=c->win, ci=1;
  for(int l=0;l<c->nlayers;l++){
    const SkLayer*d=c->layers+l;
    int co=d->co, step=d->stride, side=n/step, off=(int)d->offset;
    int cap=(l==c->nlayers-1)?255:96;
    if(d->k==1&&(co&3)==0){
      /* v2通道分组:4输出通道共享输入载入;
         v4:内层smlad四宽dot4。整数结合律
         保证与逐通道版逐位等价。 */
      for(int j=side*side-1;j>=0;j--){
        const u8*in=x+j*ci;
        for(int o=0;o<co;o+=4){
          int v0=c->bias[off+o],v1=c->bias[off+o+1],
              v2=c->bias[off+o+2],v3=c->bias[off+o+3],k=0;
          const i8*w0=c->weights+d->start+ci*o;
          for(;k+4<=ci;k+=4){
            v0=dot4(in+k,w0+k,v0);
            v1=dot4(in+k,w0+ci+k,v1);
            v2=dot4(in+k,w0+2*ci+k,v2);
            v3=dot4(in+k,w0+3*ci+k,v3);
          }
          for(;k<ci;k++){int a=in[k];
            v0+=a*w0[k];v1+=a*w0[ci+k];
            v2+=a*w0[2*ci+k];v3+=a*w0[3*ci+k];}
          dest[j*co+o]=act(c,v0,off+o,cap);
          dest[j*co+o+1]=act(c,v1,off+o+1,cap);
          dest[j*co+o+2]=act(c,v2,off+o+2,cap);
          dest[j*co+o+3]=act(c,v3,off+o+3,cap);
        }
      }
    }else if(d->k==1){
      for(int j=side*side-1;j>=0;j--){
        const u8*in=x+j*ci;
        for(int o=0;o<co;o++){
          const i8*w=c->weights+d->start+ci*o;
          int v=c->bias[off+o],k=0;
          for(;k+4<=ci;k+=4)v=dot4(in+k,w+k,v);
          for(;k<ci;k++)v+=in[k]*w[k];
          dest[j*co+o]=act(c,v,off+o,cap);
        }
      }
    }else{
      for(int y=0;y<side;y++)for(int ix=0;ix<side;ix++){
        int y0=y*step-1,x0=ix*step-1;
        for(int o=0;o<co;o++){
          const i8*w=c->weights+d->start+o*9;
          int v=c->bias[off+o], ch=d->dw?o:0;
          for(int yy=0;yy<3;yy++)for(int xx=0;xx<3;xx++){
            int sy=y0+yy,sx=x0+xx;
            int val=((unsigned)sy<(unsigned)n&&(unsigned)sx<(unsigned)n)?
              x[(sy*n+sx)*ci+ch]:(l==0?128:0);
            v+=w[yy*3+xx]*val;
          }
          dest[(y*side+ix)*co+o]=act(c,v,off+o,cap);
        }
      }
    }
    if(l==c->nlayers-1){memcpy(out,dest,side*side*co);return;}
    /* 双缓冲：scratch 前后半轮换（调用方保证足够） */
    x=dest; dest=(dest==scratch)?scratch+c->scratch_half:scratch;
    ci=co;n=side;
  }
}

int sk_tmpl_dist(const u8*patch,const short*tmpl,int best){
  int sum=0; for(int i=0;i<49;i++)sum+=patch[i];
  int d=0;
  for(int i=0;i<49;i++){
    int z=49*patch[i]-sum-tmpl[i];
    d+=z<0?-z:z;
    if(d>=best)return d;
  }
  return d;
}

int sk_validate(const SkConfig*c){
  if(!c||!c->layers||!c->weights||!c->bias||!c->shifts)return -1;
  if(c->win<=0||c->nlayers<=0||c->patrol_every<1)return -2;
  int n=c->win,ci=1,maxout=0;
  for(int l=0;l<c->nlayers;l++){
    const SkLayer*d=c->layers+l;
    if(d->k!=1&&d->k!=3)return -3;
    if(d->stride<1||n%d->stride)return -4;
    if(d->dw&&d->co!=ci)return -5;
    if(d->co<1)return -6;
    int side=n/d->stride, out=side*side*d->co;
    if(out>maxout)maxout=out;
    ci=d->co;n=side;
  }
  if(c->channels&&c->channels!=ci)return -7;
  if(c->scratch_half<maxout)return -8;
  return 0;
}
