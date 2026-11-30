"""上传页（生产者）：多 PDF 上传 -> 存本地 -> 写 SQLite -> 投递 Kafka。"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from core import db
from core.config import SETTINGS
from core.mq import send_parse_task

st.title("上传文档")
st.caption("上传后写入本地并投递到 Kafka，状态置为「待解析」，由 worker 异步解析。")

uploaded = st.file_uploader("选择 PDF（可多选）", type=["pdf"], accept_multiple_files=True)

if uploaded and st.button("上传并提交解析", type="primary"):
    for f in uploaded:
        save_path = SETTINGS.pdf_dir / f"{uuid.uuid4().hex}{Path(f.name).suffix}"
        save_path.write_bytes(f.getvalue())

        file_id = db.add_file(f.name, str(save_path), db.STATE_UPLOADED)
        try:
            send_parse_task({"id": file_id, "file_name": f.name, "file_path": str(save_path)})
            db.set_state(file_id, db.STATE_PENDING)   # 任务入队 = 待解析
            st.success(f"已提交：{f.name}")
        except Exception as e:  # Kafka 不可用等
            db.set_state(file_id, db.STATE_FAILED, error=str(e))
            st.error(f"提交失败：{f.name} -> {e}")

st.divider()
st.caption(f"PDF 保存目录：{SETTINGS.pdf_dir}")
