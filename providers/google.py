"""Google Gemini provider implementation."""

import json
from typing import Any, AsyncIterator

import structlog

from fmuscoder.providers.base import (
    BaseProvider,
    LLMResponse,
    LLMStreamChunk,
    Message,
    ToolCall,
)

logger = structlog.get_logger()


class GoogleProvider(BaseProvider):
    """Google Gemini API provider."""

    DEFAULT_MODEL = "gemini-2.5-flash"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(api_key, base_url)
        self._client = None

    def _get_client(self) -> Any:
        """Get or create Google Generative AI client."""
        if self._client is None:
            try:
                import google.generativeai as genai
            except ImportError:
                raise ImportError(
                    "Google Generative AI package not installed. "
                    "Install with: pip install fmuscoder[google]"
                )

            if self.api_key:
                genai.configure(api_key=self.api_key)
            else:
                raise ValueError("API key required for Google provider")

            self._client = genai

        return self._client

    def _convert_messages(self, messages: list[Message]) -> tuple[str | None, list[dict]]:
        """Convert internal messages to Google format.

        Returns:
            Tuple of (system_prompt, contents)
        """
        system_prompt = None
        contents = []

        for msg in messages:
            if msg.role == "system":
                system_prompt = msg.content if isinstance(msg.content, str) else None
            elif msg.role == "user":
                # Handle both string and list (multimodal) content
                if isinstance(msg.content, list):
                    # Multimodal content with images
                    parts = []
                    for item in msg.content:
                        if isinstance(item, dict):
                            if item.get("type") == "text":
                                # Text block
                                parts.append({"text": item.get("text", "")})
                            elif item.get("type") == "image":
                                # Image block for Google (from images.py to_message_content)
                                parts.append(
                                    {
                                        "inline_data": {
                                            "mime_type": item.get("mime_type", "image/png"),
                                            "data": item.get("data", ""),
                                        }
                                    }
                                )
                            elif "image" in item:
                                # Direct image format
                                parts.append({"inline_data": item["image"]})
                    contents.append({"role": "user", "parts": parts if parts else [{"text": ""}]})
                else:
                    # String content
                    contents.append(
                        {
                            "role": "user",
                            "parts": [{"text": msg.content or ""}],
                        }
                    )
            elif msg.role == "assistant":
                parts = [{"text": msg.content or ""}]
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        parts.append(
                            {
                                "function_call": {
                                    "name": tc["name"],
                                    "args": tc["arguments"],
                                }
                            }
                        )
                contents.append(
                    {
                        "role": "model",
                        "parts": parts,
                    }
                )
            elif msg.role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "function_response": {
                                    "name": msg.name or "",
                                    "response": {"result": msg.content or ""},
                                }
                            }
                        ],
                    }
                )

        return system_prompt, contents

    def _convert_tools(self, tools: list[dict] | None) -> list[dict] | None:
        """Convert tool schemas to Google format.

        Gemini has restrictions on JSON Schema:
        - No 'anyOf', 'allOf', 'oneOf'
        - 'type' is required
        - Limited support for complex schemas
        """
        if not tools:
            return None

        def sanitize_schema(schema: dict) -> dict:
            """Sanitize schema for Gemini compatibility."""
            if not isinstance(schema, dict):
                return schema

            result = {}

            # Copy allowed fields
            for key in ["type", "description", "enum", "items", "properties", "required"]:
                if key in schema:
                    result[key] = schema[key]

            # Handle anyOf by using the first option
            if "anyOf" in schema and isinstance(schema["anyOf"], list):
                # Use the first non-null option
                for option in schema["anyOf"]:
                    if isinstance(option, dict) and option.get("type") != "null":
                        result.update(sanitize_schema(option))
                        break

            # Recursively sanitize nested schemas
            if "properties" in result and isinstance(result["properties"], dict):
                result["properties"] = {
                    k: sanitize_schema(v) for k, v in result["properties"].items()
                }

            if "items" in result and isinstance(result["items"], dict):
                result["items"] = sanitize_schema(result["items"])

            # Ensure 'type' is present
            if "type" not in result and "properties" in result:
                result["type"] = "object"

            return result

        return [
            {
                "function_declarations": [
                    {
                        "name": tool["function"]["name"],
                        "description": tool["function"]["description"],
                        "parameters": sanitize_schema(tool["function"]["parameters"]),
                    }
                ]
            }
            for tool in tools
        ]

    async def complete(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Get completion from Google Gemini."""
        client = self._get_client()

        system_prompt, contents = self._convert_messages(messages)
        google_tools = self._convert_tools(tools)

        # Create model
        model_obj = client.GenerativeModel(
            model_name=model,
            system_instruction=system_prompt,
        )

        # Configure generation
        generation_config = {
            "temperature": temperature,
        }
        if max_tokens:
            generation_config["max_output_tokens"] = max_tokens

        try:
            response = model_obj.generate_content(
                contents,
                generation_config=generation_config,
                tools=google_tools,
            )

            content = None
            tool_calls = []

            if response.parts:
                for part in response.parts:
                    if hasattr(part, "text") and part.text:
                        content = part.text
                    elif hasattr(part, "function_call"):
                        fc = part.function_call
                        tool_calls.append(
                            ToolCall(
                                id=f"{fc.name}_{hash(str(fc.args))}",
                                name=fc.name,
                                arguments=dict(fc.args) if fc.args else {},
                            )
                        )

            usage = {}
            if hasattr(response, "usage_metadata"):
                usage = {
                    "prompt_tokens": response.usage_metadata.prompt_token_count,
                    "completion_tokens": response.usage_metadata.candidates_token_count,
                    "total_tokens": response.usage_metadata.total_token_count,
                }

            return LLMResponse(
                content=content,
                tool_calls=tool_calls,
                usage=usage,
                finish_reason="stop" if response.candidates else None,
            )

        except Exception as e:
            logger.error(f"Google API error: {e}")
            raise

    async def stream(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream completion from Google Gemini."""
        client = self._get_client()

        system_prompt, contents = self._convert_messages(messages)
        google_tools = self._convert_tools(tools)

        # Create model
        model_obj = client.GenerativeModel(
            model_name=model,
            system_instruction=system_prompt,
        )

        # Configure generation
        generation_config = {
            "temperature": temperature,
        }
        if max_tokens:
            generation_config["max_output_tokens"] = max_tokens

        try:
            response = model_obj.generate_content(
                contents,
                generation_config=generation_config,
                tools=google_tools,
                stream=True,
            )

            tool_calls_buffer: dict[str, dict] = {}

            for chunk in response:
                if chunk.parts:
                    for part in chunk.parts:
                        if hasattr(part, "text") and part.text:
                            yield LLMStreamChunk(content=part.text)
                        elif hasattr(part, "function_call"):
                            fc = part.function_call
                            call_id = f"{fc.name}_{hash(str(fc.args))}"
                            if call_id not in tool_calls_buffer:
                                tool_calls_buffer[call_id] = {
                                    "id": call_id,
                                    "name": fc.name,
                                    "arguments": dict(fc.args) if fc.args else {},
                                }

            # Yield any tool calls at the end
            if tool_calls_buffer:
                yield LLMStreamChunk(
                    tool_calls=[
                        ToolCall(
                            id=tc["id"],
                            name=tc["name"],
                            arguments=tc["arguments"],
                        )
                        for tc in tool_calls_buffer.values()
                    ]
                )

            yield LLMStreamChunk(is_finished=True)

        except Exception as e:
            logger.error(f"Google streaming error: {e}")
            raise

    def count_tokens(self, messages: list[Message], model: str) -> int:
        """Rough token count for Google."""
        total = 0
        for msg in messages:
            if msg.content:
                # Google uses ~4 chars per token on average
                total += len(msg.content) // 4
        return total

    def get_default_model(self) -> str:
        """Get default model."""
        return self.DEFAULT_MODEL

    def supports_tools(self) -> bool:
        """Check if tools are supported."""
        return True

    def supports_streaming(self) -> bool:
        """Check if streaming is supported."""
        return True
