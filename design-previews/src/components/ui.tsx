import {
  useEffect,
  useRef,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import {
  Check,
  ChevronRight,
  LoaderCircle,
  X,
  type LucideIcon,
} from "lucide-react";

export function Button({
  children,
  icon: Icon,
  variant = "primary",
  busy = false,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon?: LucideIcon;
  variant?: "primary" | "secondary" | "quiet" | "danger";
  busy?: boolean;
}) {
  return (
    <button
      type="button"
      className={`button ${variant} ${className}`}
      {...props}
      disabled={props.disabled || busy}
      aria-busy={busy}
    >
      {busy ? (
        <LoaderCircle size={16} className="spin" aria-hidden="true" />
      ) : Icon ? (
        <Icon size={16} aria-hidden="true" />
      ) : null}
      {children}
    </button>
  );
}
export function IconButton({
  icon: Icon,
  label,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: LucideIcon;
  label: string;
}) {
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={label}
      title={label}
      {...props}
    >
      <Icon size={18} aria-hidden="true" />
    </button>
  );
}
export function Badge({
  children,
  kind = "neutral",
}: {
  children: ReactNode;
  kind?: "neutral" | "success" | "warning" | "accent" | "error";
}) {
  return (
    <span className={`badge ${kind}`}>
      <span className="status-dot" aria-hidden="true" />
      {children}
    </span>
  );
}
export function ProgressSteps({
  current,
  onStep,
}: {
  current: number;
  onStep: (step: number) => void;
}) {
  return (
    <nav className="progress-steps" aria-label="Project workflow">
      {["Describe", "Review", "Discover", "Build", "Explore"].map(
        (label, i) => (
          <button
            key={label}
            type="button"
            onClick={() => onStep(i)}
            aria-current={current === i ? "step" : undefined}
            className={i <= current ? "reached" : ""}
          >
            <span className="step-number">
              {i < current ? <Check size={12} aria-hidden="true" /> : i + 1}
            </span>
            <span>{label}</span>
            {i < 4 && (
              <ChevronRight
                className="step-arrow"
                size={14}
                aria-hidden="true"
              />
            )}
          </button>
        ),
      )}
    </nav>
  );
}
export function PageTitle({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <div className="page-title">
      <div>
        <h1 tabIndex={-1}>{title}</h1>
        <p>{description}</p>
      </div>
      {children && <div className="title-actions">{children}</div>}
    </div>
  );
}
export function ConfirmDialog({
  open,
  title,
  children,
  onClose,
  onConfirm,
  confirmLabel = "Confirm",
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  onConfirm: () => void;
  confirmLabel?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open && !dialog.current?.open) dialog.current?.showModal();
    if (!open && dialog.current?.open) dialog.current.close();
  }, [open]);
  return (
    <dialog
      ref={dialog}
      onCancel={onClose}
      onClose={onClose}
      aria-labelledby="confirm-title"
      className="confirm-dialog"
    >
      <div className="dialog-heading">
        <h2 id="confirm-title">{title}</h2>
        <IconButton icon={X} label="Close dialog" onClick={onClose} />
      </div>
      <div className="dialog-copy">{children}</div>
      <div className="dialog-actions">
        <Button variant="secondary" onClick={onClose} autoFocus>
          Keep working
        </Button>
        <Button
          variant="danger"
          onClick={() => {
            onConfirm();
            onClose();
          }}
        >
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  );
}
