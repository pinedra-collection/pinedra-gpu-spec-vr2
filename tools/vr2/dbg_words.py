#!/usr/bin/env python3
"""Decode a SPEC VR2 core's live state words (doc/CORE.md control block +0x2020, +0x2028, +0x2030).

    dbg_words.py WORD2020 [WORD2028 [WORD2030]]      the words as hex (mister_mem.py peek's output)
"""
import sys

CP = ("S_INIT S_ID S_REL S_CLR S_CLR2 S_CLR3 S_CLR4 S_CLR5 S_WAIT S_POLL S_POLL_RX S_HB_RUN S_HB_STAT S_ACK S_RING "
      "S_PAY S_EXEC S_SNAP S_SNAP_RD S_SNAP_PUSH S_DRAW S_CLEAR_WAIT S_CLEAR S_FE_WAIT S_FE_TABLE S_FE_PREV S_FE_HOLD "
      "S_FE_DESC S_FE_DESCW S_FE_RUN S_FENCE_WAIT S_FIN S_FIN_FENCE S_CAUGHT_UP S_STAT S_DROP S_DROP_WAIT S_VSTAT").split()
RS = ("S_IDLE S_DESC S_TILE S_LOAD S_ENTRY S_REC S_REC_END S_SNAP S_SNAP_SLOT S_SNAP_WR S_LVL S_REC_LOAD S_LDEC "
      "S_LDRAIN S_CLEAR_DEC S_CLEAR_FOLD S_CLEAR_DRAIN S_CLEAR_SET S_CLEAR S_TEND S_FENCE S_DONE S_SHADE").split()


def bits(v, hi, lo):
    return (v >> lo) & ((1 << (hi - lo + 1)) - 1)


def show(names, v):
    return " ".join("%s %d" % (n, bits(v, hi, lo)) for n, hi, lo in names)


def cp(v):
    st = bits(v, 63, 58)
    return "command processor %s | " % (CP[st] if st < len(CP) else st) + show([
        ("rd_req", 57, 57), ("rd_inflight", 56, 56), ("m_rd", 55, 55), ("m_we", 54, 54), ("wd_v", 53, 53),
        ("rd_ring", 52, 52), ("rd_settle", 51, 50), ("bq_count", 49, 45), ("rd_got", 44, 37), ("m_bcnt", 36, 29),
        ("head", 28, 21), ("tail", 20, 13), ("rptr", 12, 5), ("r_out", 4, 4), ("fin", 3, 3), ("session", 2, 2),
        ("m_busy", 1, 1), ("frame_recs", 0, 0)], v)


def fe(v):
    r = bits(v, 63, 37) << 5
    st = bits(r, 30, 25)
    out = "renderer %s | " % (RS[st] if st < len(RS) else st) + show([
        ("w_idle", 24, 24), ("s_idle", 23, 23), ("tex_idle", 22, 22), ("vw_idle", 21, 21), ("fl_need", 20, 19),
        ("fl_wait", 18, 17), ("buf_done", 16, 15), ("res_pend", 14, 13), ("rs_run", 12, 12), ("sb_flbusy0", 11, 11),
        ("sb_flbusy1", 10, 10), ("lane_busy0", 9, 9), ("lane_busy1", 8, 8), ("sh_run", 7, 7), ("rf_cv", 6, 6),
        ("rf_dv", 5, 5)], r)
    return out + "\nframe | " + show([
        ("ld_done", 36, 36), ("arb_tags_near_full", 35, 35), ("arb_in_burst", 34, 34), ("arb_queued", 33, 33),
        ("arb_grant", 32, 29), ("fb_hold", 28, 28), ("d_pend", 27, 27), ("r_busy", 26, 26), ("hdmi_live", 25, 25),
        ("d_valid", 24, 24), ("f_idle", 23, 23), ("s_idle", 22, 22), ("b_idle", 21, 21), ("fe_req", 20, 20),
        ("fe_done", 19, 19), ("vr2_start", 18, 18), ("rd_busy", 17, 17), ("dec_busy", 16, 16), ("eng_busy", 15, 15),
        ("ad_busy", 14, 14)], v) + "\nfront end | " + show([
        ("b_valid", 13, 13), ("b_ready", 12, 12), ("t_valid", 11, 11), ("t_ready", 10, 10), ("e_valid", 9, 9),
        ("e_ready", 8, 8), ("vw_valid", 7, 7), ("vw_ready", 6, 6), ("ld_rd", 5, 5), ("sn_we", 4, 4),
        ("port_busy (m_busy2 before 2026-12-11b)", 3, 3), ("arb_head_asks (m_busy8)", 2, 2), ("m_rd2", 1, 1),
        ("arb_queue_full", 0, 0)], v)


def acct(v):
    return "accounting | " + show([
        ("step_slots", 63, 56), ("slot_free", 55, 52), ("cur_slot", 51, 50), ("nsl", 49, 48),
        ("scnt!=0 (lane1 s3..0, lane0 s3..0)", 47, 40), ("bcnt!=0 (lane1 b1 b0, lane0 b1 b0)", 39, 36),
        ("cnt!=0", 35, 34), ("fifo_dvalid", 33, 32), ("scnt[1][next]", 31, 22), ("scnt[0][next]", 21, 12),
        ("cur_buf", 11, 11)], v) + "\nlanes (cores from 2026-12-11) | " + show([
        ("stepper_stalled", 10, 10), ("rs_take", 9, 9), ("dir_mode", 8, 8), ("lane_ready (1, 0)", 7, 6),
        ("so_hold (1, 0)", 5, 4), ("blend_job_waiting (1, 0)", 3, 2), ("shade_job_waiting (1, 0)", 1, 0)], v)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    print(cp(int(sys.argv[1], 16)))
    if len(sys.argv) > 2:
        print(fe(int(sys.argv[2], 16)))
    if len(sys.argv) > 3:
        print(acct(int(sys.argv[3], 16)))
