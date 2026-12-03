"""ELF qualification helpers called by check_engine.py after the raw-text suite."""
import hashlib
import json
import subprocess
from engine_elf_vectors import elf, rejected_files, BASE


def qualify(out, binary, reference, invoke, raw_cases, ins, memory):
    directory = out/'elf'
    directory.mkdir()
    program, request = directory/'program.elf', directory/'input.json'
    empty_input = dict(format='lean-engine/input-v1', memory=[], writable=True, fuel=100, trace_limit=256)
    request.write_text(json.dumps(empty_input))
    exit_code = ins(0x95)
    rejected = []
    for name, data in rejected_files(ins(0xb7, imm=7)+exit_code):
        program.write_bytes(data)
        for command in ('inspect-elf','run-elf'):
            args = [binary,command,program] + ([request] if command=='run-elf' else [])
            r = invoke(args, allowed=(2,))
            if r.stdout or not r.stderr:
                raise RuntimeError(f'ELF rejection lacks diagnostic: {name}/{command}')
        rejected.append(dict(id=name, sha256=hashlib.sha256(data).hexdigest()))
    (directory/'rejections.json').write_text(json.dumps(rejected,indent=2)+'\n')
    cases = [(name,code,data,writable,fuel,0) for name,code,data,writable,fuel in raw_cases]
    # Explicit nonzero entrypoints, backward calls, register calls and limits.
    cases += [
        ('entry/skips-write',ins(0x7b,1,0)+exit_code,memory(77),True,1,1),
        ('entry/last',ins(0xb7,imm=99)+exit_code,[],True,1,1),
        ('entry/backward-call',ins(0xb7,imm=7)+exit_code+ins(0x85,src=1,imm=-3)+exit_code,[],True,20,2),
        ('entry/register-call',ins(0xb7,imm=9)+exit_code+ins(0x79,2,1)+ins(0x8d,2)+exit_code,memory(BASE),True,20,2),
        ('entry/loop',exit_code+ins(0x05,offset=-1)+exit_code,[],True,7,1),
        ('max-text/last-entry',exit_code*4096,[],True,1,4095),
        ('max-text/first-entry',exit_code*4096,[],True,1,0),
    ]
    results=[]
    packed = directory/'packed.elf'
    raw = directory/'program.bin'
    for index,(name,code,data,writable,fuel,entry) in enumerate(cases):
        encoded = elf(code,entry)
        program.write_bytes(encoded)
        raw.write_bytes(code)
        if packed.exists(): packed.unlink()
        invoke([binary,'pack-elf',raw,entry,packed])
        if packed.read_bytes() != encoded:
            raise RuntimeError(f'ELF packer differs from independent encoding: {name}')
        metadata = json.loads(invoke([binary,'inspect-elf',program]).stdout)
        expected = dict(format='lean-engine/elf-v3-text-v1',sbpf_version=3,text_offset=120,
            text_address=BASE,text_bytes=len(code),instructions=len(code)//8,entry_pc=entry,entry_address=BASE+8*entry)
        if metadata != expected: raise RuntimeError(f'ELF metadata mismatch: {name}')
        request.write_text(json.dumps(empty_input|dict(memory=data,writable=writable,fuel=fuel)))
        a_result = invoke([binary,'run-elf',program,request],allowed=(0,1))
        r_result = invoke([reference,'--elf',program,request])
        a,r=json.loads(a_result.stdout),json.loads(r_result.stdout)
        for key in ('return_code','fault','memory','staged_memory','stack_words','call_depth'):
            if a[key]!=r[key]: raise RuntimeError(f'ELF differential mismatch: {name}/{key}')
        if any(r['loaded'][k]!=metadata[k] for k in ('entry_pc','text_address','text_bytes')):
            raise RuntimeError(f'ELF reference loader metadata mismatch: {name}')
        if a['fault'] is None and (a['steps']!=r['steps'] or a['registers']!=r['registers']):
            raise RuntimeError(f'ELF return registers or steps mismatch: {name}')
        if [{k:t[k] for k in ('pc','registers')} for t in a['trace']] != r['trace']:
            raise RuntimeError(f'ELF execution trace mismatch: {name}')
        if a_result.returncode != (0 if a['return_code']==0 else 1):
            raise RuntimeError(f'ELF CLI exit mismatch: {name}')
        if index==0:
            # Native loading and execution do not shell out to external tools.
            native = subprocess.run([str(binary),'run-elf',str(program),str(request)],
                env={'PATH':'/nonexistent'},capture_output=True,text=True,timeout=30)
            if native.returncode!=a_result.returncode or native.stdout!=a_result.stdout:
                raise RuntimeError('ELF execution depends on host tools')
        if name=='example/nested-counter/40/10/5':
            (directory/'nested-counter.elf').write_bytes(encoded)
            (directory/'nested-counter-result.json').write_text(a_result.stdout)
        results.append(dict(id=name,matched=True,entry_pc=entry,elf_sha256=hashlib.sha256(encoded).hexdigest(),
            lean_steps=a['steps'],reference_steps=r['steps'],return_code=a['return_code'],fault=a['fault']))
    # Output protection and invalid packer inputs must fail before replacing data.
    request.write_text(json.dumps(empty_input))
    raw.write_bytes(exit_code)
    sentinel=packed.read_bytes()
    controls=[]
    for name,args in [('overwrite',[raw,0,packed]),('negative-entry',[raw,-1,packed]),
        ('fractional-entry',[raw,'1.0',packed]),('entry-outside',[raw,1,packed]),
        ('huge-entry',[raw,2**64,packed])]:
        r=invoke([binary,'pack-elf',*args],allowed=(2,))
        if r.stdout or not r.stderr or packed.read_bytes()!=sentinel:
            raise RuntimeError(f'ELF packer control failed: {name}')
        controls.append(name)
    link=directory/'link.elf';link.symlink_to(packed.name)
    invoke([binary,'pack-elf',raw,0,link],allowed=(2,))
    if packed.read_bytes()!=sentinel: raise RuntimeError('ELF symlink target overwritten')
    link.unlink();controls.append('symlink-overwrite')
    report=dict(profile='lean-engine/elf-v3-text-v1',cases=len(results),results=results,
        rejected_files=len(rejected),rejection_commands_per_file=2,packer_controls=controls,
        native_execution_without_tools='passed',reference_loader='solana-sbpf 0.23.0 Executable::load')
    (directory/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report
