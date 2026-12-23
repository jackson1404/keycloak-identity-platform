from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .auth import CurrentUser, get_current_user, require_roles
from .config import get_settings

settings = get_settings()

app = FastAPI(title="ChainPilot Identity API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/me")
def read_me(user: CurrentUser = Depends(get_current_user)) -> dict[str, object]:
    return user.to_response()


@app.get("/api/manager/summary")
def manager_summary(
    user: CurrentUser = Depends(require_roles("manager", "app-admin")),
) -> dict[str, object]:
    return {
        "message": "Manager access granted",
        "username": user.username,
        "roles": list(user.roles),
    }
