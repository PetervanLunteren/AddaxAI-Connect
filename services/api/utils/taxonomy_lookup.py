"""
Scientific name and rank per label of a project, for the API.

A fixed-class model's labels come from its taxonomy.csv in the catalog. A
SpeciesNet project's labels are its own, so they come from its taxonomy
mapping only (one latin row per label, see shared.taxonomy), with no rank.
Person, vehicle and a label for a group of taxa have no entry.

Used by the exports, the label list the rule dialogs read, and the
detection rule check for a channel that only takes named species.
"""
from typing import Dict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.classification_models import SPECIESNET, get_model, taxonomy
from shared.models import Project, TaxonomyMapping
from shared.taxonomy import scientific_names


async def load_taxonomy_lookup(db: AsyncSession, project: Project) -> Dict[str, dict]:
    """{label: {"scientific_name", "taxon_rank"}} for the project's model."""
    if get_model(project.classification_model).kind == SPECIESNET:
        result = await db.execute(
            select(TaxonomyMapping.latin, TaxonomyMapping.common)
            .where(TaxonomyMapping.project_id == project.id)
        )
        return {
            common: {"scientific_name": latin, "taxon_rank": None}
            for common, latin in scientific_names(result.all()).items()
        }
    return taxonomy(project.classification_model)


async def named_labels(db: AsyncSession, project: Project) -> Dict[str, str]:
    """{label: scientific name}, only the labels that have one."""
    return {
        label: info["scientific_name"]
        for label, info in (await load_taxonomy_lookup(db, project)).items()
        if info.get("scientific_name")
    }
