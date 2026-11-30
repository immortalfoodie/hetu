"""Every user-facing English string must have a Marathi translation."""
import tools_extract_i18n as ex
from app.i18n import MR


def test_all_ui_strings_have_marathi():
    missing = [k for k in ex.extract() if k not in MR]
    assert not missing, f"{len(missing)} strings missing Marathi, e.g. {missing[:5]}"


def test_marathi_is_devanagari_not_copied_english():
    copied = [k for k, v in MR.items() if v == k and any(c.isalpha() and c.isascii() for c in k) and len(k) > 12]
    assert not copied, copied[:5]
