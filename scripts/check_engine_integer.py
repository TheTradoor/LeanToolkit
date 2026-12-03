"""Qualify integer validation, ELF execution and the weighted-record consumer."""
import hashlib
import json
from engine_integer_vectors import ALU, BRANCH, MAX, ins, words
from engine_memory_vectors import elf_data


def qualify(out,binary,reference,invoke):
    directory=out/'integer-records';directory.mkdir()
    raw=directory/'program.bin';request=directory/'input.json';elf=directory/'program.elf'
    end=ins(0x95);rejects=[];results=[]
    def rejected(name,code):
        raw.write_bytes(code)
        p=invoke([binary,'run',raw,request],allowed=(2,))
        assert not p.stdout and p.stderr,name
        rejects.append(name)
    request.write_text(json.dumps(dict(format='lean-engine/input-v1',memory=[],writable=True,fuel=20,trace_limit=256)))
    for prefix in (b'',end):
        for op in (0x37,0x97):rejected(f'zero-immediate/{op}/{len(prefix)}',prefix+ins(op)+end)
        for op in (0x67,0x77,0xc7):
            for amount in (-2**31,-1,64,65,2**31-1):
                rejected(f'shift-range/{op}/{amount}/{len(prefix)}',prefix+ins(op,imm=amount)+end)
        for op in ALU.values():
            for bad in (ins(op,src=1,imm=1),ins(op,offset=1,imm=1),ins(op,10,imm=1),ins(op+8,imm=1),ins(op+8,offset=1),ins(op+8,10,2)):
                rejected(f'alu-operands/{bad.hex()}/{len(prefix)}',prefix+bad+end)
        for op in BRANCH.values():
            for bad in (ins(op,src=1),ins(op+8,imm=1),ins(op,offset=32767),ins(op,offset=-32768)):
                rejected(f'branch-operands/{bad.hex()}/{len(prefix)}',prefix+bad+end)
        for op in (0x86,0x8e,0x96,0x9e,0x46,0x4e,0x56,0x5e,0x66,0x6e,0x76,0x7e,0xd6,0xde,0xf6,0xfe):
            rejected(f'unsupported-pqr/{op}/{len(prefix)}',prefix+ins(op,imm=1)+end)
    # Every new assembler mnemonic is independently checked against the wire encoding.
    assembly=directory/'assembly.json';assembled=directory/'assembled.bin';codec=[]
    for family,base in list(ALU.items())+list(BRANCH.items()):
        for mode in ('imm','reg'):
            if family=='lt' and mode=='reg':continue
            label=(family+'64_' if family in ALU else 'j'+family+'_')+mode
            i=dict(op=label,dst=2,src=3 if mode=='reg' else 0,offset=0,imm=1 if mode=='imm' else 0)
            assembly.write_text(json.dumps(dict(format='lean-engine/program-v1',instructions=[i,dict(op='exit',dst=0,src=0,offset=0,imm=0)])))
            assembled.unlink(missing_ok=True);invoke([binary,'assemble',assembly,assembled])
            assert assembled.read_bytes()==ins(base+(8 if mode=='reg' else 0),2,i['src'],0,i['imm'])+end,label
            codec.append(label)
    def compare(name,text,data,writable=True,fuel=1000,expected=None,return_code=None,fault=None):
        raw.write_bytes(text);elf.write_bytes(elf_data(text,bytes(8)))
        req=dict(format='lean-engine/input-v1',memory=data,writable=writable,fuel=fuel,trace_limit=256)
        request.write_text(json.dumps(req))
        actual=None
        for mode in ('raw','elf'):
            a=json.loads(invoke([binary,'run' if mode=='raw' else 'run-elf',raw if mode=='raw' else elf,request],allowed=(0,1)).stdout)
            r=json.loads(invoke([reference]+([] if mode=='raw' else ['--elf'])+[raw if mode=='raw' else elf,request]).stdout)
            for k in ('return_code','fault','memory','staged_memory','stack_words','call_depth'):assert a[k]==r[k],(name,mode,k)
            assert [{k:t[k] for k in ('pc','registers')} for t in a['trace']]==r['trace'],(name,mode,'trace')
            if a['fault'] is None:assert a['steps']==r['steps'] and a['registers']==r['registers'],name
            if actual is not None:assert a==actual,(name,'raw/ELF')
            actual=a
        if expected is not None:assert actual['memory']==expected,(name,'oracle-memory')
        if return_code is not None:assert actual['return_code']==return_code,(name,'oracle-return')
        if fault is not None:assert actual['fault']==fault,(name,'oracle-fault')
        results.append(dict(id=name,raw_and_elf_matched=True,steps=actual['steps'],fault=actual['fault'],return_code=actual['return_code'],program_sha256=hashlib.sha256(text).hexdigest()))
        return actual,req
    # Each new opcode also executes in a data-bearing ELF, with the same input.
    for op in list(ALU.values())+list(BRANCH.values()):
        for mode in (0,8):
            text=ins(0x79,2,1)+ins(0x79,3,1,8)+ins(op+mode,2,3 if mode else 0,0,0 if mode else 1)+end
            compare(f'elf-integer/{op+mode}',text,words(MAX,63))
    demo=directory/'weighted-batch.bin';invoke([binary,'example','weighted-batch',demo]);text=demo.read_bytes()
    # Ensure the documented assembler example and native library consumer agree.
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    example=directory/'example.bin';invoke([binary,'assemble',root/'engine/examples/weighted-batch.json',example]);assert example.read_bytes()==text
    tests=[('success',[(120,3,10),(75,2,8),(8,5,3)]),('empty',[]),('maximum-count',[(1,1,1)]*16),('too-many',[(1,1,1)]*17),('late-zero',[(120,3,10),(75,2,8),(8,5,0)]),('late-product-overflow',[(1,1,1),(MAX,2,1)]),('total-overflow',[(MAX,1,1),(1,1,1)]),('max-value',[(MAX,1,1)]),('zero-product',[(0,MAX,1)]),('round-up',[(MAX,1,MAX-1)]),('max-divisor',[(MAX,1,MAX)])]
    for name,rows in tests:
        data=words(len(rows),999,*[v for row in rows for v in (*row,999)])
        outputs=[];total=0;ok=len(rows)<=16
        for value,multiplier,divisor in rows:
            product=value*multiplier
            if divisor==0 or product>MAX:ok=False;break
            value=(product+divisor-1)//divisor
            total+=value
            if total>MAX:ok=False;break
            outputs.append(value)
        expected=words(len(rows),total,*[v for row,x in zip(rows,outputs) for v in (*row,x)]) if ok else data
        a,req=compare('records/'+name,text,data,expected=expected,return_code=0 if ok else 1)
        if name=='late-zero':assert a['staged_memory']!=data and a['memory']==data
        if name in ('success','late-zero'):
            (directory/(name+'-input.json')).write_text(json.dumps(req,indent=2)+'\n')
            (directory/(name+'-trace.json')).write_text(json.dumps(a,indent=2)+'\n')
    good=words(3,999,120,3,10,999,75,2,8,999,8,5,3,999)
    for size in (0,7,8,15,16,40,47,48,len(good)-1):
        compare(f'records/truncated/{size}',text,good[:size],expected=good[:size],fault='read_access_violation' if size in (0,7,8,15,16,48) else 'write_access_violation')
    compare('records/readonly',text,good,False,expected=good,fault='write_access_violation')
    for fuel in (1,26,50):compare(f'records/fuel/{fuel}',text,good,fuel=fuel,expected=good,fault='instruction_budget_exhausted')
    (directory/'weighted-batch.elf').write_bytes(elf_data(text,bytes(8)))
    return dict(cases=len(results),results=results,rejected_controls=len(rejects),rejections=rejects,assembler_encodings=len(codec),codec=codec)
