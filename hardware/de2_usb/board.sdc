create_clock -name osc -period 20.000 [get_ports CLOCK_50]
derive_pll_clocks
# Port clock tracks the PLL phase and clock-output path. No false paths on DQ.
set sdr_pll_pin [get_pins {pll|auto_generated|pll1|clk[1]}]
if {[get_collection_size $sdr_pll_pin] != 1} {error "Missing or ambiguous SDRAM PLL output; do not qualify this image"}
create_generated_clock -name sdr_pin -source $sdr_pll_pin -divide_by 1 [get_ports DRAM_CLK]
derive_clock_uncertainty
# Preliminary external device + board envelope (ns), not measured PCB delays.
# Outputs: setup 2 + skew 0.5; hold 1 + skew 0.5. Inputs: tAC <= 6,
# tOH >= 2, round-trip trace delay budget 0..1.5 ns.
set_input_delay -clock sdr_pin -max 7.5 [get_ports {DRAM_DQ[*]}]
set_input_delay -clock sdr_pin -min 2.0 [get_ports {DRAM_DQ[*]}]
set dout [get_ports {DRAM_DQ[*] DRAM_ADDR[*] DRAM_BA[*] DRAM_DQM[*] DRAM_RAS_N DRAM_CAS_N DRAM_WE_N DRAM_CS_N DRAM_CKE}]
set_output_delay -clock sdr_pin -max 2.5 $dout
set_output_delay -clock sdr_pin -min -1.5 $dout
set_false_path -from [get_ports KEY0_N]
