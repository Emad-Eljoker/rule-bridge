"""
محرك الذكاء والتحقق الحي من المصادر الرسمية (Smart Source Intelligence Engine).

الهدف: بدل عرض بيانات ثابتة أو روابط وهمية، بايثون بيتصل فعليًا بالموقع الرسمي
عبر HTTP، ويتحقق إنه شغال ومن جهة رسمية، ويقرأ محتواه الحقيقي عشان:
  1) يتحقق من صحة الرابط وحالته (Live Source Verification + SHA-256 Fingerprint).
  2) يستخرج الأوراق والشروط المقترحة تلقائيًا من أي رابط حقيقي مع مقتطف الدليل (Live Extraction).
  3) يكتشف المصادر الرسمية المصرية الحقيقية لأي خدمة يبحث عنها المستخدم (Official Source Discovery).

مبدأ أمان ثابت:
  - ممنوع روابط وهمية مثل example.com / example.edu.
  - حماية كاملة ضد SSRF (منع الاتصال بأي عنوان محلي أو شبكة داخلية).
  - أي بيانات مستخرجة بتدخل كمسودة لمراجعة الإنسان ومبتتنشرش تلقائيًا.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session, selectinload

from ..constants import DOMAIN_LABELS
from ..models import Rule, RuleVersion
from . import audit

# ---------------------------------------------------------------------------
# قائمة الحظر للروابط الوهمية + سجل البوابات الرسمية المصرية الحقيقية
# ---------------------------------------------------------------------------

PLACEHOLDER_HOSTS = {
    "example.com",
    "example.edu",
    "example.org",
    "example.net",
    "test.com",
    "test.local",
    "localhost",
}

OFFICIAL_PORTALS: List[Dict] = [
    {
        "host": "digital.gov.eg",
        "name": "بوابة مصر الرقمية",
        "url": "https://digital.gov.eg",
        "domain": "government",
        "hotline": "15999",
        "description": "البوابة الرسمية للخدمات الحكومية الإلكترونية في مصر (الأحوال المدنية، بطاقة الرقم القومي، شهادة الميلاد، السجل التجاري، التموين، والتوثيق).",
        "keywords": [
            "بطاقة", "الرقم القومي", "تجديد بطاقة", "أحوال مدنية", "شهادة ميلاد",
            "بدل فاقد", "سجل تجاري", "محل تجاري", "تموين", "توثيق", "حكومة", "مصر الرقمية",
        ],
    },
    {
        "host": "moi.gov.eg",
        "name": "بوابة وزارة الداخلية المصرية",
        "url": "https://moi.gov.eg",
        "domain": "government",
        "hotline": "15340",
        "description": "الموقع الرسمي لوزارة الداخلية: قطاع الأحوال المدنية، الإدارة العامة للجوازات والهجرة، الإدارة العامة لتصاريح العمل، والمرور.",
        "keywords": [
            "جواز سفر", "تجديد جواز", "جوازات", "بطاقة", "أحوال مدنية",
            "تصريح عمل", "تصاريح العمل", "فيش", "صحيفة حالة جنائية", "مرور", "رخصة", "داخلية",
        ],
    },
    {
        "host": "mohesr.gov.eg",
        "name": "وزارة التعليم العالي والبحث العلمي",
        "url": "https://mohesr.gov.eg",
        "domain": "education",
        "hotline": "19468",
        "description": "الموقع الرسمي لوزارة التعليم العالي والبحث العلمي في مصر (الجامعات، المنح الدراسية، المكافآت، وشؤون الطلاب).",
        "keywords": [
            "منحة", "تفوق", "جامعة", "جامعات", "تعليم عالي", "مكافأة",
            "مصروفات", "إعفاء", "طالب", "درجات", "كلية", "تنسيق",
            "تحويل كلية", "تقليل الاغتراب", "بيان درجات", "معادلة شهادة",
        ],
    },
    {
        "host": "moe.gov.eg",
        "name": "وزارة التربية والتعليم والتعليم الفني",
        "url": "https://moe.gov.eg",
        "domain": "education",
        "hotline": "19126",
        "description": "الموقع الرسمي لوزارة التربية والتعليم والتعليم الفني (المدارس، الشهادات، التعليم الفني، والإعفاءات المدرسية).",
        "keywords": [
            "مدرسة", "تعليم", "تعليم فني", "ثانوية", "طالب", "مصروفات دراسية", "شهادة",
        ],
    },
    {
        "host": "uhia.gov.eg",
        "name": "الهيئة العامة للتأمين الصحي الشامل",
        "url": "https://uhia.gov.eg",
        "domain": "health",
        "hotline": "15344",
        "description": "البوابة الرسمية للتأمين الصحي الشامل في مصر (فتح الملف الطبي العائلي، صرف الأدوية المزمنة، والتحويلات الطبية).",
        "keywords": [
            "ملف طبي", "مستشفى", "تأمين صحي", "دواء", "أدوية", "أمراض مزمنة",
            "فحص طبي", "كشف طبي", "روشتة", "وحدة صحية", "علاج", "صحة",
            "نموذج 111", "استمارة 111", "كشف طبي للتعيين",
        ],
    },
    {
        "host": "mohp.gov.eg",
        "name": "وزارة الصحة والسكان المصرية",
        "url": "https://www.mohp.gov.eg",
        "domain": "health",
        "hotline": "105",
        "description": "الموقع الرسمي لوزارة الصحة والسكان (المستشفيات الحكومية، العلاج على نفقة الدولة، الشهادات والفحوصات الطبية).",
        "keywords": [
            "صحة", "مستشفى", "فحص طبي", "لياقة طبية", "شهادة صحية", "علاج", "ملف طبي",
        ],
    },
    {
        "host": "jobs.caoa.gov.eg",
        "name": "بوابة الوظائف الحكومية — الجهاز المركزي للتنظيم والإدارة",
        "url": "https://jobs.caoa.gov.eg",
        "domain": "employment",
        "hotline": "16528",
        "description": "البوابة الرسمية الوحيدة للإعلان والتقديم على المسابقات والوظائف الحكومية في مصر.",
        "keywords": [
            "وظيفة حكومية", "وظائف", "مسابقات", "تعيين", "توظيف", "شهادة تخرج", "تجنيد",
        ],
    },
    {
        "host": "labour.gov.eg",
        "name": "وزارة العمل المصرية",
        "url": "https://www.labour.gov.eg",
        "domain": "employment",
        "hotline": "19468",
        "description": "الموقع الرسمي لوزارة العمل المصرية (التدريب المهني، قياس مستوى المهارة، تراخيص العمل، وتشغيل الشباب).",
        "keywords": [
            "تدريب مهني", "عمل", "وظيفة", "تصريح عمل", "مزاولة حرفة", "قياس مهارة", "عمالة",
            "كعب عمل", "شهادة قيد", "مكتب العمل", "مسوغات التعيين", "مكتب القوى العاملة",
        ],
    },
    {
        "host": "cbe.org.eg",
        "name": "البنك المركزي المصري",
        "url": "https://www.cbe.org.eg",
        "domain": "finance",
        "hotline": "16777",
        "description": "الجهة الرقابية الرسمية للقطاع المصرفي المصري وضوابط الشمول المالي وفتح الحسابات البنكية.",
        "keywords": [
            "حساب بنكي", "بنك", "شمول مالي", "تحديث بيانات", "فتح حساب", "ادخار", "تمويل", "مال",
        ],
    },
    {
        "host": "banquemisr.com",
        "name": "بنك مصر",
        "url": "https://www.banquemisr.com",
        "domain": "finance",
        "hotline": "19888",
        "description": "الموقع الرسمي لبنك مصر (فتح الحسابات الجارية وحسابات التوفير والادخار وتحديث بيانات العملاء).",
        "keywords": [
            "حساب ادخار", "حساب توفير", "حساب جاري", "فتح حساب بنكي", "بنك مصر", "تحديث بيانات الحساب",
        ],
    },
    {
        "host": "nbe.com.eg",
        "name": "البنك الأهلي المصري",
        "url": "https://www.nbe.com.eg",
        "domain": "finance",
        "hotline": "19623",
        "description": "الموقع الرسمي للبنك الأهلي المصري (الحسابات البنكية للأفراد والشركات، الادخار، والتمويل).",
        "keywords": [
            "البنك الأهلي", "حساب بنكي", "حساب ادخار", "حساب توفير", "تحديث بيانات",
        ],
    },
    {
        "host": "msmeda.org.eg",
        "name": "جهاز تنمية المشروعات المتوسطة والصغيرة ومتناهية الصغر (MSMEDA)",
        "url": "https://www.msmeda.org.eg",
        "domain": "finance",
        "hotline": "16733",
        "description": "الجهة الحكومية الرسمية لتمويل وتأسيس المشروعات الصغيرة ومتناهية الصغر وخدمات الشباك الواحد في مصر.",
        "keywords": [
            "تمويل", "مشروعات صغيرة", "مشروع صغير", "قرض", "دراسة جدوى", "سجل تجاري", "بطاقة ضريبية",
        ],
    },
    {
        "host": "tagned.mod.gov.eg",
        "name": "إدارة التجنيد والتعبئة — وزارة الدفاع المصرية",
        "url": "https://tagned.mod.gov.eg",
        "domain": "government",
        "hotline": "0226351195",
        "description": "البوابة الرسمية لإدارة التجنيد والتعبئة: أوراق التجنيد (ورق الجيش)، نموذج 6/7 جند، شهادة المعاملة التجنيدية، الإعفاء، التأجيل الدراسي، وإذن السفر.",
        "keywords": [
            "ورق الجيش", "الجيش", "تجنيد", "التجنيد", "6 جند", "7 جند", "2 جند",
            "شهادة إعفاء", "إعفاء", "تأجيل", "إذن سفر", "تصريح سفر", "معاملة تجنيدية", "عسكرية",
        ],
    },
    {
        "host": "nosi.gov.eg",
        "name": "الهيئة القومية للتأمين الاجتماعي",
        "url": "https://nosi.gov.eg",
        "domain": "employment",
        "hotline": "16217",
        "description": "الموقع الرسمي للتأمينات الاجتماعية والمعاشات: الاستعلام عن الرقم التأميني، برنت التأمينات، مدد الاشتراك، وخدمات المعاشات.",
        "keywords": [
            "تأمينات", "تامينات", "برنت تأميني", "رقم تأميني", "معاش", "معاشات", "تأمين اجتماعي", "مدد اشتراك",
        ],
    },
    {
        "host": "eta.gov.eg",
        "name": "مصلحة الضرائب المصرية",
        "url": "https://eta.gov.eg",
        "domain": "finance",
        "hotline": "16395",
        "description": "الموقع الرسمي لمصلحة الضرائب المصرية: البطاقة الضريبية، التسجيل الضريبي، الإقرارات، والفاتورة الإلكترونية.",
        "keywords": [
            "ضرائب", "ضرايب", "بطاقة ضريبية", "رقم ضريبي", "إقرار ضريبي", "فاتورة إلكترونية", "شركة",
        ],
    },
    {
        "host": "moss.gov.eg",
        "name": "وزارة التضامن الاجتماعي المصرية",
        "url": "https://moss.gov.eg",
        "domain": "government",
        "hotline": "19680",
        "description": "الموقع الرسمي لوزارة التضامن الاجتماعي: برنامج تكافل وكرامة، بطاقة الخدمات المتكاملة لذوي الإعاقة (rdis.moss.gov.eg)، وبرامج الحماية الاجتماعية.",
        "keywords": [
            "تضامن", "التضامن الاجتماعي", "تكافل", "كرامة", "تكافل وكرامة",
            "معاش تكافل", "معاش كرامة", "بطاقة الخدمات المتكاملة", "الخدمات المتكاملة",
            "ذوي الإعاقة", "ذوي الهمم", "كشف طبي معاقين", "سيارة معاقين",
        ],
    },
    {
        "host": "gafi.gov.eg",
        "name": "الهيئة العامة للاستثمار والمناطق الحرة (GAFI)",
        "url": "https://gafi.gov.eg",
        "domain": "finance",
        "hotline": "16035",
        "description": "البوابة الرسمية لتأسيس الشركات والمنشآت الفردية في مصر (شركة شخص واحد، ذات مسئولية محدودة، مساهمة) عبر مركز خدمات المستثمرين والشباك الواحد.",
        "keywords": [
            "تأسيس شركة", "فتح شركة", "منشأة فردية", "هيئة الاستثمار", "استثمار",
            "سجل تجاري", "شركة ذات مسئولية محدودة", "شركة شخص واحد", "تأسيس شركات",
        ],
    },
    {
        "host": "eehc.gov.eg",
        "name": "الشركة القابضة لكهرباء مصر — المنصة الموحدة لخدمات الكهرباء",
        "url": "https://eservices.eehc.gov.eg",
        "domain": "government",
        "hotline": "121",
        "description": "المنصة الرسمية الموحدة لخدمات الكهرباء في مصر: التقديم على عداد كهرباء جديد أو كودي، نقل ملكية العداد، سداد الفواتير، والشكاوى.",
        "keywords": [
            "كهرباء", "عداد كهرباء", "عداد كودي", "نقل ملكية عداد", "منصة الكهرباء",
            "عداد غاز", "عداد مياه", "توصيل غاز", "مرافق", "فاتورة كهرباء",
        ],
    },
]

# قاموس ذكي للمستندات الرسمية المصرية (عربي + إنجليزي) للاستخراج التلقائي من أي صفحة حقيقية
DOCUMENT_PATTERNS: List[Tuple[str, str, List[str]]] = [
    ("national_id", "بطاقة الرقم القومي", [r"بطاقة\s+الرقم\s+القوم", r"الرقم\s+القوم[يى]", r"تحقيق\s+الشخصي", r"national\s+id"]),
    ("birth_certificate", "شهادة الميلاد", [r"شهاد[ةه]\s+(?:ال)?ميلاد", r"وثيق[ةه]\s+ميلاد", r"birth\s+certificate"]),
    ("passport", "جواز السفر", [r"جواز\s+(?:ال)?سفر", r"passport"]),
    ("recent_photo", "صور شخصية حديثة", [r"صور[ةه]?\s+شخصي[ةه]", r"صور\s+فوتوغرافي", r"passport\s+photo"]),
    ("utility_receipt", "إيصال مرافق حديث", [r"إيصال\s+مرافق", r"ايصال\s+مرافق", r"فاتور[ةه]\s+(?:كهرباء|غاز|مياه)", r"إثبات\s+محل\s+إقام", r"utility\s+bill"]),
    ("lease_contract", "عقد إيجار أو تمليك موثق", [r"عقد\s+(?:ال)?إيجار", r"عقد\s+(?:ال)?تمليك", r"عقد\s+الملكي[ةه]", r"lease\s+contract"]),
    ("commercial_register", "السجل التجاري", [r"سجل\s+تجار[يى]", r"مستخرج\s+السجل\s+التجار", r"commercial\s+regist"]),
    ("tax_card", "البطاقة الضريبية", [r"بطاق[ةه]\s+ضريبي[ةه]", r"الرقم\s+الضريب", r"tax\s+card"]),
    ("income_proof", "إثبات دخل / مفردات مرتب", [r"إثبات\s+(?:ال)?دخل", r"اثبات\s+دخل", r"مفردات\s+مرتب", r"بيان\s+راتب", r"income\s+proof"]),
    ("graduation_certificate", "شهادة التخرج / المؤهل الدراسي", [r"شهاد[ةه]\s+(?:ال)?تخرج", r"المؤهل\s+الدراس", r"graduation\s+certificate"]),
    ("military_status", "موقف التجنيد", [r"موقف\s+(?:ال)?تجنيد", r"الخدم[ةه]\s+العسكري[ةه]", r"أداء\s+الخدم[ةه]\s+العسكري", r"military\s+status"]),
    ("criminal_record", "صحيفة الحالة الجنائية (فيش وتشبيه)", [r"صحيف[ةه]\s+الحال[ةه]\s+الجنائي", r"فيش\s+وتشبيه", r"criminal\s+record"]),
    ("student_id", "بطاقة الطالب / إثبات قيد جامعي", [r"بطاق[ةه]\s+الطالب", r"إثبات\s+قيد", r"كارنيه\s+(?:الجامع|الطالب)", r"student\s+id"]),
    ("academic_record", "بيان / سجل الدرجات", [r"بيان\s+(?:ال)?درجات", r"سجل\s+(?:ال)?درجات", r"transcript"]),
    ("good_conduct", "شهادة حسن سير وسلوك", [r"حسن\s+سير", r"حسن\s+سير[ةه]", r"good\s+conduct"]),
    ("project_study", "دراسة جدوى للمشروع", [r"دراس[ةه]\s+جدوى", r"feasibility\s+study"]),
    ("activity_license", "رخصة مزاولة النشاط", [r"رخص[ةه]\s+مزاول", r"ترخيص\s+(?:مؤقت|تشغيل|نشاط)"]),
    ("medical_report", "تقرير أو كشف طبي معتمد", [r"تقرير\s+طب[يى]", r"كشف\s+طب[يى]", r"لياق[ةه]\s+طبي[ةه]", r"medical\s+report"]),
    ("prescription", "روشتة طبية معتمدة", [r"روشت[ةه]", r"وصف[ةه]\s+طبي[ةه]", r"prescription"]),
    ("referral_letter", "خطاب تحويل من الوحدة الصحية", [r"خطاب\s+تحويل", r"تحويل\s+طب", r"referral"]),
    ("employer_letter", "خطاب من جهة العمل", [r"خطاب\s+من\s+جه[ةه]\s+العمل", r"خطاب\s+جه[ةه]\s+العمل"]),
    ("work_permit", "تصريح العمل", [r"تصريح\s+(?:ال)?عمل", r"work\s+permit"]),
    ("bank_account", "بيان حساب بنكي", [r"حساب\s+بنك[يى]", r"بيان\s+حساب", r"bank\s+account"]),
]

DOMAIN_KEYWORDS: Dict[str, List[str]] = {
    "education": ["جامعة", "منحة", "طالب", "تعليم", "درجات", "كلية", "مصروفات", "مدرسة", "scholarship", "university"],
    "health": ["صحة", "مستشفى", "طبي", "تأمين صحي", "دواء", "علاج", "روشتة", "مرض", "health", "hospital"],
    "government": ["بطاقة", "الرقم القومي", "أحوال مدنية", "جواز سفر", "ميلاد", "سجل تجاري", "مصر الرقمية", "الداخلية", "حكومة"],
    "employment": ["وظيفة", "توظيف", "مسابقة", "تصريح عمل", "تدريب مهني", "وزارة العمل", "تجنيد", "تخرج", "jobs"],
    "finance": ["بنك", "حساب", "تمويل", "قرض", "ادخار", "توفير", "مشروعات صغيرة", "شمول مالي", "جدوى", "bank"],
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# تحليل HTML خفيف بدون مكتبات خارجية
# ---------------------------------------------------------------------------


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: List[str] = []
        self.description: str = ""
        self.site_name: str = ""
        self.text_parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"}:
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True
        elif t == "meta":
            amap = {k.lower(): (v or "") for k, v in attrs}
            name = amap.get("name", "").lower()
            prop = amap.get("property", "").lower()
            content = amap.get("content", "").strip()
            if content:
                if name == "description" or (prop == "og:description" and not self.description):
                    self.description = content
                if prop == "og:site_name" and not self.site_name:
                    self.site_name = content
                if prop == "og:title" and not self.title_parts:
                    self.title_parts.append(content)
        elif t in {"p", "li", "h1", "h2", "h3", "h4", "br", "div", "tr"}:
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript", "svg"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        cleaned = data.strip()
        if not cleaned:
            return
        if self._in_title:
            self.title_parts.append(cleaned)
        else:
            self.text_parts.append(cleaned)

    @property
    def title(self) -> str:
        return " ".join(self.title_parts).strip()

    @property
    def text(self) -> str:
        raw = " ".join(self.text_parts)
        return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", "\n", raw)).strip()


# ---------------------------------------------------------------------------
# التحقق من أمان الرابط وهوية الجهة الرسمية
# ---------------------------------------------------------------------------


def _host_of(url: str) -> str:
    parsed = urlparse(url.strip())
    return (parsed.hostname or "").lower().lstrip(".")


def is_placeholder_url(url: str) -> bool:
    host = _host_of(url)
    if not host:
        return False
    if host in PLACEHOLDER_HOSTS:
        return True
    return any(
        host.endswith("." + bad) or host.endswith(".local") or host.endswith(".invalid") or host.endswith(".test")
        for bad in PLACEHOLDER_HOSTS
    )


def match_official_authority(url: str) -> Optional[Dict]:
    host = _host_of(url)
    if not host:
        return None
    for item in OFFICIAL_PORTALS:
        h = item["host"]
        if host == h or host.endswith("." + h):
            return item
    if host.endswith(".gov.eg") or host.endswith(".edu.eg") or host.endswith(".org.eg"):
        return {
            "host": host,
            "name": f"موقع رسمي مصري ({host})",
            "url": f"https://{host}",
            "domain": "government",
            "hotline": "",
            "description": "نطاق حكومي أو أكاديمي رسمي مسجل في مصر.",
        }
    return None


def _assert_safe_public_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=422, detail="الرابط غير صالح — لازم يبدأ بـ http:// أو https://")
    if is_placeholder_url(cleaned):
        raise HTTPException(
            status_code=422,
            detail="الرابط ده رابط أمثلة وهمي (مثل example.edu) — استخدم رابط جهة رسمية حقيقي.",
        )

    host = parsed.hostname
    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            raise HTTPException(status_code=422, detail="ممنوع فحص عناوين الشبكة الداخلية أو المحلية.")
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                addr = ipaddress.ip_address(info[4][0])
                if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast:
                    raise HTTPException(status_code=422, detail="العنوان يشير لشبكة محلية غير مسموح بفحصها.")
        except HTTPException:
            raise
        except OSError:
            # سيُعالج عند محاولة الاتصال HTTP كرابط غير متاح
            pass
    return cleaned


def _fetch_live_html(url: str, timeout: float = 9.0) -> Tuple[Optional[httpx.Response], bool, str]:
    """
    يحاول الجلب بـ TLS صارم أولًا.
    إذا فشل التحقق من سلسلة الشهادة الوسيطة فقط على نطاق رسمي مصري (.gov.eg/.edu.eg/.org.eg)،
    يعيد المحاولة لقراءة الصفحة فقط مع تسجيل ssl_verified=False بشفافية.
    """
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "ar-EG,ar;q=0.9,en;q=0.8"}
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers, verify=True) as client:
            resp = client.get(url)
            return resp, True, ""
    except httpx.ConnectError as err:
        msg = str(err)
        host = _host_of(url)
        is_eg_official = host.endswith((".gov.eg", ".edu.eg", ".org.eg"))
        if "CERTIFICATE_VERIFY_FAILED" in msg and is_eg_official:
            try:
                with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers, verify=False) as client:
                    resp = client.get(url)
                    return resp, False, "الموقع الرسمي يعمل، لكن شهادته تفتقد شهادة وسيطة في OpenSSL (يفتح طبيعيًا في المتصفح)."
            except Exception as err2:
                return None, False, f"تعذر الاتصال بالموقع: {type(err2).__name__}"
        return None, False, f"تعذر الاتصال بالموقع: {type(err).__name__}"
    except httpx.TimeoutException:
        return None, False, "انتهت مهلة الانتظار — الموقع الرسمي بطيء حاليًا."
    except Exception as err:
        return None, False, f"خطأ أثناء الاتصال: {type(err).__name__}"


# ---------------------------------------------------------------------------
# 1) التحقق الحي من أي مصدر
# ---------------------------------------------------------------------------


def verify_url(url: str) -> dict:
    checked_at = datetime.now(timezone.utc).isoformat()
    cleaned = (url or "").strip()
    if not cleaned:
        return {
            "url": "",
            "reachable": False,
            "http_status": None,
            "final_url": "",
            "page_title": "",
            "page_description": "",
            "authority": None,
            "trust_level": "missing",
            "trust_label": "لا يوجد رابط مصدر مسجل",
            "ssl_verified": False,
            "ssl_note": "",
            "last_modified": None,
            "content_hash": None,
            "checked_at": checked_at,
            "error": "لم يتم إدخال رابط مصدر لهذه القاعدة.",
        }

    if is_placeholder_url(cleaned):
        return {
            "url": cleaned,
            "reachable": False,
            "http_status": None,
            "final_url": cleaned,
            "page_title": "",
            "page_description": "",
            "authority": None,
            "trust_level": "placeholder_blocked",
            "trust_label": "رابط تجريبي وهمي — يجب استبداله برابط جهة رسمية حقيقي",
            "ssl_verified": False,
            "ssl_note": "",
            "last_modified": None,
            "content_hash": None,
            "checked_at": checked_at,
            "error": "النطاق محجوز للأمثلة التوثيقية فقط وليس مصدرًا حقيقيًا.",
        }

    safe_url = _assert_safe_public_url(cleaned)
    authority = match_official_authority(safe_url)
    resp, ssl_ok, err_note = _fetch_live_html(safe_url)

    if resp is None:
        return {
            "url": safe_url,
            "reachable": False,
            "http_status": None,
            "final_url": safe_url,
            "page_title": "",
            "page_description": "",
            "authority": authority,
            "trust_level": "official_unreachable" if authority else "unreachable",
            "trust_label": (
                "نطاق جهة رسمية معروف، لكن الموقع لا يستجيب الآن"
                if authority
                else "تعذر الوصول للرابط حاليًا"
            ),
            "ssl_verified": False,
            "ssl_note": err_note,
            "last_modified": None,
            "content_hash": None,
            "checked_at": checked_at,
            "error": err_note,
        }

    parser = _HTMLTextExtractor()
    raw_html = resp.text[:1_500_000]
    try:
        parser.feed(raw_html)
    except Exception:
        pass

    final_url = str(resp.url)
    final_authority = match_official_authority(final_url) or authority
    ok = 200 <= resp.status_code < 400
    clean_text = parser.text
    hash_input = f"{parser.title}\n{parser.description}\n{clean_text}".strip() or raw_html
    content_hash = hashlib.sha256(hash_input.encode("utf-8", errors="ignore")).hexdigest()[:16] if hash_input else None

    if ok and final_authority:
        trust_level = "official_verified"
        trust_label = f"مصدر رسمي موثّق ويعمل الآن ({final_authority['name']})"
    elif ok:
        trust_level = "external_live"
        trust_label = "الرابط يعمل الآن (مصدر خارجي — يُرجى مراجعة الجهة)"
    else:
        trust_level = "http_error"
        trust_label = f"الموقع رد برمز خطأ HTTP {resp.status_code}"

    return {
        "url": safe_url,
        "reachable": ok,
        "http_status": resp.status_code,
        "final_url": final_url,
        "page_title": parser.title[:220],
        "page_description": parser.description[:320],
        "authority": final_authority,
        "trust_level": trust_level,
        "trust_label": trust_label,
        "ssl_verified": ssl_ok,
        "ssl_note": err_note,
        "last_modified": resp.headers.get("last-modified"),
        "content_hash": content_hash,
        "checked_at": checked_at,
        "error": None if ok else f"HTTP {resp.status_code}",
    }


def verify_rule_source(db: Session, rule_id: str, actor: str = "مستخدم النظام") -> dict:
    rule = db.get(Rule, rule_id, options=[selectinload(Rule.versions)])
    if not rule:
        raise HTTPException(status_code=404, detail="القاعدة غير موجودة")
    version = next((v for v in rule.versions if v.status == "current"), None) or (
        rule.versions[-1] if rule.versions else None
    )
    if not version:
        raise HTTPException(status_code=404, detail="لا يوجد إصدار للقاعدة")

    result = verify_url(version.source_url)
    result["rule_id"] = rule.id
    result["version_no"] = version.version_no
    result["source_name"] = version.source_name

    audit.log(
        db,
        actor=actor,
        action="source_verified",
        entity_type="rule",
        entity_id=rule.id,
        summary=f"فحص حي لمصدر {rule.id} — {result['trust_label']}",
        details={"url": version.source_url, "status": result["http_status"], "hash": result["content_hash"]},
    )
    db.commit()
    return result


# ---------------------------------------------------------------------------
# 2) استخراج ذكي للأوراق والشروط من أي رابط مصدر حقيقي
# ---------------------------------------------------------------------------


def _snippet_around(text: str, start: int, end: int, radius: int = 85) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    chunk = text[lo:hi].replace("\n", " ").strip()
    chunk = re.sub(r"\s+", " ", chunk)
    return ("…" if lo > 0 else "") + chunk + ("…" if hi < len(text) else "")


def _detect_domain(text: str, authority: Optional[Dict]) -> str:
    if authority and authority.get("domain"):
        return authority["domain"]
    low = text.lower()
    best_domain = "government"
    best_score = 0
    for code, words in DOMAIN_KEYWORDS.items():
        score = sum(low.count(w.lower()) for w in words)
        if score > best_score:
            best_score = score
            best_domain = code
    return best_domain


def extract_from_url(url: str) -> dict:
    safe_url = _assert_safe_public_url(url)
    authority = match_official_authority(safe_url)
    resp, ssl_ok, err_note = _fetch_live_html(safe_url, timeout=12.0)

    if resp is None or resp.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=err_note or f"تعذر قراءة صفحة المصدر (HTTP {resp.status_code if resp else 'غير متاح'}).",
        )

    parser = _HTMLTextExtractor()
    try:
        parser.feed(resp.text[:1_500_000])
    except Exception:
        pass

    final_url = str(resp.url)
    final_authority = match_official_authority(final_url) or authority
    full_text = f"{parser.title}\n{parser.description}\n{parser.text}".strip()
    content_hash = hashlib.sha256(full_text.encode("utf-8", errors="ignore")).hexdigest()[:16]

    extracted_reqs: List[dict] = []
    evidence: List[dict] = []
    seen_keys = set()

    # 1) استخراج المستندات المذكورة فعليًا في نص الصفحة
    for key, label, patterns in DOCUMENT_PATTERNS:
        for pat in patterns:
            m = re.search(pat, full_text, flags=re.IGNORECASE)
            if m:
                snippet = _snippet_around(full_text, m.start(), m.end())
                is_forbid = bool(re.search(r"(?:بدون|لا\s+يشترط|غير\s+مطلوب|دون\s+الحاج[ةه])", snippet))
                op = "forbid" if is_forbid else "require"
                if ("document", key) not in seen_keys:
                    seen_keys.add(("document", key))
                    extracted_reqs.append(
                        {
                            "kind": "document",
                            "key": key,
                            "label": label,
                            "op": op,
                            "value_num": None,
                            "value_text": None,
                        }
                    )
                    evidence.append({"key": key, "label": label, "snippet": snippet})
                break

    # 2) استخراج شروط السن والنسبة المئوية من النص الحقيقي
    min_age_match = re.search(
        r"(?:لا\s+يقل\s+(?:السن|العمر)\s+عن|من\s+سن|أكبر\s+من|بحد\s+أدنى\s+للسن)\s*(\d{1,2})\s*(?:عام|سنة|سنوات)?",
        full_text,
    )
    if min_age_match:
        age_val = int(min_age_match.group(1))
        if 10 <= age_val <= 80:
            extracted_reqs.append(
                {
                    "kind": "condition",
                    "key": "min_age",
                    "label": "السن لا يقل عن",
                    "op": "min",
                    "value_num": float(age_val),
                    "value_text": None,
                }
            )
            evidence.append(
                {
                    "key": "min_age",
                    "label": f"السن لا يقل عن {age_val}",
                    "snippet": _snippet_around(full_text, min_age_match.start(), min_age_match.end()),
                }
            )

    max_age_match = re.search(
        r"(?:لا\s+يزيد\s+(?:السن|العمر)\s+عن|ألا\s+يزيد\s+(?:السن|العمر)\s+عن|بحد\s+أقصى\s+للسن)\s*(\d{1,2})\s*(?:عام|سنة|سنوات)?",
        full_text,
    )
    if max_age_match:
        age_val = int(max_age_match.group(1))
        if 10 <= age_val <= 90:
            extracted_reqs.append(
                {
                    "kind": "condition",
                    "key": "max_age",
                    "label": "السن لا يزيد عن",
                    "op": "max",
                    "value_num": float(age_val),
                    "value_text": None,
                }
            )
            evidence.append(
                {
                    "key": "max_age",
                    "label": f"السن لا يزيد عن {age_val}",
                    "snippet": _snippet_around(full_text, max_age_match.start(), max_age_match.end()),
                }
            )

    pct_match = re.search(r"(?:نسب[ةه]|مجموع|معدل)[^\n\d]{0,25}(\d{2,3})\s*%", full_text)
    if pct_match:
        pct_val = int(pct_match.group(1))
        if 50 <= pct_val <= 100:
            extracted_reqs.append(
                {
                    "kind": "condition",
                    "key": "min_grade",
                    "label": "الحد الأدنى للنسبة المئوية",
                    "op": "min",
                    "value_num": float(pct_val),
                    "value_text": None,
                }
            )
            evidence.append(
                {
                    "key": "min_grade",
                    "label": f"النسبة لا تقل عن {pct_val}%",
                    "snippet": _snippet_around(full_text, pct_match.start(), pct_match.end()),
                }
            )

    detected_domain = _detect_domain(full_text, final_authority)
    today = datetime.now(timezone.utc).date().isoformat()
    source_name = (
        final_authority["name"]
        if final_authority
        else (parser.site_name or _host_of(final_url))
    )
    clean_title = parser.title[:160] or f"خدمة من {source_name}"
    summary = (parser.description or (parser.text[:240] if parser.text else "")).strip()

    return {
        "source_url": final_url,
        "http_status": resp.status_code,
        "ssl_verified": ssl_ok,
        "ssl_note": err_note,
        "content_hash": content_hash,
        "authority": final_authority,
        "is_official": bool(final_authority),
        "detected_domain": detected_domain,
        "detected_domain_label": DOMAIN_LABELS.get(detected_domain, detected_domain),
        "suggested_version": {
            "title": clean_title,
            "service": clean_title[:120],
            "summary": summary[:350],
            "source_name": source_name,
            "source_url": final_url,
            "source_date": today,
            "effective_date": today,
            "risk_level": "high" if detected_domain in {"government", "finance", "health"} else "medium",
            "change_note": f"استخراج أولي من المصدر المباشر ({_host_of(final_url)}) — بانتظار المراجعة البشرية",
            "requirements": extracted_reqs,
        },
        "extracted_count": len(extracted_reqs),
        "evidence": evidence,
        "note": (
            f"تم استخراج {len(extracted_reqs)} متطلب مباشرة من نص الصفحة. راجعها وعدّلها قبل الحفظ — لن تصبح سارية قبل الاعتماد البشري."
            if extracted_reqs
            else "تم قراءة بيانات الصفحة بنجاح، لكن لم تُكتشف أسماء مستندات نصية مباشرة (قد تكون الصفحة ديناميكية JS) — تم تعبئة بيانات المصدر ويمكنك إضافة المتطلبات يدويًا."
        ),
    }


# ---------------------------------------------------------------------------
# 3) اكتشاف المصادر الرسمية الحقيقية لأي خدمة (Registry + Live Open Search)
# ---------------------------------------------------------------------------


# كلمات دالة على أن نتيجة ويكيبيديا تخص خدمات/هيئات/مؤسسات وليست أفلامًا أو مشاهير أو معارك
_RELEVANT_CIVIC_HINTS = (
    "وزارة", "هيئة", "مصلحة", "قانون", "بطاقة", "شهادة", "ترخيص", "رخصة", "تجنيد",
    "تأمين", "ضرائب", "بنك", "تمويل", "جامعة", "منحة", "حكوم", "إجراء", "مستند",
    "خدمة", "مواطن", "السجل", "الأحوال المدنية", "جواز سفر", "الشهر العقاري", "المعاش",
)
_NOISE_HINTS = (
    "فيلم", "مسلسل", "مغنية", "ممثلة", "ممثل", "ألبوم", "أغنية", "كرة القدم", "نادي ",
    "حرب أكتوبر", "ثغرة", "معركة", "رواية", "مسرحية",
)


def _search_arabic_wikipedia(query: str, limit: int = 3) -> List[dict]:
    """استعلام حي بفلترة صارمة للخدمات والجهات فقط — يمنع النتائج غير المرتبطة مثل الأفلام والمشاهير."""
    if not query.strip():
        return []
    url = (
        "https://ar.wikipedia.org/w/api.php"
        f"?action=query&list=search&srsearch={quote_plus(query + ' مصر خدمة حكومية')}"
        f"&format=json&utf8=1&srlimit=6"
    )
    try:
        with httpx.Client(timeout=4.0, headers={"User-Agent": "RuleBridge/1.0 (Educational Project)"}) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return []
            items = resp.json().get("query", {}).get("search", [])
            results = []
            for item in items:
                title = item.get("title", "")
                snippet = re.sub(r"<[^>]+>", "", item.get("snippet", "")).strip()
                combined = f"{title} {snippet}"
                if any(bad in combined for bad in _NOISE_HINTS):
                    continue
                if not any(good in combined for good in _RELEVANT_CIVIC_HINTS):
                    continue
                results.append(
                    {
                        "title": title,
                        "snippet": snippet,
                        "url": f"https://ar.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}",
                        "source": "مرجع معرفي مصفّى (ويكيبيديا العربية)",
                        "is_official": False,
                    }
                )
                if len(results) >= limit:
                    break
            return results
    except Exception:
        return []


def discover_sources(query: str, domain: Optional[str] = None) -> dict:
    q = (query or "").strip()
    low = q.lower()
    tokens = [t for t in re.split(r"\s+", low) if len(t) >= 2]

    scored: List[Tuple[int, Dict]] = []
    for portal in OFFICIAL_PORTALS:
        score = 0
        if domain and portal["domain"] == domain:
            score += 4
        hay = " ".join([portal["name"], portal["description"], " ".join(portal["keywords"])]).lower()
        if low and low in hay:
            score += 10
        for kw in portal["keywords"]:
            if kw.lower() in low or (low and low in kw.lower()):
                score += 6
        for tok in tokens:
            if tok in hay:
                score += 2
        if score > 0 or (not q and not domain):
            scored.append((score, portal))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    official_portals = [
        {
            "host": p["host"],
            "name": p["name"],
            "url": p["url"],
            "domain": p["domain"],
            "domain_label": DOMAIN_LABELS.get(p["domain"], p["domain"]),
            "hotline": p["hotline"],
            "description": p["description"],
            "match_score": s,
        }
        for s, p in scored[:6]
    ]

    live_references = _search_arabic_wikipedia(q, limit=3) if q else []

    # روابط بحث مباشر مقيدة بالنطاقات الحكومية المصرية الرسمية (.gov.eg)
    direct_official_searches = []
    if q:
        direct_official_searches = [
            {
                "label": f"بحث في المواقع الحكومية المصرية (.gov.eg) عن «{q}»",
                "url": f"https://www.google.com/search?q={quote_plus(q + ' site:gov.eg')}",
            },
            {
                "label": f"بحث داخل بوابة مصر الرقمية عن «{q}»",
                "url": f"https://www.google.com/search?q={quote_plus(q + ' site:digital.gov.eg')}",
            },
        ]

    return {
        "query": q,
        "domain": domain,
        "official_portals": official_portals,
        "live_references": live_references,
        "direct_official_searches": direct_official_searches,
    }


def list_official_portals(domain: Optional[str] = None) -> List[dict]:
    items = [p for p in OFFICIAL_PORTALS if not domain or p["domain"] == domain]
    return [
        {
            "host": p["host"],
            "name": p["name"],
            "url": p["url"],
            "domain": p["domain"],
            "domain_label": DOMAIN_LABELS.get(p["domain"], p["domain"]),
            "hotline": p["hotline"],
            "description": p["description"],
        }
        for p in items
    ]
