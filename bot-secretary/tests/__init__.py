"""Every test runs against a throw-away config and data folder, never the user's real ones."""
import os
import tempfile

_bot = os.path.basename(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
_env = (_bot[4:] if _bot.startswith("bot-") else _bot).upper().replace("-", "_")
_tmp = tempfile.mkdtemp(prefix=f"{_bot}-test-")
os.environ[f"BOT_{_env}_CONF"] = os.path.join(_tmp, "conf")
os.environ[f"BOT_{_env}_STATE"] = os.path.join(_tmp, "data")
