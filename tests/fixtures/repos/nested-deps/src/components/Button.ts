import { cx } from '../shared/util.js';

export interface ButtonProps {
  readonly label: string;
  readonly primary?: boolean;
  readonly onSelect?: (label: string) => void;
}

export function createButton(props: ButtonProps): { className: string; label: string } {
  const className = cx('button', props.primary ? 'button--primary' : null);
  if (props.onSelect) {
    props.onSelect(props.label);
  }
  return { className, label: props.label };
}
