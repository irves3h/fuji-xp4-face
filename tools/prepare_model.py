# SPDX-License-Identifier: GPL-2.0-only
"""中文模块说明：仅用Python标准库从GFX100S 2.13 DAT导出独立XP4模型。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]


class FirmwareTables:
    """中文类说明：持有反相DAT及分类器描述所在应用段，提供原厂地址读取。"""

    def __init__(self, path, config):
        """方法说明：复用2.13输入识别，在内存解包应用段，原文件保持只读。"""
        raw = path.read_bytes()
        if len(raw) != config['source_bytes'] or hashlib.sha256(raw).hexdigest() != config['source_sha256']:
            raise ValueError('请提供GFX100S 2.13原厂GXUP0004.DAT')
        self.data = raw.translate(bytes.maketrans(bytes(range(256)), bytes(255-i for i in range(256))))
        self.config = config
        region = config['application']
        self.base = region['address']
        self.application = self.unpack(region['dat_offset'])

    def unpack(self, start):
        """方法说明：按既有method-4规则恢复应用段并核对段头声明长度。"""
        size, packed = struct.unpack_from('<2I', self.data, start)
        body = memoryview(self.data)[start+20:start+packed]
        result = bytearray()
        position = 0
        while position < len(body):
            command = body[position]
            position += 1
            if command < 128:
                result.extend(body[position:position+command])
                position += command
            else:
                second = body[position]
                position += 1
                distance = ((command & 127) << 4) | (second >> 4)
                for _ in range(second & 15):
                    result.append(result[-distance])
        if len(result) != size:
            raise ValueError('method-4段长度与头部不符')
        return result

    def read(self, address, size):
        """方法说明：按应用RAM地址或分类表原始映射读取明确长度的字节。"""
        if address >= self.base:
            at = address-self.base
            return self.application[at:at+size]
        at = address+self.config['classifier_dat_bias']
        return self.data[at:at+size]

    def bank(self, task):
        """方法说明：解析一组P／A／B／C描述，返回原始坐标、评分及有符号门槛。"""
        bank, address, count = task
        head = self.read(address, (4 if bank == 'P' else count*4)+count*12)
        sizes = struct.unpack_from('<'+'H'*count, head)
        pointer_at = 4 if bank == 'P' else count*4
        pointers = [struct.unpack_from('<'+'I'*count, head, pointer_at+i*count*4) for i in range(3)]
        groups = []
        for i, size in enumerate(sizes):
            coordinates = list(struct.unpack('<'+'Q'*size, self.read(pointers[0][i], size*8)))
            lookup = self.read(pointers[1][i], size*128)
            thresholds = [v-4096 if v >= 2048 else v for v in struct.unpack('<'+'H'*size, self.read(pointers[2][i], size*2))]
            groups.append((coordinates, lookup, thresholds))
        return bank, groups


def route(pose, roll):
    """方法说明：使用已还原的姿态和倾角规则选择原表、镜像及90度旋转。"""
    if pose == 0:
        bank = 'A'
        residue = roll % 3
        pair = int(residue != 0)
        mirror = residue == 1
        quarter = ((roll-1)//3 if mirror else (roll+int(residue == 2))//3) % 4
    else:
        bank = 'B' if pose < 3 else 'C'
        mirror = pose % 2 == 0
        residue = ((-roll if mirror else roll) % 12) % 3
        pair = residue
        quarter = ((roll-(-(0, 1, -1)[residue] if mirror else (0, 1, -1)[residue]))//3) % 4
    return bank, pair*2, quarter, mirror


def transform(group, quarter, mirror):
    """方法说明：变换三层坐标，奇数次旋转交换方向平滑模式，保留原评分字节。"""
    coordinates, lookup, thresholds = group
    transformed = []
    for word in coordinates:
        flag = word >> 60
        edge = (32 >> (flag & 3))-1
        result = 0
        for pair in range(6):
            x, y = (word >> (pair*10)) & 31, (word >> (pair*10+5)) & 31
            if mirror:
                x = edge-x
            for _ in range(quarter):
                x, y = edge-y, x
            result |= x << (pair*10) | y << (pair*10+5)
        if quarter % 2 and flag >> 2 in (2, 3):
            flag = flag+4 if flag >> 2 == 2 else flag-4
        transformed.append(result | flag << 60)
    return transformed, lookup, thresholds


def prepare(dat, output, profile, config_path):
    """方法说明：四线程准备表组和60条路由，导出与Rust库共用的241组模型格式。"""
    config = json.loads(config_path.read_text('utf8'))
    tables = FirmwareTables(dat, config)
    tasks = [('P', 0x0287623C, 1), ('A', 0x02876128, 4), ('B', 0x028761C8, 6), ('C', 0x02876168, 6)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        banks = dict(pool.map(tables.bank, tasks))

        def one(pair):
            """方法说明：独立生成当前姿态倾角的两个完整分类器。"""
            pose, roll = pair
            bank, first, quarter, mirror = route(pose, roll)
            return pose, roll, bank, [transform(banks[bank][i], quarter, mirror) for i in (first, first+1)]

        rows = list(pool.map(one, ((p, r) for p in range(5) for r in range(12))))
    blob = bytearray()
    groups = []

    def append(group, limit=None, margin=0):
        """方法说明：连续写入坐标、评分和门槛，按配置选择A／C门槛余量。"""
        coords, lookup, thresholds = group
        count = len(coords) if limit is None else limit
        offsets = []
        for data in (struct.pack('<'+'Q'*count, *coords[:count]), lookup[:count*128],
                     struct.pack('<'+'h'*count, *(max(-2048, v-margin) for v in thresholds[:count]))):
            offsets.append(len(blob))
            blob.extend(data)
        groups.append(dict(features=count, offsets=offsets))
        return len(groups)-1

    append(banks['P'][0])
    routes = []
    for pose, roll, bank, pair in rows:
        margin = 48 if profile == 'ac48' and bank in ('A', 'C') else 0
        indices = [append(pair[0], n, margin) for n in (50, 200)]
        indices.extend(append(g, margin=margin) for g in pair)
        routes.append(dict(pose=pose, roll=roll, indices=indices))
    roots = [list(struct.unpack('<4H', tables.read(0x0287608C+i*8, 8))) for i in range(3)]
    dimensions = [list(struct.unpack('<2H', tables.read(0x0287578C+0x450+i*16, 4))) for i in range(23)]
    request = bytearray(144)
    request[1], request[4] = 31, 1
    struct.pack_into('<H', request, 2, 0x7fff)
    struct.pack_into('<I', request, 8, config['threshold'])
    struct.pack_into('<H', request, 14, 0x0fff)
    for i, (width, height) in enumerate(dimensions[:15]):
        struct.pack_into('<4H', request, 16+i*8, 0, 0, width, height)
    model = dict(dimensions=dimensions, roots=roots, tone=list(tables.read(0x00C755E0, 256)),
                 gain=list(struct.unpack('<256H', tables.read(0x00C756E0, 512))), groups=groups, routes=routes,
                 request=list(request), geometry=config['geometry'], weights=config['weights'],
                 threshold=config['threshold'], margins=list(struct.unpack('<15I', tables.read(0x02876988+60, 60))),
                 empty_rescue=False)
    output.mkdir(parents=True, exist_ok=True)
    (output/'banks.bin').write_bytes(blob)
    (output/'model.json').write_text(json.dumps(model, ensure_ascii=False, indent=2)+'\n', 'utf8')
    return dict(model=str(output/'model.json'), groups=len(groups), table_bytes=len(blob), profile=profile, workers=4)


def main():
    """方法说明：从显式DAT路径生成原表或A／C门槛放宽模型。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dat', type=Path, required=True)
    parser.add_argument('--profile', choices=['stock', 'ac48'], default='stock')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--config', type=Path, default=ROOT/'configs/gfx100s-2.13.json')
    args = parser.parse_args()
    print(json.dumps(prepare(args.dat, args.output or ROOT/'models'/args.profile, args.profile, args.config), ensure_ascii=False))


if __name__ == '__main__':
    main()
