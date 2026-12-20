import re
from datetime import datetime

from sqlalchemy import Column, Integer, ForeignKey, Text, DateTime, String
from database import Base
from services.workspace_answers import terms


class Turn(Base):
    __tablename__ = "hr_assistant_turns"
    id = Column(Integer, primary_key=True)
    owner = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String, nullable=False)
    question = Column(Text, nullable=False)
    reply = Column(Text, nullable=False)
    kind = Column(String, nullable=False)
    created = Column(DateTime, default=datetime.utcnow)


def turns(db, user):
    return db.query(Turn).filter_by(owner=user.id, role=user.role)


def history(db, user, before=0):
    query = turns(db, user)
    if before:
        query = query.filter(Turn.id < before)
    rows = query.order_by(Turn.id.desc()).limit(21).all()
    return {"items": [dict(id=t.id, text=t.question, reply=t.reply) for t in rows[:20]],
            "more": len(rows) > 20}


def remember(db, user, question, result, kind="record"):
    if isinstance(result, dict) and result.get("reply"):
        row = Turn(owner=user.id, role=user.role, question=question, reply=result["reply"],
                   kind=result.pop("_kind", kind))
        db.add(row)
        db.flush()
        result["turnId"] = row.id
        db.commit()
    return result


def related(db, user, text):
    follow = bool(re.search(
        r"\b(it|that|those|them|this|earlier|previous|above|continue|elaborate|last answer|more detail|what else)\b"
        r"|^(and |what about |how about |make |rewrite |shorten |expand |summari[sz]e )", text, re.I))
    keywords = terms(text) - {"previous", "last", "answer", "again", "more", "earlier", "please", "make", "give", "write"}
    best, high = None, 0
    for index, row in enumerate(turns(db, user).filter(Turn.kind.in_(["general", "record"]))
                                .order_by(Turn.id.desc()).yield_per(50)):
        if index == 0 and follow and not re.search(r"\b(earlier|previously)\b", text, re.I):
            # A newly named payroll or policy topic must not inherit an unrelated answer.
            topics = keywords & {"salary", "leave", "policy", "attendance", "bonus", "deduction"}
            if not topics or topics & terms(row.question + " " + row.reply):
                return row, True
            follow = False
        overlap = keywords & terms(row.question + " " + row.reply[:3000])
        if overlap and (len(overlap) >= 2 or len(keywords) <= 2 or follow):
            if len(overlap) > high:
                best, high = row, len(overlap)
    return best, follow
