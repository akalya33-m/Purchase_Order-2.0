"""Generates samples/supplier_bill_sample.png - a clean digital supplier bill for testing."""
import os

from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(__file__), "supplier_bill_sample.png")
FONT_DIR = r"C:\Windows\Fonts"


# Use an installed Windows font when available and a portable Pillow fallback otherwise.
def font(name, size):
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    except OSError:
        return ImageFont.load_default()


ROWS = [
    ("1", "A4 sheet", "500", "1.80", "900.00"),
    ("2", "Marker Pen Black", "24", "18.50", "444.00"),
    ("3", "Stapler Pins 24/6", "40", "12.00", "480.00"),
    ("4", "Spiral Notebook 200 pages", "30", "45.00", "1350.00"),
    ("5", "Highlighter Yellow", "12", "22.00", "264.00"),
]

# Draw a predictable supplier invoice layout that exercises the bill OCR parser.
image = Image.new("RGB", (1400, 900), "white")
draw = ImageDraw.Draw(image)
bold, regular = font("arialbd.ttf", 34), font("arial.ttf", 28)

draw.text((60, 40), "Sri Murugan Paper Traders", font=font("arialbd.ttf", 44), fill="black")
draw.text((60, 110), "Invoice No: SMT-2026-0457", font=regular, fill="black")
draw.text((800, 110), "Date: 28/10/2026", font=regular, fill="black")

columns = [("S.No", 60), ("Item Description", 190), ("Qty", 800), ("Rate", 960), ("Amount", 1160)]
y = 200
draw.line((50, y - 10, 1350, y - 10), fill="black", width=2)
for title, x in columns:
    draw.text((x, y), title, font=bold, fill="black")
draw.line((50, y + 50, 1350, y + 50), fill="black", width=2)

y += 80
for sno, name, qty, rate, amount in ROWS:
    for (_, x), value in zip(columns, (sno, name, qty, rate, amount)):
        draw.text((x, y), value, font=regular, fill="black")
    y += 70

draw.line((50, y, 1350, y), fill="black", width=2)
draw.text((960, y + 20), "Total", font=bold, fill="black")
draw.text((1160, y + 20), "3438.00", font=bold, fill="black")

image.save(OUT)
print("saved", OUT)
