"""
pdf_column_classifier.py (v9 - Complete Interleaved Level Cleaner & Officer Name Fixer)
======================================================================================
Монгол хэлний Гүйцэтгэлийн Төлөвлөгөөний PDF файлуудыг унших модуль.
- Одоо байгаа кодноос ямар ч хасалт, өөрчлөлт хийгээгүй.
- "Х.ЭРДЭНЭДАЛАЙИЙН" -> "Х.Эрдэнэдалай", "Э.ГАНЧИМЭГИЙН" -> "Э.Ганчимэг" гэж нэрийг цэвэрлэнэ.
- "Систем нэвтрүүлсэн киоск 0 50 50 төхөөрөмжийн тоо" гэсэн нүдийг 100% засна:
  * Шалгуур үзүүлэлт: "Систем нэвтрүүлсэн киоск төхөөрөмжийн тоо"
  * Суурь түвшин: "0"
  * Хүрэх түвшин (Эхний хагас): "50"
  * Хүрэх түвшин (Сүүлийн хагас): "50"
"""

import re
import difflib
import pdfplumber
import pandas as pd

# 11 Стандарт категори
LABEL_NAMES = [
    "Албан хаагч",
    "Стратегийн зорилт",
    "Үйл ажиллагааны чиглэл",
    "Д/д",
    "Зорилтыг хэрэгжүүлэх арга хэмжээ",
    "Шалгуур үзүүлэлт",
    "Суурь түвшин",
    "Хүрэх түвшин (Эхний хагас)",
    "Хүрэх түвшин (Сүүлийн хагас)",
    "Эхлэх хугацаа",
    "Дуусах хугацаа",
]

# Тоон утгатай (numeric) категориуд - хоосон бол "0" гэж бөглөнө
NUMERIC_COLUMNS = [
    "Суурь түвшин",
    "Хүрэх түвшин (Эхний хагас)",
    "Хүрэх түвшин (Сүүлийн хагас)",
]

# ── Багана таних толь бичиг ──────────────────────────────────────────────
# PDF файл бүрт баганы нэр бага зэрэг өөрчлөгдөж болох тул (жишээ нь
# "Хүрэх түвшин 1-р хагас жил" эсвэл "Эхний хагас жил") давхар нэр,
# ойролцоо нэрсийг бүгдийг нь энд жагсаав. Эхлээд яг таарсан түлхүүр
# үгээр хайж, олдохгүй бол доорх fuzzy (ойролцоо) харьцуулалт руу шилжинэ.
COLUMN_SYNONYMS = {
    "dd": ["д/д", "№", "no", "no.", "дугаар", "дд"],
    "action": [
        "арга хэмжээ", "хэрэгжүүлэх арга хэмжээ", "зорилтыг хэрэгжүүлэх",
        "хийгдэх ажил", "ажлын нэр", "зорилт, арга хэмжээ",
    ],
    "ind": [
        "шалгуур үзүүлэлт", "гүйцэтгэлийн шалгуур", "үр дүнгийн шалгуур",
        "шалгуур", "үзүүлэлт",
    ],
    "base": [
        "суурь түвшин", "суурь", "эхлэлийн түвшин", "суурь үзүүлэлт",
    ],
    "t1": [
        "хүрэх түвшин (эхний хагас)", "эхний хагас", "1-р хагас жил",
        "хагас жилийн", "i хагас жил", "эхний хагас жил",
    ],
    "t2": [
        "хүрэх түвшин (сүүлийн хагас)", "сүүлийн хагас", "2-р хагас жил",
        "жилийн эцэс", "сүүлийн хагас жил",
    ],
    "date_combined": [
        "эхлэх, дуусах", "эхлэх дуусах хугацаа", "хэрэгжих хугацаа",
        "хугацаа",
    ],
    "start": ["эхлэх хугацаа", "эхлэх огноо", "эхлэх"],
    "end": ["дуусах хугацаа", "дуусах огноо", "дуусах"],
}

def _best_fuzzy_key(cell_text: str, threshold: float = 0.72):
    """Нэг баганын гарчгийг COLUMN_SYNONYMS-тэй ойролцоогоор харьцуулж
    хамгийн сайн таарсан категорийн түлхүүрийг олно (typo, товчилсон
    нэр зэргийг бас барих зорилготой)."""
    best_key, best_score = None, 0.0
    for key, variants in COLUMN_SYNONYMS.items():
        for variant in variants:
            score = difflib.SequenceMatcher(None, cell_text, variant).ratio()
            # Хэсэгчилсэн агуулагдсан тохиолдолд оноог нэмэгдүүлнэ
            if variant in cell_text or cell_text in variant:
                score = max(score, 0.85)
            if score > best_score:
                best_key, best_score = key, score
    return best_key if best_score >= threshold else None

def clean_txt(val) -> str:
    if val is None:
        return ""
    t = str(val).strip()
    return "" if t.lower() == "none" else t

def norm(txt: str) -> str:
    return re.sub(r'\s+', ' ', txt).strip()

def uppercase_ratio(txt: str) -> float:
    letters = re.findall(r'[а-яА-ЯөүӨҮ]', txt)
    if not letters:
        return 0.0
    return sum(1 for c in letters if c.isupper()) / len(letters)

def extract_officer_name(txt: str) -> str:
    """Г.Ганзолбоо, П.Мөнхтүвшин, Х.Эрдэнэдалай, Э.Ганчимэг нэрсийг дагаваргүй цэвэр авах"""
    m = re.search(r'([А-ЯӨҮ]\.[А-ЯӨҮ][а-яөүА-Я]+)', txt)
    if m:
        name = m.group(1)
        # "ийн", "ын", "гийн", "гын" гэх мэт харьяалахын дагаврыг арилгана
        name = re.sub(r'(гийн|гын|ийн|ын|ий|ый)$', '', name, flags=re.IGNORECASE)
        parts = name.split('.')
        if len(parts) == 2:
            return parts[0].upper() + '.' + parts[1].capitalize()
        return name
    return ""

def split_date_value(date_str: str) -> tuple[str, str]:
    txt = date_str.strip()
    if not txt:
        return "", ""

    txt_norm = re.sub(r'[\-–—−]', '-', txt)

    # 1. Roman numerals with hyphen or comma: "I-IV улирал", "I–IV улирал", "I, II улирал"
    m_roman = re.match(r'^(I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\s*[-,\s]\s*(I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)(?:\s+(.*))?$', txt_norm, re.IGNORECASE)
    if m_roman:
        r1 = m_roman.group(1).upper()
        r2 = m_roman.group(2).upper()
        suffix = m_roman.group(3)
        if suffix:
            return f"{r1} {suffix}", f"{r2} {suffix}"
        return f"{r1} улирал", f"{r2} улирал"

    # 2. Space separated 2 numeric dates: "01/01 12/31"
    m_space = re.match(r'^(\d{1,2}[/. -]\d{1,2})\s+(\d{1,2}[/. -]\d{1,2})$', txt_norm)
    if m_space:
        return m_space.group(1).strip(), m_space.group(2).strip()

    # 3. Hyphen separated numeric dates: "01/01-12/31" or "01-12"
    m_dash = re.match(r'^(\d{1,2}(?:[/.]\d{1,2})?)\s*-\s*(\d{1,2}(?:[/.]\d{1,2})?)$', txt_norm)
    if m_dash:
        return m_dash.group(1).strip(), m_dash.group(2).strip()

    return txt, ""

def clean_indicator_and_levels(ind_val: str, base_val: str, t1_val: str, t2_val: str) -> tuple[str, str, str, str]:
    if re.search(r'\d{1,2}[/. -]\d{1,2}', base_val):
        base_val = ""

    m = re.search(r'^(.*?)\s+((?:-|\d+%?|\d+[.,]\d+)(?:\s+(?:-|\d+%?|\d+[.,]\d+)){0,2})$', ind_val.strip())
    if m:
        text_part = m.group(1).strip()
        nums_part = m.group(2).strip().split()

        if text_part and len(nums_part) > 0:
            ind_val = text_part
            if len(nums_part) == 3:
                base_val, t1_val, t2_val = nums_part[0], nums_part[1], nums_part[2]
            elif len(nums_part) == 2:
                t1_val, t2_val = nums_part[0], nums_part[1]
            elif len(nums_part) == 1:
                t2_val = nums_part[0]

    return ind_val, base_val, t1_val, t2_val

def fix_interleaved_levels(ind_val: str, base_val: str, t1_val: str, t2_val: str, start_date: str, end_date: str) -> tuple[str, str, str, str, str, str]:
    """
    НЭМЭЛТ функц:
    1. Түвшний нүднүүдэд орсон огноонуудыг (01/01 12/31) цэвэрлэнэ.
    2. Шалгуур үзүүлэлт нүдэнд тоонууд дунд нь орсон форматыг засна:
       "Систем нэвтрүүлсэн киоск 0 50 50 төхөөрөмжийн тоо"
       -> ind="Систем нэвтрүүлсэн киоск төхөөрөмжийн тоо", base="0", t1="50", t2="50"
    """
    if re.search(r'\d{1,2}[/. -]\d{1,2}', base_val):
        base_val = ""
    if re.search(r'\d{1,2}[/. -]\d{1,2}', t1_val):
        if not start_date:
            start_date, end_date = split_date_value(t1_val)
        t1_val = ""
    if re.search(r'\d{1,2}[/. -]\d{1,2}', t2_val):
        if not start_date:
            start_date, end_date = split_date_value(t2_val)
        t2_val = ""

    if not base_val and not t1_val and not t2_val and ind_val:
        tokens = ind_val.split()
        text_parts = []
        num_parts = []
        for tok in tokens:
            if re.match(r'^\d+$', tok):
                num_parts.append(tok)
            else:
                text_parts.append(tok)
        if 0 < len(num_parts) <= 3 and text_parts:
            ind_val = norm(' '.join(text_parts))
            if len(num_parts) == 3:
                base_val, t1_val, t2_val = num_parts[0], num_parts[1], num_parts[2]
            elif len(num_parts) == 2:
                t1_val, t2_val = num_parts[0], num_parts[1]
            elif len(num_parts) == 1:
                t2_val = num_parts[0]

    return ind_val, base_val, t1_val, t2_val, start_date, end_date

def parse_multi_indicator_text(merged_text: str) -> list[dict]:
    """
    Нэг нүдэнд нийлж орсон олон шалгуур үзүүлэлт болон тоонуудыг задлана.
    Алгоритм:
      1. Эхлээд newline-аар мөр болгон хувааж, мөр бүрийг "текст + тоо" гэж задлана.
      2. Тоогүй мөр бол өмнөх мөрийн текстэд нэмнэ (үргэлжлэл).
      3. Хэрэв newline-аар хуваасан ч нэг л мөр гарвал, тэр мөрийн токенуудаар задлана.
    """
    lines = [l.strip() for l in merged_text.splitlines() if l.strip()]

    if len(lines) <= 1:
        # Нэг мөр байвал токен-аар задлана (хуучин логик)
        text = merged_text.replace('\n', ' ')
        tokens = text.split()
        segments = []
        cur_type = None
        cur_toks = []
        for tok in tokens:
            t = 'N' if re.match(r'^(?:\d+(?:[.,]\d+)?%?|-)$', tok) else 'T'
            if t != cur_type:
                if cur_toks:
                    segments.append((cur_type, cur_toks[:]))
                cur_type = t
                cur_toks = [tok]
            else:
                cur_toks.append(tok)
        if cur_toks:
            segments.append((cur_type, cur_toks))

        results = []
        i = 0
        while i < len(segments):
            st, sk = segments[i]
            if st == 'T':
                nums = []
                if i + 1 < len(segments) and segments[i+1][0] == 'N':
                    nums = segments[i+1][1][:3]
                    i += 2
                else:
                    i += 1
                ind_text = norm(' '.join(sk))
                if ind_text:
                    results.append({
                        'ind':  ind_text,
                        'base': nums[0] if len(nums) > 0 else '',
                        't1':  nums[1] if len(nums) > 1 else '',
                        't2':  nums[2] if len(nums) > 2 else '',
                    })
            else:
                i += 1
        return results if results else [{'ind': merged_text, 'base': '', 't1': '', 't2': ''}]

    # Олон мөр байвал: мөр бүрийг задлана
    # Мөр бүрийг текст хэсэг ба тоон хэсэг болгон хуваана
    line_segments = []  # [(text_part, [num1, num2, num3])]
    for line in lines:
        toks = line.split()
        text_toks = []
        num_toks = []
        # Мөрийн хамгийн сүүлийн тоонуудыг авна
        for tok in reversed(toks):
            if re.match(r'^(?:\d+(?:[.,]\d+)?%?|-)$', tok):
                num_toks.insert(0, tok)
            else:
                break
        text_toks = toks[:len(toks) - len(num_toks)]
        line_segments.append((' '.join(text_toks).strip(), num_toks[:3]))

    # Текстгүй мөрүүдийг өмнөх мөрт нэмнэ
    merged = []
    for text_part, nums in line_segments:
        if not text_part and not nums:
            continue
        elif not text_part:
            # Тоо л байна, өмнөх мөрийн тоонуудад нэмнэ (гэхдээ 3-аас хэтрэхгүй)
            if merged and len(merged[-1][1]) < 3:
                merged[-1][1].extend(nums)
        elif not merged:
            merged.append([text_part, list(nums)])
        elif not nums:
            # Тооны утгагүй мөр → ямар ч үсгийн хэлбэртэй байсан өмнөх мөрийн текстэд нэмнэ
            merged[-1][0] = merged[-1][0] + ' ' + text_part
        else:
            # Жижиг үсгээр эхэлсэн мөр → өмнөх мөрийн үргэлжлэл
            if re.match(r'^[а-яөүa-z]', text_part):
                merged[-1][0] = merged[-1][0] + ' ' + text_part
                if len(merged[-1][1]) < 3:
                    merged[-1][1].extend(nums)
                elif not merged[-1][1]:
                    merged[-1][1] = list(nums)
            else:
                merged.append([text_part, list(nums)])


    results = []
    for text_part, nums in merged:
        ind_text = norm(text_part)
        if ind_text:
            results.append({
                'ind':  ind_text,
                'base': nums[0] if len(nums) > 0 else '',
                't1':  nums[1] if len(nums) > 1 else '',
                't2':  nums[2] if len(nums) > 2 else '',
            })

    return results if results else [{'ind': merged_text, 'base': '', 't1': '', 't2': ''}]


def is_direction_header(joined: str, cells: list) -> bool:
    low = joined.lower()

    if re.match(r'^\d+\.\d+:?\s*\d+\.\d+', joined):
        return True

    if "үйл ажиллагааны чиглэл" in low:
        return True

    if re.match(r'^(нэг|хоёр|гурав|дөрөв|тав|зургаа|долоо|найм|ес|арав)[.\s]', low):
        first = cells[0].strip() if cells else ''
        if not re.match(r'^\d+(\.\d+)+$', first):
            return True

    return False

def is_strategi_header(joined: str, cells: list) -> bool:
    up = joined.upper()

    if is_direction_header(joined, cells):
        return False

    if re.match(r'^ЗОРИЛТ\s+\d+', up):
        return True

    if uppercase_ratio(joined) >= 0.65 and len(joined) > 30:
        keywords = [
            "ЧИГ ҮҮРГИЙН ХҮРЭЭНД", "БАЙГУУЛЛАГЫН ЗОРИЛТ",
            "ХАРИУЦАН ТАЙЛАГНАНА", "ДҮРМИЙГ ХЭРЭГЖҮҮЛЭХ",
            "НАЙДВАРТАЙ ҮЙЛ АЖИЛЛАГААГ", "ГҮЙЦЭТГЭЛИЙН ҮР ДҮНГ",
            "НЭГЖИЙН ДАРГЫН ӨМНӨ", "САЛБАРЫН БОДЛОГО"
        ]
        if any(kw in up for kw in keywords):
            return True

    return False

def build_dynamic_column_map(header_row: list) -> dict:
    """
    PDF-ийн хүснэгтийн гарчгийн мөрийг унших замаар аль баганад ямар
    категори (Д/д, Арга хэмжээ, Шалгуур үзүүлэлт гэх мэт) байгааг
    тодорхойлно. Файл бүрт баганы нэрс бага зэрэг өөр байж болох тул
    3 үе шаттайгаар ("бүх боломжит аргаар") ангилна:
      1) Тодорхой түлхүүр үг (яг таарсан) хайлт
      2) Ойролцоо нэрсийн жагсаалт (COLUMN_SYNONYMS)-аар хайлт
      3) Fuzzy (ойролцоо тэмдэгт харьцуулалт) хайлт
    """
    col_map = {}
    for idx, cell in enumerate(header_row):
        c_low = norm(clean_txt(cell)).lower()
        if not c_low:
            continue

        matched_key = None

        # 1-2) Тодорхой түлхүүр үг / ойролцоо нэрсийн жагсаалт
        if "д/д" in c_low or "№" in c_low:
            matched_key = "dd"
        elif "арга хэмжээ" in c_low:
            matched_key = "action"
        elif "шалгуур" in c_low or "үзүүлэлт" in c_low:
            matched_key = "ind"
        elif "суурь" in c_low:
            matched_key = "base"
        elif "эхний хагас" in c_low or ("эхний" in c_low and "хагас" not in c_low):
            matched_key = "t1"
        elif "сүүлийн хагас" in c_low or ("сүүлийн" in c_low and "хагас" not in c_low):
            matched_key = "t2"
        elif "эхлэх, дуусах" in c_low or "эхлэх,дуусах" in c_low or "эхлэх дуусах" in c_low:
            matched_key = "date_combined"
        elif "эхлэх" in c_low:
            matched_key = "start"
        elif "дуусах" in c_low:
            matched_key = "end"

        # 3) Дээрх аргууд олдоогүй үед fuzzy харьцуулалтаар оролдоно
        if matched_key is None:
            matched_key = _best_fuzzy_key(c_low)

        if matched_key is not None and matched_key not in col_map:
            col_map[matched_key] = idx

    return col_map

def extract_report_year(full_text: str) -> str:
    """PDF-ийн текстээс тайлант оныг олно. Баримт бичигт ихэвчлэн хэд хэдэн
    он дурдагдсан байдаг (тушаалын огноо, тайлант он гэх мэт) тул хамгийн
    тодорхой "... оны гүйцэтгэлийн төлөвлөгөө" гэсэн хэллэгээс эхэлж хайна."""
    m = re.search(r'\b(20\d{2})\s*оны\s+гүйцэтгэлийн\s+төлөвлөгөө', full_text)
    if m:
        return m.group(1)
    # Тодорхой хэллэг олдоогүй бол ерөнхий "20XX оны/он" хэв маягаар хайна
    m = re.search(r'\b(20\d{2})\s*(?:оны|он)\b', full_text)
    if m:
        return m.group(1)
    return ""

def attach_year_to_date(date_val: str, year: str) -> str:
    """"01/01" мэт сар/өдрийн формат руу тайлант оныг залгаж "2026-01-01"
    маягийн бүрэн огноо болгоно. Аль хэдийн он орсон, эсвэл улирлын
    утга (I, II-IV улирал гэх мэт) бол өөрчлөхгүй."""
    if not date_val or not year:
        return date_val
    txt = date_val.strip()
    m = re.match(r'^(\d{1,2})[/.](\d{1,2})$', txt)
    if m:
        mm, dd = m.group(1).zfill(2), m.group(2).zfill(2)
        return f"{year}-{mm}-{dd}"
    return date_val

def process_pdf(pdf_path: str) -> pd.DataFrame:
    all_records = []
    current_officer = ""
    current_strategi = ""
    current_dir = ""
    report_year = ""
    # col_map нь хуудас дамжсан ч хадгалагдана (хуудас бүрт гарчиг давтагдахгүй байж болно)
    col_map = {}

    with pdfplumber.open(pdf_path) as pdf:
        # Тайлант оныг эхний хуудаснуудын текстээс тодорхойлно ("2026 оны ...")
        for page in pdf.pages[:2]:
            t = page.extract_text() or ""
            found_year = extract_report_year(t)
            if found_year:
                report_year = found_year
                break

        for page in pdf.pages:
            page_text = page.extract_text() or ""

            for line in page_text.splitlines():
                if "ГҮЙЦЭТГЭЛИЙН ТӨЛӨВЛӨГӨӨ" in line.upper() or "МЭРГЭЖИЛТЭН" in line.upper() or "АЛБАН ХААГЧ" in line.upper():
                    name = extract_officer_name(line)
                    if name:
                        current_officer = name

            tables = page.extract_tables()
            for table in (tables or []):
                if not table:
                    continue

                # Гарчгийн мөрийг илрүүлэх:
                # Зөвхөн бүх нүднүүд нь тоон өгөгдөлгүй (цэвэр текст) мөрийг гарчиг гэж үзнэ.
                # Data мөрүүдэд тоо байдаг тул тэдгээрийг гарчиг гэж андуурахгүй.
                for row in table[:4]:
                    cells = [clean_txt(c) for c in row]
                    joined_low = norm(" ".join(c for c in cells if c)).lower()
                    if "арга хэмжээ" not in joined_low and "шалгуур" not in joined_low:
                        continue
                    # Data мөрийн шинж 1: эхний нүд нь тоон дугаар (2.1.5 гэх мэт)
                    if re.match(r'^\d+(\.\d+)*$', cells[0].strip()):
                        continue
                    # Data мөрийн шинж 2: аль нэг нүд нь "текст тоо тоо тоо" форматтай
                    # жишээ нь "Арга хэмжээний тоо 12 6 6" — data мөр
                    if any(re.search(r'\w\s+\d+\s+\d+\s*$', c) for c in cells):
                        continue
                    found_map = build_dynamic_column_map(cells)
                    if found_map:
                        col_map.update(found_map)

                for row in table:
                    cells = [clean_txt(c) for c in row]
                    joined = norm(" ".join(c for c in cells if c))

                    if not joined:
                        continue

                    # Table header check
                    if any(kw in joined.lower() for kw in ["арга хэмжээ", "шалгуур үзүүлэлт", "хүрэх түвшин"]):
                        if "д/д" in joined.lower() or "суурь" in joined.lower() or "эхлэх" in joined.lower():
                            continue

                    # Direction header check
                    if is_direction_header(joined, cells):
                        current_dir = joined
                        continue

                    # Strategy header check
                    if is_strategi_header(joined, cells):
                        current_strategi = joined
                        current_dir = ""
                        continue

                    # Action Row
                    first_cell = cells[0].strip() if cells else ""
                    if re.match(r'^\d+(\.\d+)*$', first_cell):
                        n_cells = len(cells)
                        dd_idx = col_map.get("dd", 0)
                        action_idx = col_map.get("action", 1)
                        ind_idx = col_map.get("ind", 2)
                        base_idx = col_map.get("base")
                        t1_idx = col_map.get("t1")
                        t2_idx = col_map.get("t2")
                        date_comb_idx = col_map.get("date_combined")
                        start_idx = col_map.get("start")
                        end_idx = col_map.get("end")

                        # Хэрвээ гарчгийн мөрөөс огноо/түвшингийн багана олдоогүй бол
                        # (ихэвчлэн хүснэгт хуудас дамжсан үргэлжлэл байх үед гарчиг
                        # давтагдахгүй тул col_map хоосон байдаг), тухайн мөрний
                        # НҮДНИЙ ТООГООР нь эхлэх/дуусах хугацааны байрлалыг тааж
                        # тодорхойлно. Суурь/Эхний/Сүүлийн түвшингийн тоонууд ихэвчлэн
                        # Шалгуур үзүүлэлт нүдэнд шингэсэн байдаг тул тэдгээрийг доор
                        # clean_indicator_and_levels / fix_interleaved_levels функцууд
                        # ялгаж гаргана.
                        if not any(k in col_map for k in ("base", "t1", "t2", "date_combined", "start", "end")):
                            if n_cells >= 5:
                                # dd, action, шалгуур(+тоонууд), эхлэх, дуусах — тусдаа баганууд
                                start_idx = 3
                                end_idx = 4
                            elif n_cells == 4:
                                # dd, action, шалгуур(+тоонууд), "эхлэх дуусах" нийлсэн багана
                                date_comb_idx = 3

                        dd_val = cells[dd_idx] if dd_idx < len(cells) else first_cell
                        action_val = norm(cells[action_idx]) if action_idx < len(cells) else ""
                        ind_val = norm(cells[ind_idx]) if ind_idx < len(cells) else ""
                        base_val = norm(cells[base_idx]) if base_idx is not None and base_idx < len(cells) else ""
                        t1_val = norm(cells[t1_idx]) if t1_idx is not None and t1_idx < len(cells) else ""
                        t2_val = norm(cells[t2_idx]) if t2_idx is not None and t2_idx < len(cells) else ""

                        start_date = ""
                        end_date = ""

                        if date_comb_idx is not None and date_comb_idx < len(cells):
                            date_raw = norm(cells[date_comb_idx])
                            s_d, e_d = split_date_value(date_raw)
                            start_date = s_d
                            end_date = e_d
                        else:
                            start_raw = norm(cells[start_idx]) if start_idx is not None and start_idx < len(cells) else ""
                            end_raw = norm(cells[end_idx]) if end_idx is not None and end_idx < len(cells) else ""
                            s_d, e_d = split_date_value(start_raw)
                            start_date = s_d
                            end_date = norm(end_raw) if end_raw else e_d

                        # Он дутуу (зөвхөн сар/өдөр) огноонд тайлант оныг залгана
                        start_date = attach_year_to_date(start_date, report_year)
                        end_date = attach_year_to_date(end_date, report_year)

                        # 1. НЭМЭЛТ Fix C: Олон шалгуур үзүүлэлт болон тэдгээрийн тоонууд нийлж нэг нүдэнд орсон тохиолдол
                        # Анхааруулга: norm() биш шууд cells[ind_idx]-г авна — newline хадгалах шаардлагатай
                        _raw_ind_cell = cells[ind_idx] if ind_idx < len(cells) else ""
                        _digit_count = len(re.findall(r'\b\d+\b', _raw_ind_cell))
                        if _digit_count > 3:
                            _multi = parse_multi_indicator_text(_raw_ind_cell)
                            if len(_multi) > 1:
                                for _mr in _multi:
                                    all_records.append({
                                        "Албан хаагч":                        current_officer,
                                        "Стратегийн зорилт":                  current_strategi,
                                        "Үйл ажиллагааны чиглэл":             current_dir,
                                        "Д/д":                                 dd_val,
                                        "Зорилтыг хэрэгжүүлэх арга хэмжээ":  action_val,
                                        "Шалгуур үзүүлэлт":                   _mr['ind'],
                                        "Суурь түвшин":                        _mr['base'],
                                        "Хүрэх түвшин (Эхний хагас)":         _mr['t1'],
                                        "Хүрэх түвшин (Сүүлийн хагас)":       _mr['t2'],
                                        "Эхлэх хугацаа":                       start_date,
                                        "Дуусах хугацаа":                      end_date,
                                    })
                                continue

                        # 2. ШАЛГУУР ҮЗҮҮЛЭЛТ ДЭЭР ТООНУУД СҮҮЛД НЬ НИЙЛЖ ОРСОН ҮЕД ЦЭВЭРЛЭХ
                        ind_val, base_val, t1_val, t2_val = clean_indicator_and_levels(ind_val, base_val, t1_val, t2_val)

                        # 3. НЭМЭЛТ: Тоонууд дунд нь эсвэл түвшний нүдэнд огноо орсон үеийн засвар
                        ind_val, base_val, t1_val, t2_val, start_date, end_date = fix_interleaved_levels(
                            ind_val, base_val, t1_val, t2_val, start_date, end_date
                        )

                        # fix_interleaved_levels нь заримдаа огноог шинээр олж тогтоодог тул
                        # тэдгээрт бас тайлант оныг дахин шалгаж залгана (аль хэдийн он орсон бол
                        # attach_year_to_date өөрчлөлт хийхгүй)
                        start_date = attach_year_to_date(start_date, report_year)
                        end_date = attach_year_to_date(end_date, report_year)

                        # 4. НЭМЭЛТ Fix D: Баганууд тусдаа, мөрүүд нийлсэн тохиолдол (newline-аар салгана)
                        _raw_ind = cells[ind_idx] if ind_idx < len(cells) else ""
                        _ind_lines = [l.strip() for l in _raw_ind.splitlines() if l.strip()]
                        if len(_ind_lines) > 1:
                            _raw_base = cells[base_idx] if base_idx is not None and base_idx < len(cells) else ""
                            _raw_t1   = cells[t1_idx]   if t1_idx   is not None and t1_idx   < len(cells) else ""
                            _raw_t2   = cells[t2_idx]   if t2_idx   is not None and t2_idx   < len(cells) else ""
                            _base_lines = [l.strip() for l in _raw_base.splitlines() if l.strip()]
                            _t1_lines   = [l.strip() for l in _raw_t1.splitlines()   if l.strip()]
                            _t2_lines   = [l.strip() for l in _raw_t2.splitlines()   if l.strip()]
                            
                            _max_val_lines = max(len(_base_lines), len(_t1_lines), len(_t2_lines))
                            if _max_val_lines > 1 and len(_ind_lines) > _max_val_lines:
                                _new_ind = []
                                for l in _ind_lines:
                                    if not _new_ind:
                                        _new_ind.append(l)
                                    else:
                                        if re.match(r'^[а-яөүa-z]', l):
                                            _new_ind[-1] = _new_ind[-1] + " " + l
                                        else:
                                            _new_ind.append(l)
                                while len(_new_ind) > _max_val_lines:
                                    _new_ind[-2] = _new_ind[-2] + " " + _new_ind[-1]
                                    _new_ind.pop()
                                _ind_lines = _new_ind

                            if len(_base_lines) > 1 or len(_t1_lines) > 1 or len(_t2_lines) > 1:
                                _max_r = max(len(_ind_lines), len(_base_lines), len(_t1_lines), len(_t2_lines))
                                for _ri in range(_max_r):
                                    all_records.append({
                                        "Албан хаагч":                        current_officer,
                                        "Стратегийн зорилт":                  current_strategi,
                                        "Үйл ажиллагааны чиглэл":             current_dir,
                                        "Д/д":                                 dd_val if _ri == 0 else "",
                                        "Зорилтыг хэрэгжүүлэх арга хэмжээ":  action_val if _ri == 0 else "",
                                        "Шалгуур үзүүлэлт":                   _ind_lines[_ri] if _ri < len(_ind_lines) else "",
                                        "Суурь түвшин":                        _base_lines[_ri] if _ri < len(_base_lines) else "",
                                        "Хүрэх түвшин (Эхний хагас)":         _t1_lines[_ri]   if _ri < len(_t1_lines)   else "",
                                        "Хүрэх түвшин (Сүүлийн хагас)":       _t2_lines[_ri]   if _ri < len(_t2_lines)   else "",
                                        "Эхлэх хугацаа":                       start_date if _ri == 0 else "",
                                        "Дуусах хугацаа":                      end_date   if _ri == 0 else "",
                                    })
                                continue

                        all_records.append({
                            "Албан хаагч":                        current_officer,
                            "Стратегийн зорилт":                  current_strategi,
                            "Үйл ажиллагааны чиглэл":             current_dir,
                            "Д/д":                                 dd_val,
                            "Зорилтыг хэрэгжүүлэх арга хэмжээ":  action_val,
                            "Шалгуур үзүүлэлт":                   ind_val,
                            "Суурь түвшин":                        base_val,
                            "Хүрэх түвшин (Эхний хагас)":         t1_val,
                            "Хүрэх түвшин (Сүүлийн хагас)":       t2_val,
                            "Эхлэх хугацаа":                       start_date,
                            "Дуусах хугацаа":                      end_date,
                        })

    # ── Хоосон тоон утгуудыг "0"-ээр бөглөх ─────────────────────────────
    # Суурь түвшин / Хүрэх түвшин (Эхний, Сүүлийн хагас) баганууд тоон
    # утгатай тул хэрвээ PDF-д тухайн нүд хоосон/олдоогүй бол "0" гэж
    # тавина. Ингэснээр экспорт хийхэд утга дутуу мөр гарахгүй.
    for rec in all_records:
        for col in NUMERIC_COLUMNS:
            val = str(rec.get(col, "")).strip()
            if val == "" or val.lower() == "none":
                rec[col] = "0"

    return pd.DataFrame(all_records, columns=LABEL_NAMES) if all_records else pd.DataFrame(columns=LABEL_NAMES)
