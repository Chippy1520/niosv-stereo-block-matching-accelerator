// Passive, single-frame probe. Edge 0 accepts START. Charge the PRE-edge state
// at edges 1..DONE (inclusive). Requests, response latency and stalls all stay
// in their owning state. No stage timestamps are inferred from fixed latency.
localparam integer ROW_WORDS=(IMG_W+3)/4;
longint left_load_cycles=0, right_load_cycles=0, border_scan_cycles=0, eligible_issue_cycles=0;
longint wait_winner_cycles=0, output_write_cycles=0, housekeeping_cycles=0;
longint first_read=-1, first_row_ready=-1, kth_row_ready=-1, first_scan=-1, first_issue=-1;
longint row_cycles=0, row_load_total=0, row_load_min=-1, row_load_max=-1;
longint first_k_load_cycles=0, first_k_words=0, loaded_rows=0;
longint interval_min=-1, interval_max=-1, interval_sum=0, interval_count=0;
integer previous_write_row=-1;
bit load_left, waiting_for_winner;
longint first_ram=-1, first_taps=-1, first_abs=-1, first_vertical=-1;
longint first_window=-1, first_winner=-1, first_offer=-1;

// tags[] is a packed {eligible,x,y,last}. Compare the entire tag, avoiding
// unpacked-array-of-struct field selects unsupported by some Icarus versions.
localparam integer PXW=IMG_W<=1 ? 1 : $clog2(IMG_W), PYW=IMG_H<=1 ? 1 : $clog2(IMG_H);
localparam [1+PXW+PYW:0] TARGET={1'b1,PXW'(X0),PYW'(Y0),(X0==IMG_W-1)};
wire abs_target=dut.datapath.backend.tags[0]==TARGET;
wire vertical_target=dut.datapath.backend.tags[$clog2(K)]==TARGET;
wire abs_valid=dut.datapath.backend.g_lane[LANES-1].engine.u_column_sad.valid_pipe[0];
wire vertical_valid=dut.datapath.backend.g_lane[LANES-1].engine.column_valid;

task automatic sample_stage_edge;
    integer write_row;
    longint delta;
    if (cycles>0) begin
        // due remains set through the response edge. Decode bus activity rather
        // than duplicating the DUT's private enum encoding in this monitor.
        if (avm_read || due>=0) begin
            if (avm_read) load_left=avm_address<RB;
            if (load_left) left_load_cycles++; else right_load_cycles++;
            row_cycles++;
        end else if (dut.issue_column) begin
            if (first_scan<0) first_scan=cycles;
            if (dut.x>=X0 && dut.y>=Y0) begin
                eligible_issue_cycles++; waiting_for_winner=1;
                if (first_issue<0) first_issue=cycles;
            end else border_scan_cycles++;
        end else if (avm_write) begin
            output_write_cycles++; waiting_for_winner=0;
        end else if (waiting_for_winner) wait_winner_cycles++;
        else housekeeping_cycles++;
    end
    if (avm_read && !avm_waitrequest) begin
        if (first_read<0) first_read=cycles;
        if (loaded_rows<K) first_k_words++;
    end
    // On this edge the last right word is stored; its paired left word
    // was already stored. Exclude housekeeping/scan time between row loads.
    if (dut.right_load && dut.word_index==ROW_WORDS-1) begin
        if (loaded_rows==0) first_row_ready=cycles;
        if (loaded_rows<K) first_k_load_cycles+=row_cycles;
        loaded_rows++;
        if (loaded_rows==K) kth_row_ready=cycles;
        row_load_total+=row_cycles;
        if (row_load_min<0 || row_cycles<row_load_min) row_load_min=row_cycles;
        if (row_cycles>row_load_max) row_load_max=row_cycles;
        row_cycles=0;
    end
    // Called before the bus scoreboard updates last_write on this edge.
    if (avm_write && !avm_waitrequest) begin
        write_row=((avm_address-OB)/4)/IMG_W;
        if (write_row==previous_write_row) begin
            delta=cycles-last_write;
            if (interval_min<0 || delta<interval_min) interval_min=delta;
            if (delta>interval_max) interval_max=delta;
            interval_count++; interval_sum+=delta;
        end
        previous_write_row=write_row;
    end
endtask

// Called after NBA + combinational settling, at the following falling edge;
// cycles still labels the preceding rising edge. Ignore earlier border tokens.
task automatic sample_stage_results;
    if (first_offer<0) begin
        if (first_ram<0 && dut.datapath.frontend.left_column_valid && dut.datapath.frontend.right_column_valid &&
            dut.datapath.frontend.pending_x==X0 && dut.datapath.frontend.pending_y==Y0) first_ram=cycles;
        if (first_taps<0 && dut.datapath.left_valid && (&dut.datapath.right_valid) &&
            dut.datapath.x==X0 && dut.datapath.y==Y0) first_taps=cycles;
        if (first_abs<0 && abs_target && abs_valid) first_abs=cycles;
        if (first_vertical<0 && vertical_target && vertical_valid) first_vertical=cycles;
        if (first_window<0 && dut.datapath.backend.engine_tag==TARGET && dut.datapath.backend.full_search) first_window=cycles;
        if (first_winner<0 && dut.winner_valid && dut.datapath.x_o==X0 && dut.datapath.y_o==Y0) first_winner=cycles;
        if (avm_write && avm_address==OB+4*(Y0*IMG_W+X0)) first_offer=cycles;
    end
endtask

task automatic report_stages;
    if (left_load_cycles+right_load_cycles+border_scan_cycles+eligible_issue_cycles+wait_winner_cycles+
        output_write_cycles+housekeeping_cycles!=cycles || row_load_total!=left_load_cycles+right_load_cycles ||
        left_load_cycles+right_load_cycles!=reads+responses+read_stalls+response_waits ||
        output_write_cycles!=writes+write_stalls || eligible_issue_cycles!=writes ||
        border_scan_cycles!=(OUTPUTS ? X0*(IMG_H-Y0) : 0) || loaded_rows!=(OUTPUTS ? IMG_H : 0) ||
        interval_count!=(OUTPUTS ? OUTPUTS-(IMG_H-Y0) : 0) || first_k_words!=(OUTPUTS ? 2*K*ROW_WORDS : 0))
        $fatal(1,"Stage accounting mismatch at DONE edge %0d",cycles);
    if (OUTPUTS && !(first_read>=0 && first_read<first_row_ready && first_row_ready<=kth_row_ready &&
        kth_row_ready<first_scan && first_scan<=first_issue && first_issue==first_ram && first_ram<first_taps &&
        first_taps<first_abs && first_abs<=first_vertical && first_vertical<first_window && first_window<first_winner &&
        first_winner<first_offer && first_offer<first_write)) $fatal(1,"Missing or misordered first eligible stage");
    // Missing timestamps/extrema or incomplete first-K group => -1. Empty
    // additive totals/counts are zero. Words count both images (32-bit reads).
    $write("STAGE_COUNTS left_load_cycles=%0d right_load_cycles=%0d border_scan_cycles=%0d eligible_issue_cycles=%0d wait_winner_cycles=%0d output_write_cycles=%0d housekeeping_cycles=%0d",left_load_cycles,right_load_cycles,border_scan_cycles,eligible_issue_cycles,wait_winner_cycles,output_write_cycles,housekeeping_cycles);
    $write(" first_read=%0d first_row_ready=%0d kth_row_ready=%0d first_scan=%0d first_issue=%0d",first_read,first_row_ready,kth_row_ready,first_scan,first_issue);
    $write(" loaded_rows=%0d row_load_min=%0d row_load_max=%0d row_load_total=%0d first_k_load_cycles=%0d first_k_words=%0d",loaded_rows,row_load_min,row_load_max,row_load_total,loaded_rows<K ? -1 : first_k_load_cycles,loaded_rows<K ? -1 : first_k_words);
    $write(" interval_min=%0d interval_max=%0d interval_sum=%0d interval_count=%0d",interval_min,interval_max,interval_sum,interval_count);
    $display(" first_ram=%0d first_taps=%0d first_abs=%0d first_vertical=%0d first_window=%0d first_winner=%0d first_offer=%0d",first_ram,first_taps,first_abs,first_vertical,first_window,first_winner,first_offer);
endtask
