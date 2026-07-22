import json
import re
from pathlib import Path

from assets.models import Asset
from findings.models import Finding
from scans.report_format import parse_finding, parse_report

ROOT = Path(__file__).resolve().parents[1]


def test_demo_scan_example_passes_current_parser():
    report_path = ROOT / 'examples' / 'secflow-demo-scan.json'
    raw_report = json.loads(report_path.read_text(encoding='utf-8'))

    report = parse_report(raw_report)
    findings = [parse_finding(item) for item in report.findings]

    assert report.asset['asset_type'] == Asset.AssetType.IP_ADDRESS
    assert report.asset['identifier'] == '192.0.2.10'
    assert 3 <= len(findings) <= 5
    assert {item['severity'] for item in findings} == set(Finding.Severity.values)
    for item in findings:
        assert item['external_id']
        assert item['protocol']
        assert item['description']
        assert item['recommendation']
        assert item['evidence']


def test_readme_relative_links_exist():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    link_targets = re.findall(r'(?<!!)\[[^]]+\]\(([^)]+)\)', readme)

    relative_targets = [
        target.split('#', 1)[0]
        for target in link_targets
        if not re.match(r'^[a-z][a-z0-9+.-]*:', target, flags=re.IGNORECASE)
        and not target.startswith('#')
    ]
    assert relative_targets
    assert all((ROOT / target).exists() for target in relative_targets)


def test_required_portfolio_documents_exist():
    required_paths = (
        ROOT / 'SECURITY.md',
        ROOT / 'docs' / 'ARCHITECTURE.md',
        ROOT / 'docs' / 'DEMO.md',
        ROOT / 'docs' / 'DEPLOYMENT.md',
        ROOT / 'docs' / 'PORTFOLIO.md',
        ROOT / 'docs' / 'RELEASE_CHECKLIST.md',
    )

    assert all(path.is_file() for path in required_paths)


def test_demo_scripts_do_not_contain_hardcoded_credentials():
    scripts = (
        ROOT / 'scripts' / 'demo.ps1',
        ROOT / 'scripts' / 'demo.sh',
    )
    credential_assignment = re.compile(
        r'(?i)(?:access[_-]?token|refresh[_-]?token|password)\s*[:=]\s*'
        r'["\'][^"\'\$<{\[]+'
    )

    for script in scripts:
        content = script.read_text(encoding='utf-8')
        assert 'DEMO_PASSWORD' in content
        assert 'SecFlow-Demo-2026!' not in content
        assert not re.search(r'eyJ[A-Za-z0-9_-]{20,}', content)
        assert credential_assignment.search(content) is None


def test_gitignore_covers_sensitive_and_local_artifacts():
    gitignore = (ROOT / '.gitignore').read_text(encoding='utf-8')
    expected_patterns = (
        '.env',
        '.env.production',
        '.venv/',
        '__pycache__/',
        '*.sqlite3',
        'media/',
        '.coverage',
        'coverage.xml',
        'htmlcov/',
        '.idea/',
    )

    assert all(pattern in gitignore for pattern in expected_patterns)


def test_mermaid_blocks_are_closed_and_docs_are_portable():
    markdown_files = (ROOT / 'README.md', *sorted((ROOT / 'docs').glob('*.md')))

    for path in markdown_files:
        content = path.read_text(encoding='utf-8')
        assert content.count('```mermaid') <= content.count('```') // 2
        assert not re.search(r'C:\\Users\\', content, flags=re.IGNORECASE)
        assert 'github.com/example' not in content.lower()
