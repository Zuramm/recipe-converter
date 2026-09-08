# Conversion prompt templates

Eval collection uses the production conversion prompt (v4 system + user, plus postprocess) unless you override it.

## Start from production

```bash
python -m src.eval dump-prompt -o evals/prompts/default.txt
```

Edit a copy, then either:

```bash
python -m src.eval collect --model sonet --prompt evals/prompts/default.txt
```

or set `promptFile` in `evals/config.json`. `--prompt` wins over config.

## System and user messages

A plain `.txt` file is sent as the **user** message (same as the production default).

To also send a **system** message, split the file with markers. System text is static (not interpolated), so JSON examples there can use normal `{` / `}`:

```
===SYSTEM===
You convert recipes into structured JSON.
===USER===
Recipe:
{recipe}

Source URL: {url}
Target language: {language}
```

`===SYSTEM===` must come before `===USER===`. The user section must include `{recipe}`.

Example with both messages: `evals/prompts/anthropic-recomendation.txt`.

```bash
python -m src.eval collect --model sonet --prompt evals/prompts/anthropic-recomendation.txt
```

## Placeholders

Placeholders are interpolated only in the **user** section.

| Placeholder | Required | Meaning |
| --- | --- | --- |
| `{recipe}` | yes | Extracted (or provided) recipe text |
| `{url}` | no | Source URL |
| `{language}` | no | Target language code |

JSON examples in the **user** section must use doubled braces (`{{` and `}}`) so Python `str.format` leaves them as `{` / `}`.

Image-URL guidance is still appended to the user message by the converter when the page has images; you do not need to copy that section into the file.
