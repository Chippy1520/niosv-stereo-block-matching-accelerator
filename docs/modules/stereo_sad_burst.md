# SAD2: overlapped row prefetch and buffered write bursts

[Reading map](../design.md#rtl-reading-map) · [RTL](../../rtl/stereo_sad_burst.sv) · [Self-checking bench](../../tests/rtl/tb_stereo_sad_burst.sv) · [Board and Nios integration handoff](../burst-nios-handoff.md)

This controller runs one strip with the existing SAD datapath, not a new matching algorithm. SAD1 stays available for cost/validity records; SAD2 produces a whole packed disparity plane. The separate masters can run concurrently only if the system provides independent memory service. No board profile is changed by adding this module.

- **Lines 21–99, geometry and control:** the maximum is eight 32-bit words per burst, shortened at the end of a row or a 4 KiB page. The aligned-base START and status contract retains the SAD1 register offsets; read the ID before interpreting memory.
- **Lines 101–130, load ownership:** `granted` limits how many stereo rows the reader may fetch. The reader gets each eye contiguously, writes returned words directly into the current load bank, and increments `loaded` only after the last word of the right eye. The active banks are never a DMA destination. There is no frame-sized copy or input FIFO.
- **Lines 132–195, scan ownership:** begin with K complete input rows. While scanning the current window, grant the following row into the spare, unless this is the last row. Wait for the tagged last winner, clear horizontal history separately, and rotate only when the new row is complete. Input and result row ownership are independent.
- **Lines 196–211, map packing:** each winner replaces its addressed byte in a word initialized to `0xffffffff`. Top border rows, full left-border words, the partial prefix, and final high lanes are defined. One output half is built while the other can be sent. When both halves are occupied, pause **before** starting another scan, not midway through its unstallable arithmetic.
- **Lines 213–252, writeback:** the burst base/count and stalled write data remain stable. A row half is released only after its last burst receives `writeresponsevalid`. The same event on the final row completes the frame; a posted-write bridge cannot be treated as a physical commit. See the handoff for reset and success-response requirements.

### Programming the optional depth8 output

Word offsets below are relative to the CSR base. Probe word 6 (byte offset `0x18`) for `0x44385531` (`D8U1`) before using the extension. The SAD2 ID at word 4 is unchanged.

1. While idle, write 0 to word 6. This selects raw disparity and invalidates all entries. Reset does the same; START and frame clear do not.
2. Write `(disparity << 8) | code` to word 7 (`0x1c`) once for every lane, in any order. Bits 15:8 select the lane; bits 7:0 are the output byte. Duplicate writes replace that entry, out-of-range indices are ignored, and writes while enabled are ignored.
3. Read word 7: bit 1 means every lane has been written; bit 0 means conversion is enabled. Write 1 to word 6 to enable a complete table. An incomplete table stays disabled. Both words ignore writes while busy. Disable and reload to change calibration.
4. Start normally. Only valid winner bytes are translated. Invalid pixels and high padding bytes remain `0xff`; the stride, burst protocol and frame latency are unchanged. Software supplies the calibration; there is no per-pixel division. A programmed code of 255 cannot be distinguished from a border using the byte alone.

Run `python scripts/run_depth8_rtl.py` with Icarus on PATH for the [independent packed-frame and CSR tests](../../tests/rtl/tb_sad2_depth8.sv) at 1, 5, 32 and 64 lanes.

Reproduce the directed checks with `python scripts/run_tests.py --suite burst`. For a byte-by-byte VGA oracle run use `python scripts/run_burst_frame.py --sim questa` (or `--sim verilator`; optional `--photos LEFT.png RIGHT.png`, `--lanes 32|64`). The default memory model returns the first word after 8 clocks and subsequent words every clock; the independent writer offers one 32-bit acceptance opportunity every 4 clocks and acknowledges 3 clocks after the last beat. These are explicit service assumptions, **not measurements of SDRAM refresh, SRAM timing, Nios contention or USB**. Run Quartus Analysis & Synthesis with `python scripts/check_row_buffer_synthesis.py --top burst --quartus-map PATH`.

<details><summary>Open the matching SystemVerilog source</summary>

```systemverilog
`timescale 1ns/1ps
`default_nettype none

module stereo_sad_burst #(
    parameter integer K=11, IMG_W=640, IMG_H=480, LANES=32
) (
    input wire clk, rst_n, csr_write, csr_read,
    input wire [2:0] csr_address,
    input wire [31:0] csr_writedata,
    output logic [31:0] csr_readdata,
    output logic [31:0] rd_address,
    output logic [3:0] rd_burstcount,
    output logic rd_read,
    input wire rd_waitrequest, rd_readdatavalid,
    input wire [31:0] rd_readdata,
    output logic [31:0] wr_address, wr_writedata,
    output logic [3:0] wr_burstcount,
    output logic wr_write,
    input wire wr_waitrequest, wr_writeresponsevalid
);
    localparam integer WORDS=(IMG_W+3)/4, FIRST_X=K+LANES-2;
    localparam integer EMPTY=IMG_H<K || IMG_W<=FIRST_X;
    localparam integer AW=WORDS<=1 ? 1 : $clog2(WORDS);
    localparam integer XW=IMG_W<=1 ? 1 : $clog2(IMG_W);
    localparam integer YW=IMG_H<=1 ? 1 : $clog2(IMG_H);
    localparam integer RCW=$clog2(IMG_H+1), BW=$clog2(K+1);
    localparam integer DW=LANES<=1 ? 1 : $clog2(LANES);
    function automatic [BW-1:0] advance_bank(input [BW-1:0] bank);
        advance_bank=(bank==K) ? '0 : bank+1'b1;
    endfunction
    // Both masters use byte addresses, but choose burst lengths in words.
    function automatic [3:0] burst_len(input [31:0] addr, input [AW-1:0] word_ix);
        integer n, page_left;
        begin
            n=WORDS-word_ix;
            page_left=1024-addr[11:2];
            if (n>8) n=8;
            if (n>page_left) n=page_left;
            burst_len=4'(n);
        end
    endfunction

    logic busy, done, config_error, frame_clear;
    logic [31:0] left_base, right_base, out_base, scratch;
    // Runtime depth8 map. Entry data needs no reset: validity gates enable.
    logic [7:0] depth_lut [0:LANES-1];
    logic [LANES-1:0] depth_valid;
    logic depth_enabled;
    wire depth_ready=&depth_valid;
    wire [7:0] entry_index=csr_writedata[15:8];
    always_ff @(posedge clk) begin
        if (!rst_n) begin depth_valid<='0; depth_enabled<=0; end
        else if (!busy && csr_write) begin
            if (csr_address==6 && csr_writedata==0) begin
                depth_valid<='0; depth_enabled<=0;
            end else if (csr_address==6 && csr_writedata==1) depth_enabled<=depth_ready;
            else if (csr_address==7 && !depth_enabled && entry_index<LANES) begin
                depth_lut[DW'(entry_index)]<=csr_writedata[7:0];
                depth_valid[DW'(entry_index)]<=1'b1;
            end
        end
    end
    wire aligned={left_base[1:0],right_base[1:0],out_base[1:0]}==0;
    wire running=rst_n && busy && !frame_clear;
    wire finished;
    always_comb begin
        csr_readdata='0;
        if (csr_read) case (csr_address)
            0: csr_readdata={29'b0,config_error,done,busy};
            1: csr_readdata=left_base;
            2: csr_readdata=right_base;
            3: csr_readdata=out_base;
            4: csr_readdata=32'h53414432;
            5: csr_readdata=scratch;
            6: csr_readdata=32'h44385531; // D8U1 capability
            7: csr_readdata={30'b0,depth_ready,depth_enabled};
            default: ;
        endcase
    end
    always_ff @(posedge clk) begin
        if (!rst_n) begin
            busy<=0; done<=0; config_error<=0; frame_clear<=0;
            left_base<=0; right_base<=0; out_base<=0; scratch<=0;
        end else begin
            frame_clear<=0;
            if (finished) begin busy<=0; done<=1; end
            if (csr_write && csr_address==5) scratch<=csr_writedata;
            if (csr_write && !busy) case (csr_address)
                0: if (csr_writedata[0]) begin
                    config_error<=!aligned;
                    if (aligned) begin busy<=1; done<=0; frame_clear<=1; end
                end
                1: left_base<=csr_writedata;
                2: right_base<=csr_writedata;
                3: out_base<=csr_writedata;
                default: ;
            endcase
        end
    end

    // Reader: a scanner grant covers one complete pair of eye rows. Only the
    // final right response publishes the row. No returned beat needs buffering.
    logic [RCW-1:0] loaded, granted;
    logic [BW-1:0] load_bank, oldest;
    logic eye, receiving;
    logic [31:0] left_addr, right_addr;
    logic [AW-1:0] load_word;
    logic [3:0] beats_left;
    always_comb begin
        rd_address=eye ? right_addr : left_addr;
        rd_burstcount=burst_len(rd_address,load_word);
        rd_read=running && loaded<granted && !receiving;
    end
    wire load=running && receiving && rd_readdatavalid;
    always_ff @(posedge clk) begin
        if (!rst_n || frame_clear) begin
            loaded<=0; load_bank<=0; load_word<=0; eye<=0; receiving<=0;
            left_addr<=left_base; right_addr<=right_base;
        end else if (rd_read && !rd_waitrequest) begin
            receiving<=1; beats_left<=rd_burstcount;
        end else if (load) begin
            beats_left<=beats_left-1'b1;
            if (beats_left==1) receiving<=0;
            if (eye) right_addr<=right_addr+4; else left_addr<=left_addr+4;
            if (load_word==WORDS-1) begin
                load_word<=0; eye<=!eye;
                if (eye) begin loaded<=loaded+1'b1; load_bank<=advance_bank(load_bank); end
            end else load_word<=load_word+1'b1;
        end
    end

    typedef enum logic [2:0] {WAIT_ROW, BORDER, SCAN, DRAIN, CLEAR_ROW, ROTATE, STOP} scan_t;
    scan_t scan;
    logic [XW-1:0] x;
    logic [YW-1:0] y;
    wire win, win_last;
    wire [XW-1:0] win_x;
    wire [DW-1:0] disparity;
    stereo_sad_datapath #(.K(K),.IMG_W(IMG_W),.IMG_H(IMG_H),.LANES(LANES)) datapath (
        .clk(clk),.rst_n(rst_n),.frame_clear_i(frame_clear),.row_clear_i(scan==CLEAR_ROW),
        .left_write_valid_i(load && !eye),.right_write_valid_i(load && eye),
        .write_bank_i(load_bank),.write_word_i(load_word),
        .left_write_data_i(rd_readdata),.right_write_data_i(rd_readdata),
        .read_valid_i(running && scan==SCAN),.read_x_i(x),.read_y_i(y),.read_oldest_i(oldest),
        .valid_o(win),.row_last_o(win_last),.x_o(win_x),.disparity_o(disparity),
        .sad_o(),.result_o(),.y_o()
    );

    // Two complete output rows decouple the unstallable winner pipeline from
    // the writer. Never start producing into a half until its response retires.
    logic [1:0] full;
    logic produce_half, consume_half;
    logic [AW-1:0] border_word;
    wire blank=EMPTY || y<K-1;
    wire border_last=blank ? border_word==WORDS-1 : border_word+1==FIRST_X/4;
    wire publish=running && ((scan==BORDER && blank && border_last) || (win && win_last));
    wire retire;
    always_ff @(posedge clk) begin
        if (!rst_n || frame_clear) full<=0;
        else begin
            if (publish) full[produce_half]<=1;
            if (retire) full[consume_half]<=0;
        end
    end
    always_ff @(posedge clk) begin
        if (!rst_n || frame_clear) begin
            scan<=WAIT_ROW; granted<=EMPTY ? 0 : RCW'(K);
            x<=0; y<=0; oldest<=0; produce_half<=0; border_word<=0;
        end else if (running) case (scan)
            WAIT_ROW: if (!full[produce_half] && (blank || loaded>y)) begin
                border_word<=0; x<=0;
                if (!blank && y!=IMG_H-1) granted<=granted+1'b1;
                if (blank || FIRST_X/4!=0) scan<=BORDER; else scan<=SCAN;
            end
            BORDER: if (!border_last) border_word<=border_word+1'b1;
                else if (!blank) scan<=SCAN;
                else begin
                    produce_half<=!produce_half;
                    if (y==IMG_H-1) scan<=STOP;
                    else begin y<=y+1'b1; scan<=WAIT_ROW; end
                end
            SCAN: if (x==IMG_W-1) scan<=DRAIN; else x<=x+1'b1;
            DRAIN: if (win && win_last) begin produce_half<=!produce_half; scan<=CLEAR_ROW; end
            CLEAR_ROW: scan<=ROTATE;
            ROTATE: begin
                // Row clear resets histories only, never the independent load RAM.
                // Hold oldest until all prefetched beats have been sampled.
                if (y==IMG_H-1) scan<=STOP;
                else if (loaded==granted) begin
                    oldest<=advance_bank(oldest); y<=y+1'b1; scan<=WAIT_ROW;
                end
            end
            default: ;
        endcase
    end
    logic [31:0] partial;
    wire [31:0] packed_base=(win_x==FIRST_X || 2'(win_x)==0) ? 32'hffffffff : partial;
    logic [31:0] packed_word;
    always_comb begin
        packed_word=packed_base;
        packed_word[8*2'(win_x) +: 8]=depth_enabled ? depth_lut[disparity] : 8'(disparity);
    end
    always_ff @(posedge clk) if (win) partial<=packed_word;
    wire store_border=running && scan==BORDER;
    wire store_win=running && win && (2'(win_x)==3 || win_last);
    logic [31:0] row_mem [0:2*WORDS-1];
    always_ff @(posedge clk) begin
        if (store_border || store_win)
            row_mem[(produce_half ? WORDS : 0)+(store_border ? border_word : (win_x>>2))]
                <=store_border ? 32'hffffffff : packed_word;
    end

    // Writer: pre-read the first RAM word, then advance only on accepted beats.
    // Base/count stay fixed throughout the burst, including all stalled edges.
    typedef enum logic [1:0] {PREP, SEND, RESP} write_t;
    write_t ws;
    logic [AW-1:0] send_word;
    logic [3:0] length, remaining;
    logic [31:0] dest;
    logic [YW-1:0] dest_row;
    logic end_row;
    assign wr_address=dest;
    assign wr_burstcount=length;
    assign wr_write=running && ws==SEND;
    wire accepted=wr_write && !wr_waitrequest;
    wire prep=running && ws==PREP && full[consume_half];
    assign retire=running && ws==RESP && wr_writeresponsevalid && end_row;
    assign finished=retire && dest_row==IMG_H-1;
    always_ff @(posedge clk) begin
        if (prep || (accepted && remaining!=1))
            wr_writedata<=row_mem[(consume_half ? WORDS : 0)+send_word+(prep ? 0 : 1)];
    end
    always_ff @(posedge clk) begin
        if (!rst_n || frame_clear) begin
            ws<=PREP; consume_half<=0; send_word<=0; dest<=out_base; dest_row<=0;
            length<=1; remaining<=0; end_row<=0;
        end else case (ws)
            PREP: if (prep) begin
                length<=burst_len(dest,send_word); remaining<=burst_len(dest,send_word); ws<=SEND;
            end
            SEND: if (accepted) begin
                send_word<=send_word+1'b1;
                remaining<=remaining-1'b1;
                if (remaining==1) begin end_row<=send_word==WORDS-1; ws<=RESP; end
            end
            RESP: if (wr_writeresponsevalid) begin
                dest<=dest+{length,2'b00}; ws<=PREP;
                if (end_row) begin consume_half<=!consume_half; send_word<=0; dest_row<=dest_row+1'b1; end
            end
            default: ws<=PREP;
        endcase
    end
endmodule
`default_nettype wire
```

</details>
