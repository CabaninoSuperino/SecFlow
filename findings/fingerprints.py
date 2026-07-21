import hashlib
import json
import re


def normalize_fingerprint_text(value: object) -> str:
    if value is None:
        return ''
    return re.sub(r'\s+', ' ', str(value).strip()).casefold()


def build_finding_fingerprint(
    *,
    project_id,
    asset_id,
    scanner: str,
    external_id: str,
    title: str,
    protocol: str,
    port: int | None,
    endpoint: str,
) -> str:
    identity = external_id if external_id else title
    components = (
        str(project_id),
        str(asset_id),
        normalize_fingerprint_text(scanner),
        normalize_fingerprint_text(identity),
        normalize_fingerprint_text(protocol),
        '' if port is None else str(port),
        normalize_fingerprint_text(endpoint),
    )
    canonical = json.dumps(components, ensure_ascii=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()
