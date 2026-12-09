"""Adds a strict Content-Security-Policy to the app's own pages (not Django's admin)."""
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resp = self.get_response(request)
        resp["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if resp.get("Content-Type", "").startswith("text/html") and not request.path.startswith("/admin/"):
            resp["Content-Security-Policy"] = CSP
        if request.path.startswith("/api/"):
            resp["Cache-Control"] = "no-store"
        return resp
