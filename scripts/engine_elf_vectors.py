"""Independent ELF fixture encoder and rejection vectors; never used by the engine."""
import struct

BASE = 0x100000000

def elf(code, entry=0):
    ident = b'\x7fELF\x02\x01\x01' + bytes(9)
    header = struct.pack('<16sHHIQQQIHHHHHH', ident, 3, 247, 1, BASE+8*entry,
                         64, 0, 3, 64, 56, 1, 0, 0, 0)
    segment = struct.pack('<IIQQQQQQ', 1, 1, 120, BASE, BASE, len(code), len(code), 8)
    return header + segment + code


def rejected_files(code):
    valid = elf(code)
    # Every shorter prefix of this complete, independently encoded ELF is invalid.
    for n in range(len(valid)):
        yield f'truncated/{n}', valid[:n]
    fields = [
        ('magic',0,1,[0]), ('class',4,1,[0,1]), ('byte-order',5,1,[0,2]),
        ('ident-version',6,1,[0,2]), ('osabi',7,1,[1,255]),
        ('abi-version',8,1,[1]), *[(f'padding-{i}',i,1,[1]) for i in range(9,16)],
        ('type',16,2,[0,1,2,4]), ('machine',18,2,[0,62,263]), ('version',20,4,[0,2]),
        ('entry',24,8,[0,BASE-8,BASE+1,BASE+len(code),2**64-1]),
        ('phoff',32,8,[0,63,65,2**64-1]), ('shoff',40,8,[1,120,2**64-1]),
        ('sbpf-version',48,4,[0,1,2,4,2**32-1]), ('ehsize',52,2,[0,63,65]),
        ('phentsize',54,2,[0,55,57]), ('phnum',56,2,[0,2,65535]),
        ('shentsize',58,2,[64]), ('shnum',60,2,[1,65535]), ('shstrndx',62,2,[1,65535]),
        ('segment-type',64,4,[0,2,3,4]), ('segment-flags',68,4,[0,2,4,5,7]),
        ('offset',72,8,[0,64,119,128,2**64-1]),
        ('virtual-address',80,8,[0,BASE+8,2**64-1]),
        ('physical-address',88,8,[0,BASE+8,2**64-1]),
        ('file-size',96,8,[0,1,len(code)-1,len(code)+8,2**64-1]),
        ('memory-size',104,8,[0,len(code)-1,len(code)+8,2**64-1]),
        ('alignment',112,8,[0,1,4,16,2**64-1]),
    ]
    for label, offset, size, values in fields:
        for value in values:
            data = bytearray(valid)
            data[offset:offset+size] = value.to_bytes(size,'little')
            yield f'header/{label}/{value}', bytes(data)
    yield 'trailing-byte', valid+b'\0'
    yield 'trailing-relocation-data', valid+bytes(24)
    yield 'empty-text', elf(b'')
    yield 'nonaligned-text', elf(code+b'\0')
    yield 'over-limit-text', elf(code[-8:]*4097)
    yield 'unsupported-opcode', elf(b'\xff'+code[1:])
    yield 'unreachable-unsupported-opcode', elf(code[-8:]+b'\xff'+code[1:])
    yield 'syscall', elf(struct.pack('<BBhi',0x85,0,0,1)+code[-8:])
    yield 'out-of-text-call', elf(struct.pack('<BBhi',0x85,16,0,-2)+code[-8:])
    yield 'missing-final-exit', elf(struct.pack('<BBhi',0xb7,0,0,0))
