import os
from paddleocr import PaddleOCR

def extract_text_from_image(image_path: str):
    """Simple function to extract all text lines from an image."""
    if not os.path.exists(image_path):
        print(f"Error: Image file not found at {image_path}")
        return

    # 1. Initialize PaddleOCR (English language, angle classification enabled)
    ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)

    # 2. Perform OCR inference
    result = ocr.ocr(image_path, cls=True)

    # 3. Print extracted text and confidence scores
    if result and result[0]:
        print("--- Extracted Text ---")
        for line in result[0]:
            text, confidence = line[1]
            print(f"Text: {text} | Confidence: {confidence:.2f}")
    else:
        print("No text detected in the image.")

if __name__ == "__main__":
    # Replace with your image path
    sample_image = r"C:\Users\AKALYA\OneDrive\Pictures\yuutube\WhatsApp Image 2026-09-08 at 4.27.35 PM.jpeg"
    extract_text_from_image(sample_image)