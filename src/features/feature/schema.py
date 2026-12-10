import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class FeatureCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=300)
    description: str = Field(..., min_length=1, max_length=100_000)


class FeatureUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=300)


class FeatureResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str
    created_at: datetime
    updated_at: datetime
