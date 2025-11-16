"""Claude API client using anthropic SDK."""

from anthropic import Anthropic
from typing import List, Optional

from src.utils.config import get_anthropic_api_key
from src.utils.logging import get_logger
from src.utils.model_selection import ModelSelection

logger = get_logger(__name__)


class ClaudeAPIError(Exception):
    """Exception raised when Claude API call fails."""

    pass


class ClaudeClient:
    """Client for interacting with Claude API."""

    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize Claude client.

        Args:
            api_key: Anthropic API key. If None, will be loaded from environment.
        """
        if api_key is None:
            api_key = get_anthropic_api_key()
        self.client = Anthropic(api_key=api_key)
        self.model = "claude-sonnet-4-20250514"
        self.max_tokens = 20000
        # Security: Set timeout for API calls (30 seconds)
        self.timeout = 30.0

    def _build_conversion_prompt(
        self, recipe_text: str, url: str, language: str, image_urls: List[str] = None
    ) -> str:
        """
        Build the conversion prompt from template.

        Args:
            recipe_text: Extracted recipe text content
            url: Source recipe URL
            language: Target language code
            image_urls: Optional list of image URLs found on the recipe page

        Returns:
            Formatted prompt string
        """
        prompt_template = """You are tasked with converting cooking recipes from natural language into a structured JSON format for a recipe database. You will extract and organize all recipe information according to a specific schema.

Here is the recipe text to convert:
<recipe_text>
{recipe}
</recipe_text>

Here is the target language for all titles and notes in the output:
<target_language>
{language}
</target_language>

Here is the source URL:
<source_url>
{url}
</source_url>

## JSON Schema Requirements

Your output must follow this exact JSON structure:

**Root Object:**
- `name`: recipe name extracted from the text
- `description`: brief description of the recipe
- `preparationDuration`: active working time in ISO 8601 duration format (e.g., "PT10M")
- `cookingDuration`: total cooking time including preparation in ISO 8601 duration format
- `sourceName`: name of the source (if available)
- `sourceUrl`: the provided source URL
- `steps`: array of step objects
- `ingredients`: consolidated list of all ingredients used

**Step Object Structure:**
- `title`: operation name (Cut, Wash, Add, Mix, Cook, etc.) - must be in target language
- `note`: additional details like duration, technique, or important tips - must be in target language
- `ingredients`: array of ingredient objects used in this step
- `utensils`: array of tools/equipment needed for this step
- `requires`: array of step indices that must be completed before this step

**Ingredient Object Structure:**
- `name`: ingredient name
- `amount`: object with `value` (number) and `unit` (string), or null for "to taste" ingredients

## Conversion Rules

**Unit Conversions:**
Convert all measurements to these base units only:
- "Piece" for countable items
- "Gram" for weight measurements
- "Liter" for volume measurements

Common conversions:
- 1 tablespoon = 0.015 Liter
- 1 cup flour = 120 Gram
- 1 cup liquid = 0.24 Liter
- If amount is "to taste" or unspecified, set amount to null

**Step Dependencies:**
- The `requires` array creates a tree structure where each step can only appear once across all requires arrays
- Order dependencies with longer or more complex branches first
- If ingredients are removed or split during cooking, note this in the step's note field

**Language Requirements:**
- All step titles must be in the target language
- All step notes must be in the target language
- Ingredient names should remain in their original language unless the target language requires translation

**Notes Guidelines:**
- Keep notes concise and minimal
- Only include information not captured in title, ingredients, or utensils
- Use parallel structure separated by commas
- Focus on timing, technique, or important cooking details

**Text Encoding:**
Use Unicode escape sequences for German quotes in JSON:
- „ becomes \\u201E
- " becomes \\u201C
- ‚ becomes \\u201A
- ' becomes \\u2018

## Process Instructions

Before creating the final JSON, wrap your systematic analysis in <recipe_analysis> tags. Work through these steps methodically - it's OK for this section to be quite long:

1. **Extract Basic Information**: Identify and write out the recipe name, description, preparation time, cooking time, and source information exactly as they appear in the text.

2. **Comprehensive Ingredient Analysis**:
   - List every ingredient mentioned with original amounts and units
   - Show the step-by-step conversion calculation for each ingredient to base units (Piece, Gram, Liter)
   - Note any "to taste" or unspecified amounts that should be set to null
   - Create the final consolidated ingredients list

3. **Detailed Step Breakdown**:
   - Read through the recipe and identify each distinct cooking action
   - For each action, write the appropriate cooking verb title in the target language
   - List what ingredients, utensils, and techniques are involved in each step
   - Note any timing, temperature, or technique details for the notes field

4. **Dependency Mapping**:
   - Map out which steps must be completed before others can begin
   - Draw out the dependency tree structure to ensure no step appears in multiple requires arrays
   - Number each step and show its dependencies clearly
   - Verify the tree structure is valid

5. **Language Compliance Verification**:
   - Check each step title is in the target language
   - Check each step note is in the target language
   - Check each ingredient is in the target language
   - If translation is needed from the original recipe, show the before/after for titles and notes

6. **Final Requirements Check**:
   - Verify all ingredients use only Piece, Gram, or Liter units
   - Confirm step dependencies form a valid tree
   - Check that all schema requirements are met
   - Validate JSON structure compliance

Example output structure:
```json
{{
  "name": "Example Recipe Name",
  "description": "Brief recipe description",
  "preparationDuration": "PT15M",
  "cookingDuration": "PT30M",
  "sourceName": "Example Source",
  "sourceUrl": "https://example.com/recipe",
  "steps": [
    {{
      "title": "Prepare",
      "note": "finely, until fragrant",
      "ingredients": [
        {{
          "name": "onion",
          "amount": {{
            "value": 1,
            "unit": "Piece"
          }}
        }}
      ],
      "utensils": ["knife", "cutting board"],
      "requires": []
    }}
  ],
  "ingredients": [
    {{
      "name": "onion",
      "amount": {{
        "value": 1,
        "unit": "Piece"
      }}
    }}
  ]
}}
```

Now convert the provided recipe following all requirements above."""

        # Add image URLs section if available
        if image_urls:
            image_section = f"""

## Image URLs

The following image URLs were found on the recipe page:
{chr(10).join(f"- {img_url}" for img_url in image_urls)}

Please identify which images are relevant to the recipe:
- **Include**: Images of the finished dish, ingredients, cooking steps, or preparation techniques
- **Exclude**: Ads, navigation icons, author photos, social media buttons, logos, or other non-recipe images

Prioritize the most relevant recipe images. Include relevant image URLs in the `images` array in your JSON response. If no images are relevant, include an empty `images` array.
"""
        else:
            image_section = ""

        full_prompt = prompt_template.format(recipe=recipe_text, url=url, language=language)
        return full_prompt + image_section

    def convert_recipe(
        self,
        recipe_text: str,
        url: str,
        language: str,
        model: str = "sonet",
        image_urls: List[str] = None,
    ) -> str:
        """
        Convert recipe text to structured JSON using Claude API.

        Args:
            recipe_text: Extracted recipe text content
            url: Source recipe URL
            language: Target language code
            model: AI model to use ("haiku" or "sonet"). Defaults to "sonet".
            image_urls: Optional list of image URLs found on the recipe page

        Returns:
            JSON string response from Claude API

        Raises:
            ClaudeAPIError: If API call fails
        """
        try:
            # Map user-friendly model name to API identifier
            api_model = ModelSelection.get_api_model_name(model)

            logger.info(
                "Calling Claude API for recipe conversion",
                extra={
                    "language": language,
                    "model": model,
                    "api_model": api_model,
                    "image_count": len(image_urls) if image_urls else 0,
                },
            )

            prompt = self._build_conversion_prompt(recipe_text, url, language, image_urls)

            # Include prefill assistant response to guide Claude to start with recipe_analysis
            messages = [
                {"role": "user", "content": prompt},
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "<recipe_analysis>"}],
                },
            ]

            message = self.client.messages.create(
                model=api_model,
                max_tokens=self.max_tokens,
                temperature=1,
                messages=messages,
            )

            logger.debug(f"Claude API response: {message}")

            # Extract text content from response
            if message.content and len(message.content) > 0:
                response_text = message.content[0].text
                logger.info(
                    "Claude API conversion successful",
                    extra={
                        "response_length": len(response_text),
                    },
                )
                return response_text
            else:
                raise ClaudeAPIError("Claude API returned empty response")

        except Exception as e:
            logger.error("Claude API error", extra={"error": str(e)})
            raise ClaudeAPIError(f"Claude API error: {str(e)}") from e

    def convert_recipe_with_feedback(
        self,
        recipe_text: str,
        url: str,
        language: str,
        model: str = "sonet",
        conversation_history: Optional[List[dict]] = None,
        validation_errors: Optional[str] = None,
        image_urls: List[str] = None,
    ) -> str:
        """
        Convert recipe with error feedback for retry (per FR-007).

        Args:
            recipe_text: Extracted recipe text content
            url: Source recipe URL
            language: Target language code
            model: AI model to use ("haiku" or "sonet"). Defaults to "sonet".
            conversation_history: Previous messages in conversation
            validation_errors: Validation error feedback to send to LLM
            image_urls: Optional list of image URLs found on the recipe page

        Returns:
            JSON string response from Claude API

        Raises:
            ClaudeAPIError: If API call fails
        """
        try:
            # Map user-friendly model name to API identifier
            api_model = ModelSelection.get_api_model_name(model)

            logger.info(
                "Calling Claude API with validation feedback",
                extra={
                    "has_feedback": validation_errors is not None,
                    "model": model,
                    "api_model": api_model,
                    "image_count": len(image_urls) if image_urls else 0,
                },
            )

            # Build initial prompt
            prompt = self._build_conversion_prompt(recipe_text, url, language, image_urls)

            # Build messages list
            messages = [{"role": "user", "content": prompt}]

            # Add conversation history if provided
            if conversation_history:
                messages.extend(conversation_history)

            # Add validation error feedback if provided
            if validation_errors:
                feedback_message = f"""The previous recipe conversion had validation errors. Please correct them and return a valid JSON response.

Validation Errors:
{validation_errors}

Please fix these issues and return a corrected recipe JSON following the same schema requirements."""
                messages.append({"role": "user", "content": feedback_message})

            message = self.client.messages.create(
                model=api_model,
                max_tokens=self.max_tokens,
                temperature=1,
                messages=messages,
            )

            # Extract text content from response
            if message.content and len(message.content) > 0:
                response_text = message.content[0].text
                logger.info(
                    "Claude API conversion with feedback successful",
                    extra={
                        "response_length": len(response_text),
                    },
                )
                return response_text
            else:
                raise ClaudeAPIError("Claude API returned empty response")

        except Exception as e:
            logger.error(
                "Claude API error with feedback",
                extra={"error": str(e)},
            )
            raise ClaudeAPIError(f"Claude API error: {str(e)}") from e
