"""Differential ELF data checks, including permissions and malformed headers."""
import hashlib
import json
from engine_memory_vectors import ins, elf_data


def qualify(out,binary,reference,invoke):
    directory=out/'program-memory'; directory.mkdir()
    program=directory/'program.elf'; request=directory/'input.json'
    raw=directory/'text.bin'; datafile=directory/'data.bin'; packed=directory/'packed.elf'
    end=ins(0x95); results=[]
    cases=[]
    for width,ld,st in ((1,0x71,0x73),(2,0x69,0x6b),(4,0x61,0x63),(8,0x79,0x7b)):
        for size in (8,16,65536):
            for offset in (0,1,size-width,size-width+1,size):
                # Immediate addresses above 32767 use a base register.
                prefix=ins(0xb7,2,imm=offset)
                cases.append((f'ro-load/{width}/{size}/{offset}',prefix+ins(ld,3,2)+ins(0x7b,1,3)+end,bytes([255])*size))
                cases.append((f'ro-store/{width}/{size}/{offset}',prefix+ins(st,2,0)+end,bytes([255])*size))
    demo=ins(0xb7,2)+ins(0x61,3,2)+ins(0x69,4,2,4)+ins(0x0f,3,4)+ins(0x71,4,2,6)+ins(0x0f,3,4)+ins(0x7b,1,3)+end
    cases.append(('mixed-width-sum',demo,bytes([40,0,0,0,2,0,3,0])))
    for name,text,data in cases:
        encoded=elf_data(text,data); program.write_bytes(encoded);raw.write_bytes(text);datafile.write_bytes(data)
        packed.unlink(missing_ok=True)
        invoke([binary,'pack-elf-data',raw,datafile,0,packed])
        assert packed.read_bytes()==encoded, name
        request.write_text(json.dumps(dict(format='lean-engine/input-v1',memory=[0]*8,writable=True,fuel=100,trace_limit=256)))
        metadata=json.loads(invoke([binary,'inspect-elf',program]).stdout)
        assert metadata['format']=='lean-engine/elf-v3-rodata-v1' and metadata['data_bytes']==len(data)
        assert metadata['data_address']==0 and metadata['data_offset']==176 and metadata['data_writable'] is False
        assert metadata['text_offset']==176+len(data) and metadata['text_bytes']==len(text)
        a=json.loads(invoke([binary,'run-elf',program,request],allowed=(0,1)).stdout)
        r=json.loads(invoke([reference,'--elf',program,request]).stdout)
        for key in ('return_code','fault','memory','staged_memory','stack_words','call_depth'):
            assert a[key]==r[key],(name,key,a[key],r[key])
        assert [{k:t[k] for k in ('pc','registers')} for t in a['trace']]==r['trace'],name
        if a['fault'] is None:
            assert a['steps']==r['steps'] and a['registers']==r['registers'],name
        if name=='mixed-width-sum':
            assert a['memory']==[45,0,0,0,0,0,0,0]
            (directory/'sum.elf').write_bytes(encoded)
            (directory/'sum-trace.json').write_text(json.dumps(a,indent=2)+'\n')
            (directory/'sum-input.json').write_text(request.read_text())
        results.append(dict(id=name,matched=True,fault=a['fault'],sha256=hashlib.sha256(encoded).hexdigest()))
    canonical=elf_data(demo,bytes(8)); rejected=[]
    mutations=[(f'header-byte/{i}',canonical[:i]+bytes([canonical[i]^128])+canonical[i+1:]) for i in range(176)]
    mutations += [(f'truncated/{n}',canonical[:n]) for n in range(len(canonical))]
    mutations += [('trailing',canonical+b'\0')]
    for name,bad in mutations:
        program.write_bytes(bad)
        for command in ('inspect-elf','run-elf'):
            invoke([binary,command,program]+([request] if command=='run-elf' else []),allowed=(2,))
        rejected.append(name)
    return dict(cases=len(results),results=results,rejected_files=len(rejected),rejections=rejected)
