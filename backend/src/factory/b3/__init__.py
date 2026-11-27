"""B3: Repository ingestion, license/dependency checks, and 3x baseline verification."""

from .ingestor import GitClient, RepoIngestor, SubprocessGitClient

__all__ = ["GitClient", "RepoIngestor", "SubprocessGitClient"]
