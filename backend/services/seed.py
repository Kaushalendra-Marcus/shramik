"""Demo data: a returning worker with an unfinished education application,
plus a small staff caseload so the inspector view is useful."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import Application, CaseNote, ConsentEvent, Document, Message, Worker, utcnow
from backend.services import applications as apps
from backend.services import consent
from backend.services import documents as docs
from backend.services import memory
from backend.services.schemes import store

RAM_ID = "ram-singh-demo"
SUNITA_ID = "sunita-devi-demo"
ARJUN_ID = "arjun-kumar-demo"
MEENA_ID = "meena-devi-demo"


def _add_worker(db: Session, **kwargs) -> Worker:
    worker = Worker(**kwargs)
    db.add(worker)
    db.flush()
    return worker


def _set_docs(db: Session, worker: Worker, statuses: dict[str, str]) -> None:
    for doc_type, status in statuses.items():
        docs.upsert_document(
            db,
            worker,
            doc_type,
            status,
            note="Demo data" if status == "available" else None,
        )


def _add_message(
    db: Session,
    worker: Worker,
    role: str,
    content: str,
    *,
    minutes_ago: int = 0,
    channel: str = "web",
) -> None:
    message = Message(
        worker_id=worker.id,
        role=role,
        content=content,
        channel=channel,
        created_at=utcnow() - timedelta(minutes=minutes_ago),
    )
    db.add(message)


def _ram(db: Session) -> Worker:
    now = utcnow()
    worker = _add_worker(
        db,
        id=RAM_ID,
        phone="919876543210",
        name="राम सिंह",
        language="hi",
        district="कानपुर",
        age=34,
        gender="male",
        up_resident=True,
        is_construction_worker=True,
        registered_worker=True,
        registration_active=True,
        membership_days=900,
        labour_card_no="UPBOCW-KNP-2019-04821",
        days_worked_12m=120,
        children=[
            {"name": "आरती", "age": 16, "gender": "female", "in_school": True, "class_level": 11},
            {"name": "राहुल", "age": 10, "gender": "male", "in_school": True, "class_level": 5},
        ],
        facts={},
        state={
            "onboarding_done": True,
            "pending": None,
            "last_intent": "returning",
            "demo_returning": True,
        },
        source="whatsapp",
        created_at=now - timedelta(days=32),
        updated_at=now - timedelta(days=14),
        last_active_at=now - timedelta(days=14),
    )
    _set_docs(
        db,
        worker,
        {
            "labour_card": "available",
            "aadhaar": "available",
            "bank_passbook": "available",
            "passport_photo": "available",
            "child_aadhaar": "available",
            "marksheet": "available",
            "school_certificate": "missing",
        },
    )

    # Prior conversation gives the returning-worker demo real texture.
    _add_message(
        db,
        worker,
        "user",
        "नमस्ते, मेरे बच्चों की पढ़ाई के लिए कोई सरकारी योजना है?",
        minutes_ago=14 * 24 * 60,
    )
    _add_message(
        db,
        worker,
        "assistant",
        "नमस्ते राम सिंह जी! 🙏\nआपकी जानकारी के अनुसार संत रविदास शिक्षा प्रोत्साहन योजना आपके लिए उपयुक्त है। इसमें बच्चों की पढ़ाई के लिए सहायता मिलती है।\nस्कूल प्रमाण पत्र अभी बाकी है।",
        minutes_ago=14 * 24 * 60 - 2,
    )
    _add_message(
        db,
        worker,
        "user",
        "स्कूल से प्रमाण पत्र नहीं मिल रहा।",
        minutes_ago=14 * 24 * 60 - 4,
    )
    _add_message(
        db,
        worker,
        "assistant",
        "कोई बात नहीं। बच्चे के स्कूल के प्रधानाचार्य से बोनाफाइड सर्टिफिकेट माँगिए। अगर स्कूल मना करे, तो मार्कशीट + एडमिशन रसीद + अपना स्व-घोषणा पत्र ले जाइए। जब मिल जाए, मुझे बताइए — मैं आवेदन आगे बढ़ा दूँगा।",
        minutes_ago=14 * 24 * 60 - 6,
    )

    application = Application(
        worker_id=worker.id,
        scheme_id="sant_ravidas_shiksha",
        status="documents_pending",
        current_step=0,
        steps=[
            {
                "key": "documents",
                "title_hi": "दस्तावेज़ तैयार करें",
                "status": "pending",
                "completed_at": None,
            },
            {"key": "portal", "title_hi": "UPLMIS पोर्टल पर आवेदन खोलें", "status": "pending", "completed_at": None},
            {"key": "upload", "title_hi": "फॉर्म भरें और दस्तावेज़ अपलोड करें", "status": "pending", "completed_at": None},
            {"key": "verify", "title_hi": "स्कूल/संस्थान से सत्यापन कराएँ", "status": "pending", "completed_at": None},
            {"key": "track", "title_hi": "आवेदन की स्थिति देखें और सहायता प्राप्त करें", "status": "pending", "completed_at": None},
        ],
        notes="Returning worker. School bonafide pending for 2 weeks.",
        created_at=now - timedelta(days=16),
        updated_at=now - timedelta(days=14),
        last_action_at=now - timedelta(days=14),
    )
    db.add(application)
    db.flush()
    apps.sync_application(db, worker, application)

    db.add(
        CaseNote(
            worker_id=worker.id,
            author="CSC operator",
            note="Worker visited the CSC on 18 Nov. School bonafide was not available. Advised to bring marksheet and admission receipt as fallback.",
            created_at=now - timedelta(days=12),
        )
    )
    return worker


def _sunita(db: Session) -> Worker:
    now = utcnow()
    worker = _add_worker(
        db,
        id=SUNITA_ID,
        phone="919812345678",
        name="सुनीता देवी",
        language="hi",
        district="लखनऊ",
        age=29,
        gender="female",
        up_resident=True,
        is_construction_worker=True,
        registered_worker=True,
        registration_active=False,
        membership_days=500,
        labour_card_no="UPBOCW-LKO-2022-11903",
        days_worked_12m=60,
        children=[
            {"name": "काजल", "age": 7, "gender": "female", "in_school": True, "class_level": 2},
            {"name": "अंश", "age": 3, "gender": "male", "in_school": False, "class_level": None},
        ],
        facts={},
        state={"onboarding_done": True, "pending": None},
        source="whatsapp",
        created_at=now - timedelta(days=20),
        updated_at=now - timedelta(days=2),
        last_active_at=now - timedelta(days=2),
    )
    _set_docs(
        db,
        worker,
        {
            "labour_card": "available",
            "aadhaar": "available",
            "bank_passbook": "missing",
            "school_certificate": "missing",
        },
    )
    _add_message(
        db,
        worker,
        "user",
        "मेरा लेबर कार्ड पुराना हो गया है, नवीनीकरण कैसे करूँ?",
        minutes_ago=2 * 24 * 60,
    )
    _add_message(
        db,
        worker,
        "assistant",
        "सुनीता देवी जी, कार्ड का नवीनीकरण UPLMIS/UPBOCW पोर्टल या नज़दीकी श्रम कार्यालय से कराया जा सकता है। अंशदान की रसीद और पिछला कार्ड साथ रखें।",
        minutes_ago=2 * 24 * 60 - 2,
    )
    return worker


def _arjun(db: Session) -> Worker:
    now = utcnow()
    worker = _add_worker(
        db,
        id=ARJUN_ID,
        phone="919900112233",
        name="अर्जुन कुमार",
        language="hi",
        district="वाराणसी",
        age=42,
        gender="male",
        up_resident=True,
        is_construction_worker=True,
        registered_worker=False,
        registration_active=False,
        membership_days=None,
        days_worked_12m=150,
        children=[
            {"age": 14, "gender": "female", "in_school": True, "class_level": 9},
            {"age": 11, "gender": "male", "in_school": True, "class_level": 6},
            {"age": 6, "gender": "male", "in_school": True, "class_level": 1},
        ],
        facts={},
        state={"onboarding_done": True, "pending": "labour_card", "needs_registration": True},
        source="web",
        created_at=now - timedelta(days=8),
        updated_at=now - timedelta(days=1),
        last_active_at=now - timedelta(days=1),
    )
    _set_docs(
        db,
        worker,
        {
            "aadhaar": "available",
            "bank_passbook": "available",
            "residence_proof": "available",
        },
    )
    return worker


def _meena(db: Session) -> Worker:
    now = utcnow()
    worker = _add_worker(
        db,
        id=MEENA_ID,
        phone="919933445566",
        name="मीना देवी",
        language="hi",
        district="कानपुर देहात",
        age=31,
        gender="female",
        up_resident=True,
        is_construction_worker=True,
        registered_worker=True,
        registration_active=True,
        membership_days=730,
        days_worked_12m=100,
        children=[
            {"age": 12, "gender": "female", "in_school": True, "class_level": 7},
            {"age": 9, "gender": "male", "in_school": True, "class_level": 3},
        ],
        facts={"recent_childbirth": True, "institutional_delivery": True, "birth_order": 2},
        state={"onboarding_done": True, "pending": None},
        source="web",
        created_at=now - timedelta(days=5),
        updated_at=now - timedelta(hours=8),
        last_active_at=now - timedelta(hours=8),
    )
    _set_docs(
        db,
        worker,
        {
            "labour_card": "available",
            "aadhaar": "available",
            "bank_passbook": "available",
            "discharge_summary": "reported",
            "birth_certificate": "missing",
            "maternal_card": "available",
        },
    )
    app = Application(
        worker_id=worker.id,
        scheme_id="matritva_shishu",
        status="documents_pending",
        current_step=0,
        steps=[
            {"key": "documents", "title_hi": "प्रसव के कागज़ तैयार करें", "status": "pending", "completed_at": None},
            {"key": "anganwadi", "title_hi": "आँगनवाड़ी/अस्पताल से पुष्टि", "status": "pending", "completed_at": None},
            {"key": "portal", "title_hi": "UPLMIS/श्रम कार्यालय पर आवेदन", "status": "pending", "completed_at": None},
            {"key": "track", "title_hi": "स्थिति देखें", "status": "pending", "completed_at": None},
        ],
        created_at=now - timedelta(hours=10),
        updated_at=now - timedelta(hours=8),
        last_action_at=now - timedelta(hours=8),
    )
    db.add(app)
    db.flush()
    apps.sync_application(db, worker, app)
    return worker


def _seed_consents(db: Session) -> None:
    for worker in db.scalars(select(Worker)).all():
        exists = db.scalar(
            select(func.count(ConsentEvent.id)).where(
                ConsentEvent.worker_id == worker.id,
                ConsentEvent.purpose == "core_service",
            )
        )
        if not exists:
            consent.record_event(
                db,
                worker,
                "core_service",
                "granted",
                actor_type="system",
                channel="seed",
            )


def seed(db: Session, force: bool = False) -> None:
    existing = db.scalar(select(func.count(Worker.id)))
    if existing and not force:
        _seed_consents(db)
        db.commit()
        return

    if force:
        for worker in db.scalars(select(Worker)).all():
            db.delete(worker)
        db.flush()

    ram = _ram(db)
    _sunita(db)
    _arjun(db)
    _meena(db)
    db.flush()

    for worker in db.scalars(select(Worker)).all():
        memory.refresh_memory(db, worker)
    _seed_consents(db)

    db.commit()


def reset(db: Session) -> None:
    for worker in db.scalars(select(Worker)).all():
        db.delete(worker)
    db.commit()
    seed(db, force=True)
