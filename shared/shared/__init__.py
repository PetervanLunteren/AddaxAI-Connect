"""
Shared utilities for AddaxAI Connect services

This package provides common code shared across all microservices:
- Database models (SQLAlchemy)
- Database session management
- Redis queue client
- MinIO storage client
- Configuration loading
- Email template rendering
"""

from shared.version import __version__  # noqa: F401
