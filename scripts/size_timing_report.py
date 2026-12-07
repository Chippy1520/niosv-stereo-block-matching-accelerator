"""Publish compatible completed reports without starting Quartus. --watch follows the queue."""
import argparse
import csv
import io
import json
import re
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from size_timing import BASE, ROOT, REV, SIZES, inputs, same, SHA

DOC = ROOT/'docs'
SLOW = 'Slow 1200mV 85C Model'


def panel(text, name):
    m = re.search(r'^; '+re.escape(name)+r'\s*;\s*$\n(?:^\+[-+]+\+\n)(.*?)(?=^\+[-+]+\+\n(?!;))', text, re.M|re.S)
    if not m: raise ValueError('Missing panel: '+name)
    return [[c.strip() for c in l.strip(';').split(';')] for l in m[1].splitlines() if l.startswith(';')]


def global_row(p):
    out = p/'output_files'
    text = (out/f'{REV}.sta.rpt').read_text(errors='replace')
    summary = (out/f'{REV}.sta.summary').read_text()
    values = re.findall(r"Type\s+: (.+?) (Setup|Hold) 'clk'\s+Slack\s+: ([-.\d]+)",summary)
    setup = next(float(v) for corner,check,v in values if corner==SLOW and check=='Setup')
    hold,corner = min((float(v),c) for c,k,v in values if k=='Hold')
    freq = panel(text,SLOW+' Fmax Summary')[1][0]
    # Default Quartus STA worst-path tables; never infer endpoints from RTL.
    def path(model, check, slack):
        pattern = r'^; '+re.escape(model)+r' '+check+r'(?: Summary of Paths|:.*?| Paths.*?)?\s*;\s*$'
        for m in re.finditer(pattern,text,re.M):
            block = text[m.end():].split('\n\n',1)[0]
            for line in block.splitlines():
                cells = [x.strip() for x in line.strip(';').split(';')]
                if len(cells)>=8 and cells[0]==f'{slack:.3f}' and cells[3:5]==['clk','clk']: return cells[1:3]
        raise ValueError(f'Missing {model} {check} endpoints at {slack}')
    return [setup,round(20-setup,3),freq,hold,corner,*path(SLOW,'Setup',setup),*path(corner,'Hold',hold)]


def publish(name, rows):
    stream=io.StringIO(); csv.writer(stream,lineterminator='\n').writerows(rows)
    target=DOC/name; text=stream.getvalue()
    if not target.exists() or target.read_text()!=text:
        tmp=BASE/(name+'.tmp'); tmp.write_text(text,encoding='utf-8'); tmp.replace(target)


def update():
    global_rows=[['size','status','slow85_setup_slack_ns','slow85_effective_period_ns','slow85_clk_fmax','min_hold_slack_ns','hold_corner','setup_from','setup_to','hold_from','hold_to','report_directory']]
    stage_rows=[['size','corner','stage','check','relationship_ns','slack_ns','data_delay_ns','from','to','effective_setup_period_ns']]
    full=0
    for size in SIZES:
        data=inputs(size); paths=[p for p in sorted(BASE.glob(size+'-*')) if same(p,data)]
        legacy=[p for p in (ROOT/'build/strip-eval/fit').glob('*/n3') if same(p,data)]
        status='queued'; found=False; location=''
        for p in paths+legacy:
            loc=p.relative_to(ROOT).as_posix(); out=p/'output_files'; local=p in paths
            done=(p/'sta.ok').exists() if local else (p/'exits.txt').is_file() and 'sta 0' in (p/'exits.txt').read_text().splitlines()
            if not done:
                if (p/'fit.log').exists(): status='fit launched'; location=loc
                elif (p/'map.log').exists(): status='map launched'; location=loc
                continue
            fs=(out/f'{REV}.fit.summary').read_text(); assert 'Fitter Status : Successful' in fs and '22.1std.0 Build 915' in fs
            vals=global_row(p); status='global measured; stage paths pending'
            if (p/'paths.tsv').is_file() and (p/'paths.ok').is_file():
                with (p/'paths.tsv').open() as f: rows=list(csv.DictReader(f,delimiter='\t'))
                if len(rows)!=42: raise ValueError(f'{loc}: expected seven groups, three corners, two checks')
                for r in rows:
                    period=round(20-float(r['slack_ns']),3) if r['check']=='setup' else ''
                    stage_rows.append([size,*r.values(),period])
                status='global and stage paths measured'; full+=1
            global_rows.append([size,status,*vals,loc]);found=True;break
        if not found: global_rows.append([size,status,*(['']*9),location])
    publish('routed-timing-global.csv',global_rows); publish('routed-timing-paths.csv',stage_rows)
    return full


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--watch',action='store_true');args=ap.parse_args()
    BASE.mkdir(parents=True,exist_ok=True)
    while True:
        full=update()
        if not args.watch or full==len(SIZES): break
        time.sleep(30)
