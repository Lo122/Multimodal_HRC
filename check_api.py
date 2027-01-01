"""Run uv run check_api.py to list the models available to the current API key."""

import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from dotenv import dotenv_values


if __name__ == "__main__":
    env = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
    key = os.getenv("MODELBEST_API_KEY", "").strip() or (env.get("MODELBEST_API_KEY") or "").strip()
    model_id = os.getenv("MODELBEST_MODEL_ID", "").strip() or (env.get("MODELBEST_MODEL_ID") or "").strip()
    if not key:
        raise SystemExit("请在 .env 中填写 MODELBEST_API_KEY")

    request = Request("https://api.modelbest.ai/v1/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with urlopen(request, timeout=10) as response:
            print("HTTP", response.status, [model["id"] for model in json.load(response)["data"]])
    except HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code} {exc.read().decode(errors='replace').replace(key, '***')}")
    except OSError as exc:
        raise SystemExit(f"连接失败，{exc}")
