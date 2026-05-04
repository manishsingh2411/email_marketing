from __future__ import annotations

import json
import re
import time
import logging

logger = logging.getLogger(__name__)

GENERATE_PROMPT_TEMPLATE = """Create a promotional HTML email for a small business product.

Product Name: {product_name}
Product Description: {product_description}
Target Customer Segment: {segment_tag}

{image_context}

Build a complete HTML email body using this structure:
1. Compelling headline (h2, centered)
2. Hero image immediately below headline (first image, full width)
3. 2-3 short persuasive paragraphs about the product
4. Gallery section with remaining images in a 2-column grid (if any)
5. Clear call-to-action closing paragraph

Requirements:
- Use inline CSS only, max width 600px
- Professional, warm tone suitable for small businesses
- Embed the <img> tags exactly as provided above, in the positions described

Return ONLY a valid JSON object with no markdown or extra text:
{{"subject": "subject line under 60 characters", "html": "complete HTML body"}}"""

REVIEW_PROMPT_TEMPLATE = """You are a senior email marketing editor. Improve this email draft.

Focus on:
- Fix grammar or spelling errors
- Improve headline and CTA for higher engagement
- Ensure professional, warm tone — concise and scannable
- Do NOT modify any <img> tags or src attributes

Current Subject: {subject}
Current HTML:
{html}

Return ONLY a valid JSON object with no markdown or extra text:
{{"subject": "improved subject line", "html": "improved HTML body"}}"""


def _extract_json(text: str) -> dict:
    text = text.strip()
    # Strip markdown code fences if present
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*```\s*$", "", text, flags=re.MULTILINE)
    return json.loads(text.strip())


def _call_gemini(api_key: str, model: str, system_prompt: str, user_prompt: str) -> tuple[str, int]:
    import google.generativeai as genai
    genai.configure(api_key=api_key)
    m = genai.GenerativeModel(
        model_name=model,
        system_instruction=system_prompt or "You are an expert email marketing copywriter.",
    )
    response = m.generate_content(user_prompt)
    tokens = getattr(response.usage_metadata, "total_token_count", 0) or 0
    return response.text, tokens


def _call_openai(api_key: str, model: str, system_prompt: str, user_prompt: str) -> tuple[str, int]:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt or "You are an expert email marketing copywriter."},
            {"role": "user", "content": user_prompt},
        ],
    )
    tokens = response.usage.total_tokens if response.usage else 0
    return response.choices[0].message.content, tokens


def _call_anthropic(api_key: str, model: str, system_prompt: str, user_prompt: str) -> tuple[str, int]:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model=model,
        max_tokens=4096,
        system=system_prompt or "You are an expert email marketing copywriter.",
        messages=[{"role": "user", "content": user_prompt}],
    )
    tokens = (response.usage.input_tokens + response.usage.output_tokens) if response.usage else 0
    return response.content[0].text, tokens


def call_llm(
    provider: str,
    model: str,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
) -> tuple[str, int, int]:
    """
    Call LLM and return (response_text, tokens_used, latency_ms).
    Raises on failure — caller handles logging.
    """
    start = time.time()
    provider = provider.lower()

    if provider == "gemini":
        text, tokens = _call_gemini(api_key, model, system_prompt, user_prompt)
    elif provider == "openai":
        text, tokens = _call_openai(api_key, model, system_prompt, user_prompt)
    elif provider == "anthropic":
        text, tokens = _call_anthropic(api_key, model, system_prompt, user_prompt)
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")

    latency_ms = int((time.time() - start) * 1000)
    return text, tokens, latency_ms


def build_image_context(images: list) -> str:
    """Build the image section of the generate prompt from ProductImage objects."""
    if not images:
        return "No product images available."
    lines = ["Product images to embed (use these exact <img> tags):"]
    for i, img in enumerate(images):
        url = f"/static/uploads/{img.filename}"
        role = "Hero image — place full-width after headline" if i == 0 else f"Gallery image {i}"
        lines.append(f"  {role}: <img src=\"{url}\" style=\"max-width:100%;display:block;margin:8px auto;\" alt=\"{img.filename}\">")
    return "\n".join(lines)


def generate_email(
    product_name: str,
    product_description: str,
    segment_tag: str,
    images: list,
    system_prompt: str,
    provider: str,
    model: str,
    api_key: str,
) -> tuple[str, str, int, int]:
    """
    Generate marketing email. Returns (subject, html, tokens_used, latency_ms).
    Raises on LLM or parse failure.
    """
    image_context = build_image_context(images)
    user_prompt = GENERATE_PROMPT_TEMPLATE.format(
        product_name=product_name,
        product_description=product_description,
        segment_tag=segment_tag,
        image_context=image_context,
    )
    text, tokens, latency_ms = call_llm(provider, model, api_key, system_prompt, user_prompt)
    data = _extract_json(text)
    return data["subject"], data["html"], tokens, latency_ms


def review_email(
    subject: str,
    html: str,
    system_prompt: str,
    provider: str,
    model: str,
    api_key: str,
) -> tuple[str, str, int, int]:
    """
    Review and improve email draft. Returns (subject, html, tokens_used, latency_ms).
    Raises on LLM or parse failure.
    """
    user_prompt = REVIEW_PROMPT_TEMPLATE.format(subject=subject, html=html)
    text, tokens, latency_ms = call_llm(provider, model, api_key, system_prompt, user_prompt)
    data = _extract_json(text)
    return data["subject"], data["html"], tokens, latency_ms
