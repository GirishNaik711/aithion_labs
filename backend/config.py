from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
import os


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    PROCESSING_BACKEND: str = "nca"
    # Database
    DATABASE_URL: str = "sqlite:///./data/aithon.db"

    # Storage
    PROJECTS_ROOT_PATH: str = "./projects"

    # OpenAI
    OPENAI_API_KEY: Optional[str] = None

    # AI Provider Selection
    AI_TRANSCRIPTION_PROVIDER: str = "openai"
    AI_TEXT_PROVIDER: str = "openai"
    AI_VISION_PROVIDER: str = "onnx"

    # NCA Toolkit
    NCA_BASE_URL: str = "http://localhost:8080"
    NCA_API_KEY: Optional[str] = None

    # Server
    LOG_LEVEL: str = "INFO"
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:5173"


settings = Settings()