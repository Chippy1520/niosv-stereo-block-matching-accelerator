"""Generate known-answer VGA images offline, or explicitly run them through hardware.
The two jobs use different patterns and must commit different slots/sequences.
Writes a JSON receipt on both success and failure; never resets/retries the board.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time

from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'host/windows'))
from stereo import crop_origin, execute

W, H = 640, 480
SHIFTS = {32: (7, 19), 64: (47, 63)}

def make_inputs(folder, shift):
    # Distinct x values at each supported disparity, also across byte wrap.
    # Therefore only the known disparity gives zero SAD over each valid window.
    imgs = []
    for eye, offset in [('left',0),('right',shift)]:
        path = folder/f'{eye}-{shift}.png'
        pixels = bytes((x+offset+(shift+6)*y)&255 for y in range(H) for x in range(W))
        Image.frombytes('L',(W,H),pixels).save(path)
        imgs.append(path)
    return imgs

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True,help='a NEW directory')
    p.add_argument('--hardware',action='store_true',help='submit both test pairs to a booted board, not a mock')
    p.add_argument('--lanes',type=int,choices=SHIFTS,default=32)
    p.add_argument('--master',default=''); p.add_argument('--console'); p.add_argument('--timeout',type=float,default=240)
    a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=False)
    x0, y0 = crop_origin(a.lanes)
    roi = W-x0, H-y0
    report={'mode':'hardware' if a.hardware else 'inputs-only', 'lanes':a.lanes, 'passed':False, 'jobs':[]}
    try:
        slots=[]; seqs=[]
        for shift in SHIFTS[a.lanes]:
            left,right=make_inputs(a.out,shift); raw=bytes([shift])*(roi[0]*roi[1]); expected=hashlib.sha256(raw).hexdigest()
            j={'shift':shift,'roi_sha256_expected':expected,'upload_bytes':2*W*H,'download_bytes':4*W*H};report['jobs'].append(j)
            if not a.hardware:continue
            dest=a.out/f'roi-{shift}.png'; lines=[]; j['log']=lines
            def log(s):print(s,flush=True);lines.append(s)
            start=time.perf_counter(); execute('run',left,right,dest,a.master,a.console,timeout=a.timeout,log=log,expected_lanes=a.lanes);j['elapsed_s']=time.perf_counter()-start
            with Image.open(dest) as img:
                if img.mode!='L' or img.size!=roi or img.tobytes()!=raw:raise RuntimeError('disparity check failed in valid region')
            for direction in ('upload','download'):
                elapsed=[int(s.split()[1]) for s in lines if re.fullmatch(direction+r'_ms \d+',s)]
                if len(elapsed)!=1 or elapsed[0]<=0:raise RuntimeError('missing transfer timing')
                j[direction+'_MBps']=j[direction+'_bytes']/elapsed[0]/1000
            tags=[re.fullmatch(r'verified seq=(\d+) slot=(\d+)',s) for s in lines];tags=[v for v in tags if v]
            if len(tags)!=1:raise RuntimeError('missing unique transaction verification')
            seq,slot=map(int,tags[0].groups());slots.append(slot);seqs.append(seq); j.update(seq=seq,slot=slot)
        if a.hardware:
            if set(slots)!={0,1} or seqs[1]!=(seqs[0]%0xffffffff+1):raise RuntimeError('slot/sequence did not advance')
            report['passed']=True
        print('Board PASS' if a.hardware else 'Inputs generated only; no board access or validation.')
    except Exception as e:
        report['error']=str(e); raise
    finally:
        (a.out/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':main()
