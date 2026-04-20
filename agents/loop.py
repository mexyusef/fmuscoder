"""Agent execution loop - the heart of FmusCoder.

The agent loop handles:
1. Processing user messages
2. Calling LLM with tools
3. Executing tool calls
4. Managing conversation context
5. Streaming responses
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import AsyncIterator, Callable

import structlog

from fmuscoder.agents.base import Agent, AgentContext, AgentResponse
from fmuscoder.config.loader import get_config
from fmuscoder.providers.base import LLMStreamChunk, Message
from fmuscoder.providers.registry import get_provider
from fmuscoder.tools.base import ToolContext
from fmuscoder.tools.registry import get_registry
from fmuscoder.session.compaction import compact_session, SessionCompactor
from fmuscoder.core.truncation import truncate_output
from fmuscoder.session.store import SessionStore

logger = structlog.get_logger()

SUMMARY_UPDATE_INTERVAL = 6
SUMMARY_MIN_MESSAGES = 4
TITLE_MIN_MESSAGES = 2


@dataclass
class LoopContext:
    """Context for the agent loop."""

    session_id: str
    working_dir: str
    agent: Agent
    message_callback: Callable[[str], None] | None = None
    tool_callback: Callable[[str, dict, str], None] | None = None
    interactive: bool = False


class AgentLoop:
    """Main agent execution loop.

    This class handles the conversation between the user and the LLM,
    including tool execution and context management.
    """

    def __init__(self, ctx: LoopContext) -> None:
        """Initialize the agent loop.

        Args:
            ctx: Loop context containing session, agent, and callbacks
        """
        self.ctx = ctx
        self.config = get_config()
        self.provider = get_provider(ctx.agent.config.provider)
        self.tool_registry = get_registry()
        self.messages: list[Message] = []
        self.iteration = 0
        self.compactor = SessionCompactor()
        self.session_store = SessionStore()
        self.session_metadata: dict[str, object] = {}
        loaded = self.session_store.load_session(ctx.session_id)
        if loaded and isinstance(loaded.get("metadata"), dict):
            self.session_metadata = loaded.get("metadata") or {}

        # Load previous messages if session exists
        loaded_messages = self.session_store.load_messages(ctx.session_id)
        if loaded_messages:
            self.messages = loaded_messages
            if (
                self.messages
                and self.messages[0].role != "system"
                and ctx.agent.config.system_prompt
            ):
                self.messages.insert(
                    0,
                    Message(role="system", content=ctx.agent.config.system_prompt),
                )
        else:
            # Add system message
            if ctx.agent.config.system_prompt:
                self.messages.append(
                    Message(
                        role="system",
                        content=ctx.agent.config.system_prompt,
                    )
                )

    async def run(
        self,
        user_message: str,
    ) -> AgentResponse:
        """Run one turn of the conversation.

        This will:
        1. Add the user message
        2. Call the LLM
        3. Execute any tool calls
        4. Continue until the LLM responds without tool calls

        Args:
            user_message: The user's message

        Returns:
            AgentResponse containing the final response
        """
        # Add user message
        self.messages.append(Message(role="user", content=user_message))

        max_iterations = self.ctx.agent.config.max_iterations

        while self.iteration < max_iterations:
            self.iteration += 1
            logger.debug(f"Agent iteration {self.iteration}")

            await self._maybe_compact()

            # Get tool schemas
            tools = self._get_tools()

            response = await self._complete_with_rotation(tools)

            # Add assistant message
            assistant_message = Message(
                role="assistant",
                content=response.content,
                tool_calls=[
                    {
                        "id": tc.id,
                        "name": tc.name,
                        "arguments": tc.arguments,
                    }
                    for tc in response.tool_calls
                ]
                if response.tool_calls
                else None,
            )
            self.messages.append(assistant_message)

            # Check if we need to execute tools
            if not response.tool_calls:
                # No tool calls, we're done
                await self._finalize_response()
                return AgentResponse(
                    content=response.content or "",
                    usage=response.usage,
                    finish_reason=response.finish_reason,
                )

            # Execute tool calls
            for tool_call in response.tool_calls:
                result = await self._execute_tool(tool_call)

                # Log tool result for debugging
                if not result.success:
                    logger.warning(f"Tool {tool_call.name} failed: {result.output[:200]}")

                # Add tool result to messages
                tool_message = Message(
                    role="tool",
                    content=result.output,
                    tool_call_id=tool_call.id,
                    name=tool_call.name,
                )
                self.messages.append(tool_message)

        # Max iterations reached
        logger.warning(f"Max iterations ({max_iterations}) reached")
        await self._finalize_response()
        return AgentResponse(
            content="I've reached the maximum number of iterations. Please try a more specific request.",
            finish_reason="max_iterations",
        )

    async def stream(
        self,
        user_message: str | list[dict],
    ) -> AsyncIterator[str]:
        """Stream the conversation response.

        This yields content chunks as they arrive from the LLM.
        Tool calls are executed and their results are included.

        Args:
            user_message: The user's message (str or list for multimodal)

        Yields:
            Content chunks as strings
        """
        # Add user message
        self.messages.append(Message(role="user", content=user_message))

        max_iterations = self.ctx.agent.config.max_iterations
        accumulated_content = ""

        while self.iteration < max_iterations:
            self.iteration += 1

            await self._maybe_compact()

            # Get tool schemas
            tools = self._get_tools()

            # Stream from LLM with error handling
            tool_calls_buffer: dict[str, dict] = {}
            current_tool_call: dict | None = None

            async for chunk in self._stream_with_rotation(tools):
                if chunk.content:
                    accumulated_content += chunk.content
                    yield chunk.content

                if chunk.tool_calls:
                    for tc in chunk.tool_calls:
                        if tc.id not in tool_calls_buffer:
                            tool_calls_buffer[tc.id] = {
                                "id": tc.id,
                                "name": tc.name,
                                "arguments": tc.arguments,
                            }
                        else:
                            # Merge arguments
                            tool_calls_buffer[tc.id]["arguments"].update(tc.arguments)

                if chunk.is_finished:
                    break

            # Add assistant message
            assistant_message = Message(
                role="assistant",
                content=accumulated_content if accumulated_content else None,
                tool_calls=[
                    {
                        "id": tc["id"],
                        "name": tc["name"],
                        "arguments": tc["arguments"],
                    }
                    for tc in tool_calls_buffer.values()
                ]
                if tool_calls_buffer
                else None,
            )
            self.messages.append(assistant_message)

            # Check if we need to execute tools
            if not tool_calls_buffer:
                # No tool calls, we're done
                await self._finalize_response()
                return

            # Execute tool calls
            for tool_data in tool_calls_buffer.values():
                from dataclasses import dataclass

                @dataclass
                class FakeToolCall:
                    id: str
                    name: str
                    arguments: dict

                tool_call = FakeToolCall(**tool_data)
                result = await self._execute_tool(tool_call)

                # Add tool result to messages
                tool_message = Message(
                    role="tool",
                    content=result.output,
                    tool_call_id=tool_call.id,
                    name=tool_call.name,
                )
                self.messages.append(tool_message)

                # Yield tool execution info
                if result.success:
                    yield f"\n[Executed tool: {tool_call.name}]\n"
                else:
                    yield f"\n[Tool error: {tool_call.name}]\n{result.output}\n"

            # Reset for next iteration
            accumulated_content = ""

        # Max iterations reached
        await self._finalize_response()
        yield "\n[Max iterations reached]"

    async def _complete_with_rotation(self, tools: list[dict]) -> AgentResponse | object:
        provider_name = self.ctx.agent.config.provider or self.config.provider
        model = self.ctx.agent.config.model

        from fmuscoder.core.key_rotation import get_key_candidates, mark_key_error_for, mark_key_used

        candidates = get_key_candidates(provider_name)
        if not candidates:
            self.provider = get_provider(provider_name, refresh=True)
            return await self.provider.complete(
                messages=self.messages,
                model=model or self.provider.get_default_model(),
                tools=tools if tools else None,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
            )

        attempted: list[str] = []
        last_error: Exception | None = None
        for candidate in candidates:
            attempted.append(candidate.name)
            mark_key_used(provider_name, candidate.name)
            self.provider = get_provider(
                provider_name,
                refresh=True,
                api_key=candidate.key,
                key_name=candidate.name,
            )
            try:
                return await self.provider.complete(
                    messages=self.messages,
                    model=model or self.provider.get_default_model(),
                    tools=tools if tools else None,
                    temperature=self.config.temperature,
                    max_tokens=self.config.max_tokens,
                )
            except Exception as exc:
                last_error = exc
                if self._should_mark_key_error(exc):
                    mark_key_error_for(provider_name, candidate.name, str(exc))
                if not self._should_try_next_key(exc):
                    raise

        if last_error is None:
            raise RuntimeError(f"No valid {provider_name} keys available")
        raise RuntimeError(
            f'All {provider_name} keys failed. Tried keys: {", ".join(attempted)}. '
            f'Last error on key "{attempted[-1]}": {last_error}'
        )

    async def _stream_with_rotation(self, tools: list[dict]) -> AsyncIterator[LLMStreamChunk]:
        provider_name = self.ctx.agent.config.provider or self.config.provider
        model = self.ctx.agent.config.model

        from fmuscoder.core.key_rotation import get_key_candidates, mark_key_error_for, mark_key_used

        candidates = get_key_candidates(provider_name)
        if not candidates:
            self.provider = get_provider(provider_name, refresh=True)
            async for chunk in self.provider.stream(
                messages=self.messages,
                model=model or self.provider.get_default_model(),
                tools=tools if tools else None,
                temperature=self.config.temperature,
                max_tokens=self.config.max_tokens,
            ):
                yield chunk
            return

        attempted: list[str] = []
        last_error: Exception | None = None
        for candidate in candidates:
            attempted.append(candidate.name)
            mark_key_used(provider_name, candidate.name)
            self.provider = get_provider(
                provider_name,
                refresh=True,
                api_key=candidate.key,
                key_name=candidate.name,
            )
            yielded_output = False
            try:
                async for chunk in self.provider.stream(
                    messages=self.messages,
                    model=model or self.provider.get_default_model(),
                    tools=tools if tools else None,
                    temperature=self.config.temperature,
                    max_tokens=self.config.max_tokens,
                ):
                    if chunk.content or chunk.tool_calls:
                        yielded_output = True
                    yield chunk
                return
            except Exception as exc:
                last_error = exc
                if self._should_mark_key_error(exc):
                    mark_key_error_for(provider_name, candidate.name, str(exc))
                if yielded_output or not self._should_try_next_key(exc):
                    raise

        if last_error is None:
            raise RuntimeError(f"No valid {provider_name} keys available")
        raise RuntimeError(
            f'All {provider_name} keys failed. Tried keys: {", ".join(attempted)}. '
            f'Last error on key "{attempted[-1]}": {last_error}'
        )

    def _should_try_next_key(self, error: Exception) -> bool:
        message = str(error).lower()
        return (
            "organization_restricted" in message
            or "invalid_api_key" in message
            or "incorrect api key" in message
            or "authentication" in message
            or "unauthorized" in message
            or "permission denied" in message
            or "rate_limit_exceeded" in message
            or "insufficient_quota" in message
            or "billing" in message
            or "forbidden" in message
            or "429" in message
            or "401" in message
            or "403" in message
        )

    def _should_mark_key_error(self, error: Exception) -> bool:
        message = str(error).lower()
        return (
            "organization_restricted" in message
            or "invalid_api_key" in message
            or "incorrect api key" in message
            or "authentication" in message
            or "unauthorized" in message
            or "permission denied" in message
            or "forbidden" in message
            or "401" in message
            or "403" in message
        )

    async def _execute_tool(self, tool_call) -> "ToolResult":
        """Execute a single tool call.

        Args:
            tool_call: Tool call from LLM

        Returns:
            ToolResult
        """
        last_user_message = None
        for msg in reversed(self.messages):
            if msg.role == "user":
                if isinstance(msg.content, str):
                    last_user_message = msg.content
                break

        tool_ctx = ToolContext(
            session_id=self.ctx.session_id,
            working_dir=self.ctx.working_dir,
            agent_name=self.ctx.agent.config.name,
            metadata={
                "last_user_message": last_user_message,
                "interactive": True,
            },
        )

        logger.debug(
            f"Executing tool: {tool_call.name}",
            arguments=tool_call.arguments,
        )

        result = await self.tool_registry.execute(
            tool_id=tool_call.name,
            params=tool_call.arguments,
            ctx=tool_ctx,
        )

        if result.success and isinstance(result.output, str):
            truncated = truncate_output(
                content=result.output,
                tool_id=tool_call.name,
                session_id=self.ctx.session_id,
            )
            result.output = truncated["content"]

        # Call the tool callback if provided
        if self.ctx.tool_callback:
            self.ctx.tool_callback(
                tool_call.name,
                tool_call.arguments,
                result.output,
            )

        return result

    async def _maybe_compact(self) -> None:
        """Compact messages when context grows too large."""
        model = self.ctx.agent.config.model or self.provider.get_default_model()
        provider_name = self.ctx.agent.config.provider or self.config.provider

        system_msgs = [m for m in self.messages if m.role == "system"]
        non_system = [m for m in self.messages if m.role != "system"]
        if not non_system:
            return

        should_compact, _, _ = self.compactor.should_compact(
            non_system, model, provider_name
        )
        if not should_compact:
            return

        min_messages_to_keep = 8
        if len(non_system) <= min_messages_to_keep:
            return

        old_messages = non_system[:-min_messages_to_keep]
        recent_messages = non_system[-min_messages_to_keep:]
        if len(old_messages) < 2:
            return

        original_count = len(non_system)
        summary = await self._generate_compaction_summary(old_messages, model)
        if summary:
            summary_msg = Message(
                role="system",
                content=f"[Previous conversation summary]:\n{summary}",
            )
            self.messages = system_msgs + [summary_msg] + recent_messages
            post_count = len([m for m in self.messages if m.role != "system"])
            self._apply_summary_metadata(summary, post_count)
            return

        result = compact_session(non_system, model, provider_name)
        if result.was_compacted:
            self.messages = system_msgs + non_system
            if result.summary:
                post_count = len([m for m in self.messages if m.role != "system"])
                self._apply_summary_metadata(result.summary, post_count)

    def _get_tools(self) -> list[dict] | None:
        """Return tool schemas, filtering for interactive sessions and providers."""
        tools = self.tool_registry.get_all_schemas()

        if not tools:
            return None

        # Disable ask/question tools in interactive TUI sessions.
        if self.ctx.interactive:
            tools = [
                tool
                for tool in tools
                if tool.get("function", {}).get("name") not in {"ask", "question"}
            ]

        # Groq tool calling is unstable; disable by default unless explicitly enabled.
        provider = (self.ctx.agent.config.provider or self.config.provider).lower()
        if provider == "groq" and os.environ.get("FMSCODER_GROQ_ENABLE_TOOLS") != "1":
            return None

        return tools

    def get_messages(self) -> list[Message]:
        """Get the conversation history."""
        return self.messages.copy()

    def clear_history(self, keep_system: bool = True) -> None:
        """Clear conversation history.

        Args:
            keep_system: Whether to keep the system message
        """
        if keep_system and self.messages and self.messages[0].role == "system":
            system_msg = self.messages[0]
            self.messages = [system_msg]
        else:
            self.messages = []
        self.iteration = 0

    def _message_to_text(self, message: Message) -> str:
        """Stringify a message for summary/title prompts."""
        content = message.content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    if item.get("type") == "text" and item.get("text"):
                        parts.append(str(item["text"]))
                    else:
                        parts.append("[multimodal]")
            content_text = " ".join(parts)
        else:
            content_text = str(content or "")

        if len(content_text) > 1200:
            content_text = content_text[:1200] + "…"

        role = message.role
        if role == "tool":
            role = f"tool:{message.name or 'tool'}"
        return f"{role}: {content_text}"

    def _serialize_messages(self, messages: list[Message], max_chars: int) -> str:
        """Serialize messages into a compact transcript."""
        lines: list[str] = []
        used = 0
        for msg in messages:
            if msg.role == "system":
                continue
            line = self._message_to_text(msg)
            if used + len(line) + 1 > max_chars:
                lines.append("[...truncated...]")
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines)

    async def _generate_compaction_summary(
        self, messages: list[Message], model: str
    ) -> str | None:
        transcript = self._serialize_messages(messages, 20000)
        if not transcript:
            return None
        system_prompt = (
            "You are summarizing a coding conversation for continuity. "
            "Return a concise bullet list covering goals, decisions, files/commands, "
            "tool outcomes, and remaining tasks/questions. No code fences."
        )
        user_prompt = f"Conversation:\n{transcript}\n\nSummarize."
        try:
            response = await self.provider.complete(
                messages=[
                    Message(role="system", content=system_prompt),
                    Message(role="user", content=user_prompt),
                ],
                model=model,
                tools=None,
                temperature=0.2,
                max_tokens=512,
            )
            return (response.content or "").strip() or None
        except Exception:
            return None

    async def _generate_summary(
        self,
        existing_summary: str | None,
        messages: list[Message],
        model: str,
    ) -> str | None:
        transcript = self._serialize_messages(messages, 20000)
        if not transcript:
            return None
        system_prompt = (
            "You are summarizing a coding conversation for continuity. "
            "Return a concise bullet list covering goals, decisions, files/commands, "
            "tool outcomes, and remaining tasks/questions. No code fences."
        )
        if existing_summary:
            user_prompt = (
                f"Existing summary:\n{existing_summary}\n\nNew messages:\n{transcript}\n\n"
                "Update the summary."
            )
        else:
            user_prompt = f"Conversation:\n{transcript}\n\nSummarize."
        try:
            response = await self.provider.complete(
                messages=[
                    Message(role="system", content=system_prompt),
                    Message(role="user", content=user_prompt),
                ],
                model=model,
                tools=None,
                temperature=0.2,
                max_tokens=512,
            )
            return (response.content or "").strip() or None
        except Exception:
            return None

    async def _generate_title(self, messages: list[Message], model: str) -> str | None:
        transcript = self._serialize_messages(messages[-6:], 4000)
        if not transcript:
            return None
        system_prompt = (
            "Generate a short descriptive title (3-8 words) for this conversation. "
            "Output only the title."
        )
        user_prompt = f"Conversation:\n{transcript}\n\nTitle:"
        try:
            response = await self.provider.complete(
                messages=[
                    Message(role="system", content=system_prompt),
                    Message(role="user", content=user_prompt),
                ],
                model=model,
                tools=None,
                temperature=0.2,
                max_tokens=32,
            )
            return (response.content or "").strip() or None
        except Exception:
            return None

    def _apply_summary_metadata(self, summary: str, message_count: int) -> None:
        meta = self.session_metadata if isinstance(self.session_metadata, dict) else {}
        now = datetime.now().isoformat()
        meta["summary"] = summary
        meta["summary_updated_at"] = now
        meta["summary_message_count"] = message_count
        self.session_metadata = meta

    async def _update_session_metadata(self) -> None:
        meta = self.session_metadata if isinstance(self.session_metadata, dict) else {}
        non_system = [m for m in self.messages if m.role != "system"]
        message_count = len(non_system)
        meta["message_count"] = message_count

        model = self.ctx.agent.config.model or self.provider.get_default_model()

        title_needed = (not meta.get("title")) and message_count >= TITLE_MIN_MESSAGES
        if title_needed:
            title = await self._generate_title(non_system, model)
            if title:
                meta["title"] = title
                meta["title_updated_at"] = datetime.now().isoformat()

        summary_count = int(meta.get("summary_message_count") or 0)
        if summary_count > message_count:
            summary_count = message_count

        summary_needed = (
            (not meta.get("summary") and message_count >= SUMMARY_MIN_MESSAGES)
            or (message_count - summary_count >= SUMMARY_UPDATE_INTERVAL)
        )
        if summary_needed:
            summary = await self._generate_summary(
                meta.get("summary"), non_system[summary_count:], model
            )
            if summary:
                meta["summary"] = summary
                meta["summary_updated_at"] = datetime.now().isoformat()
                meta["summary_message_count"] = message_count

        self.session_metadata = meta

    async def _finalize_response(self) -> None:
        """Persist session state and update metadata after a turn."""
        try:
            await self._update_session_metadata()
        except Exception:
            pass
        self.session_store.save_session(
            session_id=self.ctx.session_id,
            messages=self.messages,
            metadata=self.session_metadata,
        )
