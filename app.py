import sys
import io
import os
import json
import tempfile
import sqlite3
import pandas as pd
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware

from pdf_column_classifier import process_pdf, LABEL_NAMES

# ── SQLite тохиргоо ──────────────────────────────────────────────────────────
DB_PATH = "performance_data.db"

def init_db():
    """Өгөгдлийн сан болон хүснэгтийг үүсгэнэ (байхгүй бол)."""
    conn = sqlite3.connect(DB_PATH)
    # Хуучин буруу баганатай хүснэгтийг устгаад шинээр үүсгэнэ
    conn.execute("DROP TABLE IF EXISTS performance_records")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS performance_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_at TEXT,
            filename TEXT,
            officer_name TEXT,
            strategi_goal TEXT,
            activity_direction TEXT,
            dd TEXT,
            action TEXT,
            indicator TEXT,
            base_level TEXT,
            first_target TEXT,
            last_target TEXT,
            start_date TEXT,
            end_date TEXT
        )
    """)
    conn.commit()
    conn.close()

def save_to_db(filename: str, records: list):
    """Боловсруулсан өгөгдлийг SQLite өгөгдлийн санд хадгална."""
    conn = sqlite3.connect(DB_PATH)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for row in records:
        conn.execute("""
            INSERT INTO performance_records
              (uploaded_at, filename, officer_name, strategi_goal, activity_direction, dd, action,
               indicator, base_level, first_target, last_target, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            now,
            filename,
            row.get("Албан хаагч", ""),
            row.get("Стратегийн зорилт", ""),
            row.get("Үйл ажиллагааны чиглэл", ""),
            row.get("Д/д", ""),
            row.get("Зорилтыг хэрэгжүүлэх арга хэмжээ", ""),
            row.get("Шалгуур үзүүлэлт", ""),
            row.get("Суурь түвшин", ""),
            row.get("Хүрэх түвшин (Эхний хагас)", ""),
            row.get("Хүрэх түвшин (Сүүлийн хагас)", ""),
            row.get("Эхлэх хугацаа", ""),
            row.get("Дуусах хугацаа", ""),
        ))
    conn.commit()
    conn.close()

init_db()  # Апп эхлэхэд өгөгдлийн санг бэлдэнэ
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(title="Монгол Хэлний PDF Хүснэгт Ангилах Систем", version="2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", response_class=HTMLResponse)
async def get_index():
    html_path = Path("static/index.html")
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h2>static/index.html олдохгүй байна</h2>")

@app.get("/health")
async def health():
    categories = LABEL_NAMES if isinstance(LABEL_NAMES, list) else list(LABEL_NAMES.values())
    return {
        "status": "ok",
        "categories": categories
    }

@app.post("/classify_pdf")
async def classify_pdf(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Зөвхөн PDF файл оруулна уу!")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        df = process_pdf(tmp_path)
        records = df.to_dict(orient="records")
        categories = LABEL_NAMES if isinstance(LABEL_NAMES, list) else list(LABEL_NAMES.values())
        # ── Автоматаар SQLite-д хадгална ─────────────────────────────────────
        save_to_db(file.filename, records)
        # ─────────────────────────────────────────────────────────────────────
        return JSONResponse({
            "filename": file.filename,
            "total_rows": len(records),
            "categories": categories,
            "data": records
        })
    except Exception as e:
        raise HTTPException(500, f"Файл боловсруулахад алдаа гарлаа: {str(e)}")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)

@app.post("/export_json")
async def export_json(payload: dict):
    data = payload.get("data", [])
    if not data:
        raise HTTPException(400, "Экспортлох өгөгдөл олдсонгүй")
    
    tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".json", mode="w", encoding="utf-8")
    json.dump(data, tmp_file, ensure_ascii=False, indent=2)
    tmp_file.close()
    return FileResponse(tmp_file.name, media_type="application/json", filename="classified_table.json")

@app.post("/export_csv")
async def export_csv(payload: dict):
    data = payload.get("data", [])
    if not data:
        raise HTTPException(400, "Экспортлох өгөгдөл олдсонгүй")
    
    df = pd.DataFrame(data)
    tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
    df.to_csv(tmp_file.name, index=False, encoding="utf-8-sig")
    return FileResponse(tmp_file.name, media_type="text/csv", filename="classified_table.csv")

@app.post("/export_excel")
async def export_excel(payload: dict):
    data = payload.get("data", [])
    if not data:
        raise HTTPException(400, "Экспортлох өгөгдөл олдсонгүй")
    
    df = pd.DataFrame(data)
    tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
    df.to_excel(tmp_file.name, index=False)
    return FileResponse(tmp_file.name, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename="classified_table.xlsx")

@app.get("/db_stats")
async def db_stats():
    """Өгөгдлийн санд хадгалагдсан нийт мэдээллийн тоог харуулна."""
    conn = sqlite3.connect(DB_PATH)
    total = conn.execute("SELECT COUNT(*) FROM performance_records").fetchone()[0]
    files = conn.execute("SELECT DISTINCT filename FROM performance_records").fetchall()
    conn.close()
    return {
        "db_path": os.path.abspath(DB_PATH),
        "total_records": total,
        "unique_files": [f[0] for f in files]
    }

if __name__ == "__main__":
    import uvicorn
    print("\n[START] Web App running on http://localhost:8000\n")
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
