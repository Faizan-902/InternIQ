"""
Agent Execution Limits and Safety Circuit Breakers
Owner: Samriddhi Raj (Team HumanBot)
Status: Safety Limits Implementation

Enforces Table 10 & Section 10.6 execution bounds:
- Max 3 search / re-plan rounds
- Max tool calls per run
- Max claim-verifier generation attempts
- Per-run wall-clock timeout limits and graceful partial exhaustion checks
"""

import time

from pydantic import BaseModel, Field


class ExecutionBudget(BaseModel):
    max_replan_rounds: int = Field(3, description="Hard cap on re-planning loops")
    max_tool_calls: int = Field(15, description="Maximum tool calls per user run")
    max_generation_attempts: int = Field(2, description="Claim-verifier retry cap")
    timeout_seconds: int = Field(30, description="Per-run timeout limit in seconds")

    current_replan_count: int = 0
    current_tool_calls: int = 0
    current_gen_attempts: int = 0
    started_at: float | None = Field(None, description="Monotonic timestamp when budget started")

    def start_timer(self) -> None:
        """Starts the monotonic wall-clock timer if not already started."""
        if self.started_at is None:
            self.started_at = time.monotonic()

    def elapsed_seconds(self) -> float:
        """Returns elapsed wall-clock seconds since start_timer() was called."""
        if self.started_at is None:
            return 0.0
        return max(0.0, time.monotonic() - self.started_at)

    def is_timed_out(self) -> bool:
        """Returns True when elapsed wall-clock time meets or exceeds timeout_seconds."""
        if self.timeout_seconds <= 0 or self.started_at is None:
            return False
        return self.elapsed_seconds() >= self.timeout_seconds

    def can_replan(self) -> bool:
        return self.current_replan_count < self.max_replan_rounds and not self.is_timed_out()

    def can_call_tool(self) -> bool:
        return self.current_tool_calls < self.max_tool_calls and not self.is_timed_out()

    def can_generate(self) -> bool:
        return self.current_gen_attempts < self.max_generation_attempts and not self.is_timed_out()

    def record_replan(self) -> None:
        self.current_replan_count += 1
        if self.current_replan_count > self.max_replan_rounds:
            raise RuntimeError(f"Circuit Breaker: Re-plan limit of {self.max_replan_rounds} exceeded.")

    def record_tool_call(self) -> None:
        self.current_tool_calls += 1
        if self.current_tool_calls > self.max_tool_calls:
            raise RuntimeError(f"Circuit Breaker: Tool call limit of {self.max_tool_calls} exceeded.")

    def record_generation_attempt(self) -> None:
        self.current_gen_attempts += 1
        if self.current_gen_attempts > self.max_generation_attempts:
            raise RuntimeError(
                f"Circuit Breaker: Generation attempt limit of {self.max_generation_attempts} exceeded."
            )

    def exhaustion_reason(self) -> str | None:
        """Returns a machine-readable exhaustion reason if any safety cap is reached."""
        if self.is_timed_out():
            return "timeout_exceeded"
        if self.current_tool_calls >= self.max_tool_calls:
            return "tool_call_limit_reached"
        if self.current_replan_count >= self.max_replan_rounds:
            return "replan_limit_reached"
        if self.current_gen_attempts >= self.max_generation_attempts:
            return "generation_limit_reached"
        return None
