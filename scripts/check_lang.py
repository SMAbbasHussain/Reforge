from reforge_api.workflows.build import _discovery_language

# dict chassis
print(_discovery_language({"language": "python"}, {"framework": "fastify"}))
# verbose chassis description (as persisted by planning)
print(
    _discovery_language(
        {"language": "python"}, {"framework": " Fastify (REST API layer, plugins, schema validation)"}
    )
)
# nested/aliased chassis
print(_discovery_language({"language": "python"}, {"framework": "nextjs-app-router"}))
# unknown framework -> keep stack language
print(_discovery_language({"language": "python"}, {"framework": "flask"}))
# None chassis
print(_discovery_language({"language": "typescript"}, None))
