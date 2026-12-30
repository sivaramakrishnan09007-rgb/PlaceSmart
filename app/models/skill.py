"""Skill dictionary: canonical skills plus the aliases used to recognise them
inside resumes and company requirements.
"""

import re
import unicodedata

from app.extensions import db
from app.models.base import TimestampMixin

_NON_WORD = re.compile(r"[^a-z0-9+#.]+")


def normalize_skill_term(term: str) -> str:
    """Normalise a skill string for alias lookup.

    ``"Node.js "`` and ``"node js"`` both become ``"node.js"``. Keeping ``+``
    and ``#`` matters for ``C++`` / ``C#``.
    """
    if not term:
        return ""
    value = unicodedata.normalize("NFKD", term).strip().lower()
    value = value.replace("&", " and ")
    value = _NON_WORD.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


class Skill(TimestampMixin, db.Model):
    __tablename__ = "skills"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False, unique=True, index=True)
    category = db.Column(db.String(60), nullable=False, default="general", index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    aliases = db.relationship(
        "SkillAlias", back_populates="skill", cascade="all, delete-orphan"
    )

    def all_terms(self) -> list[str]:
        return [self.name] + [a.alias for a in self.aliases]

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Skill {self.name}>"


class SkillAlias(db.Model):
    __tablename__ = "skill_aliases"

    id = db.Column(db.Integer, primary_key=True)
    skill_id = db.Column(
        db.Integer, db.ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alias = db.Column(db.String(80), nullable=False, unique=True)
    normalized = db.Column(db.String(80), nullable=False, unique=True, index=True)

    skill = db.relationship("Skill", back_populates="aliases")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<SkillAlias {self.alias} -> {self.skill_id}>"
