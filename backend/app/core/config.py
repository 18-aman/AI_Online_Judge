import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    PROJECT_NAME: str = "AI-Powered Online Judge"
    
    # Database
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "judge")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "postgres")
    POSTGRES_SERVER: str = os.getenv("POSTGRES_SERVER", "127.0.0.1")
    POSTGRES_PORT: str = os.getenv("POSTGRES_PORT", "55435")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "judge")
    
    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
    
    HARDENED: bool = False
    RATE_LIMITS: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    # Security
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7 # 7 days
    
    # AI Mentor
    GROQ_API_KEY: str = ""
    # "baseline" (default) or "xgboost". Switch only after evaluate_recommender.py favours it.
    RECOMMENDER: str = "baseline"
    
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
