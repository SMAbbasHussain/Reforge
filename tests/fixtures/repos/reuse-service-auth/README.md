# reuse-service-auth

Deployable authentication and session service.

Build and run the service independently with Docker, then integrate it through
its HTTP contract:

```bash
docker build -t reuse-service-auth .
docker run -p 8080:8080 reuse-service-auth
```

The service listens on port 8080 and exposes a health endpoint.
