import os

# Utilizar la base de datos de pruebas.
os.environ["AURA_DATABASE_URL"] = "sqlite:///./aura_test.db"

# Desactivar el mantenimiento automático durante los tests.
os.environ["AURA_LOGIN_CLEANUP_ENABLED"] = "false"

# Evitar llamadas externas al LLM durante los tests.
os.environ["AURA_LLM_PROVIDER"] = "mock"
os.environ["USE_MOCK_AI"] = "true"
os.environ.pop("GROQ_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)

# Registrar todos los modelos SQLAlchemy antes de ejecutar los tests.
import app.models.registry  # noqa: E402, F401