"""Cross-check frame layout, shared-link time and recorded 32-bit transfers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from usb_budget import Frame, extra_slots, records


class CapacityTests(unittest.TestCase):
    def test_odd_width_alignment_gaps_not_sent(self):
        f = Frame(45, 13)
        # 48-byte input rows -> 624 bytes allocated as 640 per eye;
        # output is 2340 bytes allocated as 2368, no per-row 64 B gaps.
        self.assertEqual((f.eye, f.result, f.slot, f.payload), (624, 2340, 3648, 3588))

    def test_two_slots_and_jitter(self):
        f = Frame(1920, 1080)
        self.assertEqual(f.slot * 2, 24883200)
        self.assertEqual(extra_slots(30, 0), 0)
        self.assertEqual(extra_slots(30, 101), 4)
        self.assertLess((2 + extra_slots(30, 100)) * f.slot, 128 << 20)

    def test_shared_link_is_serialized_under_overlap(self):
        f = Frame(320, 240)
        seq, pipe = f.periods(1, 0.5, 0.01)
        self.assertAlmostEqual(seq, .778)
        self.assertAlmostEqual(pipe, .768)
        self.assertEqual(f.periods(1, .5, 1)[1], 1)

    def test_recorded_work_independent_of_profile(self):
        ready = dict(records(0))
        delayed = dict(records(1))
        self.assertEqual(ready.keys(), delayed.keys())
        self.assertEqual(delayed[640, 480], (713666, 160000, 281530))
        for (w, h), (_, reads, writes) in delayed.items():
            with self.subTest(w=w, h=h):
                self.assertEqual(ready[w, h][1:], (reads, writes))
                self.assertEqual(reads, 2 * ((w + 3) // 4) * (h + 2 * 10))
                self.assertEqual(writes, (w - 41) * (h - 10))
        self.assertEqual(Frame(640, 480).commands(160000, 281530), 902330)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            Frame(-1, 480)
        for up, down in ((0, 1), (1, -1), (float('nan'), 1)):
            with self.assertRaises(ValueError):
                Frame(640, 480).periods(up, down, .1)
        with self.assertRaises(ValueError):
            extra_slots(30, -1)


if __name__ == '__main__':
    unittest.main()
