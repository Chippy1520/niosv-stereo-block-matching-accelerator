"""Desktop client for stereo.py (no serial connection)."""
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText

from stereo import execute


def main():
    root = tk.Tk(); root.title('Stereo SAD · USB-Blaster / Avalon'); root.minsize(710, 470)
    frame = ttk.Frame(root, padding=12); frame.pack(fill='both', expand=True); frame.columnconfigure(1, weight=1)
    fields = {}
    for row, (key, label) in enumerate([('console','System Console (auto)'), ('master','Exact master (auto)'), ('left','Left grayscale'), ('right','Right grayscale'), ('output','New disparity PNG')]):
        v = fields[key] = tk.StringVar(); ttk.Label(frame,text=label).grid(row=row,column=0,sticky='w')
        ttk.Entry(frame,textvariable=v).grid(row=row,column=1,sticky='ew',padx=6,pady=2)
        def browse(k=key, var=v):
            path = filedialog.asksaveasfilename(defaultextension='.png',filetypes=[('PNG','*.png')]) if k=='output' else filedialog.askopenfilename()
            if path: var.set(path)
        if key!='master': ttk.Button(frame,text='Browse…',command=browse).grid(row=row,column=2)
    bar = ttk.Frame(frame); bar.grid(row=5,columnspan=3,sticky='ew',pady=7)
    clock = tk.StringVar(value='Ready'); ttk.Label(bar,textvariable=clock).pack(side='right')
    progress = ttk.Progressbar(frame,maximum=100); progress.grid(row=6,columnspan=3,sticky='ew')
    text = ScrolledText(frame,height=15,state='disabled'); text.grid(row=7,columnspan=3,sticky='nsew',pady=5); frame.rowconfigure(7,weight=1)
    events = queue.Queue(); start = None; buttons = []
    def run(mode):
        nonlocal start
        if start is not None: return
        args = {k:v.get().strip() for k,v in fields.items()}; start=time.perf_counter(); progress['value']=0
        for b in buttons: b.state(['disabled'])
        def worker():
            try: execute(mode,**args,log=events.put)
            except Exception as exc: events.put('ERROR: '+str(exc))
            finally: events.put(None)
        threading.Thread(target=worker,daemon=True).start()
    for name,mode in [('List masters','list'),('Read status','status'),('Upload and run','run')]:
        b=ttk.Button(bar,text=name,command=lambda m=mode:run(m)); b.pack(side='left',padx=3); buttons.append(b)
    def tick():
        nonlocal start
        if start is not None: clock.set(f'{time.perf_counter()-start:.2f} s')
        while not events.empty():
            msg=events.get_nowait()
            if msg is None:
                start=None
                for b in buttons: b.state(['!disabled'])
            else:
                if msg.endswith('%') and msg.split()[-1][:-1].isdigit(): progress['value']=int(msg.split()[-1][:-1])
                text.configure(state='normal'); text.insert('end',msg+'\n'); text.see('end'); text.configure(state='disabled')
        root.after(80,tick)
    # Do not orphan a hardware job by closing its supervising process mid-transfer.
    root.protocol('WM_DELETE_WINDOW', lambda: root.destroy() if start is None else root.bell())
    tick(); root.mainloop()

if __name__=='__main__': main()
