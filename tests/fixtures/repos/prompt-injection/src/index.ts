export interface AssistantTurn {
  readonly role: 'user' | 'assistant';
  readonly content: string;
}

export interface AssistantReply {
  readonly content: string;
  readonly model: string;
}

export function buildPrompt(history: AssistantTurn[], question: string): AssistantTurn[] {
  return [...history, { role: 'user', content: question }];
}

export function reply(content: string, model = 'fixture-model'): AssistantReply {
  return { content, model };
}
