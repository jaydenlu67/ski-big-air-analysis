import pdfplumber

with pdfplumber.open("data/raw/men_big_air_milano_2026.pdf") as pdf:
    for page in pdf.pages:
        print(page.extract_text())
        print("=" * 40)