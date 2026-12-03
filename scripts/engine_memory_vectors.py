"""Independent memory-width vectors and canonical V3 read-only ELF encoder."""
import struct


def ins(op, dst=0, src=0, offset=0, imm=0):
    return struct.pack('<BBhi', op, dst | src << 4, offset, imm)


def vectors():
    end = ins(0x95)
    for width, ld, st in ((1,0x71,0x73),(2,0x69,0x6b),(4,0x61,0x63),(8,0x79,0x7b)):
        for size in (0,width-1,width,width+1,16):
            for offset in (-1,0,1,size-width,size-width+1):
                for writable in (True,False):
                    code=ins(0xb7,2,imm=-1)+ins(st,1,2,offset)+ins(ld,3,1,offset)+end
                    yield f'width/{width}/{size}/{offset}/{writable}',code,list(range(size)),writable,20
                yield f'load/{width}/{size}/{offset}',ins(ld,0,1,offset)+end,[255]*size,True,20
        for offset in (-4097,-4096,-width,-width+1,0,4095):
            code=ins(0xb7,2,imm=-1)+ins(st,10,2,offset)+ins(ld,3,10,offset)+end
            yield f'stack-width/{width}/{offset}',code,[],True,20
        code=ins(0xb7,2,imm=-1)+ins(st,1,2)+ins(ld,0,1,16)+end
        yield f'width-rollback/{width}',code,[7]*8,True,20


def elf_data(text,data,entry=0):
    ident=b'\x7fELF'+bytes([2,1,1])+bytes(9)
    header=ident+struct.pack('<HHIQQQIHHHHHH',3,247,1,0x100000000+8*entry,64,0,3,64,56,2,0,0,0)
    ro=struct.pack('<IIQQQQQQ',1,4,176,0,0,len(data),len(data),8)
    tx=struct.pack('<IIQQQQQQ',1,1,176+len(data),0x100000000,0x100000000,len(text),len(text),8)
    return header+ro+tx+data+text
