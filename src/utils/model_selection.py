"""Model selection utility for mapping user-friendly names to API identifiers."""

from src.utils.config import MODEL_IDENTIFIERS, get_model_identifier


class ModelSelection:
    """Utility class for model selection and mapping."""

    @staticmethod
    def get_api_model_name(user_model: str) -> str:
        """
        Get Anthropic API model identifier from user-friendly model name.

        Args:
            user_model: User-friendly model name ("haiku" or "sonet")

        Returns:
            Full Anthropic API model identifier

        Raises:
            ValueError: If user_model is not a valid model name
        """
        return get_model_identifier(user_model)

    @staticmethod
    def is_valid_model(user_model: str) -> bool:
        """
        Check if a user-friendly model name is valid.

        Args:
            user_model: User-friendly model name to check

        Returns:
            True if model is valid, False otherwise
        """
        return user_model in MODEL_IDENTIFIERS

    @staticmethod
    def get_default_model() -> str:
        """
        Get the default model identifier.

        Returns:
            Default model name ("sonet")
        """
        return "sonet"

    @staticmethod
    def normalize_model(user_model: str | None) -> str:
        """
        Normalize model parameter: strip whitespace, lowercase, and default to sonet.

        Args:
            user_model: User-provided model name or None

        Returns:
            Normalized model name (defaults to "sonet" if None or empty)
        """
        if user_model is None:
            return ModelSelection.get_default_model()
        # Strip whitespace and check if empty
        normalized = user_model.strip().lower()
        if not normalized:
            return ModelSelection.get_default_model()
        return normalized
