"""SQLite 元信息与解析状态（单一事实源）。"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from core.config import SETTINGS

Base = declarative_base()

# 状态机：uploaded -> pending -> parsing -> done / failed
STATE_UPLOADED = "uploaded"
STATE_PENDING = "pending"
STATE_PARSING = "parsing"
STATE_DONE = "done"
STATE_FAILED = "failed"

STATE_LABELS = {
    STATE_UPLOADED: "已上传",
    STATE_PENDING: "待解析",
    STATE_PARSING: "解析中",
    STATE_DONE: "解析完成",
    STATE_FAILED: "解析失败",
}


class File(Base):
    __tablename__ = "files"

    id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(255), nullable=False)
    filepath = Column(String(1000), nullable=False)
    state = Column(String(20), nullable=False, default=STATE_UPLOADED)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.now)
    updated_at = Column(DateTime, default=dt.datetime.now, onupdate=dt.datetime.now)


engine = create_engine(
    f"sqlite:///{SETTINGS.db_path}",
    connect_args={"check_same_thread": False},
)
Base.metadata.create_all(engine)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def add_file(filename: str, filepath: str, state: str = STATE_UPLOADED) -> int:
    with SessionLocal() as s:
        f = File(filename=filename, filepath=filepath, state=state)
        s.add(f)
        s.commit()
        return f.id


def set_state(file_id: int, state: str, error: str | None = None) -> None:
    if file_id is None:
        return
    with SessionLocal() as s:
        f = s.get(File, file_id)
        if f:
            f.state = state
            f.error = error
            s.commit()


def list_files() -> list[File]:
    with SessionLocal() as s:
        return s.query(File).order_by(File.id.desc()).all()


def get_file(file_id: int) -> File | None:
    with SessionLocal() as s:
        return s.get(File, file_id)


def delete_file(file_id: int) -> File | None:
    with SessionLocal() as s:
        f = s.get(File, file_id)
        if f:
            s.delete(f)
            s.commit()
        return f
