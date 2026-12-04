from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    redis_url: str = "redis://redis:6379/0"
    verdict_url: str = "http://verdict:8000"
    scorer_url: str = "http://scorer:8000"
    kb_url: str = ""  # M6 — empty → bundled snapshot is used
    scouts_url: str = ""  # M4 — on-demand deep search
    validators_url: str = ""  # M9 — four parallel scorers (empty → scorers called directly from here)
    analyst_url: str = ""  # M7 — niches, trends, gaps
    ideation_url: str = ""  # M8 — ideator, gap analyst, skeptic
    critic_url: str = ""  # M12 — empty → built-in evidence check
    agentops_url: str = ""  # M13
    internal_token: str = "change-me-internal"

    # timeouts / retries (seconds)
    call_timeout_s: float = 20.0
    scorer_timeout_s: float = 45.0
    max_retries: int = 2
    approval_timeout_s: float = 600.0
    answer_timeout_s: float = 600.0

    # budgets
    default_budget_usd: float = 0.05
    max_steps: int = 120
    max_tokens: int = 120_000
    max_pages: int = 40
    deep_search_cost_usd: float = 0.03  # estimated cost of an on-demand scout run (shown to the user)
    score_cost_usd: float = 0.0008  # estimated cost per scorer call (hosted fallback price)
    max_debate_rounds: int = 3
    rubric_set_version: str = "r1"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
