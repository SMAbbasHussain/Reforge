#!/usr/bin/env node
/**
 * Compiler-native dependency closure for TypeScript/JavaScript (ADR 0006).
 *
 * Usage: node ts_closure.mjs <repository-root> [entry1,entry2,...] [tsconfig]
 *
 * Resolution uses the TypeScript compiler API, so tsconfig `paths`, package.json
 * `exports`, barrel `index.ts` re-exports, ambient `.d.ts` declarations and
 * type-only imports are handled by the same resolver the compiler uses. Output
 * is JSON on stdout; diagnostics go to stderr.
 */
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const root = path.resolve(process.argv[2] || ".");
const entryArg = process.argv[3] || "";
const tsconfigArg = process.argv[4] || "";

function loadTypeScript() {
  const candidates = [
    process.env.TS_ANALYZER_TYPESCRIPT,
    path.join(root, "node_modules", "typescript"),
    path.join(process.cwd(), "node_modules", "typescript"),
    "/usr/local/lib/node_modules/typescript",
  ].filter(Boolean);
  const localRequire = createRequire(path.join(process.cwd(), "__reforge_ts_resolver.cjs"));
  for (const candidate of candidates) {
    try {
      return localRequire(candidate);
    } catch {
      /* try the next location */
    }
  }
  try {
    return localRequire("typescript");
  } catch {
    throw new Error("the typescript package is not installed; install it to use compiler-native analysis");
  }
}

const ts = loadTypeScript();

function readJson(file) {
  const text = fs.readFileSync(file, "utf8");
  return ts.parseConfigFileTextToJson(file, text);
}

function defaultOptions() {
  return {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.NodeNext,
    moduleResolution: ts.ModuleResolutionKind.NodeNext,
    allowJs: true,
    checkJs: false,
    jsx: ts.JsxEmit.ReactJSX,
    skipLibCheck: true,
    baseUrl: root,
  };
}

function loadConfig() {
  const explicit = tsconfigArg ? path.resolve(root, tsconfigArg) : "";
  const candidate = explicit || path.join(root, "tsconfig.json");
  if (fs.existsSync(candidate)) {
    const parsed = readJson(candidate);
    if (parsed.error) {
      throw new Error(`cannot parse ${candidate}`);
    }
    const converted = ts.convertCompilerOptionsFromJson(
      (parsed.config && parsed.config.compilerOptions) || {},
      root,
    );
    if (converted.errors && converted.errors.length) {
      const message = ts.flattenDiagnosticMessageText(converted.errors[0].messageText, " ");
      throw new Error(`invalid tsconfig: ${message}`);
    }
    const options = { ...defaultOptions(), ...converted.options };
    const config = ts.parseJsonConfigFileContent(parsed.config, ts.sys, root, options, candidate);
    return {
      path: path.relative(root, candidate).split(path.sep).join("/"),
      options: config.options,
      fileNames: config.fileNames,
    };
  }
  return { path: null, options: defaultOptions(), fileNames: [] };
}

const config = loadConfig();

function entryPoints() {
  const requested = entryArg
    .split(",")
    .map((value) => value.trim())
    .filter(Boolean);
  if (requested.length) {
    return requested
      .map((value) => path.resolve(root, value))
      .filter((value) => fs.existsSync(value));
  }
  const candidates = ["src/index.ts", "src/index.tsx", "index.ts", "src/main.ts", "src/server.ts"];
  const found = candidates.map((value) => path.join(root, value)).filter((value) => fs.existsSync(value));
  if (found.length) {
    return found;
  }
  try {
    const manifest = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
    const entry = manifest.source || manifest.main || manifest.types;
    if (entry) {
      const resolved = path.resolve(root, entry);
      if (fs.existsSync(resolved)) {
        return [resolved];
      }
    }
  } catch {
    /* no package manifest */
  }
  return [];
}

const entries = entryPoints();
if (!entries.length) {
  console.log(JSON.stringify({ engine: "typescript", version: ts.version, files: [], externalPackages: [], declarations: [], unresolved: [] }));
  process.exit(0);
}

const rootNames = config.fileNames.length ? config.fileNames : entries;
const program = ts.createProgram({ rootNames, options: config.options });
const compilerOptions = program.getCompilerOptions();
const checker = program.getTypeChecker();

function insideRoot(file) {
  const relative = path.relative(root, file);
  return relative && !relative.startsWith("..") && !path.isAbsolute(relative);
}

function isDeclaration(file) {
  return /\.d\.[cm]?ts$/.test(file);
}

function isSource(file) {
  return /\.(ts|tsx|js|jsx|mts|cts|mjs|cjs)$/.test(file) && !isDeclaration(file);
}

function packageName(specifier) {
  if (!specifier || specifier.startsWith(".") || specifier.startsWith("/") || specifier.startsWith("node:")) {
    return null;
  }
  const parts = specifier.split("/");
  return specifier.startsWith("@") ? parts.slice(0, 2).join("/") : parts[0];
}

function specifiersOf(sourceFile) {
  const found = [];
  const push = (specifier, typeOnly) => {
    if (specifier && typeof specifier === "string") {
      found.push({ specifier, typeOnly: Boolean(typeOnly) });
    }
  };
  const visit = (node) => {
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
      const specifier = node.moduleSpecifier;
      if (specifier && ts.isStringLiteral(specifier)) {
        push(specifier.text, node.isTypeOnly || Boolean(node.importClause && node.importClause.isTypeOnly));
      }
    } else if (ts.isImportEqualsDeclaration(node) && ts.isExternalModuleReference(node.moduleReference)) {
      const expression = node.moduleReference.expression;
      if (expression && ts.isStringLiteral(expression)) {
        push(expression.text, node.isTypeOnly);
      }
    } else if (ts.isCallExpression(node)) {
      const isRequire = node.expression && node.expression.getText && node.expression.getText() === "require";
      const isDynamicImport = node.expression && node.expression.kind === ts.SyntaxKind.ImportKeyword;
      if ((isRequire || isDynamicImport) && node.arguments.length) {
        const argument = node.arguments[0];
        if (ts.isStringLiteral(argument)) {
          push(argument.text, false);
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sourceFile);
  return found;
}

const files = new Set();
const declarations = new Set();
const externals = new Set();
const unresolved = new Set();
const typeOnlyFiles = new Set();
const queue = [];
const seen = new Set();

for (const entry of entries) {
  queue.push(entry);
}

while (queue.length) {
  const current = queue.shift();
  if (!current || seen.has(current)) {
    continue;
  }
  seen.add(current);
  if (!insideRoot(current) || !isSource(current)) {
    if (insideRoot(current) && isDeclaration(current)) {
      declarations.add(path.relative(root, current).split(path.sep).join("/"));
    }
    continue;
  }
  const sourceFile = program.getSourceFile(current);
  if (!sourceFile) {
    // The compiler did not include this file in the program (for example an
    // extensionless dynamic import); fall back to a syntactic scan.
    const text = fs.readFileSync(current, "utf8");
    const synthetic = ts.createSourceFile(current, text, ts.ScriptTarget.Latest, true);
    if (synthetic) {
      files.add(path.relative(root, current).split(path.sep).join("/"));
      for (const item of specifiersOf(synthetic)) {
        resolveAndQueue(item, current);
      }
    }
    continue;
  }
  files.add(path.relative(root, current).split(path.sep).join("/"));
  if (sourceFile.isDeclarationFile) {
    declarations.add(path.relative(root, current).split(path.sep).join("/"));
    continue;
  }
  for (const item of specifiersOf(sourceFile)) {
    resolveAndQueue(item, current);
  }
}

function resolveAndQueue(item, containingFile) {
  const resolved = ts.resolveModuleName(item.specifier, containingFile, compilerOptions, ts.sys).resolvedModule;
  if (resolved && resolved.resolvedFileName && insideRoot(resolved.resolvedFileName)) {
    if (isDeclaration(resolved.resolvedFileName)) {
      declarations.add(path.relative(root, resolved.resolvedFileName).split(path.sep).join("/"));
      return;
    }
    if (!seen.has(resolved.resolvedFileName)) {
      queue.push(resolved.resolvedFileName);
    }
    if (item.typeOnly) {
      typeOnlyFiles.add(path.relative(root, resolved.resolvedFileName).split(path.sep).join("/"));
    }
    return;
  }
  const packageValue = packageName(item.specifier);
  if (packageValue) {
    externals.add(packageValue);
    return;
  }
  if (item.specifier.startsWith(".")) {
    unresolved.add(item.specifier);
  }
}

// Touch the checker so type-only vs value imports are resolved by the compiler.
for (const file of files) {
  const sourceFile = program.getSourceFile(path.join(root, file));
  if (sourceFile) {
    checker.getSymbolsInScope(sourceFile, ts.SymbolFlags.ModuleMember);
  }
}

console.log(
  JSON.stringify({
    engine: "typescript",
    version: ts.version,
    root,
    tsconfig: config.path,
    entryPoints: entries.map((entry) => path.relative(root, entry).split(path.sep).join("/")),
    files: [...files].sort(),
    externalPackages: [...externals].sort(),
    declarations: [...declarations].sort(),
    typeOnlyImports: [...typeOnlyFiles].sort(),
    unresolved: [...unresolved].sort(),
  }),
);
