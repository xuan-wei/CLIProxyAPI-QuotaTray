import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication, QLabel
from quotatray.core.models import QuotaItem
from quotatray.demo import _SAMPLE
from quotatray.ui.rows import AccountRow
from quotatray.ui.icons import vector_icon
from quotatray.ui.styles import LIGHT, DARK

@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


def test_antigravity_card_keeps_groups_and_available_labels(qapp):
    item = QuotaItem.from_dict(next(q for q in _SAMPLE if q['provider'] == 'antigravity'))
    card = AccountRow(item)
    labels = [label.text() for label in card.findChildren(QLabel)]
    assert item.plan == 'Ultra Lite'
    assert labels.count('Gemini 模型') == 1
    assert labels.count('Claude 和 GPT 模型') == 1
    assert labels.count('5小时限额') == 2
    assert labels.count('周限额') == 2
    assert labels.count('额度可用') == 2


def test_tray_corners_are_transparent_at_common_scales(qapp):
    for color in ['#243448', '#edf4fc']:
        icon = vector_icon('gauge', color)
        for size in [16, 20, 24, 32, 48]:
            image = icon.pixmap(size, size).toImage()
            assert image.pixelColor(0, 0).alpha() == 0
            assert image.pixelColor(image.width()-1, image.height()-1).alpha() == 0
            assert any(image.pixelColor(x,y).alpha() > 0 for x in range(image.width()) for y in range(image.height()))


def luminance(hex):
    values = [int(hex[i:i+2], 16)/255 for i in (1,3,5)]
    values = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in values]
    return sum(v*w for v,w in zip(values, [.2126,.7152,.0722]))


def contrast(a,b):
    x,y = sorted([luminance(a),luminance(b)])
    return (y+.05)/(x+.05)


def test_text_and_status_contrast_in_both_themes():
    for theme in [LIGHT, DARK]:
        for foreground in ['text','muted','low','warn']:
            assert contrast(theme[foreground], theme['card']) >= 4.5
        for mark in ['ok','warn','low']:
            assert contrast(theme[mark], theme['track']) >= 3
