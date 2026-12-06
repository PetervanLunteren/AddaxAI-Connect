"""
The species name fields of a project answer.

Every answer that describes a project carries the project's language, the
languages its model has, and the ready map of stored label to shown name
(shared.label_names). The frontend reads the map in normalizeLabel, so it
needs no second request and no rules of its own.
"""
from typing import Dict, List

from pydantic import BaseModel

from shared.label_names import label_names, languages
from shared.models import Project


class ProjectLabelFields(BaseModel):
    label_language: str
    label_languages: List[str]
    label_names: Dict[str, str]


def label_fields(project: Project) -> dict:
    """The three fields, for the constructor of a project answer."""
    return {
        "label_language": project.label_language,
        "label_languages": list(languages(project.classification_model)),
        "label_names": label_names(project.classification_model, project.label_language),
    }
