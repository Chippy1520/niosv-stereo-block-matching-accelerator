"""Single Windows executable: default is the GUI; arguments expose the CLI."""
import sys
import tkinter as tk
from pathlib import Path
from gui import main as gui
from stereo import main as cli

if __name__=='__main__':
    if sys.argv[1:]==['--offline-tcl-worker']:
        # PyInstaller executable isn't a general-purpose Python interpreter.
        tk.Tcl().call('source',str(Path(__file__).with_name('mock.tcl')))
    elif len(sys.argv)>1:
        cli()
    else:
        gui()
