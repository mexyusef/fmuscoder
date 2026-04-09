"""Best-of-N pattern implementation for FmusCoder.

This module implements the best-of-N pattern:
- Spawn multiple agents/completions in parallel with different strategies
- Use a selector to pick the best output
- Improves quality via ensemble approach

Usage:
    from fmuscoder.best_of_n import BestOfN

    bon = BestOfN(provider="openai", model="gpt-4o")
    result = await bon.generate(
        prompt="Refactor this function",
        n=3,
        temperatures=[0.3, 0.7, 1.0],
    )
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable

import structlog

from fmuscoder.providers.base import Provider
from fmuscoder.providers.registry import get_provider

logger = structlog.get_logger()


@dataclass
class GenerationResult:
    """Result from a single generation attempt."""

    content: str
    temperature: float
    index: int
    token_count: int = 0
    score: float | None = None


@dataclass
class BestOfNResult:
    """Final result from Best-of-N generation."""

    best_content: str
    best_index: int
    all_results: list[GenerationResult]
    selection_reason: str


class BestOfN:
    """Best-of-N pattern for improved generation quality.

    Spawns multiple completions with different configurations and
    selects the best output using either:
    - A selector LLM (more accurate)
    - Heuristics (faster)

    Example:
        bon = BestOfN(provider="openai", model="gpt-4o")

        result = await bon.generate(
            prompt="Write a function to parse JSON",
            n=3,
            temperatures=[0.3, 0.7, 1.0],
        )

        print(f"Best result (from attempt {result.best_index}):")
        print(result.best_content)
    """

    def __init__(
        self,
        provider: str = "openai",
        model: str | None = None,
        selector_provider: str | None = None,
        selector_model: str | None = None,
    ):
        """Initialize BestOfN generator.

        Args:
            provider: Provider for main generations
            model: Model for main generations (uses default if None)
            selector_provider: Provider for selector (same as main if None)
            selector_model: Model for selector (same as main if None)
        """
        self.provider_name = provider
        self.model = model
        self.selector_provider = selector_provider or provider
        self.selector_model = selector_model

    async def generate(
        self,
        prompt: str,
        n: int = 3,
        temperatures: list[float] | None = None,
        system_prompt: str | None = None,
        use_selector: bool = True,
        selection_criteria: str | None = None,
    ) -> BestOfNResult:
        """Generate N completions and select the best.

        Args:
            prompt: The prompt to generate from
            n: Number of generations (default: 3)
            temperatures: List of temperatures for each generation
            system_prompt: Optional system prompt
            use_selector: Whether to use LLM selector (vs heuristics)
            selection_criteria: Criteria for selection (e.g., "most concise")

        Returns:
            BestOfNResult with best content and all attempts
        """
        if temperatures is None:
            # Default: spread from 0.3 to 1.0
            temperatures = [0.3 + (0.7 * i / (n - 1)) for i in range(n)]

        if len(temperatures) < n:
            # Extend with last temperature
            temperatures = temperatures + [temperatures[-1]] * (n - len(temperatures))

        logger.info(f"Best-of-N: Generating {n} completions", temperatures=temperatures[:n])

        # Generate all N completions in parallel
        generation_tasks = [
            self._generate_single(prompt, temperatures[i], i, system_prompt) for i in range(n)
        ]

        results = await asyncio.gather(*generation_tasks, return_exceptions=True)

        # Filter out errors
        successful_results: list[GenerationResult] = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning(f"Generation {i} failed: {result}")
            else:
                successful_results.append(result)

        if not successful_results:
            raise RuntimeError("All generations failed")

        # Select the best
        if use_selector and len(successful_results) > 1:
            best_result, reason = await self._select_with_llm(
                prompt, successful_results, selection_criteria
            )
        else:
            best_result, reason = self._select_with_heuristics(successful_results)

        logger.info(
            f"Best-of-N: Selected result {best_result.index}",
            reason=reason,
            attempts=len(successful_results),
        )

        return BestOfNResult(
            best_content=best_result.content,
            best_index=best_result.index,
            all_results=successful_results,
            selection_reason=reason,
        )

    async def _generate_single(
        self,
        prompt: str,
        temperature: float,
        index: int,
        system_prompt: str | None = None,
    ) -> GenerationResult:
        """Generate a single completion."""
        provider = get_provider(self.provider_name)

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await provider.generate(
            messages=messages,
            model=self.model,
            temperature=temperature,
        )

        return GenerationResult(
            content=response,
            temperature=temperature,
            index=index,
            token_count=len(response.split()),  # Approximate
        )

    async def _select_with_llm(
        self,
        original_prompt: str,
        results: list[GenerationResult],
        criteria: str | None = None,
    ) -> tuple[GenerationResult, str]:
        """Use an LLM to select the best result."""
        provider = get_provider(self.selector_provider)

        # Build selection prompt
        selection_prompt = self._build_selection_prompt(original_prompt, results, criteria)

        try:
            response = await provider.generate(
                messages=[{"role": "user", "content": selection_prompt}],
                model=self.selector_model,
                temperature=0.3,  # Low temperature for consistent selection
            )

            # Parse selection (expecting "A", "B", "C", etc. or a number)
            response_clean = response.strip().upper()

            # Try to extract letter (A, B, C) or number (1, 2, 3)
            selected_index = None

            # Check for letter format
            if len(response_clean) > 0 and response_clean[0] in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                selected_index = ord(response_clean[0]) - ord("A")

            # Check for number format
            if selected_index is None:
                for word in response_clean.split():
                    if word.isdigit():
                        selected_index = int(word) - 1  # 1-based to 0-based
                        break

            if selected_index is not None and 0 <= selected_index < len(results):
                return results[
                    selected_index
                ], f"LLM selected option {chr(65 + selected_index)}: {response[:100]}"

        except Exception as e:
            logger.warning(f"LLM selection failed: {e}, falling back to heuristics")

        # Fallback to heuristics
        return self._select_with_heuristics(results)

    def _select_with_heuristics(
        self,
        results: list[GenerationResult],
    ) -> tuple[GenerationResult, str]:
        """Select best result using heuristics (no LLM call)."""
        if len(results) == 1:
            return results[0], "Only one successful result"

        # Score each result
        def score_result(r: GenerationResult) -> float:
            score = 0.0
            content = r.content

            # Prefer moderate length (not too short, not too long)
            lines = content.count("\n") + 1
            if 5 <= lines <= 50:
                score += 1.0
            elif lines < 5:
                score -= 0.5  # Too short
            else:
                score -= 0.2 * (lines / 50)  # Penalty for very long

            # Prefer content with code blocks
            if "```" in content:
                score += 1.0

            # Prefer content with explanations
            if len(content) > 100:
                score += 0.5

            # Prefer balanced temperature results
            if 0.5 <= r.temperature <= 0.8:
                score += 0.3

            return score

        scored = [(r, score_result(r)) for r in results]
        scored.sort(key=lambda x: x[1], reverse=True)

        best = scored[0][0]
        reason = (
            f"Heuristic scoring: score={scored[0][1]:.2f}, "
            f"lines={best.content.count(chr(10))+1}, "
            f"has_code={'```' in best.content}"
        )

        return best, reason

    def _build_selection_prompt(
        self,
        original_prompt: str,
        results: list[GenerationResult],
        criteria: str | None,
    ) -> str:
        """Build the prompt for the selector LLM."""
        criteria_text = criteria or "best quality, correctness, and completeness"

        prompt_parts = [
            "You are a selector that picks the best output from multiple options.",
            "",
            f"Original request: {original_prompt}",
            "",
            f"Selection criteria: {criteria_text}",
            "",
            "Here are the options:",
            "",
        ]

        for i, result in enumerate(results):
            letter = chr(65 + i)  # A, B, C, etc.
            prompt_parts.append(f"--- Option {letter} (temp={result.temperature}) ---")
            prompt_parts.append(result.content[:2000])  # Truncate very long outputs
            prompt_parts.append("")

        prompt_parts.extend(
            [
                "Which option is the best? Reply with just the letter (A, B, C, etc.) and a brief reason.",
                "Example: 'A - most comprehensive and correct'",
            ]
        )

        return "\n".join(prompt_parts)


# Convenience function for quick best-of-N generation
async def best_of_n(
    prompt: str,
    n: int = 3,
    provider: str = "openai",
    model: str | None = None,
    temperatures: list[float] | None = None,
    system_prompt: str | None = None,
) -> str:
    """Quick best-of-N generation that returns just the best content.

    Example:
        result = await best_of_n(
            prompt="Write a Python function to validate email",
            n=3,
            provider="openai",
        )
        print(result)  # Best output
    """
    bon = BestOfN(provider=provider, model=model)
    result = await bon.generate(
        prompt=prompt,
        n=n,
        temperatures=temperatures,
        system_prompt=system_prompt,
    )
    return result.best_content
