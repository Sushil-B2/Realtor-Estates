"""The imported 3D website was removed (2026-12-14). No shared site is served.

Each workspace's own site is at /site/<workspace id> (see test_public_site_isolation.py).
Synthetic data only.
"""
from urllib.request import urlopen
from urllib.error import HTTPError
import pathlib
import pytest
from conftest import BASE

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('path', ['/website/', '/website/projects/samruddhi-estate-phase-3', '/website/privacy-policy', '/website/assets/index.js'])
def test_imported_website_is_gone(path):
    with pytest.raises(HTTPError) as error:
        urlopen(BASE + path, timeout=10)
    assert error.value.code == 404


def test_imported_website_bundle_is_not_in_the_repo():
    assert not (ROOT / 'web' / 'website').exists()


def test_crm_pages_no_longer_offer_the_shared_site():
    src = (ROOT / 'web' / 'js' / 'views-growth.js').read_text(encoding='utf-8')
    assert 'imported 3D website' not in src
    assert "'/website/'" not in src and "'nagpur'" not in src
    assert "'/site/' + encodeURIComponent(tid)" in src


def test_crm_root_is_preserved():
    with urlopen(BASE + '/', timeout=10) as res:
        html = res.read().decode()
        assert '/js/core.js' in html
        assert '/js/views-growth.js' in html
