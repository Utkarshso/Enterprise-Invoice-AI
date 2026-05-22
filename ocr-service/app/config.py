import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App Config
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "Invoice OCR extraction Service"

    # Model Config
    USE_GPU: bool = False
    GPU_ID: int = 0

    # PaddleOCR
    PADDLE_LANG: str = "en"

    # Ollama / VLM
    OLLAMA_URL: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "llava:7b"
    OLLAMA_TIMEOUT_SECONDS: int = 120
    OLLAMA_ENABLED: bool = False

    # Validator
    CONFIDENCE_THRESHOLD: float = 0.7

    class Config:
        env_file = ".env"


settings = Settings()
