"""
محرك الاختبارات الفنية على المنصة وشهادات الاجتياز الموثّقة برمز QR حقيقي.

الفكرة:
1) يولّد اختبارًا فنيًا مبنيًا مباشرة على متطلبات الوظيفة ومهاراتها.
2) يصحّح الاختبار تلقائيًا ويحسب نسبة الإتقان الكلية + نسبة كل مهارة على حدة.
3) يحفظ النتيجة في SQLite برمز شهادة فريد (مثل RB-CERT-8F4A21) ويولّد رمز QR حقيقي
   قابل للمسح بكاميرا أي موبايل (SVG + مصفوفة ثنائية لتطبيق Flutter) يفتح صفحة التحقق
   على المنصة لعرض تقرير الاجتياز وتفاصيل الاختبار.
"""

from __future__ import annotations

import io
import json
import secrets
from typing import Dict, List, Optional

import segno
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CustomJobQuestion, ExamAttempt, JobPosting
from .careers import CAREER_PROFILES, get_career
from .notifications import create_notification

PASS_THRESHOLD = 60

# ---------------------------------------------------------------------------
# بنك الأسئلة الفنية الحقيقي المرتبط بمهارات كل وظيفة
# ---------------------------------------------------------------------------

SKILL_QUESTION_BANK: Dict[str, List[Dict]] = {
    "html_css": [
        {
            "id": "hc_1",
            "skill_key": "html_css",
            "skill_label": "HTML & CSS",
            "question": "أي وسم HTML دلالي (Semantic Tag) هو الأنسب لتحديد شريط التنقل الرئيسي في الموقع ودعم قارئات الشاشة لذوي الهمم؟",
            "options": ["<div class='top'>", "<nav>", "<span id='menu'>", "<section-bar>"],
            "correct": 1,
            "explanation": "الوسم <nav> يعرّف منطقة التنقل دلاليًا لمحركات البحث وقارئات الشاشة (Accessibility).",
        },
        {
            "id": "hc_2",
            "skill_key": "html_css",
            "skill_label": "HTML & CSS",
            "question": "في CSS، ما الخاصية الأفضل لتوزيع مجموعة بطاقات في صفوف وأعمدة متجاوبة تلقائيًا حسب عرض الشاشة؟",
            "options": ["float: right", "display: grid مع auto-fill و minmax", "position: fixed", "display: inline"],
            "correct": 1,
            "explanation": "CSS Grid مع repeat(auto-fill, minmax(...)) يبني شبكات متجاوبة نظيفة بدون كسر التخطيط.",
        },
    ],
    "javascript": [
        {
            "id": "js_1",
            "skill_key": "javascript",
            "skill_label": "JavaScript (ES6+)",
            "question": "ما النتيجة المتوقعة عند استخدام fetch() لجلب بيانات من API في JavaScript الحديثة؟",
            "options": [
                "ترجع النص مباشرة بشكل متزامن",
                "ترجع Promise يتم التعامل معه بـ async/await أو .then()",
                "توقف المتصفح حتى ينتهي التحميل",
                "تعمل فقط داخل ملفات CSS",
            ],
            "correct": 1,
            "explanation": "دالة fetch غير متزامنة (Asynchronous) وترجع Promise يحتوي على كائن الاستجابة Response.",
        },
        {
            "id": "js_2",
            "skill_key": "javascript",
            "skill_label": "JavaScript (ES6+)",
            "question": "أي دالة مصفوفات (Array Method) تُستخدم لإنشاء مصفوفة جديدة تحتوي فقط على العناصر التي تحقق شرطًا معينًا؟",
            "options": ["Array.prototype.filter()", "Array.prototype.push()", "Array.prototype.join()", "Array.prototype.pop()"],
            "correct": 0,
            "explanation": "دالة filter() ترجع مصفوفة جديدة تضم فقط العناصر التي يرجع الشرط لها true دون تعديل الأصل.",
        },
    ],
    "typescript": [
        {
            "id": "ts_1",
            "skill_key": "typescript",
            "skill_label": "TypeScript",
            "question": "ما الفائدة الأساسية لاستخدام TypeScript بدلًا من JavaScript العادية في مشاريع الشركات؟",
            "options": [
                "إلغاء الحاجة للـ HTML",
                "اكتشاف أخطاء الأنواع (Type Errors) قبل تشغيل الكود وتحسين الإكمال التلقائي",
                "تشغيل الكود مباشرة على قاعدة البيانات",
                "جعل المتصفح لا يحتاج إلى شبكة",
            ],
            "correct": 1,
            "explanation": "TypeScript يضيف فحص الأنواع وقت الترجمة (Compile-time) مما يقلل الأخطاء الإنتاجية بشكل كبير.",
        },
    ],
    "react": [
        {
            "id": "rc_1",
            "skill_key": "react",
            "skill_label": "React.js",
            "question": "في React، أي Hook يُستخدم لتنفيذ استدعاء API عند تحميل المكوّن لأول مرة؟",
            "options": ["useColor", "useEffect مع مصفوفة اعتماديات فارغة []", "useStyle", "useRouterOnly"],
            "correct": 1,
            "explanation": "useEffect(() => { ... }, []) ينفّذ التأثير الجانبي مرة واحدة بعد أول Render للمكوّن.",
        },
        {
            "id": "rc_2",
            "skill_key": "react",
            "skill_label": "React.js",
            "question": "لماذا نمرر خاصية key فريدة لكل عنصر عند عرض قائمة بـ map() في React؟",
            "options": [
                "لتغيير لون العنصر",
                "لمساعدة React على تتبع العناصر المتغيرة وتحديث الـ DOM بكفاءة",
                "لترتيب القائمة أبجديًا تلقائيًا",
                "لإخفاء العنصر عن المستخدم",
            ],
            "correct": 1,
            "explanation": "المفتاح الفريد key يساعد خوارزمية Reconciliation في React على تحديد العنصر المعدّل أو المحذوف بدقة.",
        },
    ],
    "nodejs": [
        {
            "id": "nd_1",
            "skill_key": "nodejs",
            "skill_label": "Node.js & REST APIs",
            "question": "في تصميم REST APIs، ما رمز الحالة HTTP الأنسب عند إنشاء سجل جديد بنجاح؟",
            "options": ["201 Created (أو 200 OK)", "404 Not Found", "500 Internal Server Error", "302 Found"],
            "correct": 0,
            "explanation": "الرمز 201 Created (أو 200) يؤكد نجاح إنشاء المورد على السيرفر.",
        },
        {
            "id": "nd_2",
            "skill_key": "nodejs",
            "skill_label": "Node.js & REST APIs",
            "question": "لماذا نستخدم Middleware للمصادقة (Authentication) في Express أو FastAPI؟",
            "options": [
                "لضغط الصور فقط",
                "للتحقق من هوية المستخدم وصلاحياته قبل وصول الطلب للمسارات المحمية",
                "لتصميم الأزرار في الواجهة",
                "لحذف قاعدة البيانات",
            ],
            "correct": 1,
            "explanation": "طبقة المصادقة تمنع الوصول غير المصرح به للبيانات والعمليات الحساسة مركزيًا.",
        },
    ],
    "python": [
        {
            "id": "py_1",
            "skill_key": "python",
            "skill_label": "Python",
            "question": "ما الفرق الجوهري بين القائمة (list) والقاموس (dict) في لغة Python؟",
            "options": [
                "القائمة تخزن عناصر مرتبة بفهرس رقمي، بينما القاموس يخزن أزواج (مفتاح: قيمة)",
                "القائمة لا تقبل أرقامًا",
                "القاموس يعمل فقط مع الملفات النصية",
                "لا يوجد أي فرق بينهما",
            ],
            "correct": 0,
            "explanation": "dict يتيح الوصول السريع O(1) عبر المفتاح بينما list يحفظ تسلسل العناصر بفهرس.",
        },
        {
            "id": "py_2",
            "skill_key": "python",
            "skill_label": "Python",
            "question": "ما فائدة استخدام البيئة الافتراضية (Virtual Environment / .venv) في مشاريع Python؟",
            "options": [
                "تسريع كارت الشاشة",
                "عزل مكتبات كل مشروع وإصداراتها عن باقي المشاريع على الجهاز",
                "تشفير كلمات المرور تلقائيًا",
                "إلغاء الحاجة لملف requirements.txt",
            ],
            "correct": 1,
            "explanation": "البيئة الافتراضية تمنع تعارض إصدارات المكتبات بين المشاريع المختلفة.",
        },
    ],
    "sql": [
        {
            "id": "sql_1",
            "skill_key": "sql",
            "skill_label": "SQL وقواعد البيانات",
            "question": "ما الغرض من استخدام Parameterized Queries (الاستعلامات المعلّمة) أو ORM مثل SQLAlchemy؟",
            "options": [
                "زيادة حجم قاعدة البيانات",
                "الحماية من ثغرات حقن قواعد البيانات (SQL Injection)",
                "تحويل SQL إلى صور",
                "إلغاء المفاتيح الأساسية",
            ],
            "correct": 1,
            "explanation": "فصل الكود عن المدخلات عبر الاستعلامات المعلّمة هو خط الدفاع الأول ضد SQL Injection.",
        },
        {
            "id": "sql_2",
            "skill_key": "sql",
            "skill_label": "SQL وقواعد البيانات",
            "question": "أي عبارة SQL تُستخدم لربط جدول الطلبات بجدول العملاء وإرجاع الصفوف المتطابقة في الجدولين؟",
            "options": ["INNER JOIN", "DROP TABLE", "ALTER VIEW", "DELETE FROM"],
            "correct": 0,
            "explanation": "INNER JOIN يدمج الصفوف بين الجدولين بناءً على تطابق المفتاح الأجنبي والأساسي.",
        },
    ],
    "flutter": [
        {
            "id": "fl_1",
            "skill_key": "flutter",
            "skill_label": "Flutter & Dart",
            "question": "متى نستخدم StatefulWidget بدلًا من StatelessWidget في Flutter؟",
            "options": [
                "عندما يكون محتوى الشاشة ثابتًا لا يتغير أبدًا",
                "عندما تتغير حالة الواجهة ديناميكيًا نتيجة تفاعل المستخدم أو بيانات جديدة",
                "فقط في شاشات الويب",
                "عند استخدام الخطوط العربية فقط",
            ],
            "correct": 1,
            "explanation": "StatefulWidget يحتفظ بحالة (State) قابلة للتحديث وإعادة بناء الواجهة عبر setState.",
        },
        {
            "id": "fl_2",
            "skill_key": "flutter",
            "skill_label": "Flutter & Dart",
            "question": "في Flutter، كيف نمنع خطأ RenderFlex Overflow عند وجود نص طويل داخل Row؟",
            "options": [
                "تغليف النص داخل Expanded أو Flexible",
                "حذف النص بالكامل",
                "استخدام Container بعرض 5000px",
                "إغلاق التطبيق",
            ],
            "correct": 0,
            "explanation": "Expanded/Flexible يحدد المساحة المتاحة للنص داخل Row فيلتف أو يُقص بنظافة دون Overflow.",
        },
    ],
    "ai_ml": [
        {
            "id": "ai_1",
            "skill_key": "ai_ml",
            "skill_label": "Machine Learning & AI",
            "question": "لماذا نقسم البيانات إلى مجموعة تدريب (Train) ومجموعة اختبار (Test) قبل تدريب نموذج تعلم الآلة؟",
            "options": [
                "لتقليل دقة النموذج عمدًا",
                "لقياس قدرة النموذج على التعميم على بيانات جديدة وكشف الـ Overfitting",
                "لأن Python لا يقبل ملفًا واحدًا",
                "لتسريع الإنترنت",
            ],
            "correct": 1,
            "explanation": "مجموعة الاختبار تقيس الأداء الحقيقي على بيانات لم يرها النموذج أثناء التدريب.",
        },
        {
            "id": "ai_2",
            "skill_key": "ai_ml",
            "skill_label": "Machine Learning & AI",
            "question": "ما هو مفهوم Overfitting (فرط التخصيص) في نماذج الذكاء الاصطناعي؟",
            "options": [
                "حفظ النموذج لتفاصيل وضوضاء بيانات التدريب مما يضعف أداءه على البيانات الجديدة",
                "استخدام GPU سريع في التدريب",
                "تنظيف البيانات المفقودة",
                "تصنيف الصور إلى فئتين",
            ],
            "correct": 0,
            "explanation": "الـ Overfitting يحدث حين يحقق النموذج دقة عالية جدًا في التدريب ومنخفضة جدًا في الاختبار.",
        },
    ],
    "excel_bi": [
        {
            "id": "bi_1",
            "skill_key": "excel_bi",
            "skill_label": "تحليل البيانات وPower BI",
            "question": "ما الخطوة الأولى والأهم قبل بناء أي لوحة تحكم (Dashboard) في Power BI أو Excel؟",
            "options": [
                "تلوين الخلايا بألوان عشوائية",
                "تنظيف البيانات ومعالجة القيم المفقودة والمكررة (Data Cleaning / Power Query)",
                "طباعة الملف فورًا",
                "حذف العناوين من الأعمدة",
            ],
            "correct": 1,
            "explanation": "دقة التحليل والقرارات تعتمد كليًا على نظافة وجودة البيانات المدخلة.",
        },
        {
            "id": "bi_2",
            "skill_key": "excel_bi",
            "skill_label": "تحليل البيانات وPower BI",
            "question": "في Power BI، ما اللغة المستخدمة لكتابة المقاييس الحسابية (Measures) مثل نسبة النمو الشهري؟",
            "options": ["HTML", "DAX (Data Analysis Expressions)", "CSS", "Bash"],
            "correct": 1,
            "explanation": "DAX هي لغة المعادلات التحليلية الرسمية داخل Power BI وPower Pivot.",
        },
    ],
    "linux_net": [
        {
            "id": "cy_1",
            "skill_key": "linux_net",
            "skill_label": "الأمن السيبراني والشبكات",
            "question": "ما الفرق الأساسي بين بروتوكول HTTP وHTTPS؟",
            "options": [
                "HTTPS يشفّر الاتصال بين المتصفح والسيرفر عبر TLS/SSL لحماية البيانات",
                "HTTP أسرع ولا يعمل مع الصور",
                "HTTPS يعمل بدون إنترنت",
                "لا يوجد فرق أمني بينهما",
            ],
            "correct": 0,
            "explanation": "HTTPS يحمي البيانات من التنصت والتلاعب عبر التشفير وشهادات التحقق الرقمية.",
        },
        {
            "id": "cy_2",
            "skill_key": "linux_net",
            "skill_label": "الأمن السيبراني والشبكات",
            "question": "ما هي ثغرة XSS (Cross-Site Scripting) وكيف نمنعها؟",
            "options": [
                "حقن كود JavaScript خبيث داخل الصفحة؛ ونمنعها بتعقيم المخرجات (HTML Escaping) وCSP",
                "انقطاع كابل الشبكة",
                "نسيان كلمة مرور Wi-Fi",
                "امتلاء مساحة القرص الصلب",
            ],
            "correct": 0,
            "explanation": "تعقيم المدخلات والمخرجات (Escaping) يمنع المتصفح من تنفيذ أكواد ضارة يكتبها مهاجم.",
        },
    ],
    "figma": [
        {
            "id": "fg_1",
            "skill_key": "figma",
            "skill_label": "UI/UX & Figma",
            "question": "ما فائدة استخدام Auto Layout وComponents داخل Figma؟",
            "options": [
                "تصعيب تعديل الشاشات",
                "بناء عناصر متجاوبة وقابلة لإعادة الاستخدام وتوحيد نظام التصميم (Design System)",
                "تحويل التصميم إلى صوت",
                "حذف الخطوط العربية",
            ],
            "correct": 1,
            "explanation": "Components وAuto Layout تضمن تناسق الواجهة وسرعة تعديلها وتجهيزها للتسليم للمبرمجين.",
        },
        {
            "id": "fg_2",
            "skill_key": "figma",
            "skill_label": "UI/UX & Figma",
            "question": "أي قاعدة أساسية تضمن سهولة القراءة وإتاحة الوصول لذوي الهمم في تصميم الواجهات؟",
            "options": [
                "استخدام نص رمادي فاتح جدًا على خلفية بيضاء",
                "تحقيق تباين لوني كافٍ (WCAG Contrast) وأحجام أزرار مريحة للضغط",
                "إخفاء جميع التسميات النصية",
                "وضع 20 زرًا متلاصقًا في سطر واحد",
            ],
            "correct": 1,
            "explanation": "معايير WCAG للتباين ومساحات اللمس المريحة تجعل التطبيق سهل الاستخدام للجميع.",
        },
    ],
    "docker_cloud": [
        {
            "id": "dk_1",
            "skill_key": "docker_cloud",
            "skill_label": "Docker & DevOps",
            "question": "ما المشكلة الرئيسية التي يحلّها Docker في فرق تطوير البرمجيات؟",
            "options": [
                "مشكلة «الكود يعمل على جهازي ولا يعمل على السيرفر» عبر تشغيل التطبيق في حاوية موحّدة",
                "كتابة محتوى التسويق",
                "تصميم الشعارات",
                "زيادة سعر الاستضافة",
            ],
            "correct": 0,
            "explanation": "الحاويات (Containers) تجمع التطبيق وكل مكتباته وبيئته في حزمة متطابقة عبر كل الأجهزة.",
        },
        {
            "id": "dk_2",
            "skill_key": "docker_cloud",
            "skill_label": "Docker & DevOps",
            "question": "ما المقصود بخط أنابيب CI/CD في هندسة DevOps؟",
            "options": [
                "تشغيل الاختبارات والبناء والنشر تلقائيًا عند كل تحديث آمن للكود",
                "إرسال الإيميلات يدويًا كل شهر",
                "تصميم قاعدة بيانات بدون نسخ احتياطي",
                "إيقاف السيرفر كل مساء",
            ],
            "correct": 0,
            "explanation": "التكامل والنشر المستمر يقلل الأخطاء البشرية ويسرّع وصول التحديثات للمستخدمين.",
        },
    ],
    "c_cpp": [
        {
            "id": "em_1",
            "skill_key": "c_cpp",
            "skill_label": "Embedded C & Microcontrollers",
            "question": "في لغة Embedded C، لماذا نستخدم الكلمة المفتاحية volatile مع المتغيرات المرتبطة بسجلات الهاردوير أو المقاطعات (Interrupts)؟",
            "options": [
                "لتسريع الطباعة على الشاشة",
                "لمنع المترجم (Compiler) من تحسين وإلغاء قراءة المتغير الذي قد يتغير من الهاردوير خارج تسلسل الكود",
                "لتكبير حجم الذاكرة",
                "لتحويل المتغير إلى نص",
            ],
            "correct": 1,
            "explanation": "volatile يُجبر المترجم على قراءة القيمة الفعلية من الذاكرة في كل مرة.",
        },
        {
            "id": "em_2",
            "skill_key": "c_cpp",
            "skill_label": "Embedded C & Microcontrollers",
            "question": "أي بروتوكول اتصال يُعد الأكثر انتشارًا داخل أنظمة السيارات (Automotive) للربط بين وحدات التحكم ECU؟",
            "options": ["CAN Bus", "FTP", "SMTP", "POP3"],
            "correct": 0,
            "explanation": "بروتوكول CAN Bus مصمم خصيصًا لبيئة السيارات لموثوقيته ومقاومته للتشويش.",
        },
    ],
    "testing": [
        {
            "id": "qa_1",
            "skill_key": "testing",
            "skill_label": "Software Testing & QA",
            "question": "ما العنصر الأهم عند كتابة تقرير خطأ برمجي (Bug Report) احترافي للمطورين؟",
            "options": [
                "كتابة «الموقع لا يعمل» فقط",
                "خطوات إعادة إنتاج الخطأ بدقة + النتيجة المتوقعة مقابل النتيجة الفعلية + لقطة شاشة",
                "إرسال الملف بدون وصف",
                "تجاهل البيئة والمتصفح",
            ],
            "correct": 1,
            "explanation": "الخطوات الواضحة (Steps to Reproduce) تختصر وقت الإصلاح وتثبت المشكلة بموضوعية.",
        },
        {
            "id": "qa_2",
            "skill_key": "testing",
            "skill_label": "Software Testing & QA",
            "question": "ما الفرق بين الاختبار الوظيفي (Functional Testing) واختبار الانحدار (Regression Testing)؟",
            "options": [
                "الانحدار يتأكد أن التعديلات الجديدة لم تكسر الميزات القديمة التي كانت تعمل بشكل سليم",
                "لا يوجد أي فرق",
                "الانحدار يتم قبل كتابة أي كود",
                "الاختبار الوظيفي خاص بقواعد البيانات فقط",
            ],
            "correct": 0,
            "explanation": "Regression Testing يحمي التطبيق من ظهور أعطال جانبية بعد كل تحديث جديد.",
        },
    ],
    "marketing": [
        {
            "id": "mk_1",
            "skill_key": "marketing",
            "skill_label": "التسويق الرقمي وتحليل الحملات",
            "question": "ما المقصود بمؤشر ROAS في الحملات الإعلانية المدفوعة؟",
            "options": [
                "العائد المالي المحقق مقابل كل جنيه تم إنفاقه على الإعلانات (Return On Ad Spend)",
                "عدد ألوان التصميم",
                "سرعة تحميل الموقع فقط",
                "عدد الموظفين في الشركة",
            ],
            "correct": 0,
            "explanation": "ROAS = إيرادات الحملة ÷ تكلفة الإعلان، وهو مؤشر أساسي لتقييم ربحية الحملة.",
        },
        {
            "id": "mk_2",
            "skill_key": "marketing",
            "skill_label": "التسويق الرقمي وتحليل الحملات",
            "question": "ما الهدف من اختبار A/B Testing في التسويق الرقمي؟",
            "options": [
                "مقارنة نسختين من إعلان أو صفحة هبوط لمعرفة أيهما يحقق معدل تحويل أعلى بالأرقام",
                "إغلاق الحساب الإعلاني",
                "زيادة الميزانية بدون قياس",
                "حذف الجمهور المستهدف",
            ],
            "correct": 0,
            "explanation": "اختبار A/B يعتمد على البيانات الحقيقية لتحسين معدل التحويل وتقليل تكلفة العميل.",
        },
    ],
    "git": [
        {
            "id": "git_1",
            "skill_key": "git",
            "skill_label": "Git & GitHub",
            "question": "ما فائدة إنشاء فرع جديد (Git Branch) عند تطوير ميزة جديدة في مشروع جماعي؟",
            "options": [
                "العمل على الميزة بعزل كامل دون تعطيل النسخة الرئيسية المستقرة (main)",
                "حذف سجل التعديلات السابق",
                "إيقاف عمل بقية الفريق",
                "تغيير لغة البرمجة",
            ],
            "correct": 0,
            "explanation": "الفروع تتيح التطوير والمراجعة عبر Pull Request قبل الدمج في الفرع الرئيسي.",
        },
    ],
    "accounting": [
        {
            "id": "acc_1",
            "skill_key": "accounting",
            "skill_label": "المحاسبة المالية",
            "question": "ما المعادلة المحاسبية الأساسية التي تقوم عليها الميزانية العمومية (قائمة المركز المالي)؟",
            "options": [
                "الأصول = الالتزامات + حقوق الملكية",
                "الإيرادات = الأصول + المصروفات",
                "المصروفات = حقوق الملكية فقط",
                "النقدية = المبيعات × الضريبة",
            ],
            "correct": 0,
            "explanation": "معادلة الميزانية (Assets = Liabilities + Equity) هي الأساس الذي يضمن توازن القيد المزدوج.",
        },
        {
            "id": "acc_2",
            "skill_key": "accounting",
            "skill_label": "المحاسبة المالية",
            "question": "أي قائمة مالية توضح صافي الربح أو الخسارة للشركة خلال فترة مالية محددة؟",
            "options": [
                "قائمة الدخل (Income Statement)",
                "كشف الحضور والانصراف",
                "سجل الموردين فقط",
                "دفتر الشيكات",
            ],
            "correct": 0,
            "explanation": "قائمة الدخل تقابل الإيرادات بالمصروفات خلال الفترة للوصول إلى صافي الربح أو الخسارة.",
        },
    ],
    "erp_tax": [
        {
            "id": "tax_1",
            "skill_key": "erp_tax",
            "skill_label": "الضرائب وبرامج ERP",
            "question": "ما الفائدة الرئيسية لاستخدام نظام ERP (مثل Odoo أو SAP) داخل الشركات؟",
            "options": [
                "ربط الحسابات والمخازن والمبيعات والموارد البشرية في قاعدة بيانات واحدة لحظيًا",
                "تصميم الإعلانات المصورة فقط",
                "إلغاء الحاجة للمراجعة المالية",
                "حذف الفواتير القديمة تلقائيًا",
            ],
            "correct": 0,
            "explanation": "أنظمة ERP توحّد بيانات الإدارات وتقلل الأخطاء اليدوية وتصدر تقارير مالية دقيقة فورًا.",
        },
        {
            "id": "tax_2",
            "skill_key": "erp_tax",
            "skill_label": "الضرائب وبرامج ERP",
            "question": "في منظومة الضرائب المصرية، ما الغرض من التسجيل في منظومة الفاتورة الإلكترونية (ETA)؟",
            "options": [
                "توثيق الفواتير التجارية إلكترونيًا لدى مصلحة الضرائب لضمان الشفافية وسهولة الفحص الضريبي",
                "إرسال رسائل دعائية للعملاء",
                "إلغاء ضريبة القيمة المضافة بالكامل",
                "حساب ساعات عمل الموظفين فقط",
            ],
            "correct": 0,
            "explanation": "الفاتورة الإلكترونية توثّق المعاملات التجارية لحظيًا وتُعد شرطًا أساسيًا لخصم الضريبة والتعامل مع الشركات.",
        },
    ],
    "graphic_design": [
        {
            "id": "gd_1",
            "skill_key": "graphic_design",
            "skill_label": "تصميم الجرافيك",
            "question": "ما نظام الألوان الصحيح عند تجهيز تصميم للطباعة الورقية (مثل الكروت والبروشورات) مقارنة بالسوشيال ميديا؟",
            "options": [
                "CMYK للطباعة الورقية، وRGB للشاشات والسوشيال ميديا",
                "RGB للطباعة الورقية دائمًا",
                "الأبيض والأسود فقط للشاشات",
                "لا يوجد أي فرق بين النظامين",
            ],
            "correct": 0,
            "explanation": "نظام CMYK مخصص لأحبار الطباعة بينما RGB مخصص لإضاءة الشاشات والويب.",
        },
        {
            "id": "gd_2",
            "skill_key": "graphic_design",
            "skill_label": "تصميم الجرافيك",
            "question": "لماذا يُفضّل تصميم الشعارات (Logos) باستخدام Adobe Illustrator بدلًا من Photoshop؟",
            "options": [
                "لأن Illustrator يعتمد على الرسوم المتجهة (Vector) التي لا تفقد جودتها مهما تم تكبيرها",
                "لأن Photoshop لا يدعم الألوان",
                "لأن Illustrator لا يحتاج إلى جهاز كمبيوتر",
                "لأن الشعارات لا تُطبع أبدًا",
            ],
            "correct": 0,
            "explanation": "ملفات Vector تحافظ على دقة حادة في كل الأحجام من كارت شخصي وحتى لافتة إعلانية ضخمة.",
        },
    ],
    "hr_recruiting": [
        {
            "id": "hr_1",
            "skill_key": "hr_recruiting",
            "skill_label": "الموارد البشرية والتوظيف",
            "question": "ما أسلوب STAR المستخدم في مقابلات التوظيف الاحترافية لتقييم المرشحين؟",
            "options": [
                "تقييم المرشح عبر الموقف والمهمة والإجراء والنتيجة (Situation, Task, Action, Result)",
                "سؤال المرشح عن اسمه فقط",
                "تقييم المرشح من صورة البطاقة فقط",
                "إعطاء اختبار رياضيات عشوائي لكل الوظائف",
            ],
            "correct": 0,
            "explanation": "منهجية STAR تقيس السلوك والخبرة العملية الحقيقية للمتقدم بموضوعية عالية.",
        },
        {
            "id": "hr_2",
            "skill_key": "hr_recruiting",
            "skill_label": "الموارد البشرية والتوظيف",
            "question": "ما الغرض من إعداد الوصف الوظيفي (Job Description) بدقة قبل نشر إعلان التوظيف؟",
            "options": [
                "تحديد المهام والمهارات المطلوبة ومعايير التقييم بوضوح لجذب المرشحين المناسبين",
                "تأخير عملية التوظيف دون سبب",
                "إخفاء طبيعة العمل عن المتقدمين",
                "استبدال عقد العمل القانوني",
            ],
            "correct": 0,
            "explanation": "الوصف الوظيفي الواضح يرفع جودة المتقدمين ويختصر وقت الفرز والمقابلات.",
        },
    ],
    "communication": [
        {
            "id": "cs_1",
            "skill_key": "communication",
            "skill_label": "خدمة العملاء والتواصل",
            "question": "ما التصرف الاحترافي الأول عند التعامل مع عميل غاضب بسبب تأخر طلبه؟",
            "options": [
                "الإنصات باهتمام، الاعتذار بلباقة، إظهار التفهم، والبدء فورًا في حل المشكلة بخطوات واضحة",
                "إغلاق المحادثة فورًا دون رد",
                "إلقاء اللوم على العميل بحدة",
                "تجاهل الرسالة حتى اليوم التالي",
            ],
            "correct": 0,
            "explanation": "التعاطف والشفافية وتقديم خطة حل واضحة تحول الموقف السلبي إلى ولاء طويل الأمد.",
        },
        {
            "id": "cs_2",
            "skill_key": "communication",
            "skill_label": "خدمة العملاء والتواصل",
            "question": "ما المقصود بمؤشر CSAT في فرق دعم وتجربة العملاء؟",
            "options": [
                "درجة رضا العملاء عن الخدمة المقدمة (Customer Satisfaction Score)",
                "عدد أجهزة الكمبيوتر في المكتب",
                "حجم قاعدة بيانات الموقع",
                "تكلفة الكهرباء الشهرية",
            ],
            "correct": 0,
            "explanation": "CSAT يقيس مباشرة مدى رضا العميل بعد إنهاء تذكرة الدعم أو المحادثة.",
        },
    ],
    "crm_sales": [
        {
            "id": "crm_1",
            "skill_key": "crm_sales",
            "skill_label": "أنظمة CRM والمبيعات",
            "question": "ما الدور الأساسي لنظام CRM (مثل HubSpot أو Zendesk) في فرق خدمة العملاء والمبيعات؟",
            "options": [
                "تنظيم بيانات العملاء وسجل المحادثات والتذاكر ومتابعة كل فرصة بيع بدقة",
                "تعديل الصور الفوتوغرافية",
                "برمجة أنظمة السيارات",
                "إلغاء التواصل مع العملاء",
            ],
            "correct": 0,
            "explanation": "أنظمة CRM تحفظ تاريخ كل عميل مما يمنع تكرار الأسئلة ويرفع سرعة الحل ونسبة إتمام الصفقات.",
        },
        {
            "id": "crm_2",
            "skill_key": "crm_sales",
            "skill_label": "أنظمة CRM والمبيعات",
            "question": "ما المقصود بمؤشر FCR (First Contact Resolution) في مراكز دعم العملاء؟",
            "options": [
                "نسبة المشكلات التي يتم حلها بالكامل من أول تواصل مع العميل دون الحاجة لتحويلات متكررة",
                "عدد المكالمات المفقودة يوميًا",
                "زمن تسجيل دخول الموظف",
                "عدد الإعلانات المنشورة",
            ],
            "correct": 0,
            "explanation": "ارتفاع FCR يعني كفاءة عالية في حل المشكلات ورضا أكبر لدى العملاء.",
        },
    ],
}

# ربط كل مسار وظيفي بمجموعات الأسئلة المطابقة لمتطلباته الفعلية
CAREER_EXAM_BUCKETS: Dict[str, List[str]] = {
    "frontend": ["html_css", "javascript", "react", "typescript", "git"],
    "full_stack": ["html_css", "javascript", "react", "nodejs", "sql"],
    "backend": ["python", "nodejs", "sql", "docker_cloud", "git"],
    "mobile_flutter": ["flutter", "sql", "git", "figma"],
    "ai_ml": ["python", "ai_ml", "sql", "git"],
    "data_analyst": ["excel_bi", "sql", "python"],
    "cybersecurity": ["linux_net", "python", "sql"],
    "ui_ux": ["figma", "html_css"],
    "devops_cloud": ["docker_cloud", "linux_net", "python", "git"],
    "embedded": ["c_cpp", "python", "git"],
    "qa_testing": ["testing", "sql", "javascript", "git"],
    "digital_marketing": ["marketing", "excel_bi"],
    "accounting_finance": ["accounting", "erp_tax", "excel_bi"],
    "graphic_design": ["graphic_design", "figma", "marketing"],
    "hr_specialist": ["hr_recruiting", "communication", "excel_bi"],
    "customer_success": ["communication", "crm_sales", "excel_bi"],
}


def _build_qr(verify_url: str) -> Dict:
    """
    يولّد رمز QR حقيقي ISO/IEC 18004 كـ SVG متجاوب بـ viewBox ومنطقة هدوء 4 وحدات (border=4)
    حتى لا يُقصّ أبدًا عند التصغير أو الطباعة ويكون قابلًا للمسح الفوري بأي كاميرا هاتف.
    """
    qr = segno.make(verify_url, error="m")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="svg",
        border=4,
        dark="#000000",
        light="#ffffff",
        xmldecl=False,
        omitsize=True,
        svgclass="segno-qr",
    )
    svg = buf.getvalue().decode("utf-8")
    matrix = [[1 if cell else 0 for cell in row] for row in qr.matrix]
    return {"qr_svg": svg, "qr_matrix": matrix}


def _questions_for_career(career_id: str) -> List[Dict]:
    buckets = CAREER_EXAM_BUCKETS.get(career_id) or ["html_css", "javascript", "python", "sql"]
    out: List[Dict] = []
    for b in buckets:
        out.extend(SKILL_QUESTION_BANK.get(b, []))
    # نختار حتى 6-8 أسئلة متوازنة تغطي كل المهارات المطلوبة للوظيفة
    return out[:8]


def _load_custom_questions(db: Optional[Session], job_id: Optional[str]) -> List[Dict]:
    if db is None or not job_id:
        return []
    rows = db.scalars(
        select(CustomJobQuestion)
        .where(CustomJobQuestion.job_id == job_id)
        .order_by(CustomJobQuestion.id.asc())
    ).all()
    out: List[Dict] = []
    for r in rows:
        opts = json.loads(r.options_json or "[]")
        if len(opts) < 2:
            continue
        c_idx = int(r.correct_idx or 0)
        if c_idx < 0 or c_idx >= len(opts):
            c_idx = 0
        out.append(
            {
                "id": f"cq_{r.id}",
                "skill_key": "company_custom",
                "skill_label": r.skill_label or "اختبار مخصص من الشركة",
                "question": r.question,
                "options": opts,
                "correct": c_idx,
                "explanation": r.explanation or "سؤال تقييم فني مخصص أضافته الشركة لهذه الوظيفة.",
                "is_custom": True,
            }
        )
    return out


def _questions_for_career_and_job(
    career_id: str,
    job_id: Optional[str] = None,
    db: Optional[Session] = None,
) -> List[Dict]:
    custom_qs = _load_custom_questions(db, job_id)
    base_qs = _questions_for_career(career_id)
    return custom_qs + base_qs


def list_exam_catalog() -> List[Dict]:
    items = []
    for p in CAREER_PROFILES:
        qs = _questions_for_career(p["id"])
        skills = sorted({q["skill_label"] for q in qs})
        items.append(
            {
                "career_id": p["id"],
                "title": p["title"],
                "title_en": p["title_en"],
                "category": p["category"],
                "icon": p["icon"],
                "questions_count": len(qs),
                "pass_threshold": PASS_THRESHOLD,
                "duration_minutes": max(8, len(qs) * 2),
                "skills_tested": skills,
            }
        )
    return items


def get_exam_for_career(
    career_id: str,
    job_id: Optional[str] = None,
    job_title: Optional[str] = None,
    db: Optional[Session] = None,
) -> Dict:
    career = get_career(career_id)
    if not career:
        raise HTTPException(status_code=404, detail="المسار الوظيفي غير موجود لهذا الاختبار")

    resolved_job_title = job_title
    if not resolved_job_title and job_id and db is not None:
        job_row = db.get(JobPosting, job_id)
        if job_row is not None:
            resolved_job_title = job_row.title

    qs = _questions_for_career_and_job(career_id, job_id=job_id, db=db)
    custom_count = sum(1 for q in qs if q.get("is_custom"))
    public_questions = [
        {
            "id": q["id"],
            "skill_key": q["skill_key"],
            "skill_label": q["skill_label"],
            "question": q["question"],
            "options": q["options"],
            "is_custom": bool(q.get("is_custom", False)),
        }
        for q in qs
    ]
    return {
        "career_id": career["id"],
        "career_title": career["title"],
        "job_id": job_id,
        "job_title": resolved_job_title or career["title"],
        "icon": career["icon"],
        "pass_threshold": PASS_THRESHOLD,
        "duration_minutes": max(8, len(qs) * 2),
        "questions_count": len(qs),
        "custom_questions_count": custom_count,
        "skills_tested": sorted({q["skill_label"] for q in qs}),
        "questions": public_questions,
    }


def _build_verify_url(verify_base_url: str, cert_code: str) -> str:
    base = (verify_base_url or "http://127.0.0.1:8501").rstrip("/")
    # على سيرفر التطوير المنفصل (بورت 8501/8510) نستخدم رابط الهاش مباشرة؛
    # أما على النطاق الإنتاجي الموحّد (Vercel / HTTPS) نستخدم /verify/{code} الأقصر والأضمن لكل كاميرات الهواتف
    if base.endswith((":8501", ":8510")):
        return f"{base}/#/verify/{cert_code}"
    return f"{base}/verify/{cert_code}"


def _format_certificate(attempt: ExamAttempt, verify_base_url: str) -> Dict:
    verify_url = _build_verify_url(verify_base_url, attempt.cert_code)
    qr = _build_qr(verify_url)
    return {
        "cert_code": attempt.cert_code,
        "verified": True,
        "passed": attempt.passed,
        "status_label": "اجتاز الاختبار بنجاح — شهادة موثّقة" if attempt.passed else "لم يجتز الحد الأدنى (يمكن الإعادة بعد مراجعة الكورسات)",
        "career_id": attempt.career_id,
        "career_title": attempt.career_title,
        "job_id": attempt.job_id,
        "job_title": attempt.job_title or attempt.career_title,
        "profile_id": attempt.profile_id,
        "candidate_name": attempt.candidate_name,
        "candidate_email": attempt.candidate_email,
        "score": attempt.score,
        "total_questions": attempt.total_questions,
        "percentage": attempt.percentage,
        "pass_threshold": PASS_THRESHOLD,
        "skill_breakdown": json.loads(attempt.skill_breakdown_json or "[]"),
        "answers_review": json.loads(attempt.answers_review_json or "[]"),
        "issued_at": attempt.created_at.isoformat() + "Z",
        "verify_url": verify_url,
        "qr_svg": qr["qr_svg"],
        "qr_matrix": qr["qr_matrix"],
    }


def submit_exam(
    db: Session,
    career_id: str,
    candidate_name: str,
    answers: Dict[str, int],
    candidate_email: str = "",
    profile_id: Optional[str] = None,
    job_id: Optional[str] = None,
    job_title: Optional[str] = None,
    verify_base_url: str = "http://127.0.0.1:8501",
) -> Dict:
    career = get_career(career_id)
    if not career:
        raise HTTPException(status_code=404, detail="المسار الوظيفي غير موجود")

    resolved_job_title = job_title
    if not resolved_job_title and job_id:
        job_row = db.get(JobPosting, job_id)
        if job_row is not None:
            resolved_job_title = job_row.title

    qs = _questions_for_career_and_job(career_id, job_id=job_id, db=db)
    if not qs:
        raise HTTPException(status_code=400, detail="لا توجد أسئلة مسجلة لهذا المسار")

    correct_count = 0
    skill_stats: Dict[str, Dict] = {}
    review: List[Dict] = []

    for q in qs:
        qid = q["id"]
        selected_idx = answers.get(qid)
        is_ok = (selected_idx is not None) and (int(selected_idx) == int(q["correct"]))
        if is_ok:
            correct_count += 1

        sk = q["skill_key"]
        st = skill_stats.setdefault(
            sk,
            {"skill_key": sk, "skill_label": q["skill_label"], "correct": 0, "total": 0},
        )
        st["total"] += 1
        if is_ok:
            st["correct"] += 1

        opts = q["options"]
        sel_text = opts[selected_idx] if isinstance(selected_idx, int) and 0 <= selected_idx < len(opts) else "لم يتم اختيار إجابة"
        review.append(
            {
                "id": qid,
                "skill_label": q["skill_label"],
                "question": q["question"],
                "selected_answer": sel_text,
                "correct_answer": opts[q["correct"]],
                "is_correct": is_ok,
                "explanation": q["explanation"],
                "is_custom": bool(q.get("is_custom", False)),
            }
        )

    total = len(qs)
    pct = int(round((correct_count / total) * 100)) if total else 0
    passed = pct >= PASS_THRESHOLD

    breakdown = []
    for st in skill_stats.values():
        spct = int(round((st["correct"] / max(1, st["total"])) * 100))
        breakdown.append(
            {
                "skill_key": st["skill_key"],
                "skill_label": st["skill_label"],
                "correct": st["correct"],
                "total": st["total"],
                "percent": spct,
                "status": "متقن" if spct >= 60 else "يحتاج مراجعة الكورس",
            }
        )

    cert_code = f"RB-CERT-{secrets.token_hex(3).upper()}"
    while db.get(ExamAttempt, cert_code) is not None:
        cert_code = f"RB-CERT-{secrets.token_hex(3).upper()}"

    attempt = ExamAttempt(
        cert_code=cert_code,
        career_id=career["id"],
        career_title=career["title"],
        job_id=job_id,
        job_title=resolved_job_title or career["title"],
        profile_id=profile_id,
        candidate_name=candidate_name.strip(),
        candidate_email=candidate_email.strip(),
        score=correct_count,
        total_questions=total,
        percentage=pct,
        passed=passed,
        skill_breakdown_json=json.dumps(breakdown, ensure_ascii=False),
        answers_review_json=json.dumps(review, ensure_ascii=False),
    )
    db.add(attempt)
    if passed and profile_id:
        create_notification(
            db,
            profile_id=profile_id,
            kind="certificate",
            title=f"مبروك! صدرت شهادتك الموثّقة بالـ QR — {career['title']}",
            body=f"اجتزت الاختبار بنسبة {pct}% برمز الشهادة {cert_code}. يمكنك عرضها أو إرفاقها تلقائيًا في الـ CV والتقديمات.",
            link=f"#/verify/{cert_code}",
            commit=False,
        )
    db.commit()
    db.refresh(attempt)
    return _format_certificate(attempt, verify_base_url)


def get_certificate(db: Session, cert_code: str, verify_base_url: str = "http://127.0.0.1:8501") -> Dict:
    code = (cert_code or "").strip().upper()
    attempt = db.get(ExamAttempt, code)
    if not attempt:
        raise HTTPException(status_code=404, detail="رمز الشهادة غير موجود — تأكد من صحة رمز الـ QR.")
    return _format_certificate(attempt, verify_base_url)


def list_certificates(
    db: Session,
    profile_id: Optional[str] = None,
    email: Optional[str] = None,
    verify_base_url: str = "http://127.0.0.1:8501",
) -> List[Dict]:
    stmt = select(ExamAttempt).order_by(ExamAttempt.created_at.desc()).limit(50)
    if profile_id:
        stmt = stmt.where(ExamAttempt.profile_id == profile_id)
    elif email:
        stmt = stmt.where(ExamAttempt.candidate_email == email.strip())
    rows = db.scalars(stmt).all()
    return [_format_certificate(r, verify_base_url) for r in rows]


def export_exams_bundle() -> List[Dict]:
    """يصدر بنك الاختبارات لتطبيق الموبايل ليعمل أوفلاين أيضًا."""
    out = []
    for p in CAREER_PROFILES:
        qs = _questions_for_career(p["id"])
        out.append(
            {
                "career_id": p["id"],
                "career_title": p["title"],
                "icon": p["icon"],
                "pass_threshold": PASS_THRESHOLD,
                "questions": qs,
            }
        )
    return out
