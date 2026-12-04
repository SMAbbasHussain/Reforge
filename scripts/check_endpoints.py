from reforge_api.compatibility.app_generator import extract_api_endpoints

src = """
const url = new URL(req.url, base);
if (url.pathname === '/api/documents') {}
if (url.pathname.startsWith('/api/search?q=')) {}
if (url.pathname === '/api/health') {}
sendJson(res, 200, { path: "/api/digests" });
const x = '/api/auth/login';
"""
print(extract_api_endpoints(src))
