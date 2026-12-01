# reuse-api-auth

Hosted authentication and session API for login and identity.

Use the hosted API at https://api.reuse-auth.example/v1 with an API key:

```bash
curl https://api.reuse-auth.example/v1/sessions \
  -H "authorization: Bearer $AUTH_TOKEN"
```

The OpenAPI contract is published in `openapi.yaml`. Do not copy the service;
consume the documented API.
