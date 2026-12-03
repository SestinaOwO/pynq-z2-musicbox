`timescale 1ns/1ps
module tb_hdmi_regs;
    reg aclk=0,pclk=0,aresetn=0,preset=1,vblank=0;
    always #5 aclk=~aclk;always #7 pclk=~pclk;
    reg [12:0] awaddr=0,araddr=0;reg av=0,wv=0,br=1,arv=0,rr=1;
    reg [31:0] wd=0;reg [3:0] strobe=15;
    wire awr,wr,bv,arr,rv;wire [1:0] bp,rp;wire [31:0] rd;
    wire [31:0] state,progress,active,events,time_ms,total,overflow,ranges[0:7],rx[0:127],ry[0:127];
    wire [7:0] rects;
    reg [12:0] text_index=0;wire [7:0] text_char;reg [5:0] controls=0;wire software_reset;
    musicbox_hdmi_regs dut(.aclk(aclk),.aresetn(aresetn),.user_controls(controls),.software_reset(software_reset),.awaddr(awaddr),.awvalid(av),.awready(awr),
        .wdata(wd),.wstrb(strobe),.wvalid(wv),.wready(wr),.bresp(bp),.bvalid(bv),.bready(br),
        .araddr(araddr),.arvalid(arv),.arready(arr),.rdata(rd),.rresp(rp),.rvalid(rv),.rready(rr),
        .pixel_clk(pclk),.pixel_reset(preset),.vblank_start(vblank),.locked(1'b1),.loss_seen(1'b0),.connected(1'b1),
        .text_index(text_index),.text_char(text_char),
        .scene_state(state),.scene_progress(progress),.scene_active(active),.scene_count(events),
        .scene_time(time_ms),.scene_total(total),.scene_overflow(overflow),.lane_ranges(ranges),
        .rect_count(rects),.rect_x(rx),.rect_y(ry));
    task write(input [12:0] address,input [31:0] data,input [1:0] expected,input integer order);
        begin
            @(negedge aclk);awaddr=address;wd=data;
            if(order==0)begin
                av=1;while(!awr)@(negedge aclk);@(negedge aclk);av=0;
                repeat(2)@(negedge aclk);wv=1;while(!wr)@(negedge aclk);@(negedge aclk);wv=0;
            end else begin
                wv=1;while(!wr)@(negedge aclk);@(negedge aclk);wv=0;
                repeat(2)@(negedge aclk);av=1;while(!awr)@(negedge aclk);@(negedge aclk);av=0;
            end
            wait(bv);#1;if(bp!==expected)$fatal(1,"AXI write response addr=%h got=%d expected=%d",address,bp,expected);
            @(negedge aclk);
        end
    endtask
    task read_reg(input [12:0] address,input [31:0] value);
        begin
            @(negedge aclk);araddr=address;arv=1;
            while(!arr)@(negedge aclk);@(negedge aclk);arv=0;
            wait(rv);#1;if(rd!==value || rp!==0)$fatal(1,"Read %h: got %h expected %h",address,rd,value);
            @(negedge aclk);
        end
    endtask
    task frame;
        begin repeat(6)@(negedge pclk);vblank=1;@(negedge pclk);vblank=0;repeat(600)@(negedge pclk);end
    endtask
    integer i;
    initial begin
        repeat(8)@(negedge aclk);aresetn=1;preset=0;
        controls=5'b10101;repeat(5)@(negedge aclk);
        read_reg(0,32'h4d42564d);read_reg(12,21);read_reg(4,10);
        for(i=0;i<288;i=i+1)write(13'h100+i*4,i==7?2:32'h10000+i,0,i%2);
        write(13'h580,32'h44434241,0,0);
        write(8,1,0,0);repeat(5)@(negedge pclk);
        if(state!==0)$fatal(1,"Scene changed before vertical blank");
        write(13'h100,99,2,1); // cannot change payload while busy
        frame();
        read_reg(4,26);
        if(state!==32'h10000 || rects!==2 || ranges[7]!==32'h10017 ||
           rx[0]!==32'h10020 || ry[127]!==32'h1011f)$fatal(1,"First bank packet torn/misaligned");
        repeat(3)@(negedge pclk);if(text_char!=="A")$fatal(1,"Text first bank");
        text_index=3;repeat(3)@(negedge pclk);if(text_char!=="D")$fatal(1,"Text byte selection");
        write(13'h100,3,0,1);write(13'h10c,1200,0,0);write(13'h11c,255,0,1);
        write(13'h580,32'h48474645,0,0);
        write(8,1,0,1);frame();
        if(state!==3 || progress!==1152 || rects!==128)$fatal(1,"Second bank or bounds failed state=%h progress=%d rects=%d",state,progress,rects);
        repeat(3)@(negedge pclk);if(text_char!=="H")$fatal(1,"Text bank switch");
        // Both RAM banks must work when re-used; responses remain stable under backpressure.
        br=0;fork
            begin write(13'h100,5,0,0);end
            begin wait(bv);repeat(8)begin @(negedge aclk);if(!bv || bp!==0)$fatal(1,"BVALID not held");end br=1;end
        join
        write(8,1,0,0);frame();if(state!==5)$fatal(1,"Reused bank failed");
        write(13'h1ed0,1,2,0);write(8,2,2,1);
        controls=6'b100000;repeat(5)@(negedge aclk);read_reg(12,32);
        if(software_reset)$fatal(1,"Physical BTN0 must not reset HDMI");
        write(16,1,0,0);
        if(!software_reset)$fatal(1,"Software reset register did not assert");
        preset=1;repeat(10)@(negedge pclk);preset=0;
        repeat(4200)@(negedge aclk);
        if(software_reset)$fatal(1,"Software reset did not finish");
        write(13'h100,32'h10100,0,0);write(8,1,0,0);frame();
        if(state!==32'h10100)$fatal(1,"Commit failed after software refresh");
        $display("HDMI REGS PASS: split AW/W, two banks, VBLANK atomic load, busy protection, backpressure, bounds.");$finish;
    end
    initial begin #2000000;$fatal(1,"register test timeout");end
endmodule
