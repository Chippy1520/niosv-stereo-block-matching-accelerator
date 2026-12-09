"""Verify the generated native system, not just the source Tcl address literals."""
import sys
import xml.etree.ElementTree as ET


def check(path, cypress=False):
    root = ET.parse(path).getroot()
    mod = {m.get('name'): m for m in root.findall('module')}
    def value(node, key):
        return node.findtext(f"parameter[@name='{key}']/value")
    for name, kind in dict(cpu='intel_niosv_m', sdram='board_sdr', sad='stereo_sad_accel', dc='isp1362_dc').items():
        if mod[name].get('kind') != kind:
            raise ValueError(f'{name}: expected {kind}')
    params = {'cpu': {'resetSlave':'ram.s1','clockFrequency':'50000000'}, 'ram': {'memorySize':'65536'},
              'sad': {'N':'1' if cypress else '3','K':'11','LANES':'64' if cypress else '32',
                      'IMG_W':'640','IMG_H':'480'}, 'dc': {'CYPRESS':str(int(cypress))}}
    for name, fields in params.items():
        for field, expected in fields.items():
            if value(mod[name], field) != expected:
                raise ValueError(f'{name}.{field} must be {expected}')
    cpu = {'ram.s1':0, 'sdram.s1':0x08000000, 'cpu.dm_agent':0x30000}
    data = {**cpu, 'sad.csr':0x10000, 'cpu.timer_sw_agent':0x11000, 'dc.s1':0x12000}
    masters = {'cpu.instruction_manager':cpu, 'cpu.data_manager':data, 'sad.memory':{'sdram.s1':cpu['sdram.s1']}}
    expected = {(m,s):address for m,slaves in masters.items() for s,address in slaves.items()}
    actual = {(c.get('start'),c.get('end')):int(value(c,'baseAddress'),0) for c in root.findall("connection[@kind='avalon']")}
    if actual != expected:
        raise ValueError(f'Unexpected native addresses/masters: {actual}')
    print(f'PASS native map: {len(actual)} Avalon connections, 50 MHz, VGA, reset RAM and firmware offsets')


if __name__ == '__main__':
    check(sys.argv[1], "--cypress" in sys.argv[2:])
