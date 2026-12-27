"""
مولّد ملف PDF احترافي جاهز للمكتبة لطباعة جميع كروت الهوية (ID Cards) لفريق Easy Way
على ورقة A4 واحدة فقط (وش وظهر — Duplex Long-Edge) بمقاس الكارنيه القياسي CR80 (54×86mm)
مع علامات قص دقيقة (Crop Marks) ورمز QR حقيقي عالي الدقة لكل عضو.
"""

from __future__ import annotations

import html
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from api.services.team import DEFAULT_TEAM_MEMBERS, _build_member_qr_svg  # noqa: E402

ORIGIN = "https://rule-bridge.vercel.app"
UI_DIR = BASE_DIR / "ui"
OUTPUT_PDF = BASE_DIR.parent / "Easy-Way-Team-IDs-Duplex-A4.pdf"
HTML_TMP = BASE_DIR / "data" / "team_ids_duplex_a4.html"


def _file_uri(p: Path) -> str:
    return p.resolve().as_uri()


def _esc(val: str) -> str:
    return html.escape(str(val or ""), quote=True)


def _render_front_card(m: Dict) -> str:
    slug = m["slug"]
    profile_url = f"{ORIGIN}/team/{slug}"
    qr_svg = _build_member_qr_svg(profile_url)
    tpl_uri = _file_uri(UI_DIR / "team" / "id-template.jpg")
    photo_uri = _file_uri(UI_DIR / m["photo_url"])
    skills = list(m["skills"])[:4]
    name_cls = "is-compact" if len(m["name_en"]) > 15 else ""
    title_cls = "is-compact" if len(m["title_en"]) > 22 else ""

    skills_html = "".join(f'<div class="id-skill">{_esc(sk)}</div>' for sk in skills)
    return f"""
      <div class="slot">
        <span class="crop tl"></span><span class="crop tr"></span>
        <span class="crop bl"></span><span class="crop br"></span>
        <div class="card front-card" dir="ltr">
          <img class="bg-img" src="{tpl_uri}" alt="" />
          <div class="photo-circle"><img src="{photo_uri}" alt="" /></div>
          <div class="name-box">
            <div class="name-en {name_cls}">{_esc(m["name_en"])}</div>
            <div class="name-ar" dir="rtl">{_esc(m["name_ar"])}</div>
          </div>
          <div class="role-en {title_cls}">{_esc(m["title_en"])}</div>
          <div class="role-ar" dir="rtl">{_esc(m["title_ar"])}</div>
          <div class="skills-row">{skills_html}</div>
          <div class="front-qr">{qr_svg}</div>
        </div>
      </div>"""


BACK_ROLE_SUMMARIES: Dict[str, str] = {
    "emad-nagy": "قيادة فريق Easy Way وتصميم معمارية RULE BRIDGE الخلفية والذكاء الاصطناعي الهجين (FastAPI + Gemini AI + Neon PostgreSQL) والنشر السحابي وتطبيق Flutter.",
    "shaza-mohamed": "اختبار جميع مسارات المنصة وضمان الجودة (E2E QA)، فحص دقة رموز الـ QR وطباعة الشهادات والـ CV، وتتبع الأخطاء ومراجعة اختبارات الـ API.",
    "retaj-eid": "تصميم وتطوير الواجهات العربية RTL وتجربة المستخدم (UI/UX)، شاشة الدخول المقسّمة، قوالب الـ CV والشهادات، وأدوات إتاحة الوصول.",
    "jannat-mohamed": "تطوير خدمات الـ REST API للوظائف وبوابة الشركات الموثّقة B2B، تنظيم قواعد البيانات وترتيب المرشحين ATS وتصدير تقارير Excel.",
    "malak-hamada": "إعداد وتدقيق قاعدة معرفة الأوراق الرسمية ومسوغات التعيين في مصر، تنظيم خرائط التعلم وبنوك أسئلة الاختبارات ودعم بيانات المستشار الذكي.",
}


def _render_back_card(m: Dict) -> str:
    slug = m["slug"]
    profile_url = f"{ORIGIN}/team/{slug}"
    short_url = f"rule-bridge.vercel.app/team/{slug}"
    qr_svg = _build_member_qr_svg(profile_url)
    role_summary = BACK_ROLE_SUMMARIES.get(slug) or m["project_role"][:150]

    return f"""
      <div class="slot">
        <span class="crop tl"></span><span class="crop tr"></span>
        <span class="crop bl"></span><span class="crop br"></span>
        <div class="card back-card" dir="rtl">
          <div class="back-top">
            <div class="back-top-row">
              <span class="back-brand" dir="ltr">Easy Way</span>
              <span class="back-code" dir="ltr">{_esc(m["member_code"])}</span>
            </div>
            <div class="back-sub-en" dir="ltr">DEVELOPMENT TEAM · RULE BRIDGE</div>
          </div>

          <div class="back-body">
            <div class="back-identity">
              <div class="back-name-en" dir="ltr">{_esc(m["name_en"])}</div>
              <div class="back-name-ar">{_esc(m["name_ar"])} · {_esc(m["title_ar"])}</div>
            </div>

            <div class="back-role-box">
              <div class="back-role-lbl">الدور في مشروع RULE BRIDGE</div>
              <div class="back-role-txt">{_esc(role_summary)}</div>
            </div>

            <div class="back-qr-block">
              <div class="back-qr-frame">{qr_svg}</div>
              <div class="back-qr-cap">امسح الرمز لعرض الملف الرسمي</div>
              <div class="back-qr-url" dir="ltr">{_esc(short_url)}</div>
            </div>
          </div>

          <div class="back-foot">
            <div>مدرسة الأورمان الثانوية لتكنولوجيا الحاسبات والإلكترونيات بالمعادي</div>
            <div class="back-foot-note">بطاقة هوية رسمية لفريق التطوير — يُرجى المسح للتحقق</div>
          </div>
        </div>
      </div>"""


def _render_empty_slot() -> str:
    return '<div class="slot is-empty"></div>'


def build_html() -> str:
    cairo_uri = _file_uri(UI_DIR / "fonts" / "Cairo-VF.ttf")
    members = list(DEFAULT_TEAM_MEMBERS)

    # شبكة 3 أعمدة × صفين = 6 خانات على ورقة A4 واحدة (كل الـ 5 أعضاء على ورقة واحدة!)
    # الصف الأول: [0, 1, 2]  |  الصف الثاني: [3, 4, None]
    front_grid: List[Optional[Dict]] = [
        members[0] if len(members) > 0 else None,
        members[1] if len(members) > 1 else None,
        members[2] if len(members) > 2 else None,
        members[3] if len(members) > 3 else None,
        members[4] if len(members) > 4 else None,
        members[5] if len(members) > 5 else None,
    ]

    # للطباعة وش وظهر (Duplex Long-Edge Flip — قلب الورقة مثل الكتاب):
    # اليسار واليمين ينعكسان في كل صف: [Col 2, Col 1, Col 0]
    back_grid: List[Optional[Dict]] = [
        front_grid[2], front_grid[1], front_grid[0],
        front_grid[5], front_grid[4], front_grid[3],
    ]

    front_slots_html = "".join(_render_front_card(m) if m else _render_empty_slot() for m in front_grid)
    back_slots_html = "".join(_render_back_card(m) if m else _render_empty_slot() for m in back_grid)

    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<title>Easy Way Team IDs — Duplex A4 Print Ready (54x86mm)</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@500;600;700&family=Inter:wght@600;700;800&display=swap" />
<style>
@font-face {{
  font-family: "CairoLocal";
  src: url("{cairo_uri}") format("truetype");
  font-weight: 400 800;
}}
@page {{
  size: A4 portrait;
  margin: 0;
}}
* {{
  box-sizing: border-box;
  -webkit-print-color-adjust: exact !important;
  print-color-adjust: exact !important;
}}
html, body {{
  margin: 0;
  padding: 0;
  background: #ffffff;
  font-family: "IBM Plex Sans Arabic", "CairoLocal", "Segoe UI", sans-serif;
}}

/* صفحة A4 بمقاس حقيقي 210x297mm وهوامش متماثلة 100% يمين=يسار وأعلى=أسفل لتطابق الوش والظهر بالملّي */
.sheet {{
  position: relative;
  width: 210mm;
  height: 297mm;
  padding: 54.5mm 16mm;
  page-break-after: always;
  break-after: page;
  overflow: hidden;
  background: #ffffff;
}}
.sheet:last-child {{
  page-break-after: auto;
  break-after: auto;
}}
.sheet-header {{
  position: absolute;
  top: 14mm;
  left: 16mm;
  right: 16mm;
  text-align: center;
  color: #334155;
  font-size: 9pt;
  font-weight: 600;
  border-bottom: 0.25mm dashed #cbd5e1;
  padding-bottom: 3mm;
}}
.sheet-footer {{
  position: absolute;
  bottom: 14mm;
  left: 16mm;
  right: 16mm;
  text-align: center;
  color: #64748b;
  font-size: 8pt;
  font-weight: 500;
}}

/* الشبكة LTR ثابتة علشان ترتيب الأعمدة 0-1-2 على الوش و2-1-0 على الظهر يكون مضبوط 100% */
.cards-grid {{
  direction: ltr;
  display: grid;
  grid-template-columns: repeat(3, 54mm);
  grid-template-rows: repeat(2, 86mm);
  column-gap: 8mm;
  row-gap: 16mm;
  width: 178mm;
  height: 188mm;
}}
.slot {{
  position: relative;
  width: 54mm;
  height: 86mm;
}}
.slot.is-empty {{
  visibility: hidden;
}}

/* علامات القص الاحترافية (Hairline Crop Marks) للمكتبة */
.crop {{
  position: absolute;
  width: 3.5mm;
  height: 3.5mm;
  pointer-events: none;
}}
.crop.tl {{ top: -2.2mm; left: -2.2mm; border-top: 0.25mm solid #0f172a; border-left: 0.25mm solid #0f172a; }}
.crop.tr {{ top: -2.2mm; right: -2.2mm; border-top: 0.25mm solid #0f172a; border-right: 0.25mm solid #0f172a; }}
.crop.bl {{ bottom: -2.2mm; left: -2.2mm; border-bottom: 0.25mm solid #0f172a; border-left: 0.25mm solid #0f172a; }}
.crop.br {{ bottom: -2.2mm; right: -2.2mm; border-bottom: 0.25mm solid #0f172a; border-right: 0.25mm solid #0f172a; }}

.card {{
  position: relative;
  width: 54mm;
  height: 86mm;
  overflow: hidden;
  border: 0.18mm solid #cbd5e1;
  background: #ffffff;
}}

/* =================== الوش (Front — القالب الرسمي Easy Way) =================== */
.front-card {{
  container-type: inline-size;
}}
.bg-img {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: fill;
  display: block;
}}
.photo-circle {{
  position: absolute;
  left: 3.35%;
  top: 44.15%;
  width: 36.1%;
  height: 24.07%;
  border-radius: 50%;
  overflow: hidden;
  background: #e2e8f0;
  z-index: 2;
}}
.photo-circle img {{
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 14%;
  display: block;
}}
.name-box {{
  position: absolute;
  left: 41.2%;
  right: 4.2%;
  top: 47.46%;
  height: 9.96%;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 0 2%;
  gap: 0.35mm;
}}
.name-en {{
  font-family: "Inter", system-ui, sans-serif;
  font-size: 2.52mm;
  font-weight: 800;
  line-height: 1.05;
  color: #ffffff;
  white-space: nowrap;
}}
.name-en.is-compact {{
  font-size: 2.15mm;
}}
.name-ar {{
  font-family: "IBM Plex Sans Arabic", "CairoLocal", sans-serif;
  font-size: 2.65mm;
  font-weight: 700;
  line-height: 1.1;
  color: #e0f2fe;
  white-space: nowrap;
}}
.role-en {{
  position: absolute;
  left: 42.4%;
  width: 40.6%;
  top: 58.66%;
  height: 5.08%;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  font-family: "Inter", system-ui, sans-serif;
  font-size: 1.85mm;
  font-weight: 700;
  color: #062147;
  white-space: nowrap;
}}
.role-en.is-compact {{
  font-size: 1.40mm;
}}
.role-ar {{
  position: absolute;
  left: 41.2%;
  right: 4.4%;
  top: 63.85%;
  height: 3.95%;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  font-family: "IBM Plex Sans Arabic", "CairoLocal", sans-serif;
  font-size: 1.92mm;
  font-weight: 700;
  color: #062147;
  white-space: nowrap;
}}
.skills-row {{
  position: absolute;
  left: 4.4%;
  right: 4.4%;
  top: 77.45%;
  height: 4.7%;
  z-index: 2;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  align-items: start;
  gap: 1.6mm;
  text-align: center;
}}
.id-skill {{
  font-family: "Inter", system-ui, sans-serif;
  font-size: 1.18mm;
  font-weight: 700;
  color: #062147;
  line-height: 1.15;
  word-break: break-word;
}}
.front-qr {{
  position: absolute;
  left: 5.95%;
  top: 84.85%;
  width: 19.3%;
  height: 12.6%;
  z-index: 3;
  background: #ffffff;
  border-radius: 1.1mm;
  padding: 0.35mm;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.front-qr svg, .back-qr-frame svg {{
  width: 100%;
  height: 100%;
  display: block;
  shape-rendering: crispEdges;
}}

/* =================== الظهر (Back — تصميم متناسق فاخر + QR كبير واضح) =================== */
.back-card {{
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background: linear-gradient(180deg, #f8fbff 0%, #ffffff 55%, #f0f9ff 100%);
}}
.back-top {{
  background: linear-gradient(135deg, #061838 0%, #0d366f 62%, #0284c7 100%);
  color: #ffffff;
  padding: 3.4mm 3.6mm 2.8mm;
  border-bottom: 0.7mm solid #38bdf8;
}}
.back-top-row {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2mm;
}}
.back-brand {{
  font-family: "Inter", sans-serif;
  font-size: 3.2mm;
  font-weight: 800;
  letter-spacing: 0.02em;
  color: #ffffff;
}}
.back-code {{
  font-family: "Inter", sans-serif;
  font-size: 2.1mm;
  font-weight: 700;
  color: #061838;
  background: #7dd3fc;
  padding: 0.5mm 1.8mm;
  border-radius: 999px;
}}
.back-sub-en {{
  margin-top: 0.8mm;
  font-family: "Inter", sans-serif;
  font-size: 1.55mm;
  font-weight: 600;
  letter-spacing: 0.08em;
  color: #bae6fd;
  text-align: center;
}}
.back-body {{
  flex: 1 1 auto;
  padding: 2.8mm 3.4mm 2mm;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: space-between;
  gap: 2mm;
}}
.back-identity {{
  width: 100%;
  text-align: center;
  padding-bottom: 1.6mm;
  border-bottom: 0.25mm solid #dbeafe;
}}
.back-name-en {{
  font-family: "Inter", sans-serif;
  font-size: 2.5mm;
  font-weight: 800;
  color: #062147;
  line-height: 1.15;
}}
.back-name-ar {{
  margin-top: 0.5mm;
  font-size: 2.1mm;
  font-weight: 700;
  color: #0369a1;
  line-height: 1.25;
}}
.back-role-box {{
  width: 100%;
  background: #ffffff;
  border: 0.25mm solid #bfdbfe;
  border-radius: 2mm;
  padding: 2mm 2.4mm;
  text-align: right;
}}
.back-role-lbl {{
  font-size: 1.9mm;
  font-weight: 700;
  color: #1d4ed8;
  margin-bottom: 0.8mm;
}}
.back-role-txt {{
  font-size: 1.72mm;
  font-weight: 500;
  color: #334155;
  line-height: 1.48;
}}
.back-qr-block {{
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 0.8mm;
}}
.back-qr-frame {{
  width: 22mm;
  height: 22mm;
  background: #ffffff;
  border: 0.35mm solid #93c5fd;
  border-radius: 2mm;
  padding: 0.6mm;
}}
.back-qr-cap {{
  font-size: 1.85mm;
  font-weight: 700;
  color: #062147;
}}
.back-qr-url {{
  font-family: "Inter", sans-serif;
  font-size: 1.45mm;
  font-weight: 600;
  color: #1d4ed8;
}}
.back-foot {{
  background: #061838;
  color: #e0f2fe;
  padding: 2.2mm 2.6mm;
  text-align: center;
  font-size: 1.6mm;
  font-weight: 600;
  line-height: 1.35;
  border-top: 0.5mm solid #0284c7;
}}
.back-foot-note {{
  font-size: 1.38mm;
  color: #93c5fd;
  margin-top: 0.35mm;
}}
</style>
</head>
<body>
  <section class="sheet">
    <div class="sheet-header">
      الوجه الأمامي (Page 1 — Front) · Easy Way Development Team · جميع الكروت الـ 5 على ورقة A4 واحدة (مقاس الكارنيه القياسي 54×86mm)
    </div>
    <div class="cards-grid">{front_slots_html}</div>
    <div class="sheet-footer">
      إعدادات الطباعة للمكتبة: Scale = 100% (Actual Size) · طباعة وش وظهر (Double-Sided: Flip on Long Edge) · قصّ على العلامات
    </div>
  </section>

  <section class="sheet">
    <div class="sheet-header">
      الوجه الخلفي (Page 2 — Back · معكوس أفقيًا تلقائيًا لتطابق الطباعة وش وظهر بالملّي مع الوجه الأمامي)
    </div>
    <div class="cards-grid">{back_slots_html}</div>
    <div class="sheet-footer">
      كل ظهر يطابق تمامًا الكارنيه المقابل له في الصفحة الأولى عند الطباعة على وجهين (Flip on Long Edge)
    </div>
  </section>
</body>
</html>"""


def main() -> None:
    HTML_TMP.parent.mkdir(parents=True, exist_ok=True)
    HTML_TMP.write_text(build_html(), encoding="utf-8")

    browsers = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    browser = next((b for b in browsers if b.exists()), None)
    if not browser:
        raise RuntimeError("Neither Chrome nor Edge found for headless PDF export.")

    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=6000",
        f"--print-to-pdf={OUTPUT_PDF}",
        _file_uri(HTML_TMP),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0 or not OUTPUT_PDF.exists():
        raise RuntimeError(f"PDF export failed ({res.returncode}): {res.stderr}")
    print(f"PDF_CREATED: {OUTPUT_PDF} ({OUTPUT_PDF.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
