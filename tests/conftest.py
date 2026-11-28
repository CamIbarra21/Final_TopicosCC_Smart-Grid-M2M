import pytest

from core.config import Config
from core.plataforma import AgentPlatform


@pytest.fixture
def config() -> Config:
    return Config(semilla=123)


@pytest.fixture
def plataforma(config: Config) -> AgentPlatform:
    return AgentPlatform(config, registrar_traza=True)
