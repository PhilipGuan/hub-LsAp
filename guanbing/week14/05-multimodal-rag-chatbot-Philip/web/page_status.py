"""解析状态页：展示三态（待解析 / 解析中 / 解析完成），3 秒自动刷新。"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from core import db

st.title("解析状态")


@st.fragment(run_every=3)
def render_table() -> None:
    files = db.list_files()
    if not files:
        st.info("暂无文件，请先到「上传文档」页上传 PDF。")
        return

    rows = [
        {
            "ID": f.id,
            "文件名": f.filename,
            "状态": db.STATE_LABELS.get(f.state, f.state),
            "更新时间": f.updated_at.strftime("%m-%d %H:%M:%S") if f.updated_at else "",
            "错误": (f.error or "")[:100],
        }
        for f in files
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)

    # 诊断：只要「刷新时间」在跳动，就说明页面是实时状态；再对比各文件「更新时间」即可判断是否为最新
    st.caption(
        f"页面刷新时间：{dt.datetime.now():%H:%M:%S} · 每 3 秒自动刷新 · 共 {len(files)} 个文件"
    )

    waiting = [f for f in files if f.state in (db.STATE_PENDING, db.STATE_PARSING)]
    if waiting:
        st.warning(
            f"有 {len(waiting)} 个文件处于「待解析/解析中」。若长时间不变，"
            "说明 Kafka 中的任务无人消费 —— 请确认已在另一个终端执行 "
            "`source .venv/bin/activate && python worker.py`。"
        )


render_table()
