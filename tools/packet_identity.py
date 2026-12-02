"""Bind a queued human decision to the exact reviewed packet content and version."""

import hashlib
import json

from tools.schemas import ApplicationDraft


def packet_fingerprint(draft: ApplicationDraft) -> str:
    content = draft.model_dump(
        mode="json",
        include={
            "opportunity_id",
            "tailored_resume_bullets",
            "cover_letter",
            "version",
        },
    )
    return hashlib.sha256(
        json.dumps(content, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
