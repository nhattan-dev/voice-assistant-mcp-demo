import os
import uuid
from datetime import date, datetime
from typing import Optional

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

load_dotenv()

app = FastAPI(title="Task API Server")

# In-memory store — pre-populated with sample data
_tasks: list[dict] = [
    {
        "id": "t1",
        "title": "Gọi khách hàng Công ty ABC",
        "due": str(date.today()),
        "done": False,
        "created_at": datetime.now().isoformat(),
    },
    {
        "id": "t2",
        "title": "Viết báo cáo tuần",
        "due": str(date.today()),
        "done": False,
        "created_at": datetime.now().isoformat(),
    },
    {
        "id": "t3",
        "title": "Review code pull request",
        "due": str(date.today()),
        "done": True,
        "created_at": datetime.now().isoformat(),
    },
    {
        "id": "t4",
        "title": "Họp team buổi chiều",
        "due": str(date.today()),
        "done": False,
        "created_at": datetime.now().isoformat(),
    },
]


class TaskCreate(BaseModel):
    title: str
    due: Optional[str] = None  # ISO date YYYY-MM-DD


@app.get("/tasks/today")
async def get_today_tasks():
    today = str(date.today())
    today_tasks = [t for t in _tasks if t.get("due") == today]
    return {"tasks": today_tasks, "date": today, "count": len(today_tasks)}


@app.post("/tasks", status_code=201)
async def create_task(body: TaskCreate):
    task = {
        "id": str(uuid.uuid4())[:8],
        "title": body.title,
        "due": body.due or str(date.today()),
        "done": False,
        "created_at": datetime.now().isoformat(),
    }
    _tasks.append(task)
    return task


@app.put("/tasks/{task_id}/done")
async def mark_done(task_id: str):
    for task in _tasks:
        if task["id"] == task_id:
            task["done"] = True
            return task
    raise HTTPException(status_code=404, detail="Task not found")


@app.get("/stats")
async def get_stats():
    today = str(date.today())
    today_tasks = [t for t in _tasks if t.get("due") == today]
    total = len(_tasks)
    done_total = sum(1 for t in _tasks if t["done"])
    today_done = sum(1 for t in today_tasks if t["done"])
    return {
        "total": total,
        "done": done_total,
        "pending": total - done_total,
        "today_total": len(today_tasks),
        "today_done": today_done,
        "today_pending": len(today_tasks) - today_done,
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
