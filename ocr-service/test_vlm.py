
import asyncio
from app.services.vlm_service import VLMService
import logging

logging.basicConfig(level=logging.INFO)

print("Starting VLM Service test...")
try:
    service = VLMService()
    print("VLM Service test complete: Success")
except Exception as e:
    print(f"VLM Service test failed: {e}")
