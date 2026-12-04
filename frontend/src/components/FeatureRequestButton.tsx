import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Dialog } from "./Dialog";
import { ApiError, submitFeatureRequest } from "../api/client";

export const FEATURE_REQUEST_MAX_LENGTH = 4000;

/** Opens the "Request a feature" box. Each request is emailed to the team inbox. */
export function FeatureRequestButton({ className = "" }: { className?: string }) {
  const [open, setOpen] = useState(false);
  // Stable, so parent re-renders never re-run Dialog's focus handling mid-typing.
  const close = useCallback(() => setOpen(false), []);
  return (
    <>
      <button
        aria-haspopup="dialog"
        className={`feature-request-button ${className}`.trim()}
        onClick={() => setOpen(true)}
        type="button"
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.2 1 2V17h6v-.3c0-.8.4-1.5 1-2A7 7 0 0 0 12 2Z" />
        </svg>
        Request a feature
      </button>
      {open && <FeatureRequestDialog onClose={close} />}
    </>
  );
}

export function FeatureRequestDialog({ onClose }: { onClose: () => void }) {
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const doneRef = useRef<HTMLButtonElement>(null);
  const trimmed = message.trim();

  // Start in the text box; after sending, the form is replaced by the
  // confirmation, so move focus to its Done button.
  useEffect(() => {
    (sent ? doneRef : textareaRef).current?.focus();
  }, [sent]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!trimmed || sending) return;
    setSending(true);
    setError("");
    try {
      await submitFeatureRequest({ message: trimmed, page: window.location.pathname });
      setSent(true);
      setMessage("");
    } catch (failure) {
      setError(
        failure instanceof ApiError
          ? failure.message
          : "Your request could not be sent. Check your connection and try again.",
      );
    } finally {
      setSending(false);
    }
  };

  return (
    <Dialog labelledBy="feature-request-title" onClose={onClose} className="settings-modal setting-update-modal feature-request-modal">
      <div className="settings-modal-header">
        <div>
          <span className="eyebrow">Help shape Session Smith</span>
          <h2 id="feature-request-title">Request a feature</h2>
        </div>
        <button aria-label="Close dialog" className="modal-close-button" onClick={onClose} type="button">
          ×
        </button>
      </div>
      {sent ? (
        <div className="setting-update-body">
          <p role="status" className="feature-request-sent">
            <strong>Thanks! Your request is on its way to the team.</strong>
            <br />
            We read every request, and we may reply by email if we have questions.
          </p>
          <div className="settings-confirm-actions">
            <button className="secondary" onClick={() => setSent(false)} type="button">
              Send another
            </button>
            <button onClick={onClose} ref={doneRef} type="button">
              Done
            </button>
          </div>
        </div>
      ) : (
        <form className="setting-update-body" onSubmit={submit}>
          <p>What would make Session Smith better for you and your table? Describe the feature and the problem it would solve.</p>
          <label>
            Your idea
            <textarea
              aria-describedby="feature-request-hint feature-request-count"
              maxLength={FEATURE_REQUEST_MAX_LENGTH}
              onChange={(event) => setMessage(event.target.value)}
              placeholder="e.g. An initiative tracker on the session prep page, so I can run combat without a separate app."
              ref={textareaRef}
              value={message}
            />
          </label>
          <div className="feature-request-meta">
            <span id="feature-request-hint">Sent to the Session Smith team with your account name and email so we can follow up.</span>
            <span id="feature-request-count" className="feature-request-count">
              {message.length}/{FEATURE_REQUEST_MAX_LENGTH}
            </span>
          </div>
          {error && (
            <p className="settings-validation-message" role="alert">
              {error}
            </p>
          )}
          <div className="settings-confirm-actions">
            <button className="secondary" onClick={onClose} type="button">
              Cancel
            </button>
            <button disabled={!trimmed || sending} type="submit">
              {sending ? "Sending…" : "Send request"}
            </button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
