"""Independent V3 encodings and boundary vectors for 64-bit integer operations."""
import random
import struct

MAX = 2**64 - 1
ALU = {'mul':0x27, 'div':0x37, 'mod':0x97, 'or':0x47, 'and':0x57,
       'xor':0xa7, 'lsh':0x67, 'rsh':0x77, 'arsh':0xc7}
BRANCH = {'gt':0x25, 'ge':0x35, 'set':0x45, 'ne':0x55, 'sgt':0x65,
          'sge':0x75, 'lt':0xa5, 'le':0xb5, 'slt':0xc5, 'sle':0xd5}


def ins(op, dst=0, src=0, offset=0, imm=0):
    return struct.pack('<BBhi', op, dst | src << 4, offset, imm)


def words(*xs):
    return list(b''.join(x.to_bytes(8,'little') for x in xs))


def vectors():
    end = ins(0x95)
    bounds = (0,1,31,32,63,64,65,2**31,2**32-1,2**63-1,2**63,MAX)
    rng = random.Random(72658)
    for name, op in ALU.items():
        pairs = [(a,b) for a in bounds for b in bounds]
        pairs += [(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(12)]
        for index,(a,b) in enumerate(pairs):
            code = ins(0x79,0,1)+ins(0x79,2,1,8)+ins(op+8,0,2)+end
            yield f'integer/{name}-reg/{index}',code,words(a,b),True,20
        immediates = (0,1,31,32,63) if name.endswith('sh') else (-2**31,-1,1,2**31-1)
        for a in bounds:
            for b in immediates:
                yield f'integer/{name}-imm/{a}/{b}',ins(0x79,0,1)+ins(op,imm=b)+end,words(a),True,20
        # Source/destination aliasing must use the old register value.
        for a in bounds:
            yield f'integer/{name}-alias/{a}',ins(0x79,0,1)+ins(op+8,0,0)+end,words(a),True,20
    for name,op in BRANCH.items():
        pairs=[(a,b) for a in (0,1,2**31-1,2**32,2**63-1,2**63,MAX) for b in (0,1,2**63-1,2**63,MAX)]
        for a,b in pairs:
            code=ins(0x79,2,1)+ins(0x79,3,1,8)+ins(op+8,2,3,2)+ins(0xb7,imm=5)+end+ins(0xb7,imm=9)+end
            yield f'integer/{name}-branch-reg/{a}/{b}',code,words(a,b),True,20
        for a in bounds:
            for b in (-2**31,-1,0,1,2**31-1):
                code=ins(0x79,2,1)+ins(op,2,offset=2,imm=b)+ins(0xb7,imm=5)+end+ins(0xb7,imm=9)+end
                yield f'integer/{name}-branch-imm/{a}/{b}',code,words(a),True,20
    for op in (0x3f,0x9f):
        # Staged mutation before a runtime arithmetic fault, with fuel boundaries.
        code=ins(0xb7,3,imm=99)+ins(0x7b,1,3)+ins(op,3,0)+end
        for fuel in (1,2,3,4):
            yield f'integer/divzero-rollback/{op}/{fuel}',code,words(7),True,fuel
    loop=ins(0x07,0,imm=1)+ins(0xb5,0,offset=-2,imm=3)+ins(0xb7,0)+end
    for fuel in (1,7,8,9,10,11):
        yield f'integer/backward-branch/{fuel}',loop,[],True,fuel
