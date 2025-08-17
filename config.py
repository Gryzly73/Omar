from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        extra='ignore'
    )

    TELEGRAM_TOKEN: str = Field(..., env="TELEGRAM_TOKEN")
    OPENAI_API_KEY: str = Field(..., env="OPENAI_API_KEY")
    STABILITY_API_KEY: str = Field(..., env="STABILITY_API_KEY")
    FOLDER_ID: str = Field(..., env="FOLDER_ID")
    ADMIN_ID: int = Field(0, env="ADMIN_ID")
    API_KEY_FILE: str = Field("authorized_key.json", env="API_KEY_FILE")
    TEXT_FILE: str = Field("Rubay.txt", env="TEXT_FILE")
    PROMPT_FILE: str = Field("system_prompt.txt", env="PROMPT_FILE")
    DB_DIR: str = Field("vectordb", env="DB_DIR")
    POINTS_FILE: str = Field("user_points.json", env="POINTS_FILE")


settings = Settings()
