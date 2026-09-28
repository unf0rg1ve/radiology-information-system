"""Pull Ollama model on startup with retry."""
import asyncio
import httpx
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
OLLAMA_URL = "http://ollama:11434"
MODEL = "qwen2.5:1.5b"
MAX_RETRIES = 6
RETRY_DELAY = 10


async def pull_model():
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
                logger.info("Pulling model %s (attempt %d/%d)...", MODEL, attempt, MAX_RETRIES)
                response = await client.post(
                    f"{OLLAMA_URL}/api/pull",
                    json={"name": MODEL},
                )
                response.raise_for_status()
                logger.info("Model %s pulled successfully", MODEL)
                return
        except Exception as e:
            logger.warning("Attempt %d/%d failed: %s", attempt, MAX_RETRIES, e)
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY)
    logger.error("Failed to pull model %s after %d attempts", MODEL, MAX_RETRIES)


if __name__ == "__main__":
    asyncio.run(pull_model())
