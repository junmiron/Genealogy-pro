/** One dialog primitive and one confirmation, built on the native `<dialog>` element.
 *
 * The browser owns the modal role and focus containment; this wrapper owns open/close,
 * focus restore to the trigger, and Escape through the dialog's cancel event.
 */

import { useEffect, useRef, type ReactNode } from "react";

import { useLocale } from "../lib/i18n";

interface DialogProps {
  open: boolean;
  title: string;
  onClose: () => void;
  children?: ReactNode;
  actions?: ReactNode;
}

export function Dialog({ open, title, onClose, children, actions }: DialogProps) {
  const { t } = useLocale();
  const ref = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open) {
      trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (typeof dialog.showModal === "function" && !dialog.open) dialog.showModal();
      else dialog.setAttribute("open", "");
      dialog.focus();
    } else {
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      dialog.removeAttribute("open");
      trigger.current?.focus();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      className="app-dialog"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header className="modal-header">
        <h3>{title}</h3>
        <button type="button" className="btn-close" onClick={onClose} aria-label={t("dialog.close")}>
          ✕
        </button>
      </header>
      <div className="modal-body">{children}</div>
      {actions && <div className="modal-actions">{actions}</div>}
    </dialog>
  );
}

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: string;
  onConfirm: () => void;
  onCancel: () => void;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
}

export function ConfirmDialog({
  open,
  title,
  message,
  onConfirm,
  onCancel,
  confirmLabel,
  cancelLabel,
  danger = false,
}: ConfirmDialogProps) {
  const { t } = useLocale();
  return (
    <Dialog
      open={open}
      title={title}
      onClose={onCancel}
      actions={
        <>
          <button type="button" className="btn-secondary" onClick={onCancel}>
            {cancelLabel ?? t("dialog.cancel")}
          </button>
          <button
            type="button"
            className={danger ? "btn-danger" : "btn-primary"}
            onClick={onConfirm}
          >
            {confirmLabel ?? t("dialog.confirm")}
          </button>
        </>
      }
    >
      <p>{message}</p>
    </Dialog>
  );
}
