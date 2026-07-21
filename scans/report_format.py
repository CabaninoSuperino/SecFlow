from dataclasses import dataclass

from assets.models import Asset
from findings.models import Finding

from .exceptions import FindingEntryError, ScanFormatError

MAX_SCANNER_LENGTH = 128
MAX_ASSET_NAME_LENGTH = 255
MAX_IDENTIFIER_LENGTH = 2048
MAX_TITLE_LENGTH = 500
MAX_EXTERNAL_ID_LENGTH = 255
MAX_PROTOCOL_LENGTH = 32
MAX_ENDPOINT_LENGTH = 2048
MAX_TEXT_LENGTH = 10_000


@dataclass(frozen=True)
class ParsedReport:
    scanner: str
    asset: dict
    findings: list[object]


def _string(
    data: dict,
    field: str,
    *,
    maximum: int,
    required: bool = False,
    error_class=ScanFormatError,
) -> str:
    value = data.get(field, '')
    if not isinstance(value, str):
        raise error_class(f'{field} must be a string.')
    value = value.strip()
    if required and not value:
        raise error_class(f'{field} is required.')
    if len(value) > maximum:
        raise error_class(f'{field} exceeds the maximum length of {maximum}.')
    return value


def parse_report(data: object) -> ParsedReport:
    if not isinstance(data, dict):
        raise ScanFormatError('The report root must be a JSON object.')

    scanner = _string(
        data,
        'scanner',
        maximum=MAX_SCANNER_LENGTH,
        required=True,
    )
    asset = data.get('asset')
    if not isinstance(asset, dict):
        raise ScanFormatError('asset must be a JSON object.')

    asset_type = _string(
        asset,
        'asset_type',
        maximum=32,
        required=True,
    )
    if asset_type not in Asset.AssetType.values:
        raise ScanFormatError('Unsupported asset_type.')

    criticality = _string(
        asset,
        'criticality',
        maximum=16,
        required=True,
    )
    if criticality not in Asset.Criticality.values:
        raise ScanFormatError('Unsupported asset criticality.')

    internet_exposed = asset.get('internet_exposed', False)
    if not isinstance(internet_exposed, bool):
        raise ScanFormatError('internet_exposed must be a boolean.')

    parsed_asset = {
        'name': _string(
            asset,
            'name',
            maximum=MAX_ASSET_NAME_LENGTH,
            required=True,
        ),
        'asset_type': asset_type,
        'identifier': _string(
            asset,
            'identifier',
            maximum=MAX_IDENTIFIER_LENGTH,
            required=True,
        ),
        'criticality': criticality,
        'internet_exposed': internet_exposed,
        'description': _string(
            asset,
            'description',
            maximum=MAX_TEXT_LENGTH,
        ),
    }

    findings = data.get('findings')
    if not isinstance(findings, list) or not findings:
        raise ScanFormatError('findings must be a non-empty list.')
    return ParsedReport(scanner=scanner, asset=parsed_asset, findings=findings)


def parse_finding(data: object) -> dict:
    if not isinstance(data, dict):
        raise FindingEntryError('A finding entry must be a JSON object.')

    severity = _string(
        data,
        'severity',
        maximum=16,
        required=True,
        error_class=FindingEntryError,
    )
    if severity not in Finding.Severity.values:
        raise FindingEntryError('Unsupported finding severity.')

    port = data.get('port')
    if port is not None:
        if isinstance(port, bool) or not isinstance(port, int):
            raise FindingEntryError('port must be an integer or null.')
        if not 1 <= port <= 65535:
            raise FindingEntryError('port must be between 1 and 65535.')

    return {
        'external_id': _string(
            data,
            'external_id',
            maximum=MAX_EXTERNAL_ID_LENGTH,
            error_class=FindingEntryError,
        ),
        'title': _string(
            data,
            'title',
            maximum=MAX_TITLE_LENGTH,
            required=True,
            error_class=FindingEntryError,
        ),
        'severity': severity,
        'protocol': _string(
            data,
            'protocol',
            maximum=MAX_PROTOCOL_LENGTH,
            error_class=FindingEntryError,
        ).lower(),
        'port': port,
        'endpoint': _string(
            data,
            'endpoint',
            maximum=MAX_ENDPOINT_LENGTH,
            error_class=FindingEntryError,
        ),
        'description': _string(
            data,
            'description',
            maximum=MAX_TEXT_LENGTH,
            error_class=FindingEntryError,
        ),
        'recommendation': _string(
            data,
            'recommendation',
            maximum=MAX_TEXT_LENGTH,
            error_class=FindingEntryError,
        ),
        'evidence': _string(
            data,
            'evidence',
            maximum=MAX_TEXT_LENGTH,
            error_class=FindingEntryError,
        ),
    }
