import os
import sqlite3
from pathlib import Path
from langgraph.checkpoint.memory import MemorySaver


def create_checkpointer():
    """Create a persistent SQLite checkpointer when available, otherwise MemorySaver."""
    db_path = os.getenv("AGENT_MEMORY_DB", "data/agent_memory.db")
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver

        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        return SqliteSaver(conn)
    except Exception:
        return MemorySaver()


memory_saver = create_checkpointer()
