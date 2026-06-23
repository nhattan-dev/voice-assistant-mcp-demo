import asyncio
import json
import os
import time
from typing import Optional

import google.generativeai as genai
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from google.generativeai.types import FunctionDeclaration, Tool
from mcp import ClientSession
from mcp.client.sse import sse_client
from pydantic import BaseModel

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
MCP_BASE_URL = os.getenv("MCP_BASE_URL", "http://localhost:8001")
GATEWAY_SHARED_TOKEN = os.getenv("GATEWAY_SHARED_TOKEN", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "models/gemini-2.5-flash")
PORT = int(os.getenv("PORT", 8002))
SESSION_TTL = 30 * 60  # 30 phút idle

genai.configure(api_key=GEMINI_API_KEY)

app = FastAPI(title="Voice Assistant Gateway")

# session_id → {"history": list[Content], "last_seen": float}
_sessions: dict = {}

# Gemini tool definitions — loaded once from MCP at startup
_gemini_tools: list[Tool] = []
_tools_loaded = False

SYSTEM_PROMPT = (
    "Bạn là trợ lý giọng nói thông minh hỗ trợ quản lý công việc bằng tiếng Việt. "
    "Khi người dùng đưa ra lệnh, hãy gọi đúng tool tương ứng rồi tóm tắt kết quả "
    "thành 1-2 câu ngắn gọn, tự nhiên bằng tiếng Việt, không dùng markdown hay bullet. "
    "Nếu không cần gọi tool, trả lời trực tiếp bằng tiếng Việt ngắn gọn."
)


class CommandRequest(BaseModel):
    text: str
    session_id: Optional[str] = None


# ---------------------------------------------------------------------------
# MCP helpers
# ---------------------------------------------------------------------------

def _mcp_sse_url() -> str:
    return f"{MCP_BASE_URL}/sse"


def _json_schema_to_gemini_params(schema: dict) -> dict:
    """Lấy properties/required từ MCP inputSchema, trả về dict Gemini chấp nhận."""
    props = schema.get("properties", {})
    required = schema.get("required", [])
    gemini_props = {}
    type_map = {
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
        "array": "ARRAY",
        "object": "OBJECT",
    }
    for name, prop in props.items():
        gemini_props[name] = {
            "type": type_map.get(prop.get("type", "string"), "STRING"),
            "description": prop.get("description", ""),
        }
    result: dict = {"type": "OBJECT", "properties": gemini_props}
    if required:
        result["required"] = required
    return result


async def _load_mcp_tools() -> None:
    global _gemini_tools, _tools_loaded
    async with sse_client(url=_mcp_sse_url()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()
            declarations = []
            for tool in result.tools:
                schema = tool.inputSchema or {}
                params = _json_schema_to_gemini_params(schema) if schema.get("properties") else None
                declarations.append(
                    FunctionDeclaration(
                        name=tool.name,
                        description=tool.description or "",
                        parameters=params,
                    )
                )
            _gemini_tools = [Tool(function_declarations=declarations)]
            _tools_loaded = True


async def _call_mcp_tool(tool_name: str, args: dict) -> dict:
    async with sse_client(url=_mcp_sse_url()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, args)
            if result.content:
                content = result.content[0]
                if hasattr(content, "text"):
                    try:
                        return json.loads(content.text)
                    except json.JSONDecodeError:
                        return {"result": content.text}
            return {}


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------

def _purge_expired() -> None:
    now = time.time()
    expired = [k for k, v in _sessions.items() if now - v["last_seen"] > SESSION_TTL]
    for k in expired:
        del _sessions[k]


def _get_session(session_id: str) -> dict:
    _purge_expired()
    if session_id not in _sessions:
        _sessions[session_id] = {"history": [], "last_seen": time.time()}
    session = _sessions[session_id]
    session["last_seen"] = time.time()
    return session


# ---------------------------------------------------------------------------
# FastAPI lifecycle
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def startup() -> None:
    try:
        await _load_mcp_tools()
        print(f"[gateway] Loaded {len(_gemini_tools[0].function_declarations)} tools from MCP")
    except Exception as exc:
        print(f"[gateway] Warning: could not load MCP tools at startup: {exc}")


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@app.get("/debug")
async def debug_gemini() -> dict:
    """Test Gemini call + list available models."""
    try:
        models = [m.name for m in genai.list_models() if "generateContent" in m.supported_generation_methods]
        # thử model đầu tiên có sẵn
        model_name = models[0] if models else "gemini-1.5-flash"
        model = genai.GenerativeModel(model_name=model_name)
        response = await asyncio.to_thread(model.generate_content, "Say OK")
        return {"ok": True, "model_used": model_name, "available_models": models, "text": response.text}
    except Exception as exc:
        try:
            available = [m.name for m in genai.list_models()]
        except Exception:
            available = []
        return {"ok": False, "error": type(exc).__name__, "detail": str(exc), "available_models": available}


@app.post("/command")
async def handle_command(
    req: CommandRequest,
    x_auth_token: Optional[str] = Header(None),
) -> dict:
    if GATEWAY_SHARED_TOKEN and x_auth_token != GATEWAY_SHARED_TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")

    if not _tools_loaded:
        try:
            await _load_mcp_tools()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"MCP unavailable: {exc}")

    session_id = req.session_id or "default"
    session = _get_session(session_id)

    try:
        model = genai.GenerativeModel(
            model_name=GEMINI_MODEL,
            tools=_gemini_tools,
            system_instruction=SYSTEM_PROMPT,
        )
        chat = model.start_chat(history=session["history"])

        # Round 1: gửi lệnh người dùng
        response = await asyncio.to_thread(chat.send_message, req.text)

        # Xử lý function call nếu có
        candidates = response.candidates
        if candidates:
            for part in candidates[0].content.parts:
                if not hasattr(part, "function_call") or not part.function_call.name:
                    continue

                fc = part.function_call
                try:
                    tool_result = await _call_mcp_tool(fc.name, dict(fc.args))
                except Exception as exc:
                    tool_result = {"error": str(exc)}

                # Round 2: feed kết quả tool về Gemini để tóm tắt
                function_response_part = genai.protos.Part(
                    function_response=genai.protos.FunctionResponse(
                        name=fc.name,
                        response={"result": json.dumps(tool_result, ensure_ascii=False)},
                    )
                )
                response = await asyncio.to_thread(chat.send_message, function_response_part)
                break

        speech = response.text.strip()
        session["history"] = list(chat.history)
        return {"speech": speech, "session_id": session_id}

    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "tools_loaded": _tools_loaded}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
