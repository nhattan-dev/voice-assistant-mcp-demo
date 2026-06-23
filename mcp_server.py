import os

import httpx
import uvicorn
from dotenv import load_dotenv
from fastmcp import FastMCP

load_dotenv()

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

mcp = FastMCP("task-manager")


@mcp.tool()
async def get_today_tasks() -> dict:
    """Lấy danh sách công việc hôm nay"""
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{API_BASE_URL}/tasks/today", timeout=10)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def add_task(title: str, due: str = "") -> dict:
    """Thêm một công việc mới.

    Args:
        title: Tên công việc
        due: Ngày hết hạn dạng YYYY-MM-DD (bỏ trống = hôm nay)
    """
    async with httpx.AsyncClient() as client:
        payload: dict = {"title": title}
        if due:
            payload["due"] = due
        r = await client.post(f"{API_BASE_URL}/tasks", json=payload, timeout=10)
        r.raise_for_status()
        return r.json()


@mcp.tool()
async def complete_task(query: str) -> dict:
    """Đánh dấu hoàn thành một công việc dựa trên tên gần đúng.

    Args:
        query: Từ khoá hoặc tên công việc cần đánh dấu xong
    """
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{API_BASE_URL}/tasks/today", timeout=10)
        r.raise_for_status()
        tasks = r.json().get("tasks", [])

        # Tìm task chưa xong có title chứa query (case-insensitive)
        matched = [
            t for t in tasks
            if not t["done"] and query.lower() in t["title"].lower()
        ]

        if not matched:
            return {"error": f"Không tìm thấy công việc chứa '{query}' chưa hoàn thành"}

        task = matched[0]
        r2 = await client.put(f"{API_BASE_URL}/tasks/{task['id']}/done", timeout=10)
        r2.raise_for_status()
        return r2.json()


@mcp.tool()
async def get_stats() -> dict:
    """Lấy thống kê tổng quan công việc"""
    async with httpx.AsyncClient() as client:
        r = await client.get(f"{API_BASE_URL}/stats", timeout=10)
        r.raise_for_status()
        return r.json()


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8001))
    mcp.run(transport="sse", host="0.0.0.0", port=port)
