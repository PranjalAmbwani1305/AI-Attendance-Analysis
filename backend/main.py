"""Vercel entrypoint (`main:app`). Local/Docker still use `app.main:app_factory`.

A module-level ASGI object is created once per serverless instance. If production config is unsafe,
Settings() raises here and the deployment fails loudly instead of serving insecurely."""
from app.main import create_app

app = create_app()
