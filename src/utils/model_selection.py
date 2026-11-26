"""Model selection utility for mapping user-friendly names to API identifiers."""

from src.utils.config import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    MODEL_IDENTIFIERS,
    get_model_identifier,
    get_model_option,
    list_model_ids,
)


class ModelSelection:
    """Utility class for model selection and mapping."""

    @staticmethod
    def get_api_model_name(user_model: str) -> str:
        """
        Get Bedrock inference profile ID from user-friendly model name.

        Args:
            user_model: User-friendly model name (e.g. "haiku", "sonet")

        Returns:
            Full Bedrock EU inference profile ID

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
        return DEFAULT_MODEL

    @staticmethod
    def get_provider(user_model: str) -> str:
        """Return the Bedrock provider for a user-friendly model name."""
        return get_model_option(user_model).provider

    @staticmethod
    def get_max_output_tokens(user_model: str) -> int | None:
        """Return the model's hard output-token cap, if Bedrock enforces one."""
        return get_model_option(user_model).max_output_tokens

    @staticmethod
    def list_model_ids() -> list[str]:
        """Return catalog model ids in display order."""
        return list_model_ids()

    @staticmethod
    def list_models_payload() -> dict:
        """Public GET /models body."""
        return {
            "default": DEFAULT_MODEL,
            "models": [
                {
                    "id": model.id,
                    "name": model.name,
                    "provider": model.provider,
                    "tier": model.tier,
                    "comparableTo": model.comparable_to,
                    "rateLimitWeight": model.weight,
                    "description": model.description,
                    "default": model.is_default,
                }
                for model in AVAILABLE_MODELS
            ],
        }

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
