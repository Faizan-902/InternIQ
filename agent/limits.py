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
    max_tokens: int = Field(50000, description="Token budget cap for model calls")
    max_candidate_batch: int = Field(50, description="Max candidate listings per stage")

    current_replan_count: int = 0
    current_tool_calls: int = 0
    current_gen_attempts: int = 0
    current_tokens: int = 0
    started_at: float | None = Field(None, description="Monotonic timestamp when budget started")
    paused_at: float | None = Field(None, description="Monotonic timestamp when human review pause started")
    human_pause_seconds: float = Field(0.0, description="Accumulated human review pause duration")
    carried_seconds: float = Field(0.0, ge=0, description="Persisted automated runtime carried across worker recovery")

    def start_timer(self) -> None:
        """Starts the monotonic wall-clock timer if not already started."""
        if self.started_at is None:
            self.started_at = time.monotonic()

    def elapsed_seconds(self) -> float:
        """Returns elapsed wall-clock seconds minus human review pause time."""
        if self.started_at is None:
            return self.carried_seconds
        end_time = self.paused_at if self.paused_at is not None else time.monotonic()
        raw_elapsed = max(0.0, end_time - self.started_at)
        return self.carried_seconds + max(0.0, raw_elapsed - self.human_pause_seconds)

    def pause_for_human_review(self) -> None:
        """Marks entry into human-in-the-loop pause so review duration is excluded from timeout."""
        if self.started_at is None:
            self.start_timer()
        if self.paused_at is None:
            self.paused_at = time.monotonic()

    def resume_from_human_review(self) -> float:
        """Closes active human review pause, accounting pause duration and returning paused seconds."""
        if self.paused_at is None:
            return 0.0
        paused_duration = max(0.0, time.monotonic() - self.paused_at)
        self.human_pause_seconds += paused_duration
        self.paused_at = None
        return paused_duration

    def record_human_pause(self, duration_seconds: float) -> None:
        """
        Policy: Human review time does not penalize automated execution budget.
        Records human pause duration to deduct from automated elapsed time.
        """
        if duration_seconds > 0:
            self.human_pause_seconds += duration_seconds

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

    def can_consume_tokens(self, count: int = 1) -> bool:
        return (self.current_tokens + count) <= self.max_tokens and not self.is_timed_out()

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

    def record_tokens(self, count: int) -> None:
        if count < 0:
            raise ValueError("Token count must be non-negative.")
        self.current_tokens += count
        if self.current_tokens > self.max_tokens:
            raise RuntimeError(f"Circuit Breaker: Token budget of {self.max_tokens} exceeded.")

    def try_consume_tokens(self, count: int) -> bool:
        """Records token usage; returns False if token budget is exceeded instead of raising."""
        if count < 0:
            return False
        self.current_tokens += count
        return self.current_tokens <= self.max_tokens

    def exhaustion_reason(self) -> str | None:
        """Returns a machine-readable exhaustion reason if any safety cap is reached."""
        if self.is_timed_out():
            return "timeout_exceeded"
        if self.current_tokens >= self.max_tokens:
            return "token_budget_exceeded"
        if self.current_tool_calls >= self.max_tool_calls:
            return "tool_call_limit_reached"
        if self.current_replan_count >= self.max_replan_rounds:
            return "replan_limit_reached"
        if self.current_gen_attempts >= self.max_generation_attempts:
            return "generation_limit_reached"
        return None
