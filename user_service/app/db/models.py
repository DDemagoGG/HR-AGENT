import uuid
from datetime import datetime

from sqlalchemy import (
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM, TIMESTAMP, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

application_status_enum = ENUM(
    "sent", "processed", "failed",
    name="application_status",
    create_type=False,
)


class Base(DeclarativeBase):
    pass


class Vacancy(Base):
    __tablename__ = "vacancies"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    required_skills: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    important_skills: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    nice_to_have_skills: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    responsibilities: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    min_experience_years: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False, server_default=func.now())

    applications: Mapped[list["Application"]] = relationship(
        back_populates="vacancy", cascade="all, delete-orphan"
    )


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    vacancy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vacancies.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(application_status_enum, nullable=False)
    resume_pdf_object_key: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False, server_default=func.now())

    vacancy: Mapped["Vacancy"] = relationship(back_populates="applications")
    analysis_result: Mapped["AnalysisResult | None"] = relationship(
        back_populates="application", cascade="all, delete-orphan", uselist=False
    )


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    __table_args__ = (
        UniqueConstraint("application_id", name="analysis_results_application_id_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_full_name: Mapped[str] = mapped_column(String(256), nullable=False)
    candidate_total_experience_years: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_contacts: Mapped[str] = mapped_column(String(256), nullable=False)
    candidate_education: Mapped[str] = mapped_column(Text, nullable=False)
    short_description: Mapped[str] = mapped_column(Text, nullable=False)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    skills: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    similar_experience: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    same_experience: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    red_flags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    red_flags_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, nullable=False, server_default=func.now())

    application: Mapped["Application"] = relationship(back_populates="analysis_result")
