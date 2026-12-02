from typing import Optional

from pydantic import BaseModel, Field


class KiloAskRequest(BaseModel):
    repo_id: str = Field(..., description="Checkout id under the shared KILO_REPOS_DIR")
    question: str = Field(..., description="Question to ask the read-only Ask agent")
    clone_url: Optional[str] = Field(
        default=None,
        description="Optional git URL to shallow-clone into the shared repo directory",
    )
    ref: Optional[str] = Field(default=None, description="Optional branch or tag to clone")
    keep_repo: bool = Field(default=False, description="Keep a cloned checkout after the request")
