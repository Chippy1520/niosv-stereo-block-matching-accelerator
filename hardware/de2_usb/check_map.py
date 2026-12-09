"""Reject a generated SOPC system incompatible with the shipping v1 service."""
import sys
import xml.etree.ElementTree as ET


def check(path):
    x=ET.parse(path).getroot(); modules={m.get('name'):m for m in x.findall('module')}
    def val(node,k):return node.findtext(f"parameter[@name='{k}']/value")
    for name,kind in {'cpu':'intel_niosv_m','sdram':'board_sdr','sad':'stereo_sad_accel','jtag':'altera_jtag_avalon_master'}.items():
        if modules[name].get('kind')!=kind:raise ValueError(name+' kind')
    for name,params in {'cpu':{'resetSlave':'ram.s1','clockFrequency':'50000000'},'sad':{'IMG_W':'640','IMG_H':'480','K':'11'},'ram':{'memorySize':'65536'},'mailbox':{'memorySize':'4096'}}.items():
        for k,v in params.items():
            if val(modules[name],k)!=v:raise ValueError(name+'.'+k)
    lanes, strips = (val(modules['sad'], param) for param in ('LANES', 'N'))
    if (lanes, strips) not in {('32', '3'), ('64', '1')}:
        raise ValueError(f'Unsupported JTAG profile: {lanes} lanes, {strips} strips')
    base={'ram.s1':0,'cpu.dm_agent':0x30000,'cpu.timer_sw_agent':0x11000,'sad.csr':0x10000,'mailbox.s1':0x20000,'sdram.s1':0x8000000}
    slaves={'cpu.instruction_manager':['ram.s1','cpu.dm_agent','sdram.s1'],'cpu.data_manager':base.keys(),'jtag.master':['mailbox.s1','sdram.s1'],'sad.memory':['sdram.s1']}
    expected={(m,s):base[s] for m,end in slaves.items() for s in end}
    actual={(c.get('start'),c.get('end')):int(val(c,'baseAddress'),0) for c in x.findall("connection[@kind='avalon']")}
    if actual!=expected:raise ValueError(f'Unexpected Avalon map: {actual}')
    print(f'PASS: VGA/ABI 1, {lanes} lanes, {strips} strips and all 12 Avalon connections')

if __name__=='__main__':check(sys.argv[1])
