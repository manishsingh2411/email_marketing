from __future__ import annotations

import json
import random
import re
import time
import logging

logger = logging.getLogger(__name__)

_VARIATION_ANGLES = [
    "Lead with the transformation — open with the result customers experience after using this product.",
    "Lead with a relatable problem this product solves for the customer, then reveal the solution.",
    "Highlight urgency or scarcity — limited availability, seasonal relevance, or a special moment to act.",
    "Build trust first — lead with credentials, track record, or years of experience before pitching.",
    "Open with a vivid before/after contrast that makes the benefit immediately obvious.",
    "Focus on the business ROI — frame the product around time saved, money saved, or revenue gained.",
    "Lead with social proof — write as if quoting a happy customer's experience (testimonial style).",
    "Emphasise ease and speed — how quickly can a customer get started and see results?",
    "Highlight one standout feature that competitors can't match and build the whole email around it.",
    "Frame the email as a personal note from the business owner — warm, direct, and conversational.",
]

GENERATE_PROMPT_TEMPLATE = """Create a promotional HTML email for a small business product.

Product Name: {product_name}
Product Description: {product_description}
Target Customer Segment: {segment_tag}
Campaign Angle (use this as the creative direction for this specific email): {variation_angle}

{image_context}

{cta_instruction}

Build a complete HTML email body using this structure:
1. Compelling headline (h2, centered)
2. Hero image immediately below headline (first image, full width)
3. 2-3 short persuasive paragraphs about the product
4. Gallery section with remaining images in a 2-column grid (if any)
5. CTA button (see above)

Requirements:
- Use inline CSS only, max width 600px
- Professional, warm tone suitable for small businesses
- Embed the <img> tags exactly as provided above, in the positions described
- The campaign angle must shape the tone, opening line, and headline — make each email feel fresh

Return ONLY a valid JSON object with no markdown, no explanation, no extra text.
All newlines inside the HTML value must be escaped as \\n. All double quotes inside HTML must be escaped as \\".
Format: {{"subject": "subject line under 60 characters", "html": "complete HTML body"}}"""

REVIEW_PROMPT_TEMPLATE = """You are a senior email marketing editor. Improve this email draft.

Focus on:
- Fix grammar or spelling errors
- Improve headline and CTA for higher engagement
- Ensure professional, warm tone — concise and scannable
- Do NOT modify any <img> tags or src attributes

Current Subject: {subject}
Current HTML:
{html}

Return ONLY a valid JSON object with no markdown, no explanation, no extra text.
All newlines inside the HTML value must be escaped as \\n. All double quotes inside HTML must be escaped as \\".
Format: {{"subject": "improved subject line", "html": "improved HTML body"}}"""


def _extract_json(text: str) -> dict:
    text = text.strip()
    # Strip markdown code fences
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*```\s*$", "", text, flags=re.MULTILINE)
    text = text.strip()

    # Trim to outermost { ... }
    start = text.find('{')
    end = text.rfind('}')
    if start != -1 and end != -1:
        text = text[start:end + 1]

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Llama/Groq sometimes emits literal newlines inside JSON strings — fix them
    # Replace bare newlines inside string values with \n
    fixed = re.sub(r'(?<!\\)\n', r'\\n', text)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass

    # Last resort: extract subject and html with regex
    subject_m = re.search(r'"subject"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    html_m = re.search(r'"html"\s*:\s*"([\s\S]*?)"\s*}', text)
    if subject_m and html_m:
        return {
            "subject": subject_m.group(1),
            "html": html_m.group(1).replace('\\n', '\n').replace('\\"', '"'),
        }

    raise ValueError(f"Could not parse LLM response as JSON. Raw output: {text[:300]}")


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


def _call_groq(api_key: str, model: str, system_prompt: str, user_prompt: str) -> tuple[str, int]:
    from groq import Groq
    client = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt or "You are an expert email marketing copywriter."},
            {"role": "user", "content": user_prompt},
        ],
    )
    tokens = response.usage.total_tokens if response.usage else 0
    return response.choices[0].message.content, tokens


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
    elif provider == "groq":
        text, tokens = _call_groq(api_key, model, system_prompt, user_prompt)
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


def build_generate_prompt(
    product_name: str,
    product_description: str,
    segment_tag: str,
    images: list,
    consulting_url: str = "",
    variation_angle: str = "",
    template: str = "",
) -> str:
    """Build the generation user prompt, picking a random variation angle if none given."""
    if not variation_angle:
        variation_angle = random.choice(_VARIATION_ANGLES)
    image_context = build_image_context(images)
    if consulting_url:
        cta_instruction = (
            f'CTA Button: include a prominent button near the bottom of the email that links to "{consulting_url}". '
            f'Use inline CSS: background-color:#2563eb; color:#ffffff; padding:12px 28px; '
            f'border-radius:6px; text-decoration:none; font-weight:bold; display:inline-block. '
            f'Button label should be action-oriented (e.g. "Book a Free Consultation", "Get a Quote", "Learn More").'
        )
    else:
        cta_instruction = "CTA: end with a compelling call-to-action closing paragraph (no button link required)."
    tmpl = template.strip() or GENERATE_PROMPT_TEMPLATE
    return tmpl.format(
        product_name=product_name,
        product_description=product_description,
        segment_tag=segment_tag,
        variation_angle=variation_angle,
        image_context=image_context,
        cta_instruction=cta_instruction,
    )


def generate_email(
    product_name: str,
    product_description: str,
    segment_tag: str,
    images: list,
    system_prompt: str,
    provider: str,
    model: str,
    api_key: str,
    consulting_url: str = "",
    variation_angle: str = "",
    generate_template: str = "",
) -> tuple[str, str, int, int, str]:
    """
    Generate marketing email. Returns (subject, html, tokens_used, latency_ms, user_prompt).
    Raises on LLM or parse failure.
    """
    user_prompt = build_generate_prompt(
        product_name, product_description, segment_tag, images, consulting_url, variation_angle,
        template=generate_template,
    )
    text, tokens, latency_ms = call_llm(provider, model, api_key, system_prompt, user_prompt)
    data = _extract_json(text)
    return data["subject"], data["html"], tokens, latency_ms, user_prompt


def review_email(
    subject: str,
    html: str,
    system_prompt: str,
    provider: str,
    model: str,
    api_key: str,
    review_template: str = "",
) -> tuple[str, str, int, int]:
    """
    Review and improve email draft. Returns (subject, html, tokens_used, latency_ms).
    Raises on LLM or parse failure.
    """
    tmpl = review_template.strip() or REVIEW_PROMPT_TEMPLATE
    user_prompt = tmpl.format(subject=subject, html=html)
    text, tokens, latency_ms = call_llm(provider, model, api_key, system_prompt, user_prompt)
    data = _extract_json(text)
    return data["subject"], data["html"], tokens, latency_ms
