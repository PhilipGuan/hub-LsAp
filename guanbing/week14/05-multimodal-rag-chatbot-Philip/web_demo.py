"""Streamlit 多页入口。

运行（在项目根目录）：
    streamlit run web_demo.py
"""
import streamlit as st

st.set_page_config(page_title="多模态 RAG (Kafka)", page_icon="🧠", layout="wide")

pg = st.navigation(
    {
        "知识库": [
            st.Page("web/page_upload.py", title="上传文档"),
            st.Page("web/page_status.py", title="解析状态"),
        ],
        "问答": [
            st.Page("web/page_chat.py", title="多模态问答"),
        ],
    }
)
pg.run()
