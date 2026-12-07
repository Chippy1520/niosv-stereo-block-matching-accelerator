"""Execute the shipping ELF against a minimal CSR model, with no SDRAM mapped."""
import struct
import unittest
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_RISCV, UC_MODE_RISCV32, UC_HOOK_MEM_WRITE
from unicorn.riscv_const import UC_RISCV_REG_PC
from pathlib import Path

ELF = Path(__file__).resolve().parent / 'out' / 'usb-service.elf'

MB, CSR, MAGIC = 0x20000, 0x10000, 0x53414431


class Board:
    def __init__(self, device=MAGIC, initial=0):
        self.cpu = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
        for addr in (0, CSR, MB):
            self.cpu.mem_map(addr, 4096)
        with ELF.open('rb') as f:
            e = ELFFile(f)
            assert e.elfclass == 32 and e.little_endian and e['e_entry'] == 0
            assert e['e_machine'] == 'EM_RISCV'
            for seg in e.iter_segments(type='PT_LOAD'):
                assert seg['p_vaddr'] == seg['p_paddr'] and seg['p_paddr'] + seg['p_memsz'] <= 4096
                self.cpu.mem_write(seg['p_paddr'], seg.data())
        self.cpu.mem_write(MB, b'\xff'*64)  # retained garbage / stale doorbell
        self.put(CSR+16, device)
        self.put(CSR, initial)
        self.cpu.reg_write(UC_RISCV_REG_PC, 0)  # board reset vector (not Unicorn's default)
        self.log = []
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.trace, begin=CSR, end=MB+4095)
        self.step()

    def trace(self, cpu, typ, addr, size, value, data):
        assert size == 4 and addr % 4 == 0
        self.log.append((addr, value))

    def put(self, addr, val):
        self.cpu.mem_write(addr, struct.pack('<I', val))

    def get(self, offset):
        return struct.unpack('<I', self.cpu.mem_read(MB+offset, 4))[0]

    def step(self, count=2000):
        self.cpu.emu_start(self.cpu.reg_read(UC_RISCV_REG_PC), 0xffffffff, count=count)

    def submit(self, seq, slot):
        self.put(MB+44, slot)
        self.put(MB+40, seq)
        self.step()


class Service(unittest.TestCase):
    def test_boot_repeat_and_layout(self):
        b = Board()
        self.assertEqual([b.get(i) for i in range(0,64,4)],
                         [MAGIC,1,640,480,11,32,3,0x8000000,1843200,2,0,0,0,1,0,0])
        self.assertEqual((b.log[0], b.log[-1]), ((MB,0), (MB,MAGIC)))
        b.put(MB+28, 0xdead0000); b.put(MB+32, 4)  # Never source DMA pointers here
        prev = 0
        for seq,slot in [(0xffffffff,0),(1,1)]:
            b.log.clear()
            b.submit(seq,slot)
            base = 0x8000000+1843200*slot
            self.assertEqual([(a,v) for a,v in b.log if a<MB],
                             [(CSR+4,base),(CSR+8,base+307200),(CSR+12,base+614400),(CSR,1)])
            self.assertEqual([b.get(i) for i in (48,52,56,60)], [seq,2,0,prev])
            b.put(CSR,3); b.step()  # DONE alone is insufficient with BUSY set
            self.assertEqual(b.get(60),prev)
            b.put(CSR,2); b.step()
            self.assertEqual(b.log[-2:], [(MB+52,3),(MB+60,seq)])
            b.log.clear(); b.submit(0,slot); b.submit(seq,slot^1)
            self.assertEqual(b.log,[])
            prev=seq

    def test_bad_slot_then_retry(self):
        b=Board(); b.log.clear(); b.submit(1,0xffffffff)
        self.assertFalse(any(a<MB for a,v in b.log))
        self.assertEqual([b.get(i) for i in (48,52,56,60)],[1,4,1,1])
        self.assertEqual(b.log[-1],(MB+60,1))
        b.submit(2,1); b.put(CSR,2); b.step()
        self.assertEqual((b.get(52),b.get(60)),(3,2))

    def test_faults_hold_ownership(self):
        for initial,device,status,error in [(1,MAGIC,None,3),(0,0,None,2),
                                           (0,MAGIC,4,4),(0,MAGIC,1,5)]:
            with self.subTest(error=error):
                b=Board(device,initial)
                if status is not None:
                    b.submit(17,0); b.put(CSR,status); b.step(12000000 if error==5 else 2000)
                self.assertEqual([b.get(i) for i in (52,56,60)],[4,error,0])
                b.put(CSR,2); b.log.clear(); b.submit(18,1)
                self.assertEqual(b.log,[])


if __name__ == '__main__':
    unittest.main(verbosity=2)
