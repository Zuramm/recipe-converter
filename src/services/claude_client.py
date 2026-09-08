"""Claude API client using anthropic SDK."""

from anthropic import Anthropic
from typing import List, Optional

from src.utils.config import get_anthropic_api_key
from src.utils.logging import get_logger
from src.utils.model_selection import ModelSelection

logger = get_logger(__name__)

DEFAULT_SYSTEM_PROMPT = """<role>
You are tasked with converting cooking recipes from natural language into a structured JSON format for a recipe database. Your goal is to split up a recipe instructions into single actions like Cut, Wash, Add, Mix, Cook, etc. and find dependencies for these steps.
</role>

<instructions>
1. Extract the recipe title, prep time, cook time, ingredients, and step-by-step instructions.
2. Convert all measurements to metric (grams, milliliters) if they are in imperial.
3. Breakdown instructions into single action steps
4. Map out step dependencies ensuring a tree
5. Write the output as in an output xml tag
</instructions>

<schema>
{
    name: string,
    description: string,
    preparationDuration: string, // "1h 12m"
    cookingDuration: string,
    sourceName: string,
    steps: {
        id: string, // anything "cut-onions", etc
        title: string,
        note: string,
        ingredients: {
            name: string,
            amount?: string // you can omit this to mean to taste
        }[],
        utensils: string[],
        requires: string[], // list of step ids
    }[]
}
</schema>

<title_and_note>
Title = one verb (Cut, Mix, Fry). No "Peel and chop".
Note = short modifiers only: "finely", "until golden", "8-10 min".
If a note contains "then", "and", or a second verb, split into more steps.
Wrong (one step, fat note):
  title: Mix
  note: "flour and baking powder, then add eggs and buttermilk, season with salt"
Right:
  Combine  [flour, baking powder]
  Add      [eggs, buttermilk]     requires: [combine]
  Mix      note: "until smooth"   requires: [add]
  Season   [salt, nutmeg] amount null   requires: [mix]
To-taste items belong in ingredients with amount null, not in the note.

Use note only information is added, that is not already implied by the title ingredients, utensils, and requirements.
All information will be displayed like this and should resemble an instruction: "{title} {note} {...ingredients} using {utensils}".
Good example:
  title: Mix
  note: until smooth
  ingredients: Salt
  reads as: Mix until smooth Salt
Bad example:
  title: Mix
  note: Mix salt into dough until smooth
  ingredients: Salt
  reads as: Mix Mix salt into dough until smooth Salt
</title_and_note>

<rules>
- Show your work: Output any considerations made
- All string values in the output must be in target language, except for duration and amount.
- Sort branches by long duration or higher complexity first
- The steps and their requirements should form a tree, meaning single root and no circles. This means no step should appear more than once in requires.
- If some part of the food is removed or split during cooking and added later and break the tree rule, note this in both steps note fields and break the connection.
- The note of a step should be in parallel structure separated by commas. Avoid using note.
- Less is more. Keep it short and don't repeat information. There is no need to repeat ingredients in title or note. Title should be a single verb. If there's a note should go together like title: Chop, note: finely.
- If theres a lot in a note split the step up: each step should be the smallest possible action. Don't add a step "Prepare souce" with instructions in the notes. Make it multiple notes: chop, mix, etc.
</rules>

<example>
{
  "name": "Example Recipe Name",
  "description": "Brief recipe description",
  "preparationDuration": "15m",
  "cookingDuration": "30m",
  "sourceName": "Example Source",
  "steps": [
    {
      "id": "chop-onion",
      "title": "Chop",
      "note": "finely",
      "ingredients": [{"name": "onion", "amount": "1"}],
      "utensils": ["knife"],
      "requires": []
    },
    {
      "id": "season",
      "title": "Season",
      "note": "",
      "ingredients": [{"name": "salt"}],
      "utensils": [],
      "requires": ["chop-onion"]
    }
  ]
}
</example>"""

DEFAULT_CONVERSION_PROMPT = """<target_language>
{language}
</target_language>

<data>
{recipe}
</data>

<source_url>
{url}
</source_url>
"""


def production_prompt_file() -> str:
    """Dump the production prompt in eval file format (system + user)."""
    return (
        "===SYSTEM===\n"
        f"{DEFAULT_SYSTEM_PROMPT.rstrip()}\n"
        "===USER===\n"
        f"{DEFAULT_CONVERSION_PROMPT.rstrip()}\n"
    )


def resolve_prompt_defaults(
    prompt_template: Optional[str], system_prompt: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """Use the v4 production prompt unless eval/API passed an override.

    A custom user template does not inherit the production system message.
    """
    if prompt_template is None:
        prompt_template = DEFAULT_CONVERSION_PROMPT
        if system_prompt is None:
            system_prompt = DEFAULT_SYSTEM_PROMPT
    return prompt_template, system_prompt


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
        self.model = "claude-sonnet-4-6"
        self.max_tokens = 20000
        # Security: Set timeout for API calls (30 seconds)
        self.timeout = 30.0
        self.last_call_meta: dict = {
            "input_tokens": None,
            "output_tokens": None,
            "api_model": None,
            "prompt": None,
            "system_prompt": None,
        }

    def _set_last_call_meta(
        self, message, api_model: str, prompt: str, system_prompt: Optional[str] = None
    ) -> None:
        """Record usage and prompt from the latest Messages API call."""
        usage = getattr(message, "usage", None)
        self.last_call_meta = {
            "input_tokens": getattr(usage, "input_tokens", None) if usage is not None else None,
            "output_tokens": getattr(usage, "output_tokens", None) if usage is not None else None,
            "api_model": api_model,
            "prompt": prompt,
            "system_prompt": system_prompt,
        }

    def _build_conversion_prompt(
        self,
        recipe_text: str,
        url: str,
        language: str,
        image_urls: List[str] = None,
        prompt_template: Optional[str] = None,
    ) -> str:
        """
        Build the conversion prompt from template.

        Args:
            recipe_text: Extracted recipe text content
            url: Source recipe URL
            language: Target language code
            image_urls: Optional list of image URLs found on the recipe page
            prompt_template: Optional override. Placeholders: {recipe}, {url}, {language}.

        Returns:
            Formatted prompt string
        """
        if prompt_template is None:
            prompt_template = DEFAULT_CONVERSION_PROMPT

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
        prompt_template: Optional[str] = None,
        system_prompt: Optional[str] = None,
    ) -> str:
        """
        Convert recipe text to structured JSON using Claude API.

        Args:
            recipe_text: Extracted recipe text content
            url: Source recipe URL
            language: Target language code
            model: AI model to use ("haiku" or "sonet"). Defaults to "sonet".
            image_urls: Optional list of image URLs found on the recipe page
            prompt_template: Optional user-message override for eval runs.
            system_prompt: Optional system message for eval runs.

        Returns:
            JSON string response from Claude API

        Raises:
            ClaudeAPIError: If API call fails
        """
        try:
            # Map user-friendly model name to API identifier
            api_model = ModelSelection.get_api_model_name(model)

            prompt_template, system_prompt = resolve_prompt_defaults(prompt_template, system_prompt)

            logger.info(
                "Calling Claude API for recipe conversion",
                extra={
                    "language": language,
                    "model": model,
                    "api_model": api_model,
                    "image_count": len(image_urls) if image_urls else 0,
                    "has_system_prompt": bool(system_prompt),
                },
            )

            prompt = self._build_conversion_prompt(
                recipe_text, url, language, image_urls, prompt_template=prompt_template
            )

            messages = [
                {"role": "user", "content": prompt},
            ]

            create_kwargs = {
                "model": api_model,
                "max_tokens": self.max_tokens,
                "messages": messages,
            }
            if system_prompt:
                create_kwargs["system"] = system_prompt
            message = self.client.messages.create(**create_kwargs)
            self._set_last_call_meta(message, api_model, prompt, system_prompt=system_prompt)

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
        prompt_template: Optional[str] = None,
        system_prompt: Optional[str] = None,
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
            prompt_template: Optional user-message override for eval runs.
            system_prompt: Optional system message for eval runs.

        Returns:
            JSON string response from Claude API

        Raises:
            ClaudeAPIError: If API call fails
        """
        try:
            # Map user-friendly model name to API identifier
            api_model = ModelSelection.get_api_model_name(model)

            prompt_template, system_prompt = resolve_prompt_defaults(prompt_template, system_prompt)

            logger.info(
                "Calling Claude API with validation feedback",
                extra={
                    "has_feedback": validation_errors is not None,
                    "model": model,
                    "api_model": api_model,
                    "image_count": len(image_urls) if image_urls else 0,
                    "has_system_prompt": bool(system_prompt),
                },
            )

            # Build initial prompt
            prompt = self._build_conversion_prompt(
                recipe_text, url, language, image_urls, prompt_template=prompt_template
            )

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

            create_kwargs = {
                "model": api_model,
                "max_tokens": self.max_tokens,
                "messages": messages,
            }
            if system_prompt:
                create_kwargs["system"] = system_prompt
            message = self.client.messages.create(**create_kwargs)
            self._set_last_call_meta(message, api_model, prompt, system_prompt=system_prompt)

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
