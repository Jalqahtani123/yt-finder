"""Read and write integration credentials. Secrets are encrypted before they touch the database."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.clock import iso, utcnow
from ..core.crypto import Crypto, DecryptionError, mask
from ..db.models import Integration, Workspace
from .registry import AI_PROVIDERS, BY_ID, EMAIL_PROVIDERS, PROVIDERS


class IntegrationStore:
    def __init__(self, settings: Settings, crypto: Crypto) -> None:
        self.settings, self.crypto = settings, crypto

    def row(self, s: Session, workspace_id: int, provider: str) -> Integration | None:
        return s.scalar(select(Integration).filter_by(workspace_id=workspace_id, provider=provider))

    def _env(self, provider: str) -> dict[str, Any]:
        st = self.settings
        model = st.llm_model if st.llm_provider == provider else ""
        values = {
            "anthropic": {"api_key": st.anthropic_api_key, "model": model},
            "openai": {"api_key": st.openai_api_key, "model": model},
            "gemini": {"api_key": st.gemini_api_key, "model": model},
            "openrouter": {"api_key": st.openrouter_api_key, "model": model},
            "ollama": {"base_url": st.ollama_base_url, "model": model} if st.llm_provider == "ollama" else {},
            "youtube": {"api_key": st.youtube_api_key},
        }.get(provider, {})
        return values if any(values.get(k) for k in ("api_key", "base_url")) else {}

    def credentials(self, s: Session, workspace_id: int, provider: str) -> dict[str, Any] | None:
        """Saved credentials win over the environment. None when not configured or switched off."""
        row = self.row(s, workspace_id, provider)
        if row:
            if not row.enabled:
                return None
            return {**row.config, **self.crypto.decrypt_json(row.secrets_enc)}
        return self._env(provider) or None

    def save(self, s: Session, workspace_id: int, provider: str, values: dict[str, Any]) -> Integration:
        spec = BY_ID[provider]
        row = self.row(s, workspace_id, provider)
        if row is None:
            row = Integration(workspace_id=workspace_id, provider=provider, category=spec.category, config={})
            s.add(row)
        try:
            secrets = self.crypto.decrypt_json(row.secrets_enc)
        except DecryptionError:  # key was rotated: the user is re-entering credentials
            secrets = {}
        config = dict(row.config or {})
        for field in spec.fields:
            if field.key not in values:
                if not field.secret and field.default and field.key not in config:
                    config[field.key] = field.default
                continue
            value = str(values[field.key]).strip()
            if field.secret:
                if value:  # an empty secret means "keep what is stored"
                    secrets[field.key] = value
            else:
                config[field.key] = value
        missing = [f.label for f in spec.fields if f.required and not (secrets if f.secret else config).get(f.key)]
        if missing:
            raise ValueError(f"Fill in {', '.join(missing)}")
        row.config = config
        row.secrets_enc = self.crypto.encrypt_json(secrets)
        row.enabled = True
        row.status, row.status_message = "untested", ""
        s.flush()
        return row

    def update_secrets(self, s: Session, row: Integration, **values: Any) -> None:
        row.secrets_enc = self.crypto.encrypt_json({**self.crypto.decrypt_json(row.secrets_enc), **values})

    def mark(self, s: Session, workspace_id: int, provider: str, ok: bool, message: str, latency: int) -> None:
        row = self.row(s, workspace_id, provider)
        if row:
            row.status = "connected" if ok else "error"
            row.status_message, row.latency_ms, row.last_checked_at = message[:500], latency, utcnow()

    def active_ai(self, workspace: Workspace) -> str:
        return workspace.settings.get("llm_provider") or self.settings.llm_provider

    def active_email(self, s: Session, workspace: Workspace) -> str | None:
        preferred = workspace.settings.get("email_provider")
        for provider in [preferred, *EMAIL_PROVIDERS] if preferred else EMAIL_PROVIDERS:
            row = self.row(s, workspace.id, provider)
            if row and row.enabled:
                return provider
        return None

    def catalog(self, s: Session, workspace: Workspace) -> list[dict[str, Any]]:
        rows = {r.provider: r for r in s.scalars(select(Integration).filter_by(workspace_id=workspace.id))}
        active_ai = self.active_ai(workspace)
        result = []
        for spec in PROVIDERS:
            row = rows.get(spec.id)
            item = spec.model_dump()
            env = self._env(spec.id) if row is None else {}
            values: dict[str, str] = dict(row.config) if row else {}
            signed_in = ""
            if row:
                try:
                    secrets = self.crypto.decrypt_json(row.secrets_enc)
                    values |= {f.key: mask(secrets.get(f.key)) for f in spec.fields if f.secret}
                    if spec.oauth and secrets.get("refresh_token"):
                        signed_in = row.config.get("account_email") or "Signed in"
                except DecryptionError as exc:
                    row.status, row.status_message = "error", str(exc)
            item |= {
                "configured": bool(row or env),
                "from_environment": bool(env),
                "enabled": row.enabled if row else bool(env),
                "values": values,
                "signed_in_as": signed_in,
                "redirect_url": f"{self.settings.public_base_url}/api/oauth/callback/{spec.id}" if spec.oauth else "",
                "status": row.status if row else ("untested" if env else "not_configured"),
                "status_message": row.status_message if row else "",
                "latency_ms": row.latency_ms if row else None,
                "last_checked_at": iso(row.last_checked_at) if row else None,
                "active": spec.id == active_ai if spec.id in AI_PROVIDERS else None,
            }
            result.append(item)
        return result
