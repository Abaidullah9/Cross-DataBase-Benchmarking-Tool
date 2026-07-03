"""Common interface every database adapter must implement.

Keeping every database behind the same small interface is what lets the
benchmarker treat SQL Server, PostgreSQL, MongoDB, and Redis identically,
even though their query languages have nothing in common.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class DatabaseAdapter(ABC):
    """Abstract base class for a benchmarkable database connection."""

    #: short machine-friendly identifier, e.g. "postgresql"
    name: str = "base"

    # -- lifecycle -----------------------------------------------------

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying connection/client."""

    @abstractmethod
    def close(self) -> None:
        """Close the underlying connection/client."""

    @abstractmethod
    def initialize_schema(self, dataset_size: int) -> None:
        """Create tables/collections/keys and seed them with sample data."""

    def toggle_indexes(self, enable: bool) -> None:
        """Enable or disable indexes, if the database supports it."""
        # Default no-op; overridden by adapters that support this.

    def commit(self) -> None:
        """Commit the current transaction, if applicable."""

    def rollback(self) -> None:
        """Roll back the current transaction, if applicable."""

    # -- benchmarked operations -----------------------------------------

    @abstractmethod
    def insert(self) -> None:
        ...

    @abstractmethod
    def select(self) -> None:
        ...

    @abstractmethod
    def update(self) -> None:
        ...

    @abstractmethod
    def delete(self) -> None:
        ...

    @abstractmethod
    def join(self) -> None:
        ...

    @abstractmethod
    def aggregate(self) -> None:
        ...
