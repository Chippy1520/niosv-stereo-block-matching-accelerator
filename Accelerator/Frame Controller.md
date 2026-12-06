# Frame Controller

[[Accelerator Architecture]] → Frame Controller → [[Stereo SAD Datapath]]

`stereo_sad_accel` owns the memory port and schedules one frame per accepted start. The enclosed datapath still owns its valid pipelines, disparity history and reduction tree. It has no result-ready input.

## Why one sequencer and no FIFO?

A streaming scheduler could overlap column reads, winner writes and next-row loads. If memory stalls after a run of eligible columns, however, their winners keep arriving. A lossless implementation needs buffer space reserved **before** those columns issue, plus arbitration and bank-lifetime tracking. A FIFO alone does not solve this.

Instead, this controller loads a whole row, issues all warm-up columns, then issues **one eligible column** and waits for its winner and accepted memory write before advancing. One register holds the result; the scan position itself holds the destination address. This gives up overlap in exchange for an invariant that remains true under stalls of arbitrary duration. No measured throughput or fitted timing is implied. Revisit streaming if a measured frame-time requirement justifies it.

## Software and memory contract

CSR addresses are word indices. Reads are combinational (zero when `csr_read` is low); writes take effect on the rising edge.

| Word | Read | Write |
|---|---|---|
| 0 | Bits 2:0 = configuration error, sticky done, busy | Bit 0 requests start; ignored while busy |
| 1–3 | Left, right, output byte bases, including while busy | Idle only |
| 4 | ID `0x53414431` | Ignored |
| 5 | Scratch | Writable even while busy |
| 6–7 | Zero | Ignored |

A misaligned idle start sets error without starting traffic or clearing an earlier done. An aligned idle start clears both flags. Software must supply disjoint, sufficiently large buffers with no 32-bit address wrap. Each input row uses `ceil(IMG_W/4)` little-endian words; an incomplete final word has unused high bytes. Output is a full raster of 32-bit slots, but only the full-search interior is written. No border initialization is performed.

The master accepts a request on an edge with read or write asserted and `waitrequest` low. Read data arrives on `readdatavalid` at least one edge later; no second request issues before that response. The master and responder must share synchronous active-low reset, which cancels any outstanding read. Progress requires eventual request acceptance and return of accepted reads.

## Source walkthrough

**Trace one pixel first.** In the 19×15 example (K=3, five disparities), the first result is at `(x=6, y=2)`. Rows 0–2 are in the banks. Columns 0–5 warm the pipeline; issuing column 6 asks for one winner. While the output write stalls, `x` stays 6 and the destination stays `output_base + 4*(2*19+6)`. Only an accepted write lets the controller advance to column 7.

Read the [source](../rtl/stereo_sad_accel.sv) in this order: [bus inputs and stored state](../rtl/stereo_sad_accel.sv#L4-L44), [what the CPU and memory see](../rtl/stereo_sad_accel.sv#L46-L75), [how events drive the datapath](../rtl/stereo_sad_accel.sv#L77-L91), [start and load](../rtl/stereo_sad_accel.sv#L93-L150), then [scan, write and change rows](../rtl/stereo_sad_accel.sv#L151-L183).

```systemverilog
`timescale 1ns/1ps
`default_nettype none

module stereo_sad_accel #(
    parameter integer K = 11, IMG_W = 640, IMG_H = 480, LANES = 32
) (
    input wire clk, rst_n,
    input wire csr_write, csr_read,
    input wire [2:0] csr_address,
    input wire [31:0] csr_writedata,
    output logic [31:0] csr_readdata,
    output logic [31:0] avm_address, avm_writedata,
    output logic avm_read, avm_write,
    input wire avm_waitrequest, avm_readdatavalid,
    input wire [31:0] avm_readdata
);
    localparam integer WORDS = (IMG_W+3)/4;
    localparam integer WORD_W = WORDS <= 1 ? 1 : $clog2(WORDS);
    localparam integer X_W = IMG_W <= 1 ? 1 : $clog2(IMG_W);
    localparam integer Y_W = IMG_H <= 1 ? 1 : $clog2(IMG_H);
    localparam integer BANK_W = $clog2(K+1); // one spare
    localparam integer FIRST_X = K+LANES-2;


    typedef enum logic [3:0] {IDLE, FRAME_CLEAR, LEFT_REQ, LEFT_RESP,
        RIGHT_REQ, RIGHT_RESP, SCAN, WAIT_WINNER, WRITE_RESULT,
        ROW_CLEAR, NEXT_ROW} state_t;
    state_t state;
    logic done, config_error;
    wire busy = state != IDLE;
    logic [31:0] left_base, right_base, output_base, scratch;
    logic [31:0] left_addr, right_addr, row_output_addr, pixel_output_addr;
    logic [31:0] result_hold;
    logic [WORD_W-1:0] word_index;
    logic [X_W-1:0] x;
    logic [Y_W-1:0] y;
    logic [BANK_W-1:0] load_bank, oldest_bank;

    wire winner_valid;
    wire [31:0] winner_record;
    wire aligned = {left_base[1:0],right_base[1:0],output_base[1:0]} == 0;
    function automatic [BANK_W-1:0] next_bank(input [BANK_W-1:0] bank);
        next_bank = bank == K ? '0 : bank + 1'b1;
    endfunction

    always_comb begin
        csr_readdata = '0;
        if (csr_read) case (csr_address)
            0: csr_readdata = {29'b0,config_error,done,busy};
            1: csr_readdata = left_base;
            2: csr_readdata = right_base;
            3: csr_readdata = output_base;
            4: csr_readdata = 32'h53414431;
            5: csr_readdata = scratch;
            default: csr_readdata = '0;
        endcase
    end

    // Request states and their registered payloads do not change on a stall.
    always_comb begin
        avm_read = 1'b0;
        avm_write = 1'b0;
        avm_address = '0;
        avm_writedata = '0;
        if (rst_n) case (state)
            LEFT_REQ: begin avm_read = 1'b1; avm_address = left_addr; end
            RIGHT_REQ: begin avm_read = 1'b1; avm_address = right_addr; end
            WRITE_RESULT: begin
                avm_write = 1'b1;
                avm_address = pixel_output_addr;
                avm_writedata = result_hold;
            end
            default: ;
        endcase
    end

    wire frame_clear = state == FRAME_CLEAR;
    wire row_clear = state == ROW_CLEAR;
    wire left_load = state == LEFT_RESP && avm_readdatavalid;
    wire right_load = state == RIGHT_RESP && avm_readdatavalid;
    wire issue_column = state == SCAN;
    stereo_sad_datapath #(.K(K), .PIXEL_W(8), .IMG_W(IMG_W), .IMG_H(IMG_H),
        .LANES(LANES), .SPARE_ROWS(1)) datapath (
        .clk(clk), .rst_n(rst_n), .frame_clear_i(frame_clear), .row_clear_i(row_clear),
        .left_write_valid_i(left_load), .right_write_valid_i(right_load),
        .write_bank_i(load_bank), .write_word_i(word_index),
        .left_write_data_i(avm_readdata), .right_write_data_i(avm_readdata),
        .read_valid_i(issue_column), .read_x_i(x), .read_y_i(y),
        .read_oldest_i(oldest_bank), .valid_o(winner_valid), .result_o(winner_record),
        .sad_o(), .disparity_o(), .x_o(), .y_o(), .row_last_o()
    );

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE;
            done <= 0;
            config_error <= 0;
            left_base <= 0;
            right_base <= 0;
            output_base <= 0;
            scratch <= 0;
        end else begin
            if (csr_write && csr_address == 5) scratch <= csr_writedata;
            case (state)
                IDLE: if (csr_write) case (csr_address)
                    1: left_base <= csr_writedata;
                    2: right_base <= csr_writedata;
                    3: output_base <= csr_writedata;
                    0: if (csr_writedata[0]) begin
                        config_error <= !aligned;
                        if (aligned) begin
                            done <= 0;
                            state <= FRAME_CLEAR;
                        end
                    end
                    default: ;
                endcase
                FRAME_CLEAR: begin
                    left_addr <= left_base;
                    right_addr <= right_base;
                    row_output_addr <= output_base;
                    word_index <= '0;
                    load_bank <= '0;
                    oldest_bank <= '0;
                    y <= '0;
                    // No complete window: finish without touching memory or issuing a column.
                    if (IMG_H < K || IMG_W <= FIRST_X) begin
                        done <= 1;
                        state <= IDLE;
                    end else state <= LEFT_REQ;
                end
                LEFT_REQ: if (!avm_waitrequest) state <= LEFT_RESP;
                LEFT_RESP: if (avm_readdatavalid) begin
                    left_addr <= left_addr + 4;
                    state <= RIGHT_REQ;
                end
                RIGHT_REQ: if (!avm_waitrequest) state <= RIGHT_RESP;
                RIGHT_RESP: if (avm_readdatavalid) begin
                    right_addr <= right_addr + 4;
                    if (word_index == WORDS-1) begin
                        word_index <= '0;
                        x <= '0;
                        pixel_output_addr <= row_output_addr;
                        if (y >= K-1) state <= SCAN;
                        else state <= NEXT_ROW;
                    end else begin
                        word_index <= word_index + 1'b1;
                        state <= LEFT_REQ;
                    end
                end
                SCAN: begin
                    if (x >= FIRST_X) state <= WAIT_WINNER;
                    else begin
                        x <= x + 1'b1;
                        pixel_output_addr <= pixel_output_addr + 4;
                    end
                end
                WAIT_WINNER: if (winner_valid) begin
                    result_hold <= winner_record;
                    state <= WRITE_RESULT;
                end
                WRITE_RESULT: if (!avm_waitrequest) begin
                    if (x == IMG_W-1) state <= ROW_CLEAR;
                    else begin
                        x <= x + 1'b1;
                        pixel_output_addr <= pixel_output_addr + 4;
                        state <= SCAN;
                    end
                end

                ROW_CLEAR: state <= NEXT_ROW;
                NEXT_ROW: if (y == IMG_H-1) begin
                    done <= 1;
                    state <= IDLE;
                end else begin
                    y <= y + 1'b1;
                    row_output_addr <= row_output_addr + 4*IMG_W;
                    load_bank <= next_bank(load_bank);
                    if (y >= K-1) oldest_bank <= next_bank(oldest_bank);
                    state <= LEFT_REQ;
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire
```

| Block | Why it is here |
|---|---|
| Widths, threshold, `next_bank` | Minimum-width counters still represent singleton dimensions. Compare `FIRST_X` without narrowing: an impossible threshold must not wrap into the image. The bank pointer wraps at K, not at a binary carry. |
| CSR and master decode | Only request states drive the master. Addresses and result payload are registers changed outside a stalled request. Status derives busy from the same state that owns the bus. |
| `FRAME_CLEAR`, paired requests/responses | Clear once before first load. Each response writes directly into the selected eye's bank and advances its own byte pointer. Do not advance the word or scan until both eyes are present. |
| `SCAN`, `WAIT_WINNER`, `WRITE_RESULT` | Skip scan entirely until K rows are resident. Thereafter every x is issued in order to warm the right taps and rolling sums. Hold eligible x through result capture and write acceptance, so its address is `output_base + 4*(y*IMG_W+x)`. |
| Empty geometry and `ROW_CLEAR` | If no window can ever mature, finish before reading memory. Otherwise every scanned row ends in a winner; the accepted final write proves the row has drained. Clear on its own following edge. No latency countdown is needed. |
| `NEXT_ROW` | Advance the load bank every row, the oldest bank only after a complete window, and the output row pointer even across skipped top rows. On the last row, set done without launching another request. |

### Line reference

Use this as a lookup while reading the source, not as a second implementation. Blank lines and closing delimiters carry no additional behavior.

| Lines | RTL | Explanation |
|---|---|---|
| 1 | `` `timescale 1ns/1ps `` | Simulation time unit and precision; no hardware. |
| 2 | `` `default_nettype none `` | Catch misspelled signal names instead of declaring a wire silently. |
| 4-6 | ` module stereo_sad_accel #( `<br>` parameter integer K = 11, IMG_W = 640, IMG_H = 480, LANES = 32 `<br>` ) ( ` | Define the accelerator and its fixed geometry. These are synthesis parameters, not CPU registers. |
| 7 | ` input wire clk, rst_n, ` | Clock and synchronous active-low reset are shared by controller and datapath. |
| 8-11 | ` input wire csr_write, csr_read, `<br>` input wire [2:0] csr_address, `<br>` input wire [31:0] csr_writedata, `<br>` output logic [31:0] csr_readdata, ` | CPU register interface: read/write strobes, word index, incoming data, outgoing data. |
| 12-15 | ` output logic [31:0] avm_address, avm_writedata, `<br>` output logic avm_read, avm_write, `<br>` input wire avm_waitrequest, avm_readdatavalid, `<br>` input wire [31:0] avm_readdata ` | Memory interface: byte address and write payload out; read/write strobes out; stall, response strobe and returning word in. |
| 17 | ` localparam integer WORDS = (IMG_W+3)/4; ` | Round the row size up to a whole number of four-pixel words. |
| 18-20 | ` localparam integer WORD_W = WORDS <= 1 ? 1 : $clog2(WORDS); `<br>` localparam integer X_W = IMG_W <= 1 ? 1 : $clog2(IMG_W); `<br>` localparam integer Y_W = IMG_H <= 1 ? 1 : $clog2(IMG_H); ` | Size the word counter, x counter and y counter separately. Each needs at least one bit for a singleton dimension. |
| 21 | ` localparam integer BANK_W = $clog2(K+1); // one spare ` | K live rows and one spare: a bank index ranges from 0 through K. |
| 22 | ` localparam integer FIRST_X = K+LANES-2; ` | The maximum disparity uses LANES−1 pixels of left margin. The window uses another K−1. |
| 25-28 | ` typedef enum logic [3:0] {IDLE, FRAME_CLEAR, LEFT_REQ, LEFT_RESP, `<br>` RIGHT_REQ, RIGHT_RESP, SCAN, WAIT_WINNER, WRITE_RESULT, `<br>` ROW_CLEAR, NEXT_ROW} state_t; `<br>` state_t state; ` | Name the phases; hold exactly one state. A read command and its later response are distinct phases. |
| 29 | ` logic done, config_error; ` | Sticky completion and configuration-error flags. |
| 30 | ` wire busy = state != IDLE; ` | Derive busy from the same state that owns the bus; no redundant busy register. |
| 31 | ` logic [31:0] left_base, right_base, output_base, scratch; ` | Three software-visible base addresses and the CPU test register. |
| 32 | ` logic [31:0] left_addr, right_addr, row_output_addr, pixel_output_addr; ` | The running input addresses and output row/pixel addresses are separate from the software bases. |
| 33 | ` logic [31:0] result_hold; ` | Hold a completed word across an arbitrarily long output stall. |
| 34 | ` logic [WORD_W-1:0] word_index; ` | Count packed input words within a row. |
| 35-36 | ` logic [X_W-1:0] x; `<br>` logic [Y_W-1:0] y; ` | Track the trailing column and bottom row of the current window in pixel units. |
| 37 | ` logic [BANK_W-1:0] load_bank, oldest_bank; ` | Track where to load a row and which live row is oldest. Rotate indices, not pixels. |
| 39-40 | ` wire winner_valid; `<br>` wire [31:0] winner_record; ` | The datapath supplies a one-cycle result-valid pulse and the packed word it qualifies. |
| 41 | ` wire aligned = {left_base[1:0],right_base[1:0],output_base[1:0]} == 0; ` | All three address bases must have their low two bits clear. |
| 42-44 | ` function automatic [BANK_W-1:0] next_bank(input [BANK_W-1:0] bank); `<br>` next_bank = bank == K ? '0 : bank + 1'b1; `<br>` endfunction ` | Advance one bank and wrap after K, including when the number of banks is not a power of two. |
| 46-48 | ` always_comb begin `<br>` csr_readdata = '0; `<br>` if (csr_read) case (csr_address) ` | Decode register reads combinationally. No read means return zero. |
| 49 | ` 0: csr_readdata = {29'b0,config_error,done,busy}; ` | Pack configuration error, done and busy into bits 2, 1 and 0. |
| 50-52 | ` 1: csr_readdata = left_base; `<br>` 2: csr_readdata = right_base; `<br>` 3: csr_readdata = output_base; ` | Read back the programmed addresses, even during a frame, never the moving pointers. |
| 53 | ` 4: csr_readdata = 32'h53414431; ` | Return the device ID so the driver can detect an incorrect base address. |
| 54 | ` 5: csr_readdata = scratch; ` | Return the value previously written to scratch. |
| 55 | ` default: csr_readdata = '0; ` | Reads of reserved words return zero. |
| 59-60 | ` // Request states and their registered payloads do not change on a stall. `<br>` always_comb begin ` | Decode external memory commands from the current registered state. |
| 61-64 | ` avm_read = 1'b0; `<br>` avm_write = 1'b0; `<br>` avm_address = '0; `<br>` avm_writedata = '0; ` | Default to an idle bus, zero address and zero data. Only the three command states override them. |
| 65 | ` if (rst_n) case (state) ` | Suppress master commands during reset. |
| 66 | ` LEFT_REQ: begin avm_read = 1'b1; avm_address = left_addr; end ` | Issue a read from the current left-image byte address. |
| 67 | ` RIGHT_REQ: begin avm_read = 1'b1; avm_address = right_addr; end ` | Issue a read from the current right-image byte address. |
| 68-72 | ` WRITE_RESULT: begin `<br>` avm_write = 1'b1; `<br>` avm_address = pixel_output_addr; `<br>` avm_writedata = result_hold; `<br>` end ` | Offer the saved winner and its destination. Neither changes until the write is accepted. |
| 73 | ` default: ; ` | In every other state the bus stays idle. |
| 77 | ` wire frame_clear = state == FRAME_CLEAR; ` | Clear the datapath once at the start of a frame. |
| 78 | ` wire row_clear = state == ROW_CLEAR; ` | Clear horizontal history between completed rows. |
| 79 | ` wire left_load = state == LEFT_RESP && avm_readdatavalid; ` | Only a valid response in the left response state loads the left bank. |
| 80 | ` wire right_load = state == RIGHT_RESP && avm_readdatavalid; ` | Only a valid response in the right response state loads the right bank. |
| 81 | ` wire issue_column = state == SCAN; ` | Every clock in SCAN issues one column; a waiting state never issues it twice. |
| 82-83 | ` stereo_sad_datapath #(.K(K), .PIXEL_W(8), .IMG_W(IMG_W), .IMG_H(IMG_H), `<br>` .LANES(LANES), .SPARE_ROWS(1)) datapath ( ` | Use the existing datapath with 8-bit pixels, the same geometry and a single spare row. |
| 84 | ` .clk(clk), .rst_n(rst_n), .frame_clear_i(frame_clear), .row_clear_i(row_clear), ` | Connect the shared clock and reset; frame and row clear are separate events. |
| 85 | ` .left_write_valid_i(left_load), .right_write_valid_i(right_load), ` | Each eye has its own word-load enable. |
| 86 | ` .write_bank_i(load_bank), .write_word_i(word_index), ` | Both words of a stereo pair target the same bank and offset. |
| 87 | ` .left_write_data_i(avm_readdata), .right_write_data_i(avm_readdata), ` | Both ports see the bus data; the load enable chooses which one stores it. |
| 88 | ` .read_valid_i(issue_column), .read_x_i(x), .read_y_i(y), ` | Send one valid scan position (x, y) to both eyes. |
| 89 | ` .read_oldest_i(oldest_bank), .valid_o(winner_valid), .result_o(winner_record), ` | Supply the oldest-bank index and receive the valid packed result. |
| 90 | ` .sad_o(), .disparity_o(), .x_o(), .y_o(), .row_last_o() ` | The separate result fields aren't needed: the FSM holds the matching position while waiting. |
| 93-95 | ` always_ff @(posedge clk) begin `<br>` if (!rst_n) begin `<br>` state <= IDLE; ` | On a rising edge reset takes priority and returns the sequencer to IDLE. |
| 96-97 | ` done <= 0; `<br>` config_error <= 0; ` | Clear sticky done and error on reset. |
| 98-101 | ` left_base <= 0; `<br>` right_base <= 0; `<br>` output_base <= 0; `<br>` scratch <= 0; ` | Reset software-visible registers. Internal data pointers initialize before first use instead. |
| 102-103 | ` end else begin `<br>` if (csr_write && csr_address == 5) scratch <= csr_writedata; ` | Outside reset, allow scratch writes even when frame registers are locked. |
| 104-105 | ` case (state) `<br>` IDLE: if (csr_write) case (csr_address) ` | Dispatch by state. Only IDLE allows base writes or a start. |
| 106-108 | ` 1: left_base <= csr_writedata; `<br>` 2: right_base <= csr_writedata; `<br>` 3: output_base <= csr_writedata; ` | Store the three CPU-provided byte addresses. |
| 109 | ` 0: if (csr_writedata[0]) begin ` | Only bit 0 of a control write requests a frame. |
| 110 | ` config_error <= !aligned; ` | Reject any unaligned base without issuing a memory transfer. |
| 111-114 | ` if (aligned) begin `<br>` done <= 0; `<br>` state <= FRAME_CLEAR; `<br>` end ` | A legal request acknowledges the previous completion and enters frame clear. |
| 116 | ` default: ; ` | Ignore other writes to read-only or reserved addresses. |
| 118-121 | ` FRAME_CLEAR: begin `<br>` left_addr <= left_base; `<br>` right_addr <= right_base; `<br>` row_output_addr <= output_base; ` | On frame clear, copy the configured bases into running pointers, including the output raster origin. |
| 122-125 | ` word_index <= '0; `<br>` load_bank <= '0; `<br>` oldest_bank <= '0; `<br>` y <= '0; ` | First packed word, destination bank, oldest bank and row are all zero. |
| 126-127 | ` // No complete window: finish without touching memory or issuing a column. `<br>` if (IMG_H < K \|\| IMG_W <= FIRST_X) begin ` | A row shorter than the full search, or an image shorter than the window, cannot produce a winner. |
| 128-130 | ` done <= 1; `<br>` state <= IDLE; `<br>` end else state <= LEFT_REQ; ` | An empty interior completes without memory traffic; otherwise begin the first read. |
| 132 | ` LEFT_REQ: if (!avm_waitrequest) state <= LEFT_RESP; ` | Hold the left read request until memory accepts it; data can arrive much later. |
| 133 | ` LEFT_RESP: if (avm_readdatavalid) begin ` | A valid response writes the returned word via the left load enable above. |
| 134-136 | ` left_addr <= left_addr + 4; `<br>` state <= RIGHT_REQ; `<br>` end ` | Advance the left address by four bytes and request the right half of the word pair. |
| 137 | ` RIGHT_REQ: if (!avm_waitrequest) state <= RIGHT_RESP; ` | Hold the right read request until accepted, independently of the left read. |
| 138-139 | ` RIGHT_RESP: if (avm_readdatavalid) begin `<br>` right_addr <= right_addr + 4; ` | A valid right response stores the other half and advances its address. |
| 140 | ` if (word_index == WORDS-1) begin ` | Was this the last packed word in the row? |
| 141-143 | ` word_index <= '0; `<br>` x <= '0; `<br>` pixel_output_addr <= row_output_addr; ` | Reset the word counter, set x to zero and point at output slot zero of this row. |
| 144-145 | ` if (y >= K-1) state <= SCAN; `<br>` else state <= NEXT_ROW; ` | Scan only when K rows are resident; otherwise go load another row. |
| 146-149 | ` end else begin `<br>` word_index <= word_index + 1'b1; `<br>` state <= LEFT_REQ; `<br>` end ` | For a nonfinal word advance the offset and request the next stereo pair. |
| 151-152 | ` SCAN: begin `<br>` if (x >= FIRST_X) state <= WAIT_WINNER; ` | SCAN issues x now. If it is eligible, stop issuing and wait for its result. |
| 153-156 | ` else begin `<br>` x <= x + 1'b1; `<br>` pixel_output_addr <= pixel_output_addr + 4; `<br>` end ` | Warm-up columns advance x and the output address without writing to the border. |
| 158-161 | ` WAIT_WINNER: if (winner_valid) begin `<br>` result_hold <= winner_record; `<br>` state <= WRITE_RESULT; `<br>` end ` | Wait for the real valid pulse. Capture the result, then present the saved word through the write state. |
| 162 | ` WRITE_RESULT: if (!avm_waitrequest) begin ` | No counters or addresses change on a stalled write. |
| 163 | ` if (x == IMG_W-1) state <= ROW_CLEAR; ` | Acceptance of the last winner proves this row has drained; no other winner can be outstanding. |
| 164-168 | ` else begin `<br>` x <= x + 1'b1; `<br>` pixel_output_addr <= pixel_output_addr + 4; `<br>` state <= SCAN; `<br>` end ` | After a nonfinal write, advance x and its address once, then issue the next column. |
| 171 | ` ROW_CLEAR: state <= NEXT_ROW; ` | Flush row history on its own edge before updating bank ownership. |
| 172-174 | ` NEXT_ROW: if (y == IMG_H-1) begin `<br>` done <= 1; `<br>` state <= IDLE; ` | At the last image row, set sticky done and become idle; no speculative next-row read. |
| 175-176 | ` end else begin `<br>` y <= y + 1'b1; ` | Otherwise increment the row coordinate. |
| 177 | ` row_output_addr <= row_output_addr + 4*IMG_W; ` | Advance by the entire output row in bytes, including its untouched border. |
| 178 | ` load_bank <= next_bank(load_bank); ` | Select the next circular bank without moving any stored pixels. |
| 179 | ` if (y >= K-1) oldest_bank <= next_bank(oldest_bank); ` | Rotate the oldest pointer only after the first complete K-row window. |
| 180 | ` state <= LEFT_REQ; ` | Begin the next row with a left read. |
| 182 | ` default: state <= IDLE; ` | Recover an unrecognized state by going idle, not by issuing a transaction. |
| 186-187 | ` endmodule `<br>`` `default_nettype wire `` | End the module and restore normal net declaration behavior for other files. |

**Try it:** `python scripts/run_tests.py --suite accel`. The independent bench checks writes against raw K×K image windows, not controller state. See [integration evidence](../docs/verification/frame-controller.md).
