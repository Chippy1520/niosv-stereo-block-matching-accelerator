"""Exercise the C engine against the independent test backend without a live USB peer."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
tests = here.parents[1]/'tests/batch'
sys.dont_write_bytecode = True
sys.path.insert(0, str(tests))
import wire as w


def run(exe, inp, **extra):
    proc = subprocess.run([exe], input=inp, capture_output=True, check=True, timeout=60,
                          env={**os.environ, **extra})
    return io.BytesIO(proc.stdout), proc.stderr.decode()


def test(exe, count):
    begin = w.packet(w.BEGIN,count)
    pairs = [w.planes(i) for i in range(count)]
    preload = begin+b''.join(w.packet(w.PAIR,i,a+b) for i,(a,b) in enumerate(pairs))
    go = w.packet(w.RUN,count)
    stream, trace = run(exe, preload+go+b''.join(w.packet(w.ACK,i) for i in range(count)))
    for i in [count,*range(count)]: assert w.receive(stream)==(w.OK,w.SESSION,i,b'')
    for i,(a,b) in enumerate(pairs):
        kind,sid,idx,p = w.receive(stream)
        assert (kind,sid,idx)==(w.MAP,w.SESSION,i)
        start,done,hz,frame = w.struct.unpack('<4I',p[:16])
        assert (done-start)&0xffffffff==17 and hz==50000000 and frame==i
        assert p[16:]==w.oracle(a,b)
    assert w.receive(stream)==(w.OK,w.SESSION,count-1,b'') and not stream.read()
    assert f'starts {count} overlaps {count-1}' in trace
    print(f'PASS {count} maps: every byte, CRC, telemetry, ACK and {count-1} overlaps')
    if count!=3: return
    for data,env,code,starts in [
        (begin[:-1],{},5,0), (begin+w.packet(w.RUN,count),{},3,0),
        (preload+go,{'EMU_STUCK':'1'},9,1),
        (preload+go+w.packet(w.ACK,1),{},3,2),
        (preload+go+w.packet(w.BEGIN,1,session=1),{},3,2),
        (begin+w.packet(w.ACK,0,session=1),{},2,0),
        (begin+w.packet(w.PAIR,0,b'bad'),{},1,0),
        (begin+w.packet(w.PAIR,0,b''.join(pairs[0]))[:-4]+bytes(4),{},4,0)]:
        stream,trace=run(exe,data,**env)
        assert f'latched {code} starts {starts} ' in trace, trace
        if code!=5:
            msgs=[]
            while stream.tell()<len(stream.getbuffer()): msgs.append(w.receive(stream))
            assert msgs[-1][0]==w.ERROR and int.from_bytes(msgs[-1][-1],'little')==code
    print('PASS 8 failure/ownership cases (including missing ACK, bad CRC, timeout, disconnect)')


if __name__=='__main__':
    if not __debug__: raise SystemExit('requires assertions')
    with tempfile.TemporaryDirectory() as tmp:
        exe=Path(tmp)/'batch-test.exe'
        subprocess.run([os.environ.get('CC','gcc'),'-std=c11','-O2','-Wall','-Wextra','-Werror',
                        '-I',here,here/'batch.c',tests/'backend.c','-o',exe],check=True)
        for count in ([1,3,100] if '--full' in sys.argv else [1,3]): test(exe,count)
