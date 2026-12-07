"""Run with python -m unittest discover -s host/windows. No hardware access."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import stereo


class HostTests(unittest.TestCase):
    def test_console_eof_after_completion(self):
        worker = (
            "import os, stat, sys\n"
            "assert stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode)\n"
            "print('SADHOST OK', flush=True)\n"
            "assert sys.stdin.read() == ''\n"
        )
        events = []
        stereo.invoke([sys.executable, '-c', worker], os.environ, Path.cwd(), 10, events.append)
        self.assertEqual(events, ['OK'])

    def test_reference(self):
        stereo.self_test(log=lambda _: None)

    def test_guards(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root); eye = d/'eye.png'; out = d/'unused.png'
            Image.new('L',(47,14)).save(eye)
            for fault, match, no_writes in [('pending','pending',True),('busy','pending',True),
                    ('abi','incompatible',True),('stride','bounds',True),('absent','no Avalon',False),
                    ('multiple','exact master',False),('stale','changed',False),('short','short readback',False),
                    ('stall','deadline|timeout',False)]:
                with self.subTest(fault=fault), patch.dict(os.environ,SAD_TEST_FAULT=fault):
                    lines = []
                    with self.assertRaisesRegex(RuntimeError,match):
                        stereo.execute('run', eye,eye,out,fixture=True,log=lines.append,timeout=1 if fault=='stall' else 20)
                    self.assertFalse(out.exists())
                    if no_writes: self.assertIn('mock_writes 0',lines)
            with patch.dict(os.environ,SAD_TEST_FAULT='multiple'):
                lines=[]; stereo.execute('status',master='mock/1',fixture=True,log=lines.append)
                self.assertIn('mock_writes 0',lines)
            Image.new('L',(48,14)).save(eye)
            with self.assertRaisesRegex(RuntimeError,'dimensions'):
                stereo.execute('run',eye,eye,out,fixture=True,log=lambda _:None)
            Image.new('RGB',(47,14)).save(eye)
            with self.assertRaisesRegex(ValueError,'grayscale'):
                stereo.pack(eye,d/'unused.bin')

if __name__ == '__main__': unittest.main()
