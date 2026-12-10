"""Strict input contracts for the local API."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


def text_field(maximum, minimum=1, pattern=None):
    return StringConstraints(
        strip_whitespace=True, min_length=minimum, max_length=maximum, pattern=pattern
    )


Email = Annotated[str, text_field(254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Password = Annotated[str, Field(min_length=1, max_length=128)]
KnowledgeId = Annotated[str, text_field(40, pattern=r"^[A-Za-z0-9_-]+$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Login(Input):
    email: Email
    password: Password


class Register(Login):
    name: Annotated[str, text_field(70)]
    password: Annotated[str, Field(min_length=10, max_length=128)]


class ConversationCreate(Input):
    title: Annotated[str, text_field(100)] = "New chat"


class Chat(Input):
    message: Annotated[str, text_field(4000)]
    replace_message_id: Annotated[int, Field(gt=0)] | None = None


class Feedback(Input):
    rating: Literal[-1, 1]
    comment: Annotated[str, text_field(1000, minimum=0)] = ""


class KnowledgeRecord(Input):
    id: KnowledgeId
    category: Annotated[str, text_field(100)]
    subcategory: Annotated[str, text_field(100)]
    title: Annotated[str, text_field(180)]
    content: Annotated[str, text_field(6000)]
    keywords: Annotated[str, text_field(500)]
    values: dict = Field(default_factory=dict)
    conditions: Annotated[str, text_field(2000)]
    source: Annotated[str, text_field(350)]
    effective_date: date = Field(strict=False)
    synthetic: Literal[True] = True


class TrainingExample(Input):
    question: Annotated[str, text_field(4000)]
    answer: Annotated[str, text_field(6000)]


class KnowledgeProposal(Input):
    kind: Literal["knowledge"]
    payload: KnowledgeRecord


class TrainingProposal(Input):
    kind: Literal["training"]
    payload: TrainingExample


Proposal = Annotated[KnowledgeProposal | TrainingProposal, Field(discriminator="kind")]


class Rollback(Input):
    version: Annotated[int, Field(gt=0)]
