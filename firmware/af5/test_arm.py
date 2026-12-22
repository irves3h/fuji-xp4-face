"""合成 YYUV 画面，验证 ARM 接管、遮挡释放和跨尺度分数。"""
import argparse,struct,subprocess,tempfile
from pathlib import Path
from unicorn import Uc,UC_ARCH_ARM,UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
def main():
    """以独立的 Cortex-A7 镜像运行策略用例。"""
    ap=argparse.ArgumentParser()
    ap.add_argument('--clang',default='clang')
    args=ap.parse_args()
    folder=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'test.bin'
        subprocess.run([args.clang,'--target=armv7-none-eabi','-mcpu=cortex-a7','-marm',
                        '-mfloat-abi=soft','-ffreestanding','-nostdlib','-Os',
                        '-Wl,-Ttext=0x10000,-e,test,--oformat=binary',
                        folder/'test.c',folder/'af5.c','-o',out],check=True)
        u=Uc(UC_ARCH_ARM,UC_MODE_ARM)
        u.mem_map(0,0x400000)
        u.mem_write(0x10000,out.read_bytes())
        u.reg_write(UC_ARM_REG_SP,0x300000)
        u.reg_write(UC_ARM_REG_LR,0x310000)
        u.emu_start(0x10000,0x310000,count=20000000)
        assert u.reg_read(UC_ARM_REG_PC)==0x310000
        code=struct.unpack('<I',u.mem_read(0x320000,4))[0]
        assert code==63,hex(code)
        print('AF5 ARM 接管和释放用例通过')
if __name__=='__main__':main()
