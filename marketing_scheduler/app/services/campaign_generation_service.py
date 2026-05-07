from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import (
    Customer, Product, ProductSendLog, SegmentProductMap,
    ReviewSession, ReviewSessionRecipient,
    CronRunLog, LLMCallLog, ist_now, IST,
)
from app.services import llm_service, settings_service, review_service

logger = logging.getLogger(__name__)


def _get_api_key(provider: str, settings: dict) -> str:
    from app import config
    provider = provider.lower()
    if provider == "gemini":
        return config.GEMINI_API_KEY
    if provider == "openai":
        return settings.get("openai_api_key", "")
    if provider == "anthropic":
        return settings.get("anthropic_api_key", "")
    if provider == "groq":
        return settings.get("groq_api_key", "")
    return ""


def _get_all_segments(db: Session) -> list[str]:
    customers = (
        db.query(Customer)
        .filter(Customer.is_active == True, Customer.tags != "")  # noqa: E712
        .all()
    )
    segments: set[str] = set()
    for c in customers:
        for tag in c.tags.split(","):
            tag = tag.strip()
            if tag:
                segments.add(tag)
    return sorted(segments)


def _get_segment_customers(db: Session, segment_tag: str) -> list[Customer]:
    candidates = (
        db.query(Customer)
        .filter(Customer.is_active == True, Customer.tags.contains(segment_tag))  # noqa: E712
        .all()
    )
    return [
        c for c in candidates
        if segment_tag in [t.strip() for t in c.tags.split(",")]
    ]


def _pick_next_product(db: Session, segment_tag: str, cooldown_weeks: int) -> Product | None:
    all_products = (
        db.query(Product).filter(Product.is_active == True).all()  # noqa: E712
    )
    if not all_products:
        return None

    # Restrict to mapped products if any mappings exist for this segment
    mapped_ids = {
        m.product_id for m in db.query(SegmentProductMap)
        .filter(SegmentProductMap.segment_tag == segment_tag)
        .all()
    }
    if mapped_ids:
        all_products = [p for p in all_products if p.id in mapped_ids]
        if not all_products:
            return None

    cutoff = datetime.now(IST) - timedelta(weeks=cooldown_weeks)
    recent_ids = {
        log.product_id
        for log in db.query(ProductSendLog)
        .filter(ProductSendLog.segment_tag == segment_tag, ProductSendLog.sent_at > cutoff)
        .all()
    }

    all_send_times = {
        log.product_id: log.sent_at
        for log in db.query(ProductSendLog)
        .filter(ProductSendLog.segment_tag == segment_tag)
        .all()
    }

    available = [p for p in all_products if p.id not in recent_ids]
    pool = available if available else all_products
    pool.sort(key=lambda p: all_send_times.get(p.id) or datetime.min)
    return pool[0]


def _log_llm_call(
    db: Session,
    cron_run_id: int | None,
    session_id: int | None,
    call_type: str,
    provider: str,
    model: str,
    prompt: str,
    response: str,
    tokens: int,
    latency_ms: int,
    status: str = "success",
    error_detail: str = "",
) -> None:
    log = LLMCallLog(
        cron_run_id=cron_run_id,
        review_session_id=session_id,
        call_type=call_type,
        provider=provider,
        model=model,
        prompt_text=prompt,
        response_text=response,
        tokens_used=tokens,
        latency_ms=latency_ms,
        status=status,
        error_detail=error_detail,
    )
    db.add(log)
    db.commit()


def _delete_pending_session(db: Session, segment_tag: str) -> bool:
    """
    Delete any pending/failed session for this segment.
    Returns True if we should skip (session is actively sending).
    """
    existing = (
        db.query(ReviewSession)
        .filter(ReviewSession.segment_tag == segment_tag)
        .order_by(ReviewSession.created_at.desc())
        .first()
    )
    if not existing:
        return False
    if existing.status in ("dispatching", "approved"):
        # Actively sending or just approved — don't interrupt
        logger.info(f"Segment '{segment_tag}' has an active send in progress — skipping")
        return True
    # Delete the stale session so a fresh one can be generated
    db.delete(existing)
    db.commit()
    return False


def _generate_for_segment(
    db: Session,
    segment_tag: str,
    product: Product,
    settings: dict,
    cron_run_id: int,
    system_prompt: str,
    generate_template: str = "",
    review_template: str = "",
) -> bool:
    """Generate email and create ReviewSession for one segment. Returns True on success."""
    gen_provider = settings.get("llm_generator_provider", "gemini")
    gen_model = settings.get("llm_generator_model", "gemini-2.0-flash")
    rev_provider = settings.get("llm_reviewer_provider", "gemini")
    rev_model = settings.get("llm_reviewer_model", "gemini-1.5-pro")
    gen_api_key = _get_api_key(gen_provider, settings)
    rev_api_key = _get_api_key(rev_provider, settings)

    _system = system_prompt or "You are an expert email marketing copywriter."
    # Build prompt upfront for failure logging; generate_email returns the actual prompt used
    gen_user_prompt_preview = llm_service.build_generate_prompt(
        product_name=product.name,
        product_description=product.description,
        segment_tag=segment_tag,
        images=product.images,
        consulting_url=product.consulting_url or "",
        template=generate_template,
    )
    gen_full_prompt = f"[SYSTEM]\n{_system}\n\n[USER]\n{gen_user_prompt_preview}"
    prompt_snapshot = gen_full_prompt

    # Step 1: Generate
    try:
        subject, html, gen_tokens, gen_latency, actual_user_prompt = llm_service.generate_email(
            product_name=product.name,
            product_description=product.description,
            segment_tag=segment_tag,
            images=product.images,
            system_prompt=system_prompt,
            provider=gen_provider,
            model=gen_model,
            api_key=gen_api_key,
            consulting_url=product.consulting_url or "",
            generate_template=generate_template,
        )
        gen_full_prompt = f"[SYSTEM]\n{_system}\n\n[USER]\n{actual_user_prompt}"
        prompt_snapshot = gen_full_prompt
        _log_llm_call(
            db, cron_run_id, None, "generate",
            gen_provider, gen_model, gen_full_prompt, f"Subject: {subject}\n---\n{html}",
            gen_tokens, gen_latency,
        )
    except Exception as e:
        logger.error(f"LLM generate failed for segment '{segment_tag}': {e}")
        _log_llm_call(
            db, cron_run_id, None, "generate",
            gen_provider, gen_model, gen_full_prompt, "",
            0, 0, status="failed", error_detail=str(e),
        )
        _create_failed_session(db, segment_tag, product, prompt_snapshot)
        return False

    # Step 2: Review
    rev_user_prompt = llm_service.REVIEW_PROMPT_TEMPLATE.format(subject=subject, html=html)
    rev_full_prompt = f"[SYSTEM]\n{_system}\n\n[USER]\n{rev_user_prompt}"
    try:
        subject, html, rev_tokens, rev_latency = llm_service.review_email(
            subject=subject,
            html=html,
            system_prompt=system_prompt,
            provider=rev_provider,
            model=rev_model,
            api_key=rev_api_key,
            review_template=review_template,
        )
        _log_llm_call(
            db, cron_run_id, None, "review",
            rev_provider, rev_model, rev_full_prompt, f"Subject: {subject}\n---\n{html}",
            rev_tokens, rev_latency,
        )
    except Exception as e:
        logger.warning(f"LLM review failed for segment '{segment_tag}' — using draft: {e}")
        _log_llm_call(
            db, cron_run_id, None, "review",
            rev_provider, rev_model, rev_full_prompt, "",
            0, 0, status="failed", error_detail=str(e),
        )

    # Step 3: Create ReviewSession
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(IST) + timedelta(hours=48)

    customers = _get_segment_customers(db, segment_tag)
    session = ReviewSession(
        run_date=datetime.now(IST),
        segment_tag=segment_tag,
        product_id=product.id,
        subject=subject,
        html_content=html,
        prompt_snapshot=prompt_snapshot,
        status="pending_review",
        review_token=token,
        token_expires_at=expires_at,
    )
    db.add(session)
    db.flush()  # get session.id before adding recipients

    for customer in customers:
        db.add(ReviewSessionRecipient(
            session_id=session.id,
            customer_id=customer.id,
        ))

    db.commit()

    # Update LLMCallLog rows with session_id now that we have it
    db.query(LLMCallLog).filter(
        LLMCallLog.cron_run_id == cron_run_id,
        LLMCallLog.review_session_id == None,  # noqa: E711
    ).update({"review_session_id": session.id})
    db.commit()

    logger.info(
        f"Session created for segment='{segment_tag}' product='{product.name}' "
        f"recipients={len(customers)} token={token[:8]}..."
    )
    return True


def _create_failed_session(
    db: Session, segment_tag: str, product: Product, prompt_snapshot: str,
) -> None:
    session = ReviewSession(
        run_date=datetime.now(IST),
        segment_tag=segment_tag,
        product_id=product.id,
        prompt_snapshot=prompt_snapshot,
        status="generation_failed",
    )
    db.add(session)
    db.commit()


def run_generation(db: Session) -> CronRunLog:
    """
    Main entry point for the cron job and manual trigger.
    Generates email content for each segment and creates ReviewSessions.
    """
    settings = settings_service.get_all_settings(db)
    system_prompt = settings.get("llm_system_prompt", "")
    cooldown_weeks = int(settings.get("product_cooldown_weeks", "3") or 3)
    generate_template = settings.get("llm_generate_prompt_template", "")
    review_template = settings.get("llm_review_prompt_template", "")

    segments = _get_all_segments(db)
    cron_log = CronRunLog(
        run_date=datetime.now(IST),
        status="running",
        segments_total=len(segments),
    )
    db.add(cron_log)
    db.commit()

    generated = 0
    failed = 0

    for segment_tag in segments:
        skip = _delete_pending_session(db, segment_tag)
        if skip:
            continue

        product = _pick_next_product(db, segment_tag, cooldown_weeks)
        if not product:
            logger.warning(f"No active products — skipping segment '{segment_tag}'")
            failed += 1
            continue

        success = _generate_for_segment(
            db, segment_tag, product, settings, cron_log.id, system_prompt,
            generate_template=generate_template,
            review_template=review_template,
        )
        if success:
            generated += 1
        else:
            failed += 1

    cron_log.status = "completed" if failed == 0 else ("failed" if generated == 0 else "completed")
    cron_log.segments_generated = generated
    cron_log.segments_failed = failed
    cron_log.completed_at = datetime.now(IST)
    db.commit()

    logger.info(f"Generation run complete: {generated} generated, {failed} failed")

    if generated > 0:
        cron_log.review_token = secrets.token_urlsafe(32)
        cron_log.token_expires_at = datetime.now(IST) + timedelta(hours=48)
        db.commit()
        review_service.notify_owner(db, cron_log)
    elif failed > 0:
        logger.error(f"All {failed} segment(s) failed generation — review notification suppressed")
    else:
        logger.warning("No segments were processed (all skipped or no segments found)")

    return cron_log


def generate_sample(
    db: Session,
    product_id: int,
    segment_tag: str,
) -> dict:
    """Generate a sample email for the prompt config page preview."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise ValueError("Product not found")

    settings = settings_service.get_all_settings(db)
    system_prompt = settings.get("llm_system_prompt", "")
    provider = settings.get("llm_generator_provider", "gemini")
    model = settings.get("llm_generator_model", "gemini-2.0-flash")
    api_key = _get_api_key(provider, settings)

    _system = system_prompt or "You are an expert email marketing copywriter."

    try:
        subject, html, tokens, latency_ms, actual_prompt = llm_service.generate_email(
            product_name=product.name,
            product_description=product.description,
            segment_tag=segment_tag,
            images=product.images,
            system_prompt=system_prompt,
            provider=provider,
            model=model,
            api_key=api_key,
            consulting_url=product.consulting_url or "",
        )
        full_prompt = f"[SYSTEM]\n{_system}\n\n[USER]\n{actual_prompt}"
        _log_llm_call(
            db, None, None, "sample",
            provider, model, full_prompt,
            f"Subject: {subject}\n---\n{html}",
            tokens, latency_ms,
        )
    except Exception as e:
        fallback_prompt = f"[SYSTEM]\n{_system}\n\n[USER]\n(prompt unavailable — generation failed)"
        _log_llm_call(
            db, None, None, "sample",
            provider, model, fallback_prompt, "",
            0, 0, status="failed", error_detail=str(e),
        )
        raise

    return {"subject": subject, "html": html, "tokens_used": tokens, "latency_ms": latency_ms}
