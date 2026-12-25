"""Keeps Genie's graph in Twiggy's own database.

LangGraph's ready-made Postgres saver would need a second connection pool and
its own tables, keeps every past state, and its async version doesn't run on
Windows' default event loop. Genie saves once per turn and only ever continues
from the latest state, so this one keeps just that, on Postgres and SQLite alike.
"""

import asyncio
from collections.abc import Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP, BaseCheckpointSaver, ChannelVersions, Checkpoint, CheckpointMetadata, CheckpointTuple, get_checkpoint_id, get_checkpoint_metadata,
)
from sqlalchemy import delete, select

from ..db import Database, GraphState, GraphWrite


class DatabaseSaver(BaseCheckpointSaver[int]):
    def __init__(self, db: Database):
        super().__init__()
        self.db = db

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        conversation = config["configurable"]["thread_id"]
        wanted = get_checkpoint_id(config)
        with self.db.read() as s:
            state = s.get(GraphState, conversation)
            if not state or (wanted and wanted != state.checkpoint_id):
                return None
            writes = s.scalars(
                select(GraphWrite).where(GraphWrite.conversation_id == conversation, GraphWrite.checkpoint_id == state.checkpoint_id)
                .order_by(GraphWrite.task_id, GraphWrite.position)
            ).all()
        saved = self.serde.loads_typed((state.kind, state.data))
        return CheckpointTuple(
            config={"configurable": {"thread_id": conversation, "checkpoint_ns": "", "checkpoint_id": state.checkpoint_id}},
            checkpoint=saved["checkpoint"], metadata=saved["metadata"],
            pending_writes=[(w.task_id, w.channel, self.serde.loads_typed((w.kind, w.data))) for w in writes],
        )

    def put(self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions) -> RunnableConfig:
        conversation = config["configurable"]["thread_id"]
        kind, data = self.serde.dumps_typed({"checkpoint": checkpoint, "metadata": get_checkpoint_metadata(config, metadata)})
        with self.db.tx() as s:
            s.merge(GraphState(conversation_id=conversation, checkpoint_id=checkpoint["id"], kind=kind, data=data))
            s.execute(delete(GraphWrite).where(GraphWrite.conversation_id == conversation, GraphWrite.checkpoint_id != checkpoint["id"]))
        return {"configurable": {"thread_id": conversation, "checkpoint_ns": "", "checkpoint_id": checkpoint["id"]}}

    def put_writes(self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        at = config["configurable"]
        with self.db.tx() as s:
            for i, (channel, value) in enumerate(writes):
                kind, data = self.serde.dumps_typed(value)
                s.merge(GraphWrite(
                    conversation_id=at["thread_id"], checkpoint_id=at["checkpoint_id"], task_id=task_id,
                    position=WRITES_IDX_MAP.get(channel, i), channel=channel, kind=kind, data=data,
                ))

    def get_next_version(self, current: int | None, channel: None) -> int:
        return (current or 0) + 1

    # The graph is asynchronous and the database code isn't, so each call gets a thread.

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def aput(self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions) -> RunnableConfig:
        return await asyncio.to_thread(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str, task_path: str = "") -> None:
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)
