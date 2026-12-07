"""Check Quartus's word-wide Intel HEX against the actual ELF PT_LOAD bytes."""
import argparse
from pathlib import Path
import struct


def check(elf_path, hex_path, max_segment_end=4096):
    if not 0 < max_segment_end <= 65536: raise ValueError('bad reset RAM limit')
    e=elf_path.read_bytes()
    if e[:6]!=b'\x7fELF\x01\x01' or struct.unpack_from('<H',e,18)[0]!=243 or struct.unpack_from('<I',e,24)[0]!=0:
        raise ValueError('expected little-endian RV32 ELF, entry 0')
    ph=struct.unpack_from('<I',e,28)[0]; step,num=struct.unpack_from('<HH',e,42)
    expected=bytearray(65536);loaded=0
    for i in range(num):
        typ,off,va,pa,size,mem,_,_=struct.unpack_from('<8I',e,ph+i*step)
        if typ!=1:continue
        if va!=pa or pa+mem>max_segment_end or mem<size or off+size>len(e):raise ValueError('bad reset segment')
        expected[pa:pa+size]=e[off:off+size]; loaded+=size
    if not loaded or not any(expected[:4]):raise ValueError('empty reset code')
    actual=bytearray(65536);covered=set();high=0;eof=False
    for line in hex_path.read_text().splitlines():
        if not line or line[0]!=':' or eof:raise ValueError('invalid HEX record')
        r=bytes.fromhex(line[1:]); n=r[0];a=int.from_bytes(r[1:3],'big');t=r[3];data=r[4:-1]
        if len(data)!=n or sum(r)&255:raise ValueError('bad HEX checksum/size')
        if t==1:eof=True;continue
        if t in (2,4):
            if n!=2 or a!=0:raise ValueError('bad HEX address extension')
            high=int.from_bytes(data,'big') << (4 if t==2 else 16);continue
        if t!=0 or n%4:raise ValueError('unexpected HEX record type/word width')
        for j in range(0,n,4):
            byte=(high+a)*4+j
            if byte>65532 or byte in covered:raise ValueError('out-of-range or duplicate word')
            actual[byte:byte+4]=data[j:j+4][::-1];covered.add(byte)
    if not eof or actual!=expected:raise ValueError('RAM initialization differs from ELF')
    return loaded

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('elf',type=Path);p.add_argument('hex',type=Path)
    p.add_argument('--max-segment-end', type=int, default=4096);a=p.parse_args()
    print(f'PASS: reset vector and {check(a.elf,a.hex,a.max_segment_end)} ELF load bytes match RAM image; remaining bytes zero')
