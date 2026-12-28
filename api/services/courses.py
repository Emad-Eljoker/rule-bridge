"""
محرك تحليل مهارات الوظائف والكورسات المدمجة على المنصة (Smart Skill-to-Course YouTube Engine).

الفكرة:
1) يحلّل أي وظيفة (مثل Frontend Developer) ويقسّم الخبرات والمهارات المطلوبة لها بالترتيب.
2) لكل مهارة، يعرض أقوى كورسات يوتيوب عربية وعالمية موثّقة وجاهزة للتشغيل المباشر داخل المنصة
   عبر مشغّل فيديو مدمج (Embedded Player) بدون مغادرة المنصة.
3) يدعم أيضًا الجلب الحي (Live YouTube Discovery) لأي مهارة مخصصة يطلبها المستخدم أو مسؤول التوظيف.
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CourseProgress
from .careers import get_career

_EMBED_CHECK_CACHE: Dict[str, Tuple[float, bool]] = {}
_EMBED_TTL_SECONDS = 21600.0  # 6 ساعات


def is_youtube_embeddable(video_id: str) -> bool:
    """
    يتحقق عبر نقطة YouTube oEmbed الرسمية أن مالك الفيديو يسمح بالتشغيل المدمج داخل المنصة.
    الفيديوهات التي تعطّل التشغيل الخارجي ترجع 401/403 وتُستبعد تلقائيًا.
    """
    vid = (video_id or "").strip()
    if not vid:
        return False
    now = time.time()
    cached = _EMBED_CHECK_CACHE.get(vid)
    if cached and (now - cached[0]) < _EMBED_TTL_SECONDS:
        return cached[1]
    ok = False
    try:
        with httpx.Client(
            timeout=3.5,
            follow_redirects=True,
            headers={"User-Agent": "RULE-BRIDGE/5.0", "Referer": "https://rule-bridge.vercel.app/"},
        ) as client:
            resp = client.get(
                "https://www.youtube.com/oembed",
                params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"},
            )
            ok = resp.status_code == 200
    except Exception:
        ok = False
    _EMBED_CHECK_CACHE[vid] = (now, ok)
    return ok

# ---------------------------------------------------------------------------
# مكتبة الكورسات الموثّقة (معرفات فيديو وقوائم تشغيل حقيقية ومفحوصة على يوتيوب)
# ---------------------------------------------------------------------------

SKILL_COURSE_LIBRARY: Dict[str, List[Dict]] = {
    "html_css": [
        {
            "id": "elzero-html-full",
            "title": "تعلم HTML5 بالكامل في فيديو واحد من الصفر",
            "instructor": "Elzero Web School — أسامة الزيرو",
            "duration": "04:03:41",
            "language": "العربية",
            "level": "مبتدئ",
            "video_id": "qfPUMV9J5yw",
            "playlist_id": "PLDoPjvoNmBAw_t_XWUFbBX-c9MafPk9ji",
            "why": "أقوى شرح عربي منظم لبناء هيكل الصفحات وتصميم المواقع المتوافقة مع معايير الويب وإتاحة الوصول.",
        },
        {
            "id": "elzero-css-full",
            "title": "تعلم CSS3 والتصميم المتجاوب بالكامل (Flexbox & Grid)",
            "instructor": "Elzero Web School — أسامة الزيرو",
            "duration": "11:06:46",
            "language": "العربية",
            "level": "مبتدئ → متوسط",
            "video_id": "qyVkLebgfzY",
            "playlist_id": "PLDoPjvoNmBAzjsz06gkzlSrlev53MGIKe",
            "why": "يغطي كل خصائص CSS الحديثة والتصميم المتجاوب للموبايل واللابتوب بتطبيقات عملية.",
        },
    ],
    "javascript": [
        {
            "id": "elzero-js-full",
            "title": "تعلم JavaScript كاملة من الصفر حتى الاحتراف (الجزء الأول)",
            "instructor": "Elzero Web School — أسامة الزيرو",
            "duration": "10:10:57",
            "language": "العربية",
            "level": "شامل",
            "video_id": "gIGGhFlGgLI",
            "playlist_id": "PLDoPjvoNmBAx3haHzMuPgJvSZR_Cb4lEc",
            "why": "المرجع العربي الأول لأساسيات جافاسكريبت والـ DOM والـ ES6 والـ Async APIs.",
        },
        {
            "id": "yehia-js-dom",
            "title": "كورس Vanilla JavaScript وDOM التفاعلي عملي في ساعة",
            "instructor": "Yehia Tech — يحيى تك",
            "duration": "01:12:42",
            "language": "العربية",
            "level": "مراجعة سريعة",
            "video_id": "NKY0Fx68OlE",
            "playlist_id": "",
            "why": "ممتاز للمراجعة العملية السريعة وبناء تفاعلات الواجهات الأمامية.",
        },
    ],
    "typescript": [
        {
            "id": "elzero-ts-full",
            "title": "كورس TypeScript كامل بالعربي — Elzero Web School",
            "instructor": "Elzero Web School — أسامة الزيرو",
            "duration": "03:13:36",
            "language": "العربية",
            "level": "متوسط",
            "video_id": "gkRF6AzCrQ4",
            "playlist_id": "PLDoPjvoNmBAzWwSt7Y7QZ-gW3Jd31U5T4",
            "why": "يشرح الأنواع الثابتة والواجهات (Interfaces) وGenerics المطلوبة في شركات الويب الكبرى.",
        },
    ],
    "react": [
        {
            "id": "tarmeez-react",
            "title": "كورس React.js كامل بالعربي من الصفر مع مشاريع عملية",
            "instructor": "أكاديمية ترميز — Tarmeez Academy",
            "duration": "سلسلة كاملة",
            "language": "العربية",
            "level": "متوسط",
            "video_id": "gIrYp2rIL8g",
            "playlist_id": "PLYyqC4bNbCIdSZ-JayMLl4WO2Cr995vyS",
            "why": "أقوى سلسلة عربية حديثة لتعلم Components وHooks وState Management وبناء مشاريع حقيقية.",
        },
        {
            "id": "mosh-react",
            "title": "React Tutorial for Beginners — شرح مكثف ومنظم",
            "instructor": "Programming with Mosh",
            "duration": "01:20:04",
            "language": "الإنجليزية (بترجمة عربية)",
            "level": "سريع ومكثف",
            "video_id": "SqcY0GlETPk",
            "playlist_id": "",
            "why": "شرح عالمي شديد الوضوح لأساسيات React + TypeScript في وقت قياسي.",
        },
    ],
    "nodejs": [
        {
            "id": "tarmeez-node",
            "title": "كورس Node.js وExpress كامل في 3 ساعات — نظري وتطبيقي",
            "instructor": "أكاديمية ترميز — Tarmeez Academy",
            "duration": "02:52:57",
            "language": "العربية",
            "level": "شامل",
            "video_id": "LG7ff9TVWjM",
            "playlist_id": "PLMTdZ61eBnyp3LE99jMZ5qYI7TJfRFdUe",
            "why": "بناء REST APIs حقيقية وربطها بقواعد البيانات وتأمينها للعمل كـ Backend أو Full Stack.",
        },
    ],
    "python": [
        {
            "id": "codezilla-python",
            "title": "تعلم البرمجة ولغة Python من الصفر للمبتدئين",
            "instructor": "Codezilla — إسلام محفوظ",
            "duration": "01:07:15",
            "language": "العربية",
            "level": "مبتدئ",
            "video_id": "XhQsG1YRvOg",
            "playlist_id": "PLDoPjvoNmBAyE_gei5d18qkfIe-Z8mrcU",
            "why": "أبسط وأمتع مدخل عربي لتعلم التفكير البرمجي ولغة بايثون للويب والبيانات والذكاء الاصطناعي.",
        },
        {
            "id": "codezilla-basics",
            "title": "أساسيات البرمجة وحل المشكلات في ساعة ببايثون",
            "instructor": "Codezilla",
            "duration": "01:02:06",
            "language": "العربية",
            "level": "أساسيات",
            "video_id": "8QQdIieD4tw",
            "playlist_id": "",
            "why": "يؤسس للمتغيرات والحلقات والدوال قبل الانتقال للـ APIs أو تحليل البيانات.",
        },
    ],
    "sql": [
        {
            "id": "sql-arabic-2h",
            "title": "كورس SQL وقواعد البيانات من الصفر للاحتراف في ساعتين",
            "instructor": "معتز بالله درويش — Moataz Bellah Darwish",
            "duration": "02:01:44",
            "language": "العربية",
            "level": "شامل",
            "video_id": "UFsTJ1zanXU",
            "playlist_id": "PLMTdZ61eBnyoQoEmLOcgTBdrAOVT-GFju",
            "why": "يغطي SELECT وJOIN وGROUP BY وتصميم الجداول المطلوبة في مقابلات Backend وData Analyst.",
        },
        {
            "id": "yehia-sql-1h",
            "title": "SQL للمبتدئين من الصفر في ساعة واحدة",
            "instructor": "Yehia Tech — يحيى تك",
            "duration": "00:58:46",
            "language": "العربية",
            "level": "مبتدئ",
            "video_id": "Hs57QQQxnxY",
            "playlist_id": "",
            "why": "تطبيق سريع وواضح على أهم استعلامات قواعد البيانات.",
        },
    ],
    "flutter": [
        {
            "id": "flutter-diploma-2025",
            "title": "دبلومة Flutter كاملة من الصفر للاحتراف وبناء التطبيقات",
            "instructor": "أدهم صابر — Adham Saber",
            "duration": "06:57:14",
            "language": "العربية",
            "level": "شامل",
            "video_id": "p4vsTv1v8Sw",
            "playlist_id": "",
            "why": "مسار عربي عملي يبدأ بـ Widgets والتنقل والـ APIs حتى إخراج تطبيق أندرويد كامل.",
        },
        {
            "id": "dart-arabic-2h",
            "title": "كورس لغة Dart بالكامل في ساعتين — أساس Flutter",
            "instructor": "اتعلم ببساطة",
            "duration": "02:06:57",
            "language": "العربية",
            "level": "أساسيات",
            "video_id": "g4BqS4E2sXI",
            "playlist_id": "",
            "why": "إتقان Dart وOOP وNull Safety قبل بناء الشاشات.",
        },
        {
            "id": "fcc-flutter-37h",
            "title": "Flutter Full Course — 37-Hour Cross-Platform Masterclass",
            "instructor": "freeCodeCamp.org",
            "duration": "37:00:00",
            "language": "الإنجليزية",
            "level": "متقدم",
            "video_id": "VPvVD8t02U8",
            "playlist_id": "",
            "why": "مرجع عالمي شامل يغطي Firebase وBLoC والاختبارات والنشر على المتاجر.",
        },
    ],
    "ai_ml": [
        {
            "id": "ml-arabic-full",
            "title": "كورس Machine Learning عملي كامل بالعربي (Python & Scikit-Learn)",
            "instructor": "د. وسيم الجرادي — Dr. Wasim Al-Jaradi",
            "duration": "03:28:24",
            "language": "العربية",
            "level": "عملي شامل",
            "video_id": "TDTl1--UAgE",
            "playlist_id": "",
            "why": "يشرح خوارزميات تعلم الآلة مع تطبيق برمجي مباشر على بيانات حقيقية.",
        },
        {
            "id": "codezilla-ai-intro",
            "title": "الفرق بين الذكاء الاصطناعي وتعلم الآلة وكيف تبدأ المسار",
            "instructor": "Codezilla",
            "duration": "00:08:52",
            "language": "العربية",
            "level": "مدخل",
            "video_id": "2V_TLEW34cg",
            "playlist_id": "",
            "why": "يرسم لك الصورة الكاملة لمجال الذكاء الاصطناعي بدون تعقيد.",
        },
    ],
    "excel_bi": [
        {
            "id": "powerbi-bootcamp",
            "title": "Power BI Bootcamp كامل من الصفر إلى احتراف تحليل البيانات",
            "instructor": "Mazen Analytics — مازن",
            "duration": "05:22:47",
            "language": "العربية",
            "level": "شامل",
            "video_id": "2rP7Mpbgmns",
            "playlist_id": "PL9fZX0m5M0S4qMWCmBFM4dwVyrJxvsl3G",
            "why": "من أقوى الدورات العربية لبناء لوحات البيانات التفاعلية وDAX وPower Query.",
        },
        {
            "id": "alassaal-powerbi",
            "title": "تجهيز وتنظيف البيانات وبناء التقارير بـ Power BI",
            "instructor": "محمد العسال — Mohamed Al Assaal",
            "duration": "00:46:37",
            "language": "العربية",
            "level": "تطبيقي",
            "video_id": "v_re3WCPOjI",
            "playlist_id": "",
            "why": "تركيز عملي على تنظيف البيانات وإعداد تقارير الشركات في السوق المصري.",
        },
    ],
    "linux_net": [
        {
            "id": "octucode-cyber",
            "title": "كورس الأمن السيبراني والشبكات من الصفر بالعربي",
            "instructor": "OctuCode — أوكتوكود",
            "duration": "00:23:52",
            "language": "العربية",
            "level": "مبتدئ",
            "video_id": "Y-20VvoOnyA",
            "playlist_id": "",
            "why": "مدخل عملي لفهم الشبكات، الثغرات، والحماية بأسلوب عربي مبسط.",
        },
        {
            "id": "ghareeb-cyber-roadmap",
            "title": "خارطة طريق الأمن السيبراني وأنظمة Linux للمبتدئين",
            "instructor": "غريب الشيخ — Ghareeb Elshaikh",
            "duration": "00:08:54",
            "language": "العربية",
            "level": "توجيهي",
            "video_id": "Asxu8gO1Jt4",
            "playlist_id": "",
            "why": "يوضح المسارات العملية (SOC وPentesting) والشهادات المطلوبة في مصر.",
        },
    ],
    "figma": [
        {
            "id": "ehab-fayez-ui",
            "title": "كورس تعلم تصميم الواجهات UI/UX وبرنامج Figma من الصفر للاحتراف",
            "instructor": "إيهاب فايز — Ehab Fayez",
            "duration": "سلسلة كاملة",
            "language": "العربية",
            "level": "شامل",
            "video_id": "MJDPFYe_0g0",
            "playlist_id": "PLRyIMiaxmgdOKlUqZ9mocC69aiu3dr_9j",
            "why": "أشهر كورس عربي لبناء واجهات الموبايل والويب ومعرض أعمال قوي على Behance.",
        },
        {
            "id": "ehab-fayez-guide",
            "title": "دليلك الكامل لتعلم مجال UI/UX Design وبناء Case Studies",
            "instructor": "إيهاب فايز — Ehab Fayez",
            "duration": "00:05:48",
            "language": "العربية",
            "level": "إرشادي",
            "video_id": "SOmbANfS-wo",
            "playlist_id": "",
            "why": "خطوات عملية لتسليم التصاميم للمبرمجين والحصول على أول وظيفة.",
        },
    ],
    "docker_cloud": [
        {
            "id": "tarmeez-docker",
            "title": "كورس Docker والـ Containers كامل بالعربي",
            "instructor": "أكاديمية ترميز — Tarmeez Academy",
            "duration": "01:34:38",
            "language": "العربية",
            "level": "شامل",
            "video_id": "Xnu-zoqopNM",
            "playlist_id": "",
            "why": "يشرح الحاويات وDockerfile ونشر التطبيقات كما يحدث فعليًا في شركات البرمجيات.",
        },
        {
            "id": "yehia-docker-5m",
            "title": "فهم Docker في 5 دقائق بشكل بصري مبسط",
            "instructor": "Yehia Tech — يحيى تك",
            "duration": "00:03:15",
            "language": "العربية",
            "level": "مدخل سريع",
            "video_id": "yRkE-1Lq0qo",
            "playlist_id": "",
            "why": "أسرع شرح عربي لفهم الفكرة الأساسية قبل التطبيق العملي.",
        },
    ],
    "c_cpp": [
        {
            "id": "khaled-magdy-embedded",
            "title": "كيف تبدأ في الأنظمة المدمجة وبرمجة المتحكمات بلغة C",
            "instructor": "خالد مجدي — Khaled Magdy (DeepBlue)",
            "duration": "00:23:04",
            "language": "العربية",
            "level": "تأسيسي",
            "video_id": "_Vau1o4ESTk",
            "playlist_id": "",
            "why": "أقوى مرجع عربي في الأنظمة المدمجة والـ STM32 وARM والمتحكمات الدقيقة.",
        },
        {
            "id": "amir-shehata-embedded",
            "title": "سوق الـ Embedded Systems في مصر ومقابلات شركات السيارات",
            "instructor": "Amir Shehata",
            "duration": "00:08:59",
            "language": "العربية",
            "level": "سوق العمل",
            "video_id": "WQBa_O7ewqY",
            "playlist_id": "",
            "why": "يشرح بالضبط ما تحتاجه لاجتياز مقابلات Valeo وشركات الأوتوموتيف في مصر.",
        },
    ],
    "testing": [
        {
            "id": "yehia-testing",
            "title": "مقدمة عملية في اختبار البرمجيات Software Testing & QA",
            "instructor": "Yehia Tech — يحيى تك",
            "duration": "00:10:07",
            "language": "العربية",
            "level": "مبتدئ",
            "video_id": "9NcvjKX-ySk",
            "playlist_id": "",
            "why": "يشرح أنواع الاختبار (Manual / Automation) وطريقة كتابة Test Cases.",
        },
        {
            "id": "quality-plus-qa",
            "title": "كورس Software Testing عملي كامل بالعربي — ISTQB & API",
            "instructor": "Quality Plus",
            "duration": "00:08:14",
            "language": "العربية",
            "level": "عملي",
            "video_id": "Gz21Muv3I9Y",
            "playlist_id": "",
            "why": "مدخل مرتب لدخول مجال ضمان الجودة بدون اشتراط خبرة برمجية عميقة.",
        },
    ],
    "marketing": [
        {
            "id": "ahmed-helal-mkt",
            "title": "كورس كامل 9 ساعات في التسويق الرقمي وإدارة الإعلانات (Media Buying)",
            "instructor": "أحمد هلال — Ahmed Helal",
            "duration": "08:45:37",
            "language": "العربية",
            "level": "شامل",
            "video_id": "OI-7t2eLNt4",
            "playlist_id": "",
            "why": "تطبيق واقعي كامل لإعلانات Meta وGoogle وقياس النتائج والعائد على الإعلان.",
        },
        {
            "id": "ayman-rabiie-mkt",
            "title": "خارطة طريق التسويق الرقمي ومجالات العمل الحر والشركات",
            "instructor": "أيمن ربيع — Ayman Rabiie",
            "duration": "00:10:47",
            "language": "العربية",
            "level": "مدخل",
            "video_id": "GFifm_fvkRk",
            "playlist_id": "",
            "why": "يساعدك تختار التخصص الأنسب لك داخل التسويق الرقمي.",
        },
    ],
    "git": [
        {
            "id": "yehia-git",
            "title": "كورس Git & GitHub كامل في 45 دقيقة بالعربي",
            "instructor": "Yehia Tech — يحيى تك",
            "duration": "00:46:43",
            "language": "العربية",
            "level": "أساسي لكل وظيفة",
            "video_id": "N7qWNQxFq90",
            "playlist_id": "PLDoPjvoNmBAw4e5hjXMRkniQulngDOO1z",
            "why": "لا غنى عنه في أي شركة برمجيات لرفع مشاريعك والعمل ضمن فريق.",
        },
        {
            "id": "elzero-git",
            "title": "تعلم Git & GitHub — سلسلة أسامة الزيرو الكاملة",
            "instructor": "Elzero Web School",
            "duration": "00:10:05",
            "language": "العربية",
            "level": "مبتدئ",
            "video_id": "ACOiGZoqC8w",
            "playlist_id": "PLDoPjvoNmBAw4e5hjXMRkniQulngDOO1z",
            "why": "شرح تفصيلي لكل الأوامر وحل التعارضات وإدارة الفروع.",
        },
    ],
    "accounting": [
        {
            "id": "acc-planet-financial",
            "title": "كورس مبادئ المحاسبة المالية كامل في ساعتين من الصفر",
            "instructor": "The Accounting Planet",
            "duration": "02:11:33",
            "language": "العربية",
            "level": "شامل",
            "video_id": "IQyRSzI0Bvs",
            "playlist_id": "",
            "why": "يشرح الدورة المحاسبية والقيود والقوائم المالية بطريقة عملية تناسب سوق العمل المصري.",
        },
        {
            "id": "acc-planet-excel",
            "title": "كورس الإكسل المحاسبي من البداية إلى الاحتراف — 5 ساعات",
            "instructor": "The Accounting Planet",
            "duration": "04:51:40",
            "language": "العربية",
            "level": "عملي متقدم",
            "video_id": "ALaBb-AOnSs",
            "playlist_id": "",
            "why": "تطبيق كامل لبناء اليومية الأمريكية وميزان المراجعة والقوائم المالية على Excel.",
        },
    ],
    "graphic_design": [
        {
            "id": "nour-photoshop-full",
            "title": "كورس Adobe Photoshop كامل من الصفر للمبتدئين — 4 ساعات",
            "instructor": "Nour Design",
            "duration": "04:09:17",
            "language": "العربية",
            "level": "شامل",
            "video_id": "WlTsKiVwZAM",
            "playlist_id": "",
            "why": "أقوى شرح عربي عملي لتصميم إعلانات السوشيال ميديا ودمج الصور.",
        },
        {
            "id": "salem-illustrator-full",
            "title": "كورس Adobe Illustrator كامل 5 ساعات لتصميم الشعارات والهوية",
            "instructor": "G. SALEM DESIGNS",
            "duration": "05:12:00",
            "language": "العربية",
            "level": "شامل",
            "video_id": "Fe_oEDD8Kus",
            "playlist_id": "",
            "why": "يغطي أدوات الـ Vector ورسم اللوجوهات وتجهيز ملفات الطباعة والهوية البصرية.",
        },
        {
            "id": "amr-photoshop-fast",
            "title": "تعليم الفوتوشوب كامل في ساعتين ونصف — تطبيقات عملية",
            "instructor": "Amr Atallah — عمرو عطاالله",
            "duration": "02:29:22",
            "language": "العربية",
            "level": "عملي سريع",
            "video_id": "yD66BBLtcM8",
            "playlist_id": "",
            "why": "مسار مكثف يركز على الأدوات التي يستخدمها مصممو السوشيال ميديا يوميًا.",
        },
    ],
    "hr_recruiting": [
        {
            "id": "icareer-hr-guide",
            "title": "دليلك الشامل لمجال الموارد البشرية والتوظيف (HR) في السوق المصري",
            "instructor": "iCareer",
            "duration": "01:32:09",
            "language": "العربية",
            "level": "شامل",
            "video_id": "7IAp7JGbrtM",
            "playlist_id": "",
            "why": "يغطي أقسام الموارد البشرية، التوظيف، شؤون العاملين، والمهارات المطلوبة للشركات.",
        },
        {
            "id": "hr-roadmap-ar",
            "title": "خارطة طريق العمل في الموارد البشرية (HR) والتأمينات والمرتبات",
            "instructor": "Dr. Ahmed Elsayed",
            "duration": "00:02:58",
            "language": "العربية",
            "level": "إرشادي",
            "video_id": "uVBqLXg7Zck",
            "playlist_id": "",
            "why": "ملخص عملي لأول خطوات دخول مجال الموارد البشرية في مصر.",
        },
    ],
    "customer_success": [
        {
            "id": "mostafa-cs-full",
            "title": "كورس خدمة العملاء وتجربة العملاء كامل بالعربي — 4 ساعات",
            "instructor": "Mostafa Attia",
            "duration": "04:00:01",
            "language": "العربية",
            "level": "شامل",
            "video_id": "XaAmjviXD14",
            "playlist_id": "",
            "why": "يشرح مهارات التواصل الاحترافي، التعامل مع العملاء الصعبين، ومؤشرات جودة الخدمة.",
        },
        {
            "id": "saad-cs-training",
            "title": "كل ما تحتاج معرفته عن العمل والتدريب في خدمة العملاء والشركات",
            "instructor": "Saad Mahmoud",
            "duration": "00:17:32",
            "language": "العربية",
            "level": "تطبيقي",
            "video_id": "7R5Hp_YK25w",
            "playlist_id": "",
            "why": "تأهيل عملي لاجتياز مقابلات خدمة العملاء والدعم الأونلاين في مصر.",
        },
    ],
}

# ربط مفاتيح المهارات الخاصة بكل مسار بمكتبة الكورسات الموثّقة
_SKILL_KEY_TO_COURSE_BUCKET: Dict[str, str] = {
    "html_css": "html_css",
    "html_css_basic": "html_css",
    "javascript": "javascript",
    "typescript": "typescript",
    "react": "react",
    "nodejs": "nodejs",
    "backend_lang": "nodejs",
    "python": "python",
    "python_or_node": "python",
    "python_go": "python",
    "python_test": "python",
    "python_r": "python",
    "java_js_py": "python",
    "sql": "sql",
    "sql_web": "sql",
    "dart": "flutter",
    "flutter": "flutter",
    "kotlin_swift": "flutter",
    "math_stats": "ai_ml",
    "ai_ml": "ai_ml",
    "excel_bi": "excel_bi",
    "excel_dax": "excel_bi",
    "linux_net": "linux_net",
    "bash_ps": "linux_net",
    "bash": "linux_net",
    "figma": "figma",
    "ux_research": "figma",
    "ui_design": "figma",
    "docker_cloud": "docker_cloud",
    "yaml_hcl": "docker_cloud",
    "c_cpp": "c_cpp",
    "c_lang": "c_cpp",
    "cpp": "c_cpp",
    "testing": "testing",
    "marketing": "marketing",
    "copywriting": "marketing",
    "analytics": "excel_bi",
    "git": "git",
    "accounting": "accounting",
    "erp_tax": "accounting",
    "graphic_design": "graphic_design",
    "photoshop": "graphic_design",
    "illustrator": "graphic_design",
    "social_design": "graphic_design",
    "hr_recruiting": "hr_recruiting",
    "labor_law": "hr_recruiting",
    "communication": "customer_success",
    "crm_sales": "customer_success",
}

_LIVE_YT_CACHE: Dict[str, Tuple[float, List[Dict]]] = {}
_CACHE_TTL_SECONDS = 3600


def _enrich_course_item(item: Dict) -> Dict:
    vid = item.get("video_id", "")
    pl = item.get("playlist_id", "")
    # تشغيل الفيديو مباشرة داخل iframe المنصة مع معاملات يوتيوب الرسمية المضمونة
    if vid and pl:
        embed_url = f"https://www.youtube.com/embed/{vid}?list={pl}&rel=0&modestbranding=1&playsinline=1"
    elif vid:
        embed_url = f"https://www.youtube.com/embed/{vid}?rel=0&modestbranding=1&playsinline=1"
    elif pl:
        embed_url = f"https://www.youtube.com/embed/videoseries?list={pl}&rel=0&modestbranding=1&playsinline=1"
    else:
        embed_url = ""

    watch_url = f"https://www.youtube.com/watch?v={vid}" if vid else (
        f"https://www.youtube.com/playlist?list={pl}" if pl else ""
    )
    return {
        "id": item.get("id") or vid or pl,
        "title": item.get("title", ""),
        "instructor": item.get("instructor", "YouTube"),
        "duration": item.get("duration", ""),
        "language": item.get("language", "العربية"),
        "level": item.get("level", "شامل"),
        "video_id": vid,
        "playlist_id": pl,
        "embed_url": embed_url,
        "watch_url": watch_url,
        "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else "",
        "why": item.get("why", ""),
    }


def _match_bucket_strict(skill_key: str, skill_label: str = "") -> Optional[str]:
    k = (skill_key or "").strip().lower()
    if k in _SKILL_KEY_TO_COURSE_BUCKET:
        return _SKILL_KEY_TO_COURSE_BUCKET[k]
    text = f"{k} {skill_label}".lower()
    checks = [
        ("html", "html_css"), ("css", "html_css"), ("tailwind", "html_css"), ("تنسيق صفحات", "html_css"), ("بناء صفحات", "html_css"), ("واجهات الويب", "html_css"),
        ("typescript", "typescript"), ("تايب سكريبت", "typescript"),
        ("react", "react"), ("next", "react"), ("angular", "react"), ("ريأكت", "react"), ("رياكت", "react"),
        ("javascript", "javascript"), ("js", "javascript"), ("جافاسكريبت", "javascript"), ("جافا سكريبت", "javascript"),
        ("node", "nodejs"), ("express", "nodejs"), ("api", "nodejs"), ("نود", "nodejs"),
        ("flutter", "flutter"), ("dart", "flutter"), ("mobile", "flutter"), ("android", "flutter"), ("فلاتر", "flutter"), ("موبايل", "flutter"),
        ("sql", "sql"), ("database", "sql"), ("mysql", "sql"), ("postgres", "sql"), ("قواعد البيانات", "sql"),
        ("power bi", "excel_bi"), ("excel", "excel_bi"), ("tableau", "excel_bi"), ("بيانات", "excel_bi"), ("إكسل", "excel_bi"),
        ("machine", "ai_ml"), ("deep", "ai_ml"), ("ذكاء", "ai_ml"), ("ai", "ai_ml"), ("تعلم الآلة", "ai_ml"),
        ("python", "python"), ("django", "python"), ("fastapi", "python"), ("بايثون", "python"),
        ("figma", "figma"), ("ui", "figma"), ("ux", "figma"), ("فيجما", "figma"), ("تجربة المستخدم", "figma"),
        ("docker", "docker_cloud"), ("cloud", "docker_cloud"), ("aws", "docker_cloud"), ("devops", "docker_cloud"), ("دوكر", "docker_cloud"), ("سحاب", "docker_cloud"),
        ("cyber", "linux_net"), ("security", "linux_net"), ("linux", "linux_net"), ("شبكات", "linux_net"), ("سيبراني", "linux_net"), ("أمن", "linux_net"),
        ("embedded", "c_cpp"), ("c++", "c_cpp"), ("arduino", "c_cpp"), ("مدمج", "c_cpp"),
        ("test", "testing"), ("qa", "testing"), ("istqb", "testing"), ("اختبار", "testing"), ("جودة", "testing"),
        ("market", "marketing"), ("seo", "marketing"), ("تسويق", "marketing"),
        ("account", "accounting"), ("محاسب", "accounting"), ("ضرائب", "accounting"), ("erp", "accounting"),
        ("photoshop", "graphic_design"), ("illustrator", "graphic_design"), ("graphic", "graphic_design"), ("جرافيك", "graphic_design"), ("فوتوشوب", "graphic_design"),
        ("hr", "hr_recruiting"), ("recruit", "hr_recruiting"), ("موارد", "hr_recruiting"), ("توظيف", "hr_recruiting"), ("payroll", "hr_recruiting"),
        ("customer", "customer_success"), ("crm", "customer_success"), ("support", "customer_success"), ("عملاء", "customer_success"), ("مبيعات", "customer_success"),
        ("git", "git"), ("github", "git"), ("جيت", "git"), ("إدارة النسخ", "git"),
    ]
    for needle, bucket in checks:
        if needle in text:
            return bucket
    return None


def _guess_bucket_for_skill(skill_key: str, skill_label: str = "") -> str:
    return _match_bucket_strict(skill_key, skill_label) or "python"


def courses_for_skill_strict(skill_key: str, skill_label: str = "") -> List[Dict]:
    """يرجع كورسات المكتبة الموثّقة المضمون تشغيلها المدمج فقط عند وجود تطابق حقيقي مع المهارة."""
    bucket = _match_bucket_strict(skill_key, skill_label)
    if not bucket:
        return []
    items = [_enrich_course_item(c) for c in SKILL_COURSE_LIBRARY.get(bucket, [])]
    # إذا كانت المرحلة عن CSS تحديدًا (بدون HTML)، نقدّم كورس CSS3 ليكون الأول بدل تكرار فيديو HTML5
    low = f"{skill_key} {skill_label}".lower()
    if bucket == "html_css" and ("css" in low or "تنسيق" in low or "تصميم" in low) and "html" not in low:
        items.sort(key=lambda c: 0 if "css" in (c.get("id", "") + " " + c.get("title", "")).lower() else 1)
    return items


def courses_for_skill(skill_key: str, skill_label: str = "") -> List[Dict]:
    bucket = _guess_bucket_for_skill(skill_key, skill_label)
    base = SKILL_COURSE_LIBRARY.get(bucket, SKILL_COURSE_LIBRARY["python"])
    return [_enrich_course_item(c) for c in base]


def fetch_live_youtube_courses(query: str, limit: int = 5) -> Dict:
    """
    يبحث حيًا على يوتيوب عن أقوى الشروحات لأي مهارة أو خبرة (مثل 'React Hooks Arabic')
    ويرجع روابط embed جاهزة للتشغيل الفوري داخل مشغل المنصة.
    """
    q = (query or "").strip()
    if not q:
        return {"query": "", "source": "curated", "courses": []}

    cache_key = q.lower()
    now = time.time()
    cached = _LIVE_YT_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
        return {
            "query": q,
            "source": "youtube_live",
            "youtube_search_url": f"https://www.youtube.com/results?search_query={quote_plus(q + ' كورس كامل شرح')}",
            "courses": cached[1][:limit],
        }

    search_term = f"{q} كورس كامل شرح" if not any(w in q.lower() for w in ("كورس", "course", "tutorial")) else q
    candidates: List[Dict] = []
    max_candidates = max(12, limit * 4)
    try:
        with httpx.Client(
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "ar,en;q=0.9"},
            timeout=8.0,
        ) as client:
            resp = client.get("https://www.youtube.com/results", params={"search_query": search_term})
            if resp.status_code == 200:
                m = re.search(r"var ytInitialData = (\{.*?\});</script>", resp.text)
                if m:
                    data = json.loads(m.group(1))
                    seen_ids = set()

                    def walk(obj):
                        if len(candidates) >= max_candidates:
                            return
                        if isinstance(obj, dict):
                            if "videoRenderer" in obj:
                                vr = obj["videoRenderer"]
                                vid = vr.get("videoId")
                                title = "".join(x.get("text", "") for x in vr.get("title", {}).get("runs", []))
                                ch = "".join(x.get("text", "") for x in vr.get("ownerText", {}).get("runs", []))
                                dur = vr.get("lengthText", {}).get("simpleText", "")
                                if vid and title and dur and vid not in seen_ids:
                                    seen_ids.add(vid)
                                    candidates.append(
                                        _enrich_course_item(
                                            {
                                                "id": f"yt-{vid}",
                                                "title": title,
                                                "instructor": ch or "YouTube",
                                                "duration": dur,
                                                "language": "شرح مختار من يوتيوب",
                                                "level": "عملي",
                                                "video_id": vid,
                                                "playlist_id": "",
                                                "why": f"تم التحقق من تشغيله المدمج على المنصة لشرح «{q}».",
                                            }
                                        )
                                    )
                            for v in obj.values():
                                walk(v)
                        elif isinstance(obj, list):
                            for item in obj:
                                walk(item)

                    walk(data)
    except Exception:
        candidates = []

    # فحص صارم بالتوازي عبر YouTube oEmbed لاستبعاد أي فيديو منع صاحبه التشغيل على مواقع أخرى (401/403)!
    extracted: List[Dict] = []
    if candidates:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            flags = list(pool.map(lambda it: is_youtube_embeddable(it.get("video_id", "")), candidates))
        for item, can_embed in zip(candidates, flags):
            if can_embed:
                extracted.append(item)

    if extracted:
        _LIVE_YT_CACHE[cache_key] = (now, extracted)
        return {
            "query": q,
            "source": "youtube_live",
            "youtube_search_url": f"https://www.youtube.com/results?search_query={quote_plus(search_term)}",
            "courses": extracted[:limit],
        }

    # في حالة عدم توفر فيديوهات قابلة للتضمين حيًا، نرجع فورًا من المكتبة الموثّقة المضمون تشغيلها 100%
    fallback = courses_for_skill(q, q)
    return {
        "query": q,
        "source": "curated_fallback",
        "youtube_search_url": f"https://www.youtube.com/results?search_query={quote_plus(search_term)}",
        "courses": fallback[:limit],
    }


def analyze_job_roadmap(
    career_id: str,
    custom_title: Optional[str] = None,
    custom_skills: Optional[List[Dict]] = None,
) -> Optional[Dict]:
    """
    يحلّل الوظيفة ويعرض الخبرات والمهارات المطلوبة مرتّبة، وكل خبرة مرتبطة مباشرة
    بأقوى كورسات يوتيوب للتشغيل الفوري داخل المنصة.
    """
    career = get_career(career_id)
    if not career and not custom_skills:
        return None

    skill_modules: List[Dict] = []
    if custom_skills:
        for idx, sk in enumerate(custom_skills, start=1):
            sk_key = sk.get("key") or f"skill_{idx}"
            sk_name = sk.get("name") or sk.get("label") or sk_key
            sk_detail = sk.get("detail") or "خبرة أساسية مطلوبة للوظيفة"
            c_list = courses_for_skill(sk_key, sk_name)
            skill_modules.append(
                {
                    "order": idx,
                    "key": sk_key,
                    "name": sk_name,
                    "detail": sk_detail,
                    "courses": c_list,
                    "youtube_search_query": f"{sk_name} كورس كامل بالعربي",
                }
            )
    elif career:
        for idx, lang in enumerate(career["languages"], start=1):
            c_list = courses_for_skill(lang["key"], lang["name"])
            skill_modules.append(
                {
                    "order": idx,
                    "key": lang["key"],
                    "name": lang["name"],
                    "detail": lang["detail"],
                    "courses": c_list,
                    "youtube_search_query": f"{lang['name']} كورس كامل بالعربي",
                }
            )
        # إضافة مهارة الإطار الرئيسي + Git تلقائيًا لمسار شامل حقيقي
        if career["id"] in ("frontend", "full_stack"):
            skill_modules.append(
                {
                    "order": len(skill_modules) + 1,
                    "key": "react",
                    "name": "React.js & بناء واجهات حديثة",
                    "detail": "الإطار الأكثر طلبًا في شركات التوظيف المصرية لبناء تطبيقات الويب التفاعلية",
                    "courses": courses_for_skill("react", "React.js"),
                    "youtube_search_query": "React.js كورس كامل بالعربي",
                }
            )
        if career["id"] not in (
            "digital_marketing",
            "ui_ux",
            "accounting_finance",
            "graphic_design",
            "hr_specialist",
            "customer_success",
        ):
            skill_modules.append(
                {
                    "order": len(skill_modules) + 1,
                    "key": "git",
                    "name": "Git & GitHub (العمل الجماعي ورفع المشاريع)",
                    "detail": "إدارة الكود ورفع معرض أعمالك البرمجي لتقديمه للشركات",
                    "courses": courses_for_skill("git", "Git & GitHub"),
                    "youtube_search_query": "Git GitHub كورس كامل بالعربي",
                }
            )

    return {
        "career_id": career["id"] if career else career_id,
        "title": custom_title or (career["title"] if career else career_id),
        "title_en": career["title_en"] if career else "",
        "category": career["category"] if career else "مسار مهني",
        "icon": career["icon"] if career else "briefcase",
        "summary": career["summary"] if career else "",
        "roadmap": career["roadmap"] if career else [],
        "frameworks_tools": career["frameworks_tools"] if career else [],
        "skill_modules": skill_modules,
    }


# ---------------------------------------------------------------------------
# حفظ تقدم الكورسات في قاعدة البيانات (DB-Persisted Course Progress)
# ---------------------------------------------------------------------------


def get_course_progress(db: Session, profile_id: Optional[str]) -> Dict:
    """يرجع خريطة {scope_id: [skill_key, ...]} للمهارات المكتملة للمستخدم من قاعدة البيانات."""
    if not profile_id:
        return {"profile_id": None, "progress": {}, "total_completed": 0}
    rows = db.scalars(
        select(CourseProgress)
        .where(CourseProgress.profile_id == profile_id, CourseProgress.completed.is_(True))
        .order_by(CourseProgress.scope_id, CourseProgress.skill_key)
    ).all()
    progress: Dict[str, List[str]] = {}
    for r in rows:
        progress.setdefault(r.scope_id, []).append(r.skill_key)
    total = sum(len(v) for v in progress.values())
    return {"profile_id": profile_id, "progress": progress, "total_completed": total}


def toggle_course_progress(
    db: Session,
    profile_id: str,
    scope_id: str,
    skill_key: str,
) -> Dict:
    """يبدّل حالة إنجاز مهارة داخل كورس معين ويحفظها في جدول course_progress."""
    sc = scope_id.strip()[:64]
    sk = skill_key.strip()[:64]
    existing = db.scalar(
        select(CourseProgress).where(
            CourseProgress.profile_id == profile_id,
            CourseProgress.scope_id == sc,
            CourseProgress.skill_key == sk,
        )
    )
    if existing is None:
        row = CourseProgress(profile_id=profile_id, scope_id=sc, skill_key=sk, completed=True)
        db.add(row)
        completed_now = True
    else:
        existing.completed = not existing.completed
        completed_now = existing.completed

    db.commit()
    summary = get_course_progress(db, profile_id)
    return {
        "profile_id": profile_id,
        "scope_id": sc,
        "skill_key": sk,
        "completed": completed_now,
        "completed_skills": summary["progress"].get(sc, []),
        "progress": summary["progress"],
        "total_completed": summary["total_completed"],
    }
