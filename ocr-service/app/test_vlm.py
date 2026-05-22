
import asyncio
import sys
import os

# Ensure we can import app
sys.path.append("/app")

from app.services.vlm_service import VLMService
from app.config import settings
import logging

logging.basicConfig(level=logging.INFO)

print(f"Starting VLM Service test for model: {settings.MODEL_PATH}")
try:
    service = VLMService()
    print("VLM Service test complete: Success")
except Exception as e:
    print(f"VLM Service test failed: {e}")
    import traceback
    traceback.print_exc()
