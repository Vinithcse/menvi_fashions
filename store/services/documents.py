import base64
from io import BytesIO

import qrcode
from django.conf import settings
from django.template.loader import render_to_string


def render_pdf(template_name, context, *, request=None):
    """Render one or more print pages with WeasyPrint; never silently switch engines."""
    try:
        from weasyprint import HTML
    except ImportError as exc:
        raise RuntimeError(
            'PDF output requires WeasyPrint. Install the declared dependency and its Windows Pango runtime.'
        ) from exc
    html = render_to_string(template_name, context, request=request)
    base_url = request.build_absolute_uri('/') if request else str(settings.BASE_DIR)
    return HTML(string=html, base_url=base_url).write_pdf()


def tracking_qr_data_uri(url):
    if not url:
        return ''
    image = qrcode.make(url)
    buffer = BytesIO()
    image.save(buffer, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def code128_svg_data_uri(value):
    """Create a local Code128 barcode SVG; no barcode web service is called."""
    value = str(value or '').strip()
    if not value:
        return ''
    try:
        import barcode
        from barcode.writer import SVGWriter
        svg = barcode.get('code128', value, writer=SVGWriter()).render({
            'module_width': 0.25,
            'module_height': 14,
            'quiet_zone': 2,
            'write_text': False,
        })
    except Exception as exc:
        raise RuntimeError(
            'Shipping-label barcodes require the declared python-barcode package.'
        ) from exc
    encoded = base64.b64encode(svg).decode('ascii')
    return f'data:image/svg+xml;base64,{encoded}'


def safe_filename_part(value):
    return ''.join(ch for ch in str(value) if ch.isalnum() or ch in '-_')[:80] or 'document'
