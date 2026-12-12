"""Content-Security-Policy fuer alle HTML-Antworten.

Skripte duerfen nur von der eigenen Seite kommen (kein Inline-JavaScript, keine CDNs).
Inline-Styles bleiben erlaubt: Templates und der Django-Admin nutzen style-Attribute.
data:-Bilder braucht das Tailwind-Forms-Plugin (Pfeile in Selects, Haken in Checkboxen).
"""

CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Nur HTML: PDFs sollen im Browser-Viewer unveraendert angezeigt werden
        if response.get("Content-Type", "").startswith("text/html"):
            response.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        return response
