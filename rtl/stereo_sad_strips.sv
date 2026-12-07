`timescale 1ns/1ps
`default_nettype none

// Full-width horizontal output bands. Every core retains the full disparity search.
module stereo_sad_strips #(
    parameter integer K=11, IMG_W=640, IMG_H=480, LANES=32, N=1
) (
    input wire clk, rst_n,
    input wire csr_write, csr_read,
    input wire [2:0] csr_address,
    input wire [31:0] csr_writedata,
    output wire [31:0] csr_readdata, avm_address, avm_writedata,
    output wire avm_read, avm_write,
    input wire avm_waitrequest, avm_readdatavalid,
    input wire [31:0] avm_readdata
);
    localparam integer ROWS = IMG_H-K+1;
    localparam integer CORES = (ROWS <= 0 || IMG_W < K+LANES-1) ? 1 : (N < ROWS ? N : ROWS);

    genvar i;
    generate if (N < 1) begin : invalid_n
        initial $fatal(1,"N must be positive");
    end else if (CORES == 1) begin : single
        stereo_sad_accel #(.K(K),.IMG_W(IMG_W),.IMG_H(IMG_H),.LANES(LANES)) core (.*);
    end else begin : bands
        // Program every child on the host's CSR write edge. Once started, even
        // a child that finishes early cannot be reprogrammed until the group is idle.
        logic [31:0] left_base, right_base, output_base, scratch, readback;
        logic busy, done, config_error;
        wire aligned = {left_base[1:0],right_base[1:0],output_base[1:0]} == 0;
        wire [CORES-1:0] finished;
        assign csr_readdata = readback;
        always_comb begin
            readback = 0;
            if (csr_read) case (csr_address)
                0: readback = {29'b0,config_error,done,busy};
                1: readback = left_base;
                2: readback = right_base;
                3: readback = output_base;
                4: readback = 32'h53414431;
                5: readback = scratch;
                default: ;
            endcase
        end
        always_ff @(posedge clk) begin
            if (!rst_n) begin
                busy <= 0; done <= 0; config_error <= 0;
                left_base <= 0; right_base <= 0; output_base <= 0; scratch <= 0;
            end else begin
                if (csr_write && csr_address == 5) scratch <= csr_writedata;
                if (busy) begin
                    if (&finished) begin busy <= 0; done <= 1; end
                end else if (csr_write) case (csr_address)
                    1: left_base <= csr_writedata;
                    2: right_base <= csr_writedata;
                    3: output_base <= csr_writedata;
                    0: if (csr_writedata[0]) begin
                        config_error <= !aligned;
                        if (aligned) begin done <= 0; busy <= 1; end
                    end
                    default: ;
                endcase
            end
        end
        wire child_write = !busy && csr_write && csr_address < 4;
        wire [2:0] child_addr = child_write ? csr_address : 3'd0;
        wire [CORES-1:0] rd, wr;
        wire [31:0] addr [0:CORES-1], data [0:CORES-1];
        logic [CORES-1:0] after_last, held, reader;
        // One read may be outstanding on the shared port. Its response may coincide
        // with a different core's read acceptance or with a write from any core.
        wire [CORES-1:0] request = wr | ((reader == 0 || avm_readdatavalid) ? rd : {CORES{1'b0}});
        wire [CORES-1:0] preferred = request & after_last;
        wire [CORES-1:0] pool = |preferred ? preferred : request;
        // Lowest set bit wins; on acceptance prefer higher indices before wrapping.
        wire [CORES-1:0] grant = |held ? held : (pool & -pool);
        assign avm_read = |(grant & rd);
        assign avm_write = |(grant & wr);
        logic [31:0] mux_addr, mux_data;
        integer j;
        always @* begin
            mux_addr = 0; mux_data = 0;
            for (j=0; j<CORES; j=j+1) if (grant[j]) begin
                mux_addr = addr[j]; mux_data = data[j];
            end
        end
        assign avm_address = mux_addr;
        assign avm_writedata = mux_data;
        always_ff @(posedge clk) begin
            if (!rst_n) begin after_last <= '0; held <= '0; reader <= '0; end
            else begin
                held <= avm_waitrequest ? grant : '0;
                if (|grant && !avm_waitrequest) after_last <= ~(grant | (grant-1'b1));
                if (avm_read && !avm_waitrequest) reader <= grant;
                else if (avm_readdatavalid) reader <= '0;
            end
        end
        for (i=0; i<CORES; i=i+1) begin : strip
            localparam integer FIRST = i*ROWS/CORES, LIMIT = (i+1)*ROWS/CORES;
            localparam integer INPUT_OFFSET = FIRST*((IMG_W+3)/4)*4;
            localparam integer OUTPUT_OFFSET = FIRST*IMG_W*4;
            // Translate byte addresses, not CSR writes: reset bases (zero) work
            // too. Padded input rows and dense output rows have different strides.
            wire [31:0] status, local_addr;
            assign addr[i] = local_addr + (wr[i] ? OUTPUT_OFFSET : INPUT_OFFSET);
            assign finished[i] = status[1];
            stereo_sad_accel #(.K(K),.IMG_W(IMG_W),.IMG_H(LIMIT-FIRST+K-1),.LANES(LANES)) core (
                .clk(clk),.rst_n(rst_n),.csr_write(child_write),.csr_read(1'b1),.csr_address(child_addr),
                .csr_writedata(csr_writedata),.csr_readdata(status),.avm_read(rd[i]),.avm_write(wr[i]),
                .avm_address(local_addr),.avm_writedata(data[i]),.avm_waitrequest(!grant[i] || avm_waitrequest),
                .avm_readdatavalid(reader[i] && avm_readdatavalid),.avm_readdata(avm_readdata)
            );
        end
    end endgenerate
endmodule
`default_nettype wire
