from _harujido_paths import hermes_path, repo_path
from pathlib import Path

DOCS = Path(repo_path('docs'))


def _read(name):
    return (DOCS / name).read_text(encoding='utf-8')


def test_phase30_product_spec_reflects_removed_bot_and_deep_boundary():
    text = _read('HARUJIDO_PRODUCT_SPEC.md')
    assert '제거했다' in text
    assert 'platforms/telegram.py' in text and 'store.py' in text
    assert 'ziwei_deep.py' in text
    assert 'HARUJIDO_DEEP_ANALYSIS' in text
    assert 'LINE' in text and 'deferred' in text
    assert 'Multi-turn registration unsupported' in text or 'multi-turn 등록은 지원하지 않습니다' in text
    assert 'explicit user approval' in text


def test_phase30_commands_and_live_smoke_docs_exist():
    commands = _read('HARUJIDO_COMMANDS_AND_FLAGS.md')
    smoke = _read('HARUJIDO_LIVE_SMOKE_CHECKLIST.md')
    assert '아카이브' in commands and 'HARUJIDO_DEEP_ANALYSIS' in commands
    assert 'config.yaml' in commands and 'No config.yaml auto modification' in commands
    assert '아카이브' in smoke
    assert '/delete_profile' in smoke and 'explicit user approval' in smoke
    assert 'LINE remains deferred' in smoke or 'LINE' in smoke
