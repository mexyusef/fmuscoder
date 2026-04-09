"""Bash command execution tool."""

import asyncio
import os
import shlex
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class BashParameters(ToolParameters):
    """Parameters for the bash tool."""

    command: str = Field(..., description="Command to execute")
    timeout: int | None = Field(None, description="Timeout in seconds (default: 60)")
    cwd: str | None = Field(None, description="Working directory for the command")


class BashTool(Tool):
    """Tool for executing bash commands."""

    tool_id = "bash"
    description = "Execute a bash shell command. Be careful with destructive commands."
    parameters = BashParameters

    # Dangerous patterns to check
    DANGEROUS_PATTERNS = [
        "rm -rf /",
        "rm -rf /*",
        "> /dev/sda",
        "dd if=/dev/zero of=/dev/sda",
        ":(){ :|:& };:",  # Fork bomb
        "chmod -R 777 /",
    ]

    async def execute(self, params: BashParameters, ctx: ToolContext) -> ToolResult:
        """Execute a bash command."""
        try:
            # Check for dangerous patterns
            cmd_lower = params.command.lower()
            for pattern in self.DANGEROUS_PATTERNS:
                if pattern in cmd_lower:
                    return ToolResult(
                        output=f"Error: Command contains dangerous pattern: {pattern}",
                        success=False,
                    )

            # Determine working directory
            cwd = params.cwd or ctx.working_dir
            cwd_path = Path(cwd).resolve()

            # Security check - allow working_dir and extra_allowed_dirs
            from fmuscoder.config.loader import get_config

            config = get_config()
            allowed_dirs = [Path(ctx.working_dir).resolve()]

            if hasattr(config.tools, "extra_allowed_dirs"):
                for extra_dir in config.tools.extra_allowed_dirs:
                    allowed_dirs.append(Path(extra_dir).expanduser().resolve())

            is_allowed = False
            for allowed_dir in allowed_dirs:
                try:
                    cwd_path.relative_to(allowed_dir)
                    is_allowed = True
                    break
                except ValueError:
                    continue

            if not is_allowed:
                return ToolResult(
                    output=f"Error: Working directory '{cwd}' is outside the allowed directories. Add it to [tools.extra_allowed_dirs] in config to allow access.",
                    success=False,
                )

            timeout = params.timeout or 60

            logger.debug(f"Executing command: {params.command}", cwd=cwd, timeout=timeout)

            # Run command
            process = await asyncio.create_subprocess_shell(
                params.command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(cwd_path),
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                return ToolResult(
                    output=f"Error: Command timed out after {timeout} seconds",
                    success=False,
                )

            # Decode output
            stdout_str = stdout.decode("utf-8", errors="replace")
            stderr_str = stderr.decode("utf-8", errors="replace")

            # Combine output
            output_parts = []
            if stdout_str:
                output_parts.append(stdout_str)
            if stderr_str:
                output_parts.append(f"[stderr]\n{stderr_str}")

            output = "\n".join(output_parts) if output_parts else "(no output)"

            # Truncate if too long
            max_len = 10000
            if len(output) > max_len:
                output = output[:max_len] + f"\n... ({len(output) - max_len} characters truncated)"

            success = process.returncode == 0

            return ToolResult(
                output=output,
                success=success,
                metadata={
                    "command": params.command,
                    "returncode": process.returncode,
                    "cwd": str(cwd_path),
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error executing command: {e}",
                success=False,
            )
