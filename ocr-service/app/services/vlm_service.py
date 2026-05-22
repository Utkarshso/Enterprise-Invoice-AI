import base64
import io
import time
import requests
from PIL import Image
from app.config import settings
import logging

logger = logging.getLogger(__name__)


class VLMService:
    _instance = None
    _ready = False

    def __new__(cls):
        if cls._instance is None:
            instance = super(VLMService, cls).__new__(cls)
            instance.initialize()  # if this raises, cls._instance stays None
            cls._instance = instance  # only assigned on successful init
        return cls._instance

    @classmethod
    def is_ready(cls):
        return cls._instance is not None and cls._instance._ready

    def initialize(self):
        candidate_urls = self._candidate_base_urls()
        logger.info(
            f"Checking Ollama model availability: {settings.OLLAMA_MODEL} on {candidate_urls}"
        )

        last_error = None
        model_found = False
        for base_url in candidate_urls:
            try:
                response = requests.get(
                    f"{base_url}/api/tags",
                    timeout=10,  # Use short timeout for availability check
                )
                response.raise_for_status()
                models = response.json().get("models", [])
                model_names = {m.get("name") for m in models if m.get("name")}
                if settings.OLLAMA_MODEL not in model_names:
                    logger.warning(
                        f"Model '{settings.OLLAMA_MODEL}' not found at {base_url}. Available: {sorted(model_names)}"
                    )
                    continue

                # Test with a minimal POST to verify the model is actually responsive
                test_payload = {
                    "model": settings.OLLAMA_MODEL,
                    "stream": False,
                    "messages": [{"role": "user", "content": "test"}],
                }
                test_response = requests.post(
                    f"{base_url}/api/chat",
                    json=test_payload,
                    timeout=15,  # Quick test timeout
                )
                test_response.raise_for_status()

                self.base_url = base_url
                model_found = True
                logger.info(f"Ollama model is available and ready at {base_url}.")
                break
            except Exception as e:
                last_error = e
                logger.warning(f"Ollama check failed at {base_url}: {e}")

        # Only set ready if model was actually found and responsive
        if model_found:
            self._ready = True
        else:
            self._ready = False
            logger.warning(f"Ollama VLM service not available (will use OCR-only mode): {last_error}")

    def _candidate_base_urls(self):
        configured = settings.OLLAMA_URL.rstrip("/")
        candidates = [configured]

        # If configured URL uses localhost/127.0.0.1, also try the Docker-internal equivalent
        if "localhost" in configured:
            candidates.append(configured.replace("localhost", "host.docker.internal"))
        if "127.0.0.1" in configured:
            candidates.append(configured.replace("127.0.0.1", "host.docker.internal"))

        # Always add these fallbacks so the service works regardless of how
        # OLLAMA_URL is set:
        #   host.docker.internal → Ollama running on the Windows host (native or published Docker port)
        #   ollama               → Ollama running as a container on the same Docker network
        candidates.append("http://host.docker.internal:11434")
        candidates.append("http://ollama:11434")

        # Remove duplicates while preserving order
        deduped = []
        for url in candidates:
            if url not in deduped:
                deduped.append(url)
        return deduped

    def extract_invoice_data(self, image: Image.Image, ocr_text: str) -> str:
        """
        Uses Ollama VLM to extract structured invoice data.
        Returns empty JSON if service is not ready.
        """
        if not self._ready:
            logger.warning("VLM service not ready, returning empty JSON")
            return "{}"
        
        # Prompt engineering for JSON extraction
        prompt = f"""[INST] <image>
You are an expert invoice extraction AI. 
Analyze this invoice image and the following extracted text from OCR:
---
{ocr_text}
---

Extract the following fields into a valid JSON object:
- invoice_number
- invoice_date
- vendor_name
- gst_number
- po_number
- tax_amount
- total_amount
- currency
- line_items (list of objects with description, quantity, unit_price, total)

Rules:
- Detect currency from symbol or ISO code.
- Normalize symbols: ₹ => INR, $ => USD, € => EUR, £ => GBP.
- Keep amount values numeric only; do not include currency symbols inside amounts.
- Keep line_items structure consistent even when some item fields are missing (use null).

Return ONLY the JSON object. Do not include markdown formatting or explanations.
[/INST]"""

        image_bytes = io.BytesIO()
        image.convert("RGB").save(image_bytes, format="JPEG")
        image_b64 = base64.b64encode(image_bytes.getvalue()).decode("utf-8")

        payload = {
            "model": settings.OLLAMA_MODEL,
            "stream": False,
            "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt, "images": [image_b64]}],
        }

        # POST to Ollama with retries/backoff since models may be loading
        max_attempts = 3
        backoff_base = 2
        generated_text = ""
        last_exc = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = requests.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=settings.OLLAMA_TIMEOUT_SECONDS,
                )
                # If server returned 5xx, raise to trigger retry logic
                if response.status_code >= 500:
                    logger.warning(
                        f"Ollama returned {response.status_code} on attempt {attempt}: {response.text[:200]}"
                    )
                    response.raise_for_status()

                response.raise_for_status()
                generated_text = (
                    response.json().get("message", {}).get("content", "").strip()
                )
                last_exc = None
                break
            except Exception as e:
                last_exc = e
                logger.warning(f"Ollama POST attempt {attempt} failed: {e}")
                if attempt < max_attempts:
                    sleep_for = backoff_base**attempt
                    logger.info(
                        f"Retrying Ollama POST in {sleep_for}s (attempt {attempt + 1}/{max_attempts})"
                    )
                    time.sleep(sleep_for)
                else:
                    logger.error(f"All Ollama POST attempts failed. Last error: {e}")

        if last_exc:
            # Re-raise the last exception so callers can handle it as needed
            raise last_exc

        if not generated_text:
            raise RuntimeError("Ollama returned an empty response.")

        # Post-process to extract JSON part if needed
        # usually comes after [/INST]
        if "[/INST]" in generated_text:
            generated_text = generated_text.split("[/INST]")[1].strip()

        return generated_text
