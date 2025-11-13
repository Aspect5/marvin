# Marvin 3.x Framework Assumptions - Verification Results

**Date**: 2025-11-13
**Framework Version**: Marvin 3.x (built on Pydantic AI)

## Executive Summary

This document verifies assumptions about the Marvin 3.x framework's architecture, specifically regarding dependency injection, memory providers, and event handling. Key findings:

- ✅ **RunContext exists** but Marvin's Agent wrapper doesn't expose it directly
- ✅ **PostgresMemory provider exists** with slightly different API than assumed
- ✅ **Handler system exists** but token usage tracking requires custom implementation
- ⚠️ **Direct use of pydantic_ai.Agent** may be needed for advanced dependency injection

---

## 1. Dependency Injection with RunContext

### What Was Assumed
- Marvin 3.x uses Pydantic AI's `RunContext[T]` for dependency injection
- Tools can receive `RunContext[T]` as a parameter
- The `deps=` parameter in `agent.run_async()` injects context
- Marvin's `Agent` class accepts a `deps_type` parameter

### What Actually Exists

#### ✅ Pydantic AI Integration
Marvin is indeed built on Pydantic AI and imports extensively from it:
```python
# From src/marvin/agents/agent.py
import pydantic_ai
from pydantic_ai.mcp import MCPServer
from pydantic_ai.models import KnownModelName, Model, ModelSettings
from pydantic_ai.result import ToolOutput
```

#### ✅ RunContext Available for Tools
Tools can use `RunContext[T]` - verified in:
```python
# From src/marvin/utilities/tools.py:8
from pydantic_ai import RunContext
```

Example from slackbot:
```python
# From examples/slackbot/src/slackbot/core.py:193
@agent.system_prompt
def personality_and_maybe_notes(ctx: RunContext[UserContext]) -> str:
    system_prompt = DEFAULT_SYSTEM_PROMPT + (
        f"\n\nUser notes: {ctx.deps['user_notes']}"
        if ctx.deps["user_notes"]
        else ""
    )
    return system_prompt
```

#### ⚠️ **Marvin's Agent Class Limitation**

**CRITICAL FINDING**: Marvin's `Agent` class does NOT expose `deps_type` or `deps=` parameters!

**Evidence**:
```python
# From src/marvin/agents/agent.py:50-94
@dataclass(kw_only=True)
class Agent(Actor):
    name: str = field(...)
    tools: list[Callable[..., Any]] = field(...)
    memories: list[Memory] = field(...)
    mcp_servers: list[Any] = field(...)
    model: KnownModelName | Model | None = field(...)
    model_settings: ModelSettings = field(...)
    prompt: str | Path = field(...)
    # NO deps_type parameter!
```

**The slackbot example uses pydantic_ai.Agent directly, NOT marvin.Agent**:
```python
# From examples/slackbot/src/slackbot/core.py:176-190
agent = Agent[UserContext, str](  # This is pydantic_ai.Agent!
    model=ai_model,
    model_settings=ModelSettings(temperature=settings.temperature),
    tools=[...],
    deps_type=UserContext,  # ← Only available on pydantic_ai.Agent
)

# Later usage:
result = await agent.run(
    user_prompt=cleaned_message,
    message_history=conversation,
    deps=user_context,  # ← Only available on pydantic_ai.Agent.run()
)
```

### Recommendations for Dependency Injection

**Option 1: Use pydantic_ai.Agent directly** (as shown in slackbot example)
```python
from pydantic_ai import Agent, RunContext
from dataclasses import dataclass

@dataclass
class SecurityContext:
    user_id: str
    session_id: str
    permissions: list[str]

# Define tools with RunContext
async def secure_tool(ctx: RunContext[SecurityContext], data: str):
    # Access security context - never exposed to LLM
    if "admin" not in ctx.deps.permissions:
        raise ValueError("Unauthorized")
    return process_data(data)

# Create agent with deps_type
agent = Agent[SecurityContext, str](
    model="openai:gpt-4o",
    tools=[secure_tool],
    deps_type=SecurityContext,
)

# Run with deps
result = await agent.run(
    user_prompt="Process this data",
    deps=SecurityContext(
        user_id="user123",
        session_id="session456",
        permissions=["admin"]
    )
)
```

**Option 2: Use marvin.Agent with closure-based context** (workaround)
```python
import marvin

class SecureAgent:
    def __init__(self, user_id: str, session_id: str):
        self.user_id = user_id
        self.session_id = session_id

        # Create tools as closures that capture context
        async def secure_tool(data: str):
            # Access context from outer scope
            if not self._check_permissions(self.user_id):
                raise ValueError("Unauthorized")
            return process_data(data)

        self.agent = marvin.Agent(
            tools=[secure_tool],
            prompt="agent.jinja"
        )

    async def run(self, instructions: str):
        return await self.agent.run_async(instructions)
```

---

## 2. PostgresProvider for Memory

### What Was Assumed
- `marvin.memory.providers.PostgresProvider` exists
- It accepts a `connection_string` parameter
- It auto-creates a `marvin_memory` table
- Memory objects can be passed to `Agent(memories=[...])`

### What Actually Exists

#### ✅ PostgresMemory Provider
**Location**: `src/marvin/memory/providers/postgres.py`

**Correct Class Name**: `PostgresMemory` (not `PostgresProvider`)

**Correct Import**:
```python
from marvin.memory.providers.postgres import PostgresMemory
```

**API Differences**:
```python
# From src/marvin/memory/providers/postgres.py:58-86
class PostgresMemory(MemoryProvider):
    database_url: str = Field(  # ← database_url, not connection_string
        default="postgresql+asyncpg://user:password@localhost:5432/your_database",
        description="Async Postgres URL with the asyncpg driver"
    )

    table_name: str = Field(
        "memory_{key}",  # ← Dynamic table name, not fixed "marvin_memory"
        description='Name of the table. "{key}" gets replaced by memory key.'
    )

    embedding_dimension: int = Field(default=1536)
    embedding_fn: OpenAIEmbeddings = Field(...)

    # Connection pooling settings
    pool_size: int = Field(5)
    max_overflow: int = Field(10)
    pool_timeout: int = Field(30)
    pool_recycle: int = Field(1800)
    pool_pre_ping: bool = Field(True)
```

**Table Schema**:
```python
# From src/marvin/memory/providers/postgres.py:148-155
memory_model = type(
    f"SQLMemoryTable_{memory_key}",
    (SQLMemoryTable,),
    {
        "__tablename__": table_name,  # e.g., "memory_user_facts"
        "vector": Column(Vector(dim=self.embedding_dimension)),
    }
)

# Base columns (from SQLMemoryTable):
# - id: String (primary key)
# - text: String
# - vector: Vector (pgvector)
```

**Auto-Creation**: ✅ YES - via `configure()` method:
```python
# From src/marvin/memory/providers/postgres.py:114-178
async def configure(self, memory_key: str) -> None:
    # Creates async engine with connection pooling
    self._engine = create_async_engine(self.database_url, ...)

    # Creates database if it doesn't exist
    if not await database_exists(self.database_url):
        await create_database(self.database_url)

    # Creates pgvector extension
    await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    # Creates table for this specific memory_key
    await conn.run_sync(_sync_create)
```

#### ✅ Memory Integration with Agent

**Correct Usage**:
```python
# From src/marvin/agents/agent.py:64-67
memories: list[Memory] = field(
    default_factory=lambda: [],
    metadata={"description": "List of memory modules available to the agent"},
)
```

**Example Usage**:
```python
import marvin
from marvin.memory import Memory
from marvin.memory.providers.postgres import PostgresMemory

# Create PostgreSQL memory provider
postgres_provider = PostgresMemory(
    database_url="postgresql+asyncpg://user:pass@localhost:5432/mydb",
    table_name="memory_{key}",  # Will create "memory_user_facts"
    embedding_dimension=1536,
    pool_size=10,
)

# Create memory module
user_memory = Memory(
    key="user_facts",  # Creates table "memory_user_facts"
    instructions="Store important facts about users",
    provider=postgres_provider,
    auto_use=True,  # Auto-query before agent runs
)

# Create agent with memory
agent = marvin.Agent(
    name="Assistant",
    memories=[user_memory],  # ← Correct parameter
    tools=[...],
)

# Memory tools are automatically added:
# - add_memory__user_facts(content: str)
# - delete_memory__user_facts(memory_id: str)
# - search_memories__user_facts(query: str, n: int = 20)
```

**How It Works**:
```python
# From src/marvin/agents/agent.py:102-104
def get_tools(self) -> list[Callable[..., Any]]:
    tools = self.tools + [t for m in self.memories for t in m.get_tools()]
    return tools
```

### Dependencies Required
```bash
uv add sqlalchemy asyncpg psycopg2-binary pgvector sqlalchemy-utils langchain-openai
```

---

## 3. Handler System for Telemetry

### What Was Assumed
- `marvin.handlers.AsyncHandler` exists
- Handlers receive events via `handle_event(self, event)`
- `LLMCallResponse` event contains `response.usage_metadata`
- Handlers can be passed via `agent.run_async(..., handlers=[...])`

### What Actually Exists

#### ✅ Handler Base Classes
**Location**: `src/marvin/handlers/handlers.py`

**Both sync and async handlers exist**:
```python
# From src/marvin/handlers/handlers.py:21-46
class Handler:
    def __init__(self):
        self.logger = get_logger(type(self).__name__)

    def _handle(self, event: Event):
        """Called whenever an event is emitted."""
        self.on_event(event=event)
        event_type = event.type.replace("-", "_")
        method = getattr(self, f"on_{event_type}", None)
        if method:
            method(event=event)

    def on_event(self, event: Event):
        """Called for every event before specific handlers."""
        pass

class AsyncHandler:
    async def _handle(self, event: Event):
        """Called whenever an event is emitted."""
        await self.on_event(event=event)
        event_type = event.type.replace("-", "_")
        method = getattr(self, f"on_{event_type}", None)
        if method:
            await method(event=event)

    async def on_event(self, event: Event):
        """Called for every event before specific handlers."""
        pass
```

#### ✅ Event Types
**Available Events** (from `src/marvin/engine/events.py`):
```python
EventType = Literal[
    "user-message",           # UserMessageEvent
    "tool-result",            # ToolResultEvent
    "tool-retry",             # ToolRetryEvent
    "tool-call",              # ToolCallEvent
    "tool-call-delta",        # ToolCallDeltaEvent
    "actor-message",          # ActorMessageEvent
    "actor-message-delta",    # ActorMessageDeltaEvent
    "orchestrator-start",     # OrchestratorStartEvent
    "orchestrator-end",       # OrchestratorEndEvent
    "orchestrator-error",     # OrchestratorErrorEvent
    "actor-start-turn",       # ActorStartTurnEvent
    "actor-end-turn",         # ActorEndTurnEvent
    "end-turn-tool-call",     # EndTurnToolCallEvent
    "end-turn-tool-result",   # EndTurnToolResultEvent
]
```

#### ⚠️ **NO Direct Token Usage Events**

**CRITICAL FINDING**: There is NO `LLMCallResponse` event or `usage_metadata` in events!

**Evidence**:
- Searched for "usage_metadata" - no results in event system
- Searched for "LLMCallResponse" - no such event class

**Token Usage IS Tracked** - but via database, not events:
```python
# From src/marvin/engine/orchestrator.py:213-219
await DBLLMCall.create(
    thread_id=self.thread.id,
    usage=run.usage(),  # ← Pydantic AI's usage tracking
    prompt_messages=prompt_messages,
    completion_messages=completion_messages,
)
```

**DBLLMCall Schema** (from `src/marvin/database.py:270-283`):
```python
class DBLLMCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id"))
    usage: Mapped[Usage] = mapped_column(UsageType)  # ← Pydantic AI Usage object
    timestamp: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True))
```

**Usage Object** (from pydantic_ai.usage):
```python
# Usage structure from pydantic_ai
class Usage:
    request_tokens: int | None
    response_tokens: int | None
    total_tokens: int | None
    # Plus provider-specific details
```

### Recommendations for Token Tracking

**Option 1: Custom Handler with Context Vars** (Track per-request)
```python
from marvin.handlers import AsyncHandler
from marvin.engine.events import ActorEndTurnEvent
from contextvars import ContextVar

_current_usage = ContextVar('current_usage', default=None)

class TokenUsageHandler(AsyncHandler):
    """Track token usage via events and context vars."""

    def __init__(self):
        super().__init__()
        self.total_tokens = 0
        self.total_cost = 0.0

    async def on_actor_end_turn(self, event: ActorEndTurnEvent):
        """Called when an actor completes its turn."""
        # Note: Usage data is not in events, but we can track via thread
        # This requires accessing the orchestrator's run result
        pass

# This approach is LIMITED because usage is not in events!
```

**Option 2: Query Database After Run** (Recommended)
```python
import marvin
from marvin.database import get_async_session, DBLLMCall
from sqlalchemy import select, func
from datetime import datetime, timedelta

async def get_thread_token_usage(thread_id: str) -> dict:
    """Get token usage for a specific thread."""
    async with get_async_session() as session:
        result = await session.execute(
            select(DBLLMCall)
            .where(DBLLMCall.thread_id == thread_id)
            .order_by(DBLLMCall.timestamp.desc())
        )
        llm_calls = result.scalars().all()

        total_request_tokens = sum(
            call.usage.request_tokens or 0
            for call in llm_calls
        )
        total_response_tokens = sum(
            call.usage.response_tokens or 0
            for call in llm_calls
        )

        return {
            "request_tokens": total_request_tokens,
            "response_tokens": total_response_tokens,
            "total_tokens": total_request_tokens + total_response_tokens,
            "num_calls": len(llm_calls),
        }

# Usage:
thread = marvin.Thread()
agent = marvin.Agent(name="Assistant")
result = await agent.run_async("Hello", thread=thread)

usage = await get_thread_token_usage(thread.id)
print(f"Total tokens: {usage['total_tokens']}")
```

**Option 3: Capture run.usage() Directly** (Best for immediate access)
```python
import marvin
from marvin.engine.orchestrator import Orchestrator
from marvin.tasks.task import Task

# Using low-level orchestrator for direct access
task = Task("Analyze this data")
orchestrator = Orchestrator(tasks=[task])

results = await orchestrator.run()

for result in results:
    usage = result.usage()  # ← Pydantic AI Usage object
    print(f"Request tokens: {usage.request_tokens}")
    print(f"Response tokens: {usage.response_tokens}")
    print(f"Total tokens: {usage.total_tokens}")
```

#### ✅ Handler Registration

**Correct Usage**:
```python
from marvin.handlers import AsyncHandler

class MyHandler(AsyncHandler):
    async def on_tool_call(self, event: ToolCallEvent):
        print(f"Tool called: {event.message.tool_name}")

# Option 1: Pass to agent.run_async()
agent = marvin.Agent(name="Assistant")
result = await agent.run_async(
    "Hello",
    handlers=[MyHandler()]  # ← Correct parameter
)

# Option 2: Pass to marvin.run_async()
result = await marvin.run_async(
    "Hello",
    handlers=[MyHandler()]
)

# Option 3: Pass to Orchestrator
orchestrator = Orchestrator(
    tasks=[task],
    handlers=[MyHandler()]
)
```

---

## 4. Complete Examples

### Example 1: Secure API with Context (Using pydantic_ai.Agent)
```python
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from dataclasses import dataclass

@dataclass
class SecurityContext:
    """Security context - never exposed to LLM."""
    user_id: str
    session_id: str
    api_key: str
    permissions: set[str]

class DataRequest(BaseModel):
    """User request structure."""
    query: str
    filters: dict[str, str] = {}

async def secure_database_query(
    ctx: RunContext[SecurityContext],
    request: DataRequest
) -> str:
    """Tool with security context injection."""
    # Access security context - NOT visible to LLM
    if "db_read" not in ctx.deps.permissions:
        raise PermissionError(f"User {ctx.deps.user_id} lacks db_read permission")

    # Log with session context
    print(f"Session {ctx.deps.session_id}: Querying with {request.query}")

    # Use API key from context
    return await make_api_call(ctx.deps.api_key, request.query)

# Create agent with dependency injection
agent = Agent[SecurityContext, str](
    model="openai:gpt-4o",
    tools=[secure_database_query],
    deps_type=SecurityContext,
)

# Run with security context
context = SecurityContext(
    user_id="user_123",
    session_id="sess_456",
    api_key="sk-...",
    permissions={"db_read", "db_write"}
)

result = await agent.run(
    user_prompt="Find all users created in the last week",
    deps=context  # Injected into tools, never sent to LLM
)
```

### Example 2: Agent with PostgreSQL Memory
```python
import marvin
from marvin.memory import Memory
from marvin.memory.providers.postgres import PostgresMemory

# Initialize PostgreSQL memory
postgres = PostgresMemory(
    database_url="postgresql+asyncpg://user:pass@localhost/marvin_db",
    table_name="memory_{key}",
    embedding_dimension=1536,
    pool_size=10,
)

# Create memory modules
user_facts = Memory(
    key="user_facts",
    instructions="Store important facts about users",
    provider=postgres,
    auto_use=True,  # Auto-search before each turn
)

conversation_history = Memory(
    key="conversation_history",
    instructions="Store past conversation summaries",
    provider=postgres,
)

# Create agent
agent = marvin.Agent(
    name="Memory Agent",
    memories=[user_facts, conversation_history],
    tools=[],  # Memory tools added automatically
    prompt="You have access to user facts and conversation history."
)

# Use agent - memory tools available automatically
result = await agent.run_async(
    "What do you remember about John?"
)

# Memory tools the agent can use:
# - add_memory__user_facts(content: str)
# - delete_memory__user_facts(memory_id: str)
# - search_memories__user_facts(query: str, n: int = 20)
# - add_memory__conversation_history(content: str)
# - delete_memory__conversation_history(memory_id: str)
# - search_memories__conversation_history(query: str, n: int = 20)
```

### Example 3: Custom Telemetry Handler
```python
import marvin
from marvin.handlers import AsyncHandler
from marvin.engine.events import (
    ToolCallEvent,
    ToolResultEvent,
    ActorEndTurnEvent,
)
from datetime import datetime

class TelemetryHandler(AsyncHandler):
    """Track tool usage and timing metrics."""

    def __init__(self):
        super().__init__()
        self.metrics = {
            "tool_calls": [],
            "start_time": None,
            "end_time": None,
        }

    async def on_actor_start_turn(self, event):
        self.metrics["start_time"] = datetime.now()

    async def on_tool_call(self, event: ToolCallEvent):
        self.metrics["tool_calls"].append({
            "tool": event.message.tool_name,
            "timestamp": event.timestamp,
            "args": event.args_dict(),
        })

    async def on_actor_end_turn(self, event: ActorEndTurnEvent):
        self.metrics["end_time"] = datetime.now()
        duration = (self.metrics["end_time"] - self.metrics["start_time"]).total_seconds()
        print(f"Turn completed in {duration:.2f}s")
        print(f"Tools called: {len(self.metrics['tool_calls'])}")

# Use handler
telemetry = TelemetryHandler()
result = await marvin.run_async(
    "Analyze this data",
    handlers=[telemetry]
)

# Access metrics after run
print(telemetry.metrics)
```

### Example 4: Database-Based Token Tracking
```python
import marvin
from marvin.database import get_async_session, DBLLMCall
from sqlalchemy import select, func

async def track_token_usage():
    """Complete example with token tracking."""

    # Create thread for tracking
    thread = marvin.Thread()

    # Create agent
    agent = marvin.Agent(name="Assistant")

    # Run multiple times
    result1 = await agent.run_async("Hello", thread=thread)
    result2 = await agent.run_async("Tell me a joke", thread=thread)
    result3 = await agent.run_async("Summarize our conversation", thread=thread)

    # Query usage from database
    async with get_async_session() as session:
        result = await session.execute(
            select(DBLLMCall)
            .where(DBLLMCall.thread_id == thread.id)
            .order_by(DBLLMCall.timestamp)
        )
        llm_calls = result.scalars().all()

        print(f"\n=== Token Usage for Thread {thread.id} ===")
        total_tokens = 0

        for i, call in enumerate(llm_calls, 1):
            request_tokens = call.usage.request_tokens or 0
            response_tokens = call.usage.response_tokens or 0
            call_total = request_tokens + response_tokens
            total_tokens += call_total

            print(f"\nCall {i} ({call.timestamp}):")
            print(f"  Request tokens:  {request_tokens}")
            print(f"  Response tokens: {response_tokens}")
            print(f"  Total:           {call_total}")

        print(f"\n=== Summary ===")
        print(f"Total LLM calls: {len(llm_calls)}")
        print(f"Total tokens:    {total_tokens}")

        # Calculate cost (example rates)
        cost = (
            sum(c.usage.request_tokens or 0 for c in llm_calls) * 0.0001 +
            sum(c.usage.response_tokens or 0 for c in llm_calls) * 0.0003
        )
        print(f"Estimated cost:  ${cost:.4f}")

# Run tracking
await track_token_usage()
```

---

## Summary of Corrections

| Assumption | Reality | Correction Needed |
|-----------|---------|-------------------|
| `marvin.Agent` has `deps_type` | ❌ Only `pydantic_ai.Agent` has it | Use `pydantic_ai.Agent` directly for context injection |
| `PostgresProvider` class name | ❌ It's `PostgresMemory` | Import `PostgresMemory` instead |
| `connection_string` parameter | ❌ It's `database_url` | Use `database_url="postgresql+asyncpg://..."` |
| `marvin_memory` table name | ❌ It's `memory_{key}` | Table names are dynamic per memory key |
| `LLMCallResponse` event exists | ❌ No such event | Use `DBLLMCall` database queries instead |
| `usage_metadata` in events | ❌ Not in events | Access `result.usage()` or query database |
| Handler receives all events | ✅ Correct | Use `on_event()` or specific handlers |
| `handlers=` parameter exists | ✅ Correct | Pass to `run_async()` or `Orchestrator` |

---

## Recommendations

### For Security-Sensitive Applications
1. **Use `pydantic_ai.Agent` directly** if you need dependency injection
2. **Never put secrets in tool parameters** - use `RunContext[T]` instead
3. **Validate permissions in tool implementations** using the injected context

### For Memory-Based Applications
1. **Use `PostgresMemory`** for production deployments
2. **Configure connection pooling** appropriately for your load
3. **Use `auto_use=True`** for memories that should be consulted every turn
4. **Sanitize memory keys** - only alphanumeric and underscores allowed

### For Observability/Telemetry
1. **Query `DBLLMCall` table** for token usage analytics
2. **Create custom handlers** for real-time event tracking
3. **Use `ActorEndTurnEvent`** to measure turn duration
4. **Store metrics externally** if you need long-term analytics

---

## Additional Resources

- **Marvin Docs**: https://github.com/PrefectHQ/marvin
- **Pydantic AI Docs**: https://ai.pydantic.dev/
- **Example Code**: `examples/slackbot/` for real-world patterns
- **Memory Examples**: `docs/patterns/memory.mdx`
- **Handler Examples**: `examples/custom_handler.py`

---

**Document Version**: 1.0
**Last Updated**: 2025-11-13
