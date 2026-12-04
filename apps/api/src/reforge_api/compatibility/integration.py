"""Integration: ordering, adapters and the assembled application skeleton (docs 12.5, 12.6).

The generated application is deliberately dependency free so it can be type
checked and tested offline inside the sandbox. Original dependencies are
recorded in provenance rather than reinstalled.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from reforge_blueprint_schema import Blueprint, topological_order

from reforge_api.security.policies import assert_operation_allowed

USER_ADAPTER_JS = """/** Map any user-shaped object onto the canonical ReforgeUser. */
export function toCanonicalUser(raw) {
  if (raw === null || raw === undefined) {
    return null;
  }
  const id = raw.id ?? raw.userId ?? raw.uid ?? raw.user_id;
  if (typeof id !== "string" || id.length === 0) {
    throw new TypeError("user object has no usable identifier");
  }
  return {
    id,
    email: typeof raw.email === "string" ? raw.email : undefined,
    displayName:
      raw.displayName ?? raw.display_name ?? raw.name ?? raw.email ?? "Unknown",
    createdAt: raw.createdAt ?? raw.created_at ?? new Date(0).toISOString(),
  };
}

/** Map any message-shaped object onto the canonical ReforgeMessage. */
export function toCanonicalMessage(raw) {
  if (raw === null || raw === undefined) {
    return null;
  }
  const sender = raw.senderId ?? raw.senderUserId ?? raw.uid ?? raw.user_id;
  const conversation = raw.conversationId ?? raw.chatId ?? raw.roomId;
  if (typeof sender !== "string" || typeof conversation !== "string") {
    throw new TypeError("message is missing sender or conversation identity");
  }
  return {
    id: String(raw.id ?? raw.messageId ?? raw.message_id ?? ""),
    conversationId: conversation,
    senderId: sender,
    content: String(raw.content ?? raw.body ?? raw.text ?? ""),
    createdAt: raw.createdAt ?? raw.created_at ?? new Date(0).toISOString(),
  };
}
"""

ADAPTER_TS = """// Typed facade over the canonical adapters (docs 12.2).
import type { ReforgeMessage, ReforgeUser } from '../contracts/models.js';

export type RawRecord = Record<string, unknown>;

function text(value: unknown): string | undefined {
  return typeof value === 'string' && value.length > 0 ? value : undefined;
}

export function toCanonicalUser(raw: RawRecord | null | undefined): ReforgeUser | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  const id = text(raw.id) ?? text(raw.userId) ?? text(raw.uid) ?? text(raw.user_id);
  if (!id) {
    throw new TypeError('user object has no usable identifier');
  }
  return {
    id,
    email: text(raw.email),
    displayName:
      text(raw.displayName) ??
      text(raw.display_name) ??
      text(raw.name) ??
      text(raw.email) ??
      'Unknown',
    createdAt: text(raw.createdAt) ?? text(raw.created_at) ?? new Date(0).toISOString(),
  };
}

export function toCanonicalMessage(raw: RawRecord | null | undefined): ReforgeMessage | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  const sender = text(raw.senderId) ?? text(raw.senderUserId) ?? text(raw.uid) ?? text(raw.user_id);
  const conversation = text(raw.conversationId) ?? text(raw.chatId) ?? text(raw.roomId);
  if (!sender || !conversation) {
    throw new TypeError('message is missing sender or conversation identity');
  }
  return {
    id: text(raw.id) ?? text(raw.messageId) ?? text(raw.message_id) ?? '',
    conversationId: conversation,
    senderId: sender,
    content: String(raw.content ?? raw.body ?? raw.text ?? ''),
    createdAt: text(raw.createdAt) ?? text(raw.created_at) ?? new Date(0).toISOString(),
  };
}
"""

CONTRACT_TEST_MJS = """import test from 'node:test';
import assert from 'node:assert/strict';
import { toCanonicalMessage, toCanonicalUser } from '../src/adapters/adapters.mjs';

test('adapters accept every identifier spelling used by candidate modules', () => {
  const fromCamel = toCanonicalUser({ userId: 'u-1', displayName: 'Ada', email: 'ada@example.com' });
  const fromUid = toCanonicalUser({ uid: 'u-1', name: 'Ada' });
  const fromId = toCanonicalUser({ id: 'u-1', displayName: 'Ada' });
  assert.equal(fromCamel.id, 'u-1');
  assert.equal(fromUid.id, 'u-1');
  assert.equal(fromId.id, 'u-1');
  assert.equal(fromUid.displayName, 'Ada');
});

test('adapters reject objects without identity', () => {
  assert.throws(() => toCanonicalUser({ displayName: 'missing id' }), TypeError);
});

test('canonical messages normalise conversation and sender fields', () => {
  const first = toCanonicalMessage({ messageId: 'm-1', chatId: 'c-1', senderUserId: 'u-9', body: 'hi' });
  const second = toCanonicalMessage({ id: 'm-2', conversationId: 'c-1', senderId: 'u-9', text: 'yo' });
  assert.deepEqual(
    { conversationId: first.conversationId, senderId: first.senderId, content: first.content },
    { conversationId: 'c-1', senderId: 'u-9', content: 'hi' },
  );
  assert.equal(second.content, 'yo');
});
"""

SMOKE_TEST_MJS = """import test from 'node:test';
import assert from 'node:assert/strict';
import { describeApplication, modules } from '../dist/index.js';

test('application assembles every integrated module', () => {
  assert.ok(modules.length > 0);
  assert.match(describeApplication(), /modules/);
});
"""


def integration_order(blueprint: Blueprint) -> list[str]:
    return topological_order(blueprint)


def generate_adapters(blueprint: Blueprint) -> str:
    header = (
        f"// Generated for project '{blueprint.project.name}' "
        f"({len(blueprint.modules)} modules).\n"
    )
    return header + USER_ADAPTER_JS


def write_adapters(root: Path, blueprint: Blueprint) -> list[str]:
    assert_operation_allowed("write_source")
    adapters_dir = root / "src" / "adapters"
    adapters_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []

    js_path = adapters_dir / "adapters.mjs"
    js_path.write_text(generate_adapters(blueprint), encoding="utf-8")
    written.append(js_path.relative_to(root).as_posix())

    ts_path = adapters_dir / "adapters.ts"
    ts_path.write_text(ADAPTER_TS, encoding="utf-8")
    written.append(ts_path.relative_to(root).as_posix())

    tests_dir = root / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    test_path = tests_dir / "contract.test.mjs"
    test_path.write_text(CONTRACT_TEST_MJS, encoding="utf-8")
    written.append(test_path.relative_to(root).as_posix())
    return written


def write_app_scaffold(
    root: Path,
    blueprint: Blueprint,
    *,
    modules: list[str],
    dependencies: dict[str, str] | None = None,
    conflicts: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Write package.json, tsconfig, entry point and a smoke test."""
    assert_operation_allowed("write_source")
    written: list[str] = []

    package_json = {
        "name": blueprint.project.name.lower().replace(" ", "-") or "reforged-application",
        "private": True,
        "version": "0.1.0",
        "type": "module",
        "scripts": {
            "build": "tsc -p tsconfig.json",
            "typecheck": "tsc -p tsconfig.json --noEmit",
            # Node 22 does not scan a bare directory argument; the shell expands the glob.
            "test": "node --test tests/*.test.mjs",
            "start": "node dist/index.js",
            "serve": "node server.mjs",
        },
    }
    if dependencies:
        package_json["dependencies"] = dict(sorted(dependencies.items()))
    (root / "package.json").write_text(json.dumps(package_json, indent=2) + "\n", encoding="utf-8")
    written.append("package.json")

    tsconfig = {
        "compilerOptions": {
            "target": "ES2022",
            "module": "NodeNext",
            "moduleResolution": "NodeNext",
            "strict": True,
            "declaration": False,
            "outDir": "dist",
            "rootDir": "src",
            "skipLibCheck": True,
            "forceConsistentCasingInFileNames": True,
        },
        "include": ["src/**/*.ts"],
    }
    (root / "tsconfig.json").write_text(json.dumps(tsconfig, indent=2) + "\n", encoding="utf-8")
    written.append("tsconfig.json")

    index_lines = [
        f"// Assembled by Reforge for '{blueprint.project.name}'.",
        "import * as models from './contracts/models.js';",
        "import * as contracts from './contracts/index.js';",
        "import { toCanonicalMessage, toCanonicalUser } from './adapters/adapters.js';",
    ]

    # Composed module glue (thin adapters over upstream repos/packages) becomes a
    # real dependency of the entry point: importing it here means typecheck,
    # build and the smoke test all exercise the upstream integration instead of
    # silently ignoring it.
    modules_dir = root / "src" / "modules"
    registry_entries: list[str] = []
    if modules_dir.is_dir():
        for module_id in modules:
            index_file = modules_dir / module_id / "index.ts"
            if not index_file.is_file():
                continue
            alias = "moduleId_" + re.sub(r"[^A-Za-z0-9_]", "_", module_id)
            index_lines.append(
                f"import {{ moduleId as {alias} }} from './modules/{module_id}/index.js';"
            )
            registry_entries.append(f"  {json.dumps(module_id)}: {alias},")

    index_lines.extend(
        [
            "",
            f"export const modules = {json.dumps(modules)} as const;",
        ]
    )
    if registry_entries:
        index_lines.extend(
            [
                "export const moduleRegistry: Record<string, string> = {",
                *registry_entries,
                "};",
                "",
                "export function integratedModuleIds(): string[] {",
                "  return Object.keys(moduleRegistry);",
                "}",
            ]
        )
    else:
        index_lines.append("export const moduleRegistry: Record<string, string> = {};")
    index_lines.extend(
        [
            "export { models, contracts, toCanonicalUser, toCanonicalMessage };",
            "",
            "export function describeApplication(): string {",
            f"  return `{blueprint.project.name}: ${{modules.length}} modules`;",
            "}",
        ]
    )
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "index.ts").write_text("\n".join(index_lines) + "\n", encoding="utf-8")
    written.append("src/index.ts")

    tests_dir = root / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "app.test.mjs").write_text(SMOKE_TEST_MJS, encoding="utf-8")
    written.append("tests/app.test.mjs")

    provenance_dir = root / "provenance"
    provenance_dir.mkdir(parents=True, exist_ok=True)
    (provenance_dir / "dependencies.json").write_text(
        json.dumps(
            {
                "declared": dependencies or {},
                "conflicts": conflicts or [],
                "note": (
                    "Declared dependencies are installed by the sandbox dependency-fetch "
                    "phase (--ignore-scripts) when the project builds, so upstream packages "
                    "are real dependencies rather than reimplemented code."
                    if dependencies
                    else "This assembled project declares no runtime dependencies."
                ),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    written.append("provenance/dependencies.json")

    from reforge_api.execution.preview import render_preview_html

    public_dir = root / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    (public_dir / "index.html").write_text(
        render_preview_html(
            project_name=blueprint.project.name,
            description=blueprint.project.description,
            blueprint_doc=blueprint.model_dump(mode="json"),
        ),
        encoding="utf-8",
    )
    written.append("public/index.html")
    return written
