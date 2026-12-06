`timescale 1ns/1ps
module tb_shared_ram;
    bit clk = 0, rst_n = 0;
    always #10 clk = !clk;
    shared_ram soc (.clk_clk(clk), .reset_reset_n(rst_n));
    initial begin repeat (10) @(negedge clk); rst_n = 1; end
    // Observe the CPU's final MMIO store, not an internal arithmetic signal.
    always @(posedge clk) if (soc.mm_interconnect_0_sad_csr_write &&
                              soc.mm_interconnect_0_sad_csr_address == 5) begin
        if (soc.mm_interconnect_0_sad_csr_writedata !== 32'h600d0000)
            $fatal(1,"CPU comparison failed: %h",soc.mm_interconnect_0_sad_csr_writedata);
        $display("PASS shared_ram: CPU calculated and checked every output word");
        $finish;
    end
    initial begin repeat (3000000) @(posedge clk); $fatal(1,"CPU timeout"); end
endmodule
