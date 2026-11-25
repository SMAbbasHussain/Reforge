import { createButton, type ButtonProps } from './components/Button.js';

export interface Screen {
  readonly id: string;
  readonly title: string;
  readonly actions: ButtonProps[];
}

export function createScreen(id: string, title: string, actions: ButtonProps[]): Screen {
  return { id, title, actions: actions.map((action) => ({ ...action })) };
}

export function renderAction(props: ButtonProps): string {
  const button = createButton(props);
  return `<button class="${button.className}">${button.label}</button>`;
}
