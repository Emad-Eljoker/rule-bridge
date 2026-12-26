"""
البيانات التجريبية للمشروع.

كل حاجة هنا تجريبية ومكتوبة للتوضيح بس — مش شروط رسمية لأي جهة.
المصادر أسماء توضيحية، والتواريخ جزء من المثال.
"""

from __future__ import annotations

# helper صغير عشان الكتابة تبقى أقصر
def doc(key: str, label: str, op: str = "require") -> dict:
    return {"kind": "document", "key": key, "label": label, "op": op}


def cond(key: str, label: str, op: str, value: float | None = None, text: str | None = None) -> dict:
    return {"kind": "condition", "key": key, "label": label, "op": op, "value_num": value, "value_text": text}


RULES: list[dict] = [
    # ------------------------------------------------------------------ التعليم
    {
        "rule_id": "EDU-001",
        "domain": "education",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "التقديم على منحة التفوق الدراسي",
                    "service": "منحة التفوق الدراسي",
                    "summary": "شروط التقديم على منحة التفوق للطلاب المنتظمين.",
                    "source_name": "وزارة التعليم العالي والبحث العلمي — دليل المنح الدراسية",
                    "source_url": "https://mohesr.gov.eg",
                    "source_date": "2025-08-01",
                    "effective_date": "2025-09-01",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("student_id", "بطاقة الطالب"),
                        doc("academic_record", "سجل الدرجات"),
                        doc("income_proof", "إثبات دخل الأسرة"),
                        cond("min_grade", "الحد الأدنى للنسبة المئوية", "min", 80),
                    ],
                },
            },
            {
                "state": "approved",
                "version": {
                    "title": "التقديم على منحة التفوق الدراسي",
                    "service": "منحة التفوق الدراسي",
                    "summary": "شروط التقديم على منحة التفوق للطلاب المنتظمين.",
                    "source_name": "وزارة التعليم العالي والبحث العلمي — تحديث شروط المنح 2026",
                    "source_url": "https://mohesr.gov.eg",
                    "source_date": "2026-08-10",
                    "effective_date": "2026-09-01",
                    "risk_level": "high",
                    "change_note": "رفع الحد الأدنى من 80% إلى 85% وإضافة توصية معلم",
                    "requirements": [
                        doc("student_id", "بطاقة الطالب"),
                        doc("academic_record", "سجل الدرجات"),
                        doc("income_proof", "إثبات دخل الأسرة"),
                        doc("teacher_recommendation", "توصية معلم"),
                        cond("min_grade", "الحد الأدنى للنسبة المئوية", "min", 85),
                    ],
                },
            },
            {
                "state": "pending",
                "version": {
                    "title": "التقديم على منحة التفوق الدراسي",
                    "service": "منحة التفوق الدراسي",
                    "summary": "شروط التقديم على منحة التفوق للطلاب المنتظمين.",
                    "source_name": "وزارة التعليم العالي والبحث العلمي — مقترح شروط المنح 2027",
                    "source_url": "https://mohesr.gov.eg",
                    "source_date": "2026-12-15",
                    "effective_date": "2027-09-01",
                    "risk_level": "high",
                    "change_note": "تعديل مقترح: رفع الحد الأدنى إلى 88% وإضافة شهادة حسن سيرة",
                    "requirements": [
                        doc("student_id", "بطاقة الطالب"),
                        doc("academic_record", "سجل الدرجات"),
                        doc("income_proof", "إثبات دخل الأسرة"),
                        doc("teacher_recommendation", "توصية معلم"),
                        doc("good_conduct", "شهادة حسن سيرة"),
                        cond("min_grade", "الحد الأدنى للنسبة المئوية", "min", 88),
                    ],
                },
            },
        ],
    },
    {
        "rule_id": "EDU-002",
        "domain": "education",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "صرف مكافأة التفوق الشهرية",
                    "service": "مكافأة التفوق",
                    "summary": "صرف المكافأة مرتبط باستمرار استحقاق منحة التفوق.",
                    "source_name": "وزارة التعليم العالي والبحث العلمي — لائحة المكافآت",
                    "source_url": "https://mohesr.gov.eg",
                    "source_date": "2026-02-01",
                    "effective_date": "2026-03-01",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("student_id", "بطاقة الطالب"),
                        doc("bank_account", "بيان حساب بنكي"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "EDU-003",
        "domain": "education",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تجديد الإعفاء من المصروفات الدراسية",
                    "service": "الإعفاء من المصروفات",
                    "summary": "الإعفاء بيتجدد بعد التأكد من استمرار صرف المكافأة.",
                    "source_name": "وزارة التربية والتعليم والتعليم الفني — شؤون الطلاب",
                    "source_url": "https://moe.gov.eg",
                    "source_date": "2026-02-15",
                    "effective_date": "2026-03-15",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("student_id", "بطاقة الطالب"),
                        doc("fee_statement", "بيان المصروفات"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "EDU-004",
        "domain": "education",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "التقديم على منحة تفوق إضافية",
                    "service": "منحة تفوق إضافية",
                    "summary": "منحة إضافية للطلاب الحاصلين على منحة التفوق الأساسية.",
                    "source_name": "وزارة التعليم العالي والبحث العلمي — دليل المنح الإضافية",
                    "source_url": "https://mohesr.gov.eg",
                    "source_date": "2026-04-01",
                    "effective_date": "2026-05-01",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("student_id", "بطاقة الطالب"),
                        doc("academic_record", "سجل الدرجات"),
                    ],
                },
            }
        ],
    },
    # --------------------------------------------------------------------- الصحة
    {
        "rule_id": "HLT-001",
        "domain": "health",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "فتح ملف طبي في مستشفى حكومي",
                    "service": "فتح ملف طبي",
                    "summary": "فتح الملف الطبي لأول مرة في المستشفى.",
                    "source_name": "الهيئة العامة للتأمين الصحي الشامل — فتح الملف الطبي",
                    "source_url": "https://uhia.gov.eg",
                    "source_date": "2026-01-10",
                    "effective_date": "2026-02-01",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("referral_letter", "خطاب تحويل من الوحدة الصحية"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "HLT-002",
        "domain": "health",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "صرف دواء للأمراض المزمنة",
                    "service": "صرف دواء مزمن",
                    "summary": "الصرف الشهري للأدوية المزمنة مرتبط بوجود ملف طبي مفتوح.",
                    "source_name": "الهيئة العامة للتأمين الصحي الشامل — تعليمات صرف الأدوية",
                    "source_url": "https://uhia.gov.eg",
                    "source_date": "2026-01-20",
                    "effective_date": "2026-02-10",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("prescription", "روشتة معتمدة"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "HLT-003",
        "domain": "health",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "إجراء فحص طبي للعمل",
                    "service": "فحص طبي للعمل",
                    "summary": "فحص اللياقة الطبية المطلوب لجهة العمل.",
                    "source_name": "الهيئة العامة للتأمين الصحي الشامل — لائحة الفحوصات الطبية",
                    "source_url": "https://uhia.gov.eg",
                    "source_date": "2026-03-05",
                    "effective_date": "2026-03-20",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("employer_letter", "خطاب من جهة العمل"),
                        cond("min_age", "السن لا يقل عن", "min", 18),
                    ],
                },
            }
        ],
    },
    # ------------------------------------------------------------------ الحكومة
    {
        "rule_id": "GOV-001",
        "domain": "government",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "استخراج بطاقة رقم قومي لأول مرة",
                    "service": "استخراج بطاقة رقم قومي",
                    "summary": "استخراج البطاقة لأول مرة لمن هم في سن التجديد.",
                    "source_name": "وزارة الداخلية المصرية — قطاع الأحوال المدنية",
                    "source_url": "https://moi.gov.eg",
                    "source_date": "2026-01-05",
                    "effective_date": "2026-01-20",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("birth_certificate", "شهادة الميلاد"),
                        doc("guardian_national_id", "بطاقة الرقم القومي لولي الأمر"),
                        cond("max_age", "السن لا يزيد عن", "max", 16),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "GOV-002",
        "domain": "government",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تجديد بطاقة الرقم القومي",
                    "service": "تجديد بطاقة الرقم القومي",
                    "summary": "تجديد البطاقة قبل انتهاء صلاحيتها.",
                    "source_name": "بوابة مصر الرقمية — خدمات الأحوال المدنية",
                    "source_url": "https://digital.gov.eg",
                    "source_date": "2026-01-05",
                    "effective_date": "2026-01-20",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "البطاقة الحالية"),
                        doc("utility_receipt", "إيصال مرافق حديث"),
                        cond("min_age", "السن لا يقل عن", "min", 16),
                    ],
                },
            },
            {
                "state": "pending",
                "version": {
                    "title": "تجديد بطاقة الرقم القومي",
                    "service": "تجديد بطاقة الرقم القومي",
                    "summary": "تجديد البطاقة قبل انتهاء صلاحيتها.",
                    "source_name": "بوابة مصر الرقمية — تحديث إجراءات الأحوال المدنية",
                    "source_url": "https://digital.gov.eg",
                    "source_date": "2026-12-10",
                    "effective_date": "2027-01-01",
                    "risk_level": "high",
                    "change_note": "تعديل مقترح: إضافة كشف سكن وإلغاء إيصال المرافق",
                    "requirements": [
                        doc("national_id", "البطاقة الحالية"),
                        doc("housing_proof", "كشف سكن"),
                        cond("min_age", "السن لا يقل عن", "min", 16),
                    ],
                },
            },
        ],
    },
    {
        "rule_id": "GOV-003",
        "domain": "government",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "استخراج شهادة ميلاد بدل فاقد",
                    "service": "شهادة ميلاد بدل فاقد",
                    "summary": "بدل فاقد لشهادة الميلاد.",
                    "source_name": "بوابة مصر الرقمية — خدمات الأحوال المدنية",
                    "source_url": "https://digital.gov.eg",
                    "source_date": "2026-01-05",
                    "effective_date": "2026-01-20",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [doc("national_id", "البطاقة الحالية")],
                },
            }
        ],
    },
    {
        "rule_id": "GOV-004",
        "domain": "government",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تجديد جواز السفر",
                    "service": "تجديد جواز السفر",
                    "summary": "تجديد جواز سفر منتهي الصلاحية.",
                    "source_name": "وزارة الداخلية المصرية — الإدارة العامة للجوازات والهجرة",
                    "source_url": "https://moi.gov.eg",
                    "source_date": "2026-02-01",
                    "effective_date": "2026-02-15",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("passport_photo", "صور شخصية حديثة"),
                        cond("min_age", "السن لا يقل عن", "min", 18),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "GOV-005",
        "domain": "government",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تجديد بطاقة الرقم القومي — دليل خدمات المحافظة",
                    "service": "تجديد بطاقة الرقم القومي",
                    "summary": "نسخة تانية لنفس الخدمة من مصدر مختلف (مقصود إنها تتعارض).",
                    "source_name": "وزارة الداخلية المصرية — قطاع الأحوال المدنية (مصدر موازٍ)",
                    "source_url": "https://moi.gov.eg",
                    "source_date": "2026-06-01",
                    "effective_date": "2026-06-15",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "البطاقة الحالية"),
                        doc("housing_proof", "كشف سكن"),
                        cond("max_age", "السن لا يزيد عن", "max", 15),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "GOV-006",
        "domain": "government",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تسجيل محل تجاري",
                    "service": "تسجيل محل تجاري",
                    "summary": "تسجيل محل تجاري جديد في السجل.",
                    "source_name": "بوابة مصر الرقمية — خدمات السجل التجاري",
                    "source_url": "https://digital.gov.eg",
                    "source_date": "2026-04-01",
                    "effective_date": "2026-04-20",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("lease_contract", "عقد إيجار موثق"),
                    ],
                },
            }
        ],
    },
    # ------------------------------------------------------------------ التوظيف
    {
        "rule_id": "EMP-001",
        "domain": "employment",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "التقدم لوظيفة حكومية",
                    "service": "التقدم لوظيفة حكومية",
                    "summary": "شروط التقدم للمسابقات الحكومية.",
                    "source_name": "بوابة الوظائف الحكومية — الجهاز المركزي للتنظيم والإدارة",
                    "source_url": "https://jobs.caoa.gov.eg",
                    "source_date": "2026-01-15",
                    "effective_date": "2026-02-01",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("graduation_certificate", "شهادة التخرج"),
                        doc("military_status", "موقف التجنيد"),
                        cond("min_age", "السن لا يقل عن", "min", 18),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "EMP-002",
        "domain": "employment",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تجديد تصريح العمل",
                    "service": "تجديد تصريح العمل",
                    "summary": "تجديد تصريح العمل السنوي.",
                    "source_name": "وزارة الداخلية المصرية — الإدارة العامة لتصاريح العمل",
                    "source_url": "https://moi.gov.eg",
                    "source_date": "2026-02-01",
                    "effective_date": "2026-02-15",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("work_permit", "تصريح العمل القديم"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "EMP-003",
        "domain": "employment",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "التقدم لبرنامج تدريب مهني",
                    "service": "تدريب مهني",
                    "summary": "برامج التدريب المهني للشباب.",
                    "source_name": "وزارة العمل المصرية — برامج التدريب المهني",
                    "source_url": "https://www.labour.gov.eg",
                    "source_date": "2026-03-01",
                    "effective_date": "2026-03-15",
                    "risk_level": "low",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        cond("min_age", "السن لا يقل عن", "min", 16),
                    ],
                },
            }
        ],
    },
    # ---------------------------------------------------------------------- المال
    {
        "rule_id": "FIN-001",
        "domain": "finance",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "فتح حساب بنكي للأفراد",
                    "service": "فتح حساب بنكي",
                    "summary": "فتح حساب جاري للأفراد.",
                    "source_name": "البنك المركزي المصري — ضوابط الشمول المالي وفتح الحسابات",
                    "source_url": "https://www.cbe.org.eg",
                    "source_date": "2026-01-10",
                    "effective_date": "2026-02-01",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("proof_of_address", "إثبات محل إقامة"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "FIN-002",
        "domain": "finance",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "فتح حساب ادخار",
                    "service": "فتح حساب ادخار",
                    "summary": "حساب ادخار بعائد شهري.",
                    "source_name": "بنك مصر — دليل فتح حسابات التوفير والادخار",
                    "source_url": "https://www.banquemisr.com",
                    "source_date": "2026-01-10",
                    "effective_date": "2026-02-01",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("proof_of_address", "إثبات محل إقامة"),
                        doc("income_proof", "إثبات دخل"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "FIN-003",
        "domain": "finance",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "طلب تمويل مشروعات صغيرة",
                    "service": "تمويل مشروعات صغيرة",
                    "summary": "تمويل المشروعات متناهية الصغر والصغيرة.",
                    "source_name": "جهاز تنمية المشروعات المتوسطة والصغيرة (MSMEDA)",
                    "source_url": "https://www.msmeda.org.eg",
                    "source_date": "2026-02-20",
                    "effective_date": "2026-03-10",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("proof_of_address", "إثبات محل إقامة"),
                        doc("income_proof", "إثبات دخل"),
                        doc("project_study", "دراسة جدوى مبسطة"),
                        cond("min_age", "السن لا يقل عن", "min", 21),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "FIN-004",
        "domain": "finance",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "فتح حساب ادخار — دليل فرع تجريبي",
                    "service": "فتح حساب ادخار",
                    "summary": "نسخة تانية لنفس الخدمة من مصدر مختلف (مقصود إنها تتعارض).",
                    "source_name": "البنك الأهلي المصري — حسابات التوفير الميسرة للشمول المالي",
                    "source_url": "https://www.nbe.com.eg",
                    "source_date": "2026-07-01",
                    "effective_date": "2026-07-15",
                    "risk_level": "high",
                    "change_note": "الإصدار الأول",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("proof_of_address", "إثبات محل إقامة"),
                        doc("income_proof", "إثبات دخل", op="forbid"),
                    ],
                },
            }
        ],
    },
    {
        "rule_id": "FIN-005",
        "domain": "finance",
        "versions": [
            {
                "state": "approved",
                "version": {
                    "title": "تحديث بيانات الحساب",
                    "service": "تحديث بيانات الحساب",
                    "summary": "تحديث بيانات العميل في الفرع.",
                    "source_name": "البنك المركزي المصري — تعليمات تحديث بيانات العملاء",
                    "source_url": "https://www.cbe.org.eg",
                    "source_date": "2026-01-10",
                    "effective_date": "2026-02-01",
                    "risk_level": "medium",
                    "change_note": "الإصدار الأول",
                    "requirements": [doc("national_id", "بطاقة الرقم القومي")],
                },
            },
            {
                "state": "rejected",
                "version": {
                    "title": "تحديث بيانات الحساب",
                    "service": "تحديث بيانات الحساب",
                    "summary": "تحديث بيانات العميل في الفرع.",
                    "source_name": "مقترح داخلي غير معتمد",
                    "source_url": "https://www.cbe.org.eg",
                    "source_date": "2026-11-01",
                    "effective_date": "2026-12-01",
                    "risk_level": "medium",
                    "change_note": "مقترح إضافة صورة البطاقة كشرط إضافي",
                    "requirements": [
                        doc("national_id", "بطاقة الرقم القومي"),
                        doc("id_photo", "صورة البطاقة"),
                    ],
                },
            },
        ],
    },
]

DEPENDENCIES: list[dict] = [
    {"dependent_rule_id": "EDU-002", "prerequisite_rule_id": "EDU-001", "note": "صرف المكافأة بيعتمد على استحقاق المنحة"},
    {"dependent_rule_id": "EDU-003", "prerequisite_rule_id": "EDU-002", "note": "الإعفاء بيتجدد بعد صرف المكافأة"},
    {"dependent_rule_id": "EDU-004", "prerequisite_rule_id": "EDU-001", "note": "المنحة الإضافية بتعتمد على المنحة الأساسية"},
    {"dependent_rule_id": "HLT-002", "prerequisite_rule_id": "HLT-001", "note": "الصرف محتاج ملف طبي مفتوح"},
    {"dependent_rule_id": "GOV-003", "prerequisite_rule_id": "GOV-002", "note": "محتاج بطاقة سارية"},
    {"dependent_rule_id": "GOV-004", "prerequisite_rule_id": "GOV-002", "note": "الجواز محتاج بطاقة رقم قومي سارية"},
    {"dependent_rule_id": "EMP-002", "prerequisite_rule_id": "EMP-001", "note": "التجديد بيعتمد على ملف التوظيف"},
    {"dependent_rule_id": "FIN-002", "prerequisite_rule_id": "FIN-001", "note": "حساب الادخار بيفتح بعد الحساب الأساسي"},
    {"dependent_rule_id": "FIN-003", "prerequisite_rule_id": "FIN-002", "note": "التمويل محتاج حساب ادخار"},
    {"dependent_rule_id": "FIN-005", "prerequisite_rule_id": "FIN-001", "note": "تحديث بيانات حساب قائم"},
]

CHECKLISTS: list[dict] = [
    # فجوة: «صورة شخصية حديثة» مطلوبة رسميًا ومفيش قاعدة بتعرّفها
    {"domain": "government", "service": "تجديد بطاقة الرقم القومي", "doc_key": "national_id", "doc_label": "البطاقة الحالية", "source_name": "قائمة مستندات شباك الخدمة — تجريبية", "source_date": "2026-01-10"},
    {"domain": "government", "service": "تجديد بطاقة الرقم القومي", "doc_key": "utility_receipt", "doc_label": "إيصال مرافق حديث", "source_name": "قائمة مستندات شباك الخدمة — تجريبية", "source_date": "2026-01-10"},
    {"domain": "government", "service": "تجديد بطاقة الرقم القومي", "doc_key": "recent_photo", "doc_label": "صورة شخصية حديثة", "source_name": "قائمة مستندات شباك الخدمة — تجريبية", "source_date": "2026-01-10"},
    # فجوة في الاتجاه التاني: القاعدة بتطلب «إثبات دخل» وهو مش في القائمة
    {"domain": "education", "service": "منحة التفوق الدراسي", "doc_key": "student_id", "doc_label": "بطاقة الطالب", "source_name": "قائمة مستندات إدارة المنح — تجريبية", "source_date": "2026-08-10"},
    {"domain": "education", "service": "منحة التفوق الدراسي", "doc_key": "academic_record", "doc_label": "سجل الدرجات", "source_name": "قائمة مستندات إدارة المنح — تجريبية", "source_date": "2026-08-10"},
]

APPLICATIONS: list[dict] = [
    {
        "applicant_name": "سارة أحمد",
        "applicant_age": 19,
        "rule_id": "EDU-001",
        "reference": "طلب منحة — تجريبي",
        "documents": [
            {"doc_key": "student_id", "doc_label": "بطاقة الطالب"},
            {"doc_key": "academic_record", "doc_label": "سجل الدرجات"},
        ],
    },
    {
        "applicant_name": "محمد سامي",
        "applicant_age": 24,
        "rule_id": "GOV-002",
        "reference": "تجديد بطاقة — تجريبي",
        "documents": [
            {"doc_key": "national_id", "doc_label": "البطاقة الحالية"},
            {"doc_key": "utility_receipt", "doc_label": "إيصال مرافق حديث"},
            {"doc_key": "recent_photo", "doc_label": "صورة شخصية حديثة"},
        ],
    },
    {
        "applicant_name": "ندى حسن",
        "applicant_age": 31,
        "rule_id": "HLT-001",
        "reference": "فتح ملف — تجريبي",
        "documents": [{"doc_key": "referral_letter", "doc_label": "خطاب تحويل"}],
    },
    {
        "applicant_name": "كريم عادل",
        "applicant_age": 24,
        "rule_id": "FIN-003",
        "reference": "طلب تمويل — تجريبي",
        "documents": [
            {"doc_key": "national_id", "doc_label": "بطاقة الرقم القومي"},
            {"doc_key": "income_proof", "doc_label": "إثبات دخل"},
            {"doc_key": "project_study", "doc_label": "دراسة جدوى"},
        ],
    },
    {
        "applicant_name": "هبة مصطفى",
        "applicant_age": 19,
        "rule_id": "FIN-003",
        "reference": "طلب تمويل — تجريبي",
        "documents": [
            {"doc_key": "national_id", "doc_label": "بطاقة الرقم القومي"},
            {"doc_key": "proof_of_address", "doc_label": "إثبات محل إقامة"},
            {"doc_key": "income_proof", "doc_label": "إثبات دخل"},
            {"doc_key": "project_study", "doc_label": "دراسة جدوى"},
        ],
    },
]
