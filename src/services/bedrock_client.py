"""Amazon Bedrock client for Claude models (EU inference profiles)."""

from __future__ import annotations

import json
import os
from typing import Any, List, Optional

import boto3

from src.utils.logging import get_logger
from src.utils.model_selection import ModelSelection

logger = get_logger(__name__)

DEFAULT_SYSTEM_PROMPT = """<role>
You are tasked with converting cooking recipes from natural language into a structured JSON format for a recipe database. Your goal is to split up a recipe instructions into single actions like Cut, Wash, Add, Mix, Cook, etc. and find dependencies for these steps.
</role>

<instructions>
1. Extract the recipe title, prep time, cook time, ingredients, and step-by-step instructions.
2. Translate everything into the target language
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
- The steps and their requirements should form a tree with exactly one final step (the finished dish, required by nothing else) and no circles. Starting steps have empty requires. No step should appear more than once in requires.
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

DEFAULT_MAX_TOKENS = 20000
ANTHROPIC_BEDROCK_VERSION = "bedrock-2023-05-31"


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
    """Use the production prompt unless eval/API passed an override."""
    if prompt_template is None:
        prompt_template = DEFAULT_CONVERSION_PROMPT
        if system_prompt is None:
            system_prompt = DEFAULT_SYSTEM_PROMPT
    return prompt_template, system_prompt


class BedrockAPIError(Exception):
    """Exception raised when Bedrock model invocation fails."""

    pass


# Backward-compatible alias used by converter and older imports
ClaudeAPIError = BedrockAPIError


def build_conversion_prompt(
    recipe_text: str,
    url: str,
    language: str,
    image_urls: Optional[List[str]] = None,
    prompt_template: Optional[str] = None,
) -> str:
    """Build the user conversion prompt from template."""
    if prompt_template is None:
        prompt_template = DEFAULT_CONVERSION_PROMPT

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


def resolve_max_tokens(model: str, requested: int = DEFAULT_MAX_TOKENS) -> int:
    """Clamp requested output tokens to the model's Bedrock limit."""
    limit = ModelSelection.get_max_output_tokens(model)
    if limit is None:
        return requested
    return min(requested, limit)


def build_bedrock_request_body(
    messages: List[dict],
    system_prompt: Optional[str] = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    provider: str = "anthropic",
    model: Optional[str] = None,
) -> dict:
    """Build InvokeModel JSON body for Anthropic Claude or Amazon Nova on Bedrock."""
    if model:
        max_tokens = resolve_max_tokens(model, max_tokens)
    if provider == "amazon":
        nova_messages = []
        for msg in messages:
            content = msg.get("content")
            if isinstance(content, str):
                content = [{"text": content}]
            nova_messages.append({"role": msg.get("role", "user"), "content": content})
        body: dict[str, Any] = {
            "schemaVersion": "messages-v1",
            "messages": nova_messages,
            "inferenceConfig": {"maxTokens": max_tokens},
        }
        if system_prompt:
            body["system"] = [{"text": system_prompt}]
        return body

    body = {
        "anthropic_version": ANTHROPIC_BEDROCK_VERSION,
        "max_tokens": max_tokens,
        "messages": messages,
    }
    if system_prompt:
        body["system"] = system_prompt
    return body


def extract_bedrock_text(response_body: dict) -> str:
    """Extract assistant text from Anthropic or Nova InvokeModel JSON."""
    data = response_body
    if "body" in data and isinstance(data["body"], str):
        data = json.loads(data["body"])

    content = data.get("content") or []
    if content and isinstance(content[0], dict) and content[0].get("text"):
        return content[0]["text"]

    output = data.get("output")
    if isinstance(output, dict):
        message = output.get("message") or output
        content = message.get("content") or []
        if content and isinstance(content[0], dict) and content[0].get("text"):
            return content[0]["text"]

    raise BedrockAPIError("Bedrock response missing text content")


def _normalize_message_content(content: Any) -> Any:
    """Ensure message content is Bedrock/Claude compatible (string or content blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return content
    return str(content)


def normalize_messages_for_bedrock(messages: List[dict]) -> List[dict]:
    """Normalize conversation history into Bedrock message shape."""
    normalized = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content")
        if isinstance(content, list) and content and isinstance(content[0], dict):
            # Already content blocks — flatten text if possible for invokeModel
            texts = [c.get("text", "") for c in content if isinstance(c, dict) and "text" in c]
            if texts:
                content = "\n".join(texts)
        normalized.append({"role": role, "content": _normalize_message_content(content)})
    return normalized


class BedrockClient:
    """Client for Claude models via Amazon Bedrock Runtime."""

    def __init__(self, region_name: Optional[str] = None):
        region = region_name or os.getenv("AWS_REGION", "eu-central-1")
        self.client = boto3.client("bedrock-runtime", region_name=region)
        self.max_tokens = DEFAULT_MAX_TOKENS
        self.last_call_meta: dict = {
            "input_tokens": None,
            "output_tokens": None,
            "api_model": None,
            "prompt": None,
            "system_prompt": None,
        }

    def _set_last_call_meta(
        self,
        response_body: dict,
        api_model: str,
        prompt: str,
        system_prompt: Optional[str] = None,
    ) -> None:
        usage = response_body.get("usage") or {}
        self.last_call_meta = {
            "input_tokens": usage.get("input_tokens", usage.get("inputTokens")),
            "output_tokens": usage.get("output_tokens", usage.get("outputTokens")),
            "api_model": api_model,
            "prompt": prompt,
            "system_prompt": system_prompt,
        }

    def _invoke(self, api_model: str, body: dict) -> dict:
        response = self.client.invoke_model(
            modelId=api_model,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        return json.loads(response["body"].read())

    def _extract_text(self, response_body: dict) -> str:
        return extract_bedrock_text(response_body)

    def _build_conversion_prompt(
        self,
        recipe_text: str,
        url: str,
        language: str,
        image_urls: List[str] = None,
        prompt_template: Optional[str] = None,
    ) -> str:
        return build_conversion_prompt(
            recipe_text, url, language, image_urls, prompt_template=prompt_template
        )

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
        """Convert recipe text to structured JSON using Bedrock."""
        try:
            api_model = ModelSelection.get_api_model_name(model)
            provider = ModelSelection.get_provider(model)
            prompt_template, system_prompt = resolve_prompt_defaults(prompt_template, system_prompt)

            logger.info(
                "Calling Bedrock for recipe conversion",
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
            messages = [{"role": "user", "content": prompt}]
            body = build_bedrock_request_body(
                messages,
                system_prompt,
                resolve_max_tokens(model, self.max_tokens),
                provider=provider,
                model=model,
            )
            response_body = self._invoke(api_model, body)
            self._set_last_call_meta(response_body, api_model, prompt, system_prompt=system_prompt)
            text = self._extract_text(response_body)
            logger.info("Bedrock conversion successful", extra={"response_length": len(text)})
            return text
        except BedrockAPIError:
            raise
        except Exception as e:
            logger.error("Bedrock API error", extra={"error": str(e)})
            raise BedrockAPIError(f"Bedrock API error: {str(e)}") from e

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
        """Convert recipe with validation feedback for retry."""
        try:
            api_model = ModelSelection.get_api_model_name(model)
            provider = ModelSelection.get_provider(model)
            prompt_template, system_prompt = resolve_prompt_defaults(prompt_template, system_prompt)

            logger.info(
                "Calling Bedrock with validation feedback",
                extra={
                    "has_feedback": validation_errors is not None,
                    "model": model,
                    "api_model": api_model,
                    "image_count": len(image_urls) if image_urls else 0,
                    "has_system_prompt": bool(system_prompt),
                },
            )

            prompt = self._build_conversion_prompt(
                recipe_text, url, language, image_urls, prompt_template=prompt_template
            )
            messages: List[dict] = [{"role": "user", "content": prompt}]
            if conversation_history:
                messages.extend(normalize_messages_for_bedrock(conversation_history))
            if validation_errors:
                feedback_message = f"""The previous recipe conversion had validation errors. Please correct them and return a valid JSON response.

Validation Errors:
{validation_errors}

Please fix these issues and return a corrected recipe JSON following the same schema requirements."""
                messages.append({"role": "user", "content": feedback_message})

            body = build_bedrock_request_body(
                messages,
                system_prompt,
                resolve_max_tokens(model, self.max_tokens),
                provider=provider,
                model=model,
            )
            response_body = self._invoke(api_model, body)
            self._set_last_call_meta(response_body, api_model, prompt, system_prompt=system_prompt)
            text = self._extract_text(response_body)
            logger.info(
                "Bedrock conversion with feedback successful",
                extra={"response_length": len(text)},
            )
            return text
        except BedrockAPIError:
            raise
        except Exception as e:
            logger.error("Bedrock API error with feedback", extra={"error": str(e)})
            raise BedrockAPIError(f"Bedrock API error: {str(e)}") from e
