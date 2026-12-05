import os
from decimal import Decimal, InvalidOperation
from ipaddress import IPv4Address, IPv4Network
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True)
class TryOnConfig:
    model: str = "gemini-nano-banana-2.1"
    size: str = "1K"
    enabled: bool = False
    daily: int = 10
    total: int = 50
    budget_micro: int = 5_000_000
    concurrent: int = 1
    timeout: int = 180


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    model: str = "gemini-2.5-flash"
    timeout_seconds: int = 20
    requests_per_minute: int = 10
    max_concurrent: int = 2
    lan_host: str = ""
    lan_client: str = ""
    tryon: TryOnConfig = field(default_factory=TryOnConfig)
    local_ai_mode: str = "off"
    compatibility_shadow: bool = True

    @classmethod
    def load(cls):
        env = {**dotenv_values(Path(__file__).resolve().parents[1] / ".env", interpolate=False), **os.environ}

        def number(name, default, maximum):
            try:
                value = int(env.get(name, default))
                if 1 <= value <= maximum:
                    return value
            except (TypeError, ValueError):
                pass
            raise ValueError(f"{name} must be between 1 and {maximum}")

        lan = [(env.get(key) or "").strip() for key in ("FITROOM_LAN_HOST", "FITROOM_LAN_CLIENT")]
        if any(lan):
            private = [IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
            if not all(lan) or lan[0] == lan[1] or not all(any(IPv4Address(ip) in n for n in private) for ip in lan):
                raise ValueError("LAN mode requires two different RFC1918 IPv4 addresses")
        flag = env.get("TRYON_ENABLED", "false").strip().lower()
        if flag not in ("true", "false"):
            raise ValueError("invalid TRYON_ENABLED")
        if env.get("TRYON_MODEL", TryOnConfig.model) != TryOnConfig.model or env.get("TRYON_IMAGE_SIZE", "1K") != "1K":
            raise ValueError("unsupported try-on model or size")
        try:
            budget = Decimal(env.get("TRYON_BUDGET_USD", "5"))
            if not budget.is_finite() or not 0 < budget <= 5:
                raise ValueError("invalid TRYON_BUDGET_USD")
        except InvalidOperation:
            raise ValueError("invalid TRYON_BUDGET_USD") from None
        mode = (env.get("FITROOM_LOCAL_AI_MODE") or "off").lower()
        mlp = (env.get("FITROOM_COMPATIBILITY_SHADOW") or "true").lower()
        if mode not in ("legacy","off","shadow","active") or mlp not in ("true","false"):
            raise ValueError("invalid local AI configuration")
        return cls(
            local_ai_mode=mode, compatibility_shadow=mlp=="true",
            tryon=TryOnConfig(enabled=flag == "true", daily=number("TRYON_DAILY_LIMIT",10,10),
                              total=number("TRYON_TOTAL_LIMIT",50,50), budget_micro=int(budget*1_000_000),
                              concurrent=number("TRYON_MAX_CONCURRENT",1,1), timeout=number("TRYON_TIMEOUT_SECONDS",180,180)),
            api_key=(env.get("GEMINI_API_KEY") or "").strip(),
            model=(env.get("GEMINI_MODEL") or cls.model).strip() or cls.model,
            timeout_seconds=number("GEMINI_TIMEOUT_SECONDS", 20, 60),
            requests_per_minute=number("STYLIST_REQUESTS_PER_MINUTE", 10, 120),
            max_concurrent=number("STYLIST_MAX_CONCURRENT", 2, 8),
            lan_host=lan[0], lan_client=lan[1],
        )
