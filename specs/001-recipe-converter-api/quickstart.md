# Quickstart: Recipe Converter API

**Date**: 2025-01-27  
**Feature**: Recipe Converter API

## Overview

This guide provides a quick start for implementing the Recipe Converter API - a serverless Python service that converts recipe URLs into structured JSON format using the Claude API.

## Prerequisites

- Python 3.11+
- AWS account (for Lambda deployment) or Serverless Framework account
- Anthropic API key for Claude API
- Node.js (for Serverless Framework CLI)

## Quick Setup

### 1. Install Dependencies

```bash
# Install Serverless Framework
npm install -g serverless

# Install Python dependencies
pip install -r requirements.txt
```

### 2. Project Structure

```
recipe-converter/
├── src/
│   ├── models/          # Pydantic models
│   ├── services/        # Business logic
│   ├── api/             # Lambda handler
│   └── utils/           # Utilities
├── tests/               # Test files
├── serverless.yml       # Serverless config
└── requirements.txt     # Python dependencies
```

### 3. Environment Variables

Set the following environment variables:

```bash
export ANTHROPIC_API_KEY=your_api_key_here
```

For local development, create a `.env` file (use `python-dotenv` to load it).

### 4. Core Components

#### Models (`src/models/`)

Define Pydantic models for type safety:

- `recipe.py`: Recipe, Step, Ingredient models
- `request.py`: ConversionRequest model
- `response.py`: ConversionResponse, ErrorResponse models

#### Services (`src/services/`)

- `url_extractor.py`: Extract recipe content from URLs
- `claude_client.py`: Claude API integration
- `validator.py`: JSON schema and tree structure validation
- `converter.py`: Main orchestration logic

#### API Handler (`src/api/handler.py`)

Lambda function handler that:
1. Parses request
2. Validates language parameter
3. Calls converter service
4. Returns response

### 5. Key Implementation Steps

#### Step 1: URL Extraction

```python
# src/services/url_extractor.py
import requests
from bs4 import BeautifulSoup
from readability import Document

def extract_recipe_content(url: str) -> str:
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    
    doc = Document(response.text)
    return doc.summary()  # or use trafilatura
```

#### Step 2: Claude API Integration

```python
# src/services/claude_client.py
from anthropic import Anthropic

def convert_recipe(recipe_text: str, recipe_id: str, url: str, language: str) -> str:
    client = Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    
    # Use prompt from prompt.sh as template
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=20000,
        messages=[{
            "role": "user",
            "content": build_prompt(recipe_text, recipe_id, url, language)
        }]
    )
    
    return message.content[0].text
```

#### Step 3: Validation

```python
# src/services/validator.py
import jsonschema
from .tree_validator import validate_tree_structure

def validate_recipe(json_str: str, schema: dict) -> List[ValidationError]:
    errors = []
    
    # Parse JSON
    try:
        recipe = json.loads(json_str)
    except json.JSONDecodeError as e:
        return [ValidationError("JSON_SCHEMA_ERROR", str(e))]
    
    # Validate schema
    try:
        jsonschema.validate(recipe, schema)
    except jsonschema.ValidationError as e:
        errors.append(ValidationError("JSON_SCHEMA_ERROR", str(e)))
    
    # Validate tree structure
    tree_errors = validate_tree_structure(recipe["steps"])
    errors.extend(tree_errors)
    
    return errors
```

#### Step 4: Tree Validation

```python
# src/services/tree_validator.py
def validate_tree_structure(steps: List[Step]) -> List[ValidationError]:
    errors = []
    
    # 1. Validate indices
    for i, step in enumerate(steps):
        for req_idx in step.requires:
            if req_idx < 0 or req_idx >= len(steps):
                errors.append(ValidationError("INVALID_INDEX", f"Step {i} requires invalid index {req_idx}"))
    
    # 2. Build graph and validate
    # ... (see data-model.md for algorithm)
    
    return errors
```

#### Step 5: Retry Logic

```python
# src/services/converter.py
def convert_with_retries(url: str, recipe_id: str, language: str, max_retries: int = 3):
    messages = []
    recipe_text = extract_recipe_content(url)
    
    for attempt in range(max_retries + 1):
        # Call Claude API
        response = claude_client.convert_recipe(recipe_text, recipe_id, url, language, messages)
        
        # Validate
        errors = validator.validate_recipe(response, schema)
        
        if not errors:
            return json.loads(response)
        
        # Feed errors back to LLM
        if attempt < max_retries:
            error_message = format_validation_errors(errors)
            messages.append({"role": "user", "content": f"Validation errors: {error_message}"})
            messages.append({"role": "assistant", "content": response})
        else:
            raise MaxRetriesExceeded(errors)
```

### 6. Testing

```bash
# Run unit tests
pytest tests/unit/

# Run integration tests (with mocked Claude API)
pytest tests/integration/

# Test locally with Serverless Framework
serverless invoke local -f convert -d '{"url": "...", "id": "...", "language": "en"}'
```

### 7. Deployment

```bash
# Deploy to AWS Lambda
serverless deploy

# Deploy specific function
serverless deploy function -f convert
```

### 8. Example Request

```bash
curl -X POST https://your-api-url/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipes/chocolate-cake",
    "id": "recipe-123",
    "language": "en"
  }'
```

### 9. Example Response

```json
{
  "recipe": {
    "id": "recipe-123",
    "name": "Chocolate Cake",
    "description": "A delicious chocolate cake recipe",
    "preparationDuration": "PT15M",
    "cookingDuration": "PT45M",
    "sourceUrl": "https://example.com/recipes/chocolate-cake",
    "ingredients": [
      {
        "name": "flour",
        "amount": {
          "value": 200,
          "unit": "Gram"
        }
      }
    ],
    "steps": [
      {
        "title": "Mix",
        "note": "until smooth",
        "ingredients": [],
        "utensils": ["bowl", "whisk"],
        "requires": []
      }
    ]
  }
}
```

## Key Files to Create

1. **requirements.txt**: Python dependencies
   ```
   anthropic>=0.18.0
   pydantic>=2.0.0
   jsonschema>=4.0.0
   requests>=2.31.0
   beautifulsoup4>=4.12.0
   readability-lxml>=0.8.1
   pytest>=7.4.0
   pytest-asyncio>=0.21.0
   ```

2. **serverless.yml**: Serverless Framework configuration
   ```yaml
   service: recipe-converter
   provider:
     name: aws
     runtime: python3.11
     region: us-east-1
   functions:
     convert:
       handler: src/api/handler.convert
       events:
         - http:
             path: convert
             method: post
   ```

3. **src/api/handler.py**: Lambda handler entry point

4. **src/services/converter.py**: Main conversion orchestration

5. **src/services/validator.py**: Validation logic

## Next Steps

1. Implement Pydantic models based on `data-model.md`
2. Implement URL extraction service
3. Implement Claude API client
4. Implement validation logic (JSON schema + tree structure)
5. Implement retry logic with error feedback
6. Write unit tests for each component
7. Write integration tests
8. Deploy to AWS Lambda
9. Test with real recipe URLs

## References

- **Specification**: [spec.md](./spec.md)
- **Data Model**: [data-model.md](./data-model.md)
- **API Contract**: [contracts/openapi.yaml](./contracts/openapi.yaml)
- **Research**: [research.md](./research.md)
- **Implementation Plan**: [plan.md](./plan.md)

