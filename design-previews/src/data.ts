import {
  Blocks,
  CircleUserRound,
  FolderKanban,
  GitBranch,
  Hammer,
  LogIn,
  Monitor,
  Search,
  Sparkles,
  SquareTerminal,
  UserPlus,
} from "lucide-react";

export type Theme = "coven" | "ion" | "atelier";
export type Screen =
  | "projects"
  | "idea"
  | "blueprint"
  | "discovery"
  | "build"
  | "explorer"
  | "preview"
  | "login"
  | "register";
export const themes = {
  coven: {
    name: "Midnight Coven",
    descriptor: "A little magic. A lot of possibility.",
    title: "Something brilliant is brewing.",
    accent: "#ffaf76",
    description:
      "An atmospheric Halloween studio. Warm ember, midnight plum, elegant serif type, and a quietly orbiting moon.",
  },
  ion: {
    name: "Ion",
    descriptor: "From spark to something real.",
    title: "Big ideas. Meet forward motion.",
    accent: "#c5f477",
    description:
      "A kinetic modern workspace. Electric lime, graphite, bold geometric type, and a living composition graph.",
  },
  atelier: {
    name: "Atelier",
    descriptor: "Good ideas deserve to be made.",
    title: "Make room for your next good idea.",
    accent: "#284cdb",
    description:
      "A bright editorial studio. Cobalt blue, warm paper, expressive serif type, and a precise, open layout.",
  },
} satisfies Record<
  Theme,
  {
    name: string;
    descriptor: string;
    title: string;
    accent: string;
    description: string;
  }
>;

export const screens: { id: Screen; label: string; icon: typeof Blocks }[] = [
  { id: "projects", label: "Projects", icon: FolderKanban },
  { id: "idea", label: "New idea", icon: Sparkles },
  { id: "blueprint", label: "Blueprint", icon: GitBranch },
  { id: "discovery", label: "Discovery", icon: Search },
  { id: "build", label: "Build", icon: Hammer },
  { id: "explorer", label: "Source & export", icon: SquareTerminal },
  { id: "preview", label: "App preview", icon: Monitor },
  { id: "login", label: "Sign in", icon: LogIn },
  { id: "register", label: "Register", icon: UserPlus },
];

export const modules = [
  {
    name: "Authentication",
    description: "Secure sign-in, sessions, and user identity.",
    icon: CircleUserRound,
    strategy: "Extract source",
    files: 4,
    symbol: "AuthService",
  },
  {
    name: "Messaging",
    description: "Direct conversations, channels, and history.",
    icon: Blocks,
    strategy: "Extract source",
    files: 6,
    symbol: "MessageService",
  },
  {
    name: "File sharing",
    description: "Uploads, attachments, and storage.",
    icon: FolderKanban,
    strategy: "Use package",
    files: 3,
    symbol: "FileService",
  },
  {
    name: "Application UI",
    description: "Responsive screens and navigation.",
    icon: Monitor,
    strategy: "Adapt pattern",
    files: 8,
    symbol: "ApplicationShell",
  },
];

export const buildStages = [
  "Validate blueprint",
  "Discover candidates",
  "Acquire repositories",
  "Analyze source",
  "Select candidates",
  "Plan extraction",
  "Extract source",
  "Generate contracts",
  "Adapt interfaces",
  "Resolve dependencies",
  "Integrate modules",
  "Validate compilation",
  "Run integration tests",
  "Check security",
  "Validate application",
  "Package artifacts",
];

export const repositories = [
  {
    name: "session-kit",
    owner: "sample-labs",
    module: "Authentication",
    fit: 96,
    license: "MIT",
    stars: "2.4k",
    language: "TypeScript",
    description: "Typed sessions and a small, focused identity layer.",
    compatible: true,
  },
  {
    name: "thread-core",
    owner: "sample-collective",
    module: "Messaging",
    fit: 94,
    license: "Apache-2.0",
    stars: "1.8k",
    language: "TypeScript",
    description: "Conversations, messages, and history with typed contracts.",
    compatible: true,
  },
  {
    name: "object-store",
    owner: "sample-labs",
    module: "File sharing",
    fit: 91,
    license: "MIT",
    stars: "980",
    language: "TypeScript",
    description: "A storage adapter with predictable upload interfaces.",
    compatible: true,
  },
  {
    name: "session-extended",
    owner: "sample-tools",
    module: "Authentication",
    fit: 82,
    license: "MPL-2.0",
    stars: "3.1k",
    language: "TypeScript",
    description: "A larger identity toolkit. License review required.",
    compatible: false,
  },
];

export const sourceFiles: Record<string, string> = {
  "src/app.ts": `// Illustrative source — design prototype\nimport { AuthService } from './modules/auth';\nimport { MessageService } from './modules/messages';\n\nexport function createApplication() {\n  const auth = new AuthService();\n  const messages = new MessageService(auth);\n\n  return { auth, messages };\n}\n`,
  "src/modules/auth.ts": `// Reused module · sample-labs/session-kit\nexport interface User {\n  id: string;\n  displayName: string;\n}\n\nexport class AuthService {\n  currentUser(): User | null {\n    return null;\n  }\n}\n`,
  "src/modules/messages.ts": `// Reused module · sample-collective/thread-core\nexport interface Message {\n  id: string;\n  senderId: string;\n  content: string;\n  createdAt: Date;\n}\n\nexport interface MessageRepository {\n  list(conversationId: string): Promise<Message[]>;\n}\n`,
  "src/contracts/user.ts": `// Shared contract generated from the blueprint\nexport interface CanonicalUser {\n  id: string;\n  email: string;\n  displayName: string;\n}\n`,
  "tests/integration.test.ts": `// Illustrative test — not an executed test result\nimport { describe, it, expect } from 'vitest';\nimport { createApplication } from '../src/app';\n\ndescribe('application composition', () => {\n  it('connects the auth and messaging modules', () => {\n    const app = createApplication();\n    expect(app.auth).toBeDefined();\n    expect(app.messages).toBeDefined();\n  });\n});\n`,
  "BUILD_MANIFEST.json": JSON.stringify(
    {
      kind: "illustrative-design-data",
      application: "Team Messenger",
      blueprint_version: 3,
      modules: ["authentication", "messaging", "file-sharing", "ui"],
      sources: ["sample-labs/session-kit", "sample-collective/thread-core"],
      execution: "Not executed. This is a visual prototype.",
    },
    null,
    2,
  ),
  "THIRD_PARTY_NOTICES.md":
    "# Third-party notices\n\nIllustrative attribution layout.\n\n## session-kit\nSample repository · MIT\n\n## thread-core\nSample repository · Apache-2.0\n\nActual attribution will come from the real build manifest.\n",
};

export function readLocation(): { theme: Theme; screen: Screen } {
  const [theme, screen] = location.hash.replace("#", "").split("/");
  return {
    theme: theme && theme in themes ? (theme as Theme) : "coven",
    screen: screens.some((s) => s.id === screen)
      ? (screen as Screen)
      : "projects",
  };
}
