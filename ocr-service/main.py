from fastapi import FastAPI, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
import easyocr
import uvicorn
import json
import os
from typing import List
from pdf2image import convert_from_bytes
from PIL import Image
import io
import numpy as np

app = FastAPI()

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize EasyOCR Reader (load once on startup)
reader = easyocr.Reader(['en'], gpu=False)

def extract_text_from_image(image_bytes: bytes) -> str:
    image = Image.open(io.BytesIO(image_bytes))
    return extract_text_from_pil(image)

def extract_text_from_pil(image: Image.Image) -> str:
    # Convert PIL Image to numpy array compatible with OpenCV/EasyOCR
    image_np = np.array(image)
    result = reader.readtext(image_np, detail=0)
    return " ".join(result)

def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    images = convert_from_bytes(pdf_bytes)
    full_text = ""
    for image in images:
        full_text += extract_text_from_pil(image) + "\n"
    return full_text

def llm_extract(text: str, fields: List[str]) -> dict:
    # Placeholder for actual LLM call. 
    # In a real scenario, you would call OpenAI/Anthropic/Local LLM here.
    # For this demo, we will do a simple "mock" extraction or just return the text 
    # mapped to fields if we find simple keywords, to demonstrate the flow.
    
    # Simple heuristic for demo purposes:
    # If the text contains "Invoice", we try to find some numbers.
    
    extracted_data = {}
    lower_text = text.lower()
    
    # Mocking extraction logic based on the field names provided
    for field in fields:
        field_lower = field.lower()
        if field_lower in lower_text:
            # Try to grab the next word as the value
            try:
                start_idx = lower_text.find(field_lower) + len(field_lower)
                # primitive extraction of the next 20 characters
                snippet = text[start_idx:start_idx+20].strip()
                # cleaner
                value = snippet.split('\n')[0].strip(": ").strip()
                extracted_data[field] = value
            except:
                extracted_data[field] = "Not Found"
        else:
             extracted_data[field] = "Not Found"
             
    # Improve this with actual OpenAI call if API Key is present
    api_key = os.getenv("OPENAI_API_KEY")
    if api_key:
        try:
            import openai
            client = openai.OpenAI(api_key=api_key)
            prompt = f"Extract the following fields: {', '.join(fields)} from this text:\n\n{text}\n\nReturn JSON only."
            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[{"role": "user", "content": prompt}],
                response_format={ "type": "json_object" }
            )
            content = response.choices[0].message.content
            return json.loads(content)
        except Exception as e:
            print(f"LLM Error: {e}")
            # Fallback to the manual extraction
            pass

    return extracted_data

@POST("/scan") # Keeping specific path consistent if needed, but creating new one below
@app.post("/extract")
async def extract_data(file: UploadFile = File(...), fields: str = Form(...)):
    print(f"Received file: {file.filename}, Fields: {fields}")
    
    file_bytes = await file.read()
    filename = file.filename.lower()
    
    extracted_text = ""
    
    try:
        if filename.endswith(".pdf"):
            extracted_text = extract_text_from_pdf(file_bytes)
        else:
            extracted_text = extract_text_from_image(file_bytes)
            
        print(f"Extracted Text: {extracted_text[:100]}...")
        
        field_list = [f.strip() for f in fields.split(',')]
        data = llm_extract(extracted_text, field_list)
        
        return {
            "status": "success",
            "text": extracted_text, # optional, good for debug
            "data": data
        }
    except Exception as e:
        print(e)
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=5000)
